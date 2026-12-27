"""OpenAI 兼容协议的大模型适配器，多提供方按顺序自动切换。"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from functools import partial
import json
import logging
import re

import httpx

from .peizhi import LlmProvider

logger = logging.getLogger('ai_zhujiao.llm')
# 剩余时间少于该值时不再尝试下一家，避免在前端超时之后才返回。
MIN_ATTEMPT_SECONDS = 6


class ZhujiaoFailure(Exception):
    def __init__(self, message: str, status: int = 503, retryable: bool = True):
        self.message = message
        self.status = status
        self.retryable = retryable
        super().__init__(message)


STATUS_MESSAGES = {
    401: 'AI 鉴权失败，请检查后端密钥。',
    402: 'AI 账户余额不足，请联系管理员。',
    403: 'AI 服务权限不足，请检查账号。',
    429: 'AI 请求较多或额度受限，请稍后重试。',
}


def parse_json_object(content: str) -> dict:
    """兼容不支持 JSON 模式的模型：去掉代码围栏，取第一个完整对象。"""
    text = content.strip()
    fence = re.match(r'^```(?:json)?\s*([\s\S]*?)\s*```$', text)
    if fence:
        text = fence.group(1)
    try:
        value = json.loads(text)
    except ValueError:
        start, end = text.find('{'), text.rfind('}')
        if start < 0 or end <= start:
            raise ZhujiaoFailure('AI 回复格式异常，请重试。', 502) from None
        try:
            value = json.loads(text[start:end + 1])
        except ValueError:
            raise ZhujiaoFailure('AI 回复格式异常，请重试。', 502) from None
    if not isinstance(value, dict):
        raise ZhujiaoFailure('AI 回复格式异常，请重试。', 502)
    return value


class CompatibleCompletion:
    """调用 ``/chat/completions``；任一提供方失败时尝试下一个。"""

    def __init__(self, providers: list[LlmProvider], timeout: float = 40, json_mode: bool = True, transport=None):
        self.providers = providers
        self.timeout = timeout
        self.json_mode = json_mode
        self.transport = transport
        self.last_provider = ''

    @asynccontextmanager
    async def tutor_session(self, deadline=None, review_required=True):
        """同一问题复用连接和可用的请求格式，不跨学生保留连接状态或改变配置顺序。"""
        routes = [(provider, self.json_mode) for provider in self.providers]
        async with httpx.AsyncClient(follow_redirects=False, transport=self.transport, trust_env=False) as client:
            yield partial(self._complete, client, routes)

    async def complete(self, system: str, payload: dict, max_tokens: int = 1600, deadline: float | None = None) -> dict:
        async with self.tutor_session() as complete:
            return await complete(system, payload, max_tokens, deadline)

    async def _complete(self, client, routes, system: str, payload: dict, max_tokens: int, deadline: float | None) -> dict:
        """deadline 为事件循环时间；同一次提问的回答与审查共用，切换备用模型也不会超出。"""
        if not routes:
            raise ZhujiaoFailure('智能助教尚未配置大模型，请联系管理员在 backend/.env 中设置。', 503, False)
        loop = asyncio.get_running_loop()
        failure = None
        for index, (provider, json_mode) in enumerate(routes):
            timeout = self.timeout
            if deadline is not None:
                remaining = deadline - loop.time()
                if remaining < MIN_ATTEMPT_SECONDS:
                    failure = failure or ZhujiaoFailure('AI 回复超时，请稍后重试。', 504)
                    break
                timeout = min(timeout, remaining)
            try:
                result, used_json = await self._call(client, provider, json_mode, system, payload, max_tokens, timeout)
                # 复核先走刚才成功的路径；若失败，其余备用模型仍可用。
                routes.pop(index)
                routes.insert(0, (provider, used_json))
                self.last_provider = provider.label
                return result
            except ZhujiaoFailure as error:
                logger.warning('大模型 %s 调用失败（%s）：%s', provider.label, error.status, error.message)
                failure = error
                if not error.retryable:
                    break
        raise failure or ZhujiaoFailure('AI 服务暂时不可用，请稍后重试。')

    async def _call(self, client: httpx.AsyncClient, provider: LlmProvider, json_mode: bool, system: str,
                    payload: dict, max_tokens: int, timeout: float) -> tuple[dict, bool]:
        body = dict(model=provider.model, max_tokens=max_tokens, temperature=0.3, stream=False, messages=[
            {'role': 'system', 'content': system},
            {'role': 'user', 'content': json.dumps(payload, ensure_ascii=False)}])
        headers = {'Authorization': 'Bearer ' + provider.api_key} if provider.api_key else {}
        url = provider.base_url + '/chat/completions'
        try:
            limits = httpx.Timeout(timeout, connect=min(8, timeout))
            request_body = {**body, 'response_format': {'type': 'json_object'}} if json_mode else body
            response = await client.post(url, headers=headers, timeout=limits, json=request_body)
            if json_mode and response.status_code in {400, 422}:
                json_mode = False
                response = await client.post(url, headers=headers, timeout=limits, json=body)
        except httpx.TimeoutException:
            raise ZhujiaoFailure('AI 回复超时，请稍后重试。', 504) from None
        except httpx.HTTPError:
            raise ZhujiaoFailure('暂时无法连接 AI 服务，请检查网络后重试。') from None
        if response.status_code != 200:
            # 上游正文只截取少量写入服务端日志，不回传给学生，避免泄露密钥或内部信息。
            logger.warning('大模型 %s 返回 HTTP %s：%s', provider.label, response.status_code,
                           response.text[:200].replace(provider.api_key, '***') if provider.api_key else response.text[:200])
            raise ZhujiaoFailure(STATUS_MESSAGES.get(response.status_code, 'AI 服务暂时不可用，请稍后重试。'))
        if len(response.content) > 300_000:
            raise ZhujiaoFailure('AI 返回内容过大，请缩小问题范围。', 502)
        try:
            choice = response.json()['choices'][0]
            content = choice['message']['content']
            if choice.get('finish_reason') not in (None, 'stop'):
                raise ZhujiaoFailure('AI 回复未完整生成，请缩小问题范围后重试。', 502)
        except (KeyError, IndexError, TypeError, ValueError):
            raise ZhujiaoFailure('AI 回复格式异常，请重试。', 502) from None
        if not isinstance(content, str):
            raise ZhujiaoFailure('AI 回复格式异常，请重试。', 502)
        return parse_json_object(content), json_mode
