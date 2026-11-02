"""OpenAI 兼容协议的大模型适配器，多提供方按顺序自动切换。"""
from __future__ import annotations

import asyncio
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

    async def complete(self, system: str, payload: dict, max_tokens: int = 1600, deadline: float | None = None) -> dict:
        """deadline 为事件循环时间；同一次提问的回答与审查共用，切换备用模型也不会超出。"""
        if not self.providers:
            raise ZhujiaoFailure('AI 助教尚未配置大模型，请联系管理员在 backend/.env 中设置。', 503, False)
        loop = asyncio.get_running_loop()
        failure = None
        for provider in self.providers:
            timeout = self.timeout
            if deadline is not None:
                remaining = deadline - loop.time()
                if remaining < MIN_ATTEMPT_SECONDS:
                    failure = failure or ZhujiaoFailure('AI 回复超时，请稍后重试。', 504)
                    break
                timeout = min(timeout, remaining)
            try:
                result = await self._call(provider, system, payload, max_tokens, timeout)
                self.last_provider = provider.label
                return result
            except ZhujiaoFailure as error:
                logger.warning('大模型 %s 调用失败（%s）：%s', provider.label, error.status, error.message)
                failure = error
                if not error.retryable:
                    break
        raise failure or ZhujiaoFailure('AI 服务暂时不可用，请稍后重试。')

    async def _call(self, provider: LlmProvider, system: str, payload: dict, max_tokens: int,
                    timeout: float | None = None) -> dict:
        body = dict(model=provider.model, max_tokens=max_tokens, temperature=0.3, stream=False, messages=[
            {'role': 'system', 'content': system},
            {'role': 'user', 'content': json.dumps(payload, ensure_ascii=False)}])
        headers = {'Authorization': 'Bearer ' + provider.api_key} if provider.api_key else {}
        url = provider.base_url + '/chat/completions'
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(timeout or self.timeout, connect=8), follow_redirects=False,
                                         transport=self.transport, trust_env=False) as client:
                response = None
                if self.json_mode:
                    response = await client.post(url, headers=headers,
                                                 json={**body, 'response_format': {'type': 'json_object'}})
                # 部分兼容接口不支持 response_format，去掉后重试一次。
                if response is None or response.status_code in {400, 422}:
                    response = await client.post(url, headers=headers, json=body)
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
        return parse_json_object(content)
