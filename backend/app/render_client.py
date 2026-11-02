"""平台侧"独立渲染服务"客户端。

- `JINKE_RENDER_SERVICE_URL` 未配置：不启用（平台继续走本机 MCP 渲染，行为不变）。
- 已配置：提交 → 轮询 → 取消；服务不可达时抛 `RENDER_SERVICE_UNAVAILABLE`，由调用方决定是否回退本机渲染。
"""
from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any, Callable

import httpx


class RenderServiceNotConfigured(RuntimeError):
    pass


class RenderServiceError(RuntimeError):
    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.details = details or {}


def service_url() -> str | None:
    value = (os.getenv("JINKE_RENDER_SERVICE_URL") or "").strip()
    return value.rstrip("/") or None


def _client_factory(timeout: float) -> httpx.Client:
    return httpx.Client(timeout=timeout)


def render_via_service(manifest_path: Path | str, timeout_seconds: int,
                       cancel_check: Callable[[], bool] | None = None, *,
                       poll_seconds: float | None = None) -> dict[str, Any]:
    base = service_url()
    if not base:
        raise RenderServiceNotConfigured("未配置独立渲染服务")
    poll = poll_seconds if poll_seconds is not None else float(os.getenv("JINKE_RENDER_POLL_SECONDS", "1") or 1)
    deadline = time.monotonic() + max(30, int(timeout_seconds)) + 30
    with _client_factory(30.0) as client:
        try:
            response = client.post(f"{base}/render", json={"manifest_path": str(manifest_path),
                                                           "timeout_seconds": int(timeout_seconds)})
        except httpx.HTTPError as exc:
            raise RenderServiceError("RENDER_SERVICE_UNAVAILABLE", f"渲染服务不可达：{type(exc).__name__}") from exc
        if response.status_code >= 400:
            raise RenderServiceError("RENDER_SERVICE_SUBMIT_FAILED",
                                     f"渲染服务提交失败（{response.status_code}）",
                                     {"detail": response.text[:300]})
        job = response.json()
        job_id = job.get("job_id")
        if not job_id:
            raise RenderServiceError("RENDER_SERVICE_SUBMIT_FAILED", "渲染服务没有返回任务号")
        while True:
            if cancel_check and cancel_check():
                try:
                    client.post(f"{base}/render/{job_id}/cancel", timeout=10.0)
                except httpx.HTTPError:
                    pass
                raise RenderServiceError("RENDER_CANCELLED", "用户已停止视频制作")
            try:
                state = client.get(f"{base}/render/{job_id}").json()
            except (httpx.HTTPError, ValueError) as exc:
                raise RenderServiceError("RENDER_SERVICE_UNAVAILABLE",
                                         f"渲染服务状态查询失败：{type(exc).__name__}") from exc
            status = str(state.get("status") or "")
            if status == "succeeded":
                result = state.get("result") or {}
                if not isinstance(result, dict) or not result.get("output_path"):
                    raise RenderServiceError("RENDER_SERVICE_FAILED", "渲染服务返回结果不完整")
                return result
            if status == "cancelled":
                raise RenderServiceError("RENDER_CANCELLED", "视频制作已停止")
            if status == "failed":
                raise RenderServiceError("RENDER_SERVICE_FAILED",
                                         str(state.get("error") or "渲染服务失败"),
                                         {"code": state.get("error_code")})
            if time.monotonic() > deadline:
                raise RenderServiceError("RENDER_SERVICE_TIMEOUT", "渲染服务超过任务截止时间")
            time.sleep(max(0.2, poll))
