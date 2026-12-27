"""Production-facing DSH subprocess adapter; credentials stay in DSH's config."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import shutil
import subprocess
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
BRIDGE = ROOT / "tools" / "dsh" / "runtime.mjs"


def _environment() -> dict[str, str]:
    from .env_compat import mirror_env
    return mirror_env(os.environ)


def inspect_runtime() -> dict[str, Any]:
    node = shutil.which("node")
    if not node or not BRIDGE.is_file():
        return {"installed": False, "configured": False, "network_verified": False,
                "missing_configuration": ["教学智能体 / Node 运行时"], "model": "", "provider": ""}
    try:
        completed = subprocess.run([node, str(BRIDGE)], input='{"operation":"inspect"}',
                                   capture_output=True, text=True, encoding="utf-8", timeout=15,
                                   cwd=str(ROOT), env=_environment())
        status = json.loads(completed.stdout)
        if completed.returncode or not isinstance(status, dict) or status.get("error"):
            raise ValueError("invalid status")
        return status
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {"installed": False, "configured": False, "network_verified": False,
                "missing_configuration": ["教学智能体配置无法读取或运行时不可启动"], "model": "", "provider": ""}


async def _stop(process: asyncio.subprocess.Process) -> None:
    if process.returncode is not None:
        return
    # Only terminate the subprocess tree owned by this request.
    if os.name == "nt":
        killer = await asyncio.create_subprocess_exec("taskkill", "/PID", str(process.pid), "/T", "/F",
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
        await killer.wait()
    else:
        process.terminate()
    try:
        await asyncio.wait_for(process.wait(), 5)
    except asyncio.TimeoutError:
        process.kill()
        await process.wait()


def _outer_call_budget() -> float:
    """外层 _provider_call 的单次预算；内层看门狗必须早于它触发（问题清单 P0-06）。

    历史缺陷：外层 300s×3 重试 < DSH 内层 600s，内层永远来不及超时，
    外层 kill 后重试会再发起一次付费调用。
    """
    return max(1.0, float(os.getenv("MODEL_REQUEST_TIMEOUT_SECONDS",
                                     os.getenv("MODEL_READ_TIMEOUT_SECONDS", "900"))))


async def run(request: dict[str, Any], *, timeout: float = 600, tutor_input: asyncio.Future[str] | None = None) -> dict[str, Any]:
    from .qmd import ProviderError
    node = shutil.which("node")
    if not node:
        raise ProviderError("服务器缺少 Node / 教学智能体运行时", "MODEL_NOT_CONFIGURED")
    # 内层超时统一收敛到“外层预算 - 30s”，无论环境变量怎么写都不会倒挂。
    timeout = max(1.0, min(float(timeout), _outer_call_budget() - 30.0))
    request = {**request, "timeout_ms": int(timeout * 1000)}
    process = None
    try:
        args = []
        if tutor_input is not None:
            if request.get("task") != "student-tutor" or request.get("operation") != "generate" or request.get("user"):
                raise ValueError("Only a blank student reviewer may wait for input")
            args.append("--tutor-review")
        process = await asyncio.create_subprocess_exec(node, str(BRIDGE), *args, cwd=str(ROOT), env=_environment(),
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        body = json.dumps(request, ensure_ascii=False).encode()
        if tutor_input is not None:
            async with asyncio.timeout(timeout + 15):
                process.stdin.write(body + b"\n")
                await process.stdin.drain()
                body = json.dumps(await tutor_input, ensure_ascii=False).encode() + b"\n"
        stdout, _ = await asyncio.wait_for(process.communicate(body), timeout + 15)
        payload = json.loads(stdout)
        if payload.get("error"):
            error = payload["error"]
            message = str(error.get("message", "教学智能体调用失败"))
            lower = message.lower()
            if any(word in lower for word in ("insufficient balance", "余额不足", "arrearage", "insufficientbalance")):
                raise ProviderError("本次教学智能体调用所用模型账号返回余额不足，请核对该账号计费状态后继续；已保存内容不会丢失。",
                                    "MODEL_INSUFFICIENT_BALANCE", False)
            if any(word in lower for word in ("throttl", "ratelimit", "rate limit", "too many requests")):
                raise ProviderError("模型限流，平台将稍后自动重试", "MODEL_RATE_LIMITED", True)
            if any(word in lower for word in ("invalidapikey", "unauthorized", "authentication", "accessdenied")):
                raise ProviderError("本次模型调用认证或权限失败，请检查当前教学智能体／百炼账号和模型权限", "MODEL_AUTH_FAILED", False)
            code = error.get("code", "DSH_RUNTIME_FAILED")
            # 传输抖动（结果缺失/超时/崩溃/连接断开）是可重试的；认证/余额/参数错误仍不重试。
            retryable = code in {"DSH_RESULT_MISSING", "DSH_TIMEOUT", "DSH_CRASH", "DSH_TRANSPORT",
            "RESULT_MISSING", "DSH_CONNECTION"} or (code == "TRANSPORT" and request.get("operation") == "generate")
            failure = ProviderError(message, code, retryable)
            failure.details = {"diagnostics": error.get("diagnostics", [])[:18]}
            raise failure
        if process.returncode:
            raise ProviderError("教学智能体制作进程未正常完成", "DSH_RUNTIME_FAILED")
        return payload
    except asyncio.TimeoutError as exc:
        # Tool timeouts must not automatically resubmit a paid media task.
        raise ProviderError("教学智能体制作超时，请检查已有任务后重试", "DSH_TIMEOUT", False) from exc
    except (OSError, ValueError) as exc:
        raise ProviderError("教学智能体运行时不可启动或未返回有效结果", "DSH_RUNTIME_FAILED", False) from exc
    finally:
        if process is not None:
            await asyncio.shield(_stop(process))


class DshProvider:
    def __init__(self, status: dict[str, Any] | None = None):
        self.status = status or inspect_runtime()
        self.api_key = "dsh-configured" if self.status.get("configured") and self.status.get("installed") and self.status.get("configuration_readable", True) else ""
        self.model = self.status.get("model") or "教学智能体未配置"
        self.base_url = "dsh://" + str(self.status.get("provider", "")) + "/" + str(self.status.get("config_fingerprint", ""))
        self.last_usage: dict[str, Any] = {}
        self.last_evidence: dict[str, Any] = {}

    async def generate_json(self, *, system: str, user: str, schema: dict[str, Any], task: str,
                            max_tokens: int | None = None, tutor_input: asyncio.Future[str] | None = None) -> dict[str, Any]:
        from .qmd import ProviderError
        self.last_usage, self.last_evidence = {}, {}
        if not self.api_key:
            raise ProviderError("请检查教学智能体的 DeepSeek 配置：" + "；".join(self.status.get("missing_configuration", [])),
                                "MODEL_NOT_CONFIGURED")
        request = {"operation": "generate", "system": system, "user": user, "schema": schema, "task": task,
                   "config_fingerprint": self.status.get("config_fingerprint")}
        if task == "student-tutor" and max_tokens:
            request["max_tokens"] = max_tokens
        options = {"tutor_input": tutor_input} if tutor_input is not None else {}
        payload = await run(request, timeout=float(os.getenv("JINKE_DSH_TIMEOUT_SECONDS", "600")), **options)
        self.last_evidence = payload["evidence"]
        self.last_usage = {**payload.get("usage", {}), "dsh": self.last_evidence}
        return payload["result"]


def call_tool(server: str | Path, tool: str, arguments: dict[str, Any], *, timeout: int = 300) -> dict[str, Any]:
    # Synchronous OCR/search/video callers run outside the HTTP event loop.
    return asyncio.run(run({"operation": "tool", "server": str(server), "tool": tool, "arguments": arguments},
                           timeout=timeout))["result"]
