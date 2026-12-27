"""Student-only service for DeepSeek through the existing DSH bridge."""

import asyncio
from contextlib import asynccontextmanager
import json
import os
from threading import BoundedSemaphore, Lock
from time import monotonic
from app import dsh_runtime

_lock = Lock()
_cached = (0, None)
# Only speculative startup is limited; under load use the original serial path.
_review_warmups = BoundedSemaphore(2)


def enabled():
    return os.getenv("JINKE_MODEL_TRANSPORT", "dsh").strip().lower() == "dsh"


def current():
    global _cached
    if not enabled() or os.getenv("JINKE_STUDENT_OFFLINE") == "1" or os.getenv("JINKE_VERIFY_OFFLINE") == "1":
        return None
    with _lock:
        if _cached[0] < monotonic():
            config = dsh_runtime.inspect_runtime()
            good = (
                config.get("provider") == "deepseek-official"
                and config.get("installed")
                and config.get("configured")
                and config.get("configuration_readable", True)
                and config.get("config_fingerprint")
            )
            _cached = (monotonic() + 60, config if good else None)
        return _cached[1]


class Completion:
    label = last_provider = "DSH · DeepSeek"

    def __init__(self, config, task="student-tutor", timeout=35):
        self.config = config
        self.task = task
        self.timeout = timeout

    @asynccontextmanager
    async def tutor_session(self, deadline, review_required):
        """Warm an independent reviewer without giving it a draft or sending a model request."""
        from ai_zhujiao.bianjie import REVIEW_PROMPT

        if not review_required or self.task != 'student-tutor' or not self.config or not _review_warmups.acquire(blocking=False):
            yield self.complete
            return
        prompt = asyncio.get_running_loop().create_future()
        reviewer = asyncio.create_task(self.complete(REVIEW_PROMPT, None, 120, deadline, tutor_input=prompt))

        async def complete(system, payload, max_tokens, deadline):
            if system != REVIEW_PROMPT:
                return await self.complete(system, payload, max_tokens, deadline)
            if not prompt.done():
                prompt.set_result(json.dumps(payload, ensure_ascii=False))
            # Waiting for the draft must not consume the review model's call budget.
            async with asyncio.timeout(self.timeout):
                return await reviewer

        try:
            yield complete
        finally:
            prompt.cancel()
            reviewer.cancel()
            try:
                await asyncio.gather(reviewer, return_exceptions=True)
            finally:
                _review_warmups.release()

    async def generate(self, system, payload, schema, deadline=None, *, max_tokens=None, tutor_input=None):
        if not self.config or self.config["provider"] != "deepseek-official":
            raise ValueError("DSH 未配置")
        budget = self.timeout if tutor_input is None else 2 * self.timeout
        if deadline is not None:
            budget = min(budget, deadline - asyncio.get_running_loop().time())
        if budget <= 0:
            raise asyncio.TimeoutError
        options = dict(max_tokens=max_tokens, tutor_input=tutor_input) if self.task == 'student-tutor' else {}
        data = await asyncio.wait_for(
            dsh_runtime.DshProvider(self.config).generate_json(
                system=system, user='' if tutor_input is not None else json.dumps(payload, ensure_ascii=False),
                schema=schema, task=self.task, **options
            ),
            timeout=budget,
        )
        if not isinstance(data, dict):
            raise ValueError("返回格式无效")
        return data

    async def complete(self, system, payload, max_tokens=1600, deadline=None, *, tutor_input=None):
        from ai_zhujiao.bianjie import Draft, REVIEW_PROMPT
        from ai_zhujiao.moxing import ZhujiaoFailure

        if self.task == "student-point":
            schema = {
                "type": "object",
                "properties": {"explanation": {"type": "string"}, "formula": {"type": "string"}},
                "required": ["explanation", "formula"],
            }
        elif system == REVIEW_PROMPT:
            schema = {
                "type": "object",
                "properties": {k: {"type": "boolean"} for k in ("answer_allowed", "extension_allowed")},
                "required": ["answer_allowed", "extension_allowed"],
            }
        else:
            schema = Draft.model_json_schema()
        try:
            return await self.generate(
                system + f"\n回复长度上限 {max_tokens} tokens。", payload, schema, deadline,
                max_tokens=max_tokens, tutor_input=tutor_input
            )
        except Exception as exc:
            raise ZhujiaoFailure("DSH · DeepSeek 暂时不可用，请稍后再试。", 503, False) from exc

    async def scholar(self, system, user):
        from .duihua import MARKER, META_SCHEMA

        system = (
            system.split("输出格式：先写给学生看的正文")[0]
            + "输出 JSON 对象，text 为正文，meta 的字段如下。"
            + json.dumps(META_SCHEMA, ensure_ascii=False)
        )
        result = await self.generate(
            system,
            user,
            {
                "type": "object",
                "properties": {"text": {"type": "string"}, "meta": {"type": "object"}},
                "required": ["text", "meta"],
            },
        )
        if not isinstance(result["text"], str) or not isinstance(result["meta"], dict):
            raise ValueError("答复类型无效")
        yield (
            result["text"].replace(MARKER, "")
            + "\n"
            + MARKER
            + "\n"
            + json.dumps(result["meta"], ensure_ascii=False)
        )


async def select_evidence(candidates, prompt):
    config = await asyncio.to_thread(current)
    if not config or not candidates:
        return set()
    rows = [{"id": i, "term": n, "quote": quote} for i, (_, n, quote) in enumerate(candidates)]
    schema = {
        "type": "object",
        "additionalProperties": False,
        "required": ["selected"],
        "properties": {
            "selected": {
                "type": "array",
                "items": {"type": "integer", "minimum": 0, "maximum": len(rows) - 1},
            }
        },
    }
    result = await Completion(config, "student-knowledge").generate(prompt, rows, schema)
    ids = result.get("selected")
    if not isinstance(ids, list) or len(ids) > len(rows):
        return set()
    return {candidates[i][0] for i in ids if type(i) is int and 0 <= i < len(rows)}
