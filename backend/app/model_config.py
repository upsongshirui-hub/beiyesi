"""平台模型服务配置：管理控制台里的「模型服务」设置。

设计对齐 OpenMAIC 的做法：把原本只能改 `.env` 的模型配置搬到界面里。

- 平台级配置（不是每位老师各自的设置），只有管理员可改；
- 服务地址 / 模型名 / API Key 保存到 `backend/.env`，重启后仍然生效；
- 保存时同步更新内存里的 `Settings` 与进程环境，`api` 通道无需重启；
- API Key 永远只返回“已设置”和尾部提示，不回传明文；
- 当前通道是 `dsh` / `bl` 时，界面会说明模型由对应运行时提供，并提示切换方式。
"""
from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from .core import AppError, current_member, require_roles
from .model_providers import TRANSPORTS, model_transport

router = APIRouter(tags=["平台设置"])

BACKEND = Path(__file__).resolve().parents[1]
DEFAULT_ENV_FILE = BACKEND / ".env"

TRANSPORT_LABELS = {
    "api": "OpenAI 兼容 API",
    "bl": "百炼 CLI（bl）",
    "dsh": "DSH 运行时",
}
TRANSPORT_NOTES = {
    "api": "直接调用 OpenAI 兼容端点；保存后立即生效。",
    "bl": "由服务器上已登录的百炼 CLI 提供模型；切换后建议重启平台。",
    "dsh": "由 DSH 运行时提供模型（当前部署默认）；切换后建议重启平台。",
}
API_ENV_KEYS = ("OPENAI_BASE_URL", "GPT_MODEL", "OPENAI_API_KEY",
                "DEEPSEEK_BASE_URL", "DEEPSEEK_MODEL", "DEEPSEEK_API_KEY")


class ModelConfigInput(BaseModel):
    transport: Literal["api", "bl", "dsh"] = "api"
    base_url: str = Field(min_length=1, max_length=500)
    model: str = Field(min_length=1, max_length=200)
    api_key: str | None = Field(default=None, max_length=500)


def _env_file() -> Path:
    override = os.getenv("JINKE_MODEL_ENV_FILE")
    return Path(override) if override else DEFAULT_ENV_FILE


def _read_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def update_env_file(path: Path, updates: dict[str, str]) -> None:
    """只改指定键，保留注释与其他行；临时文件 + 原子替换。"""
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.is_file() else []
    seen: set[str] = set()
    result: list[str] = []
    for raw in lines:
        stripped = raw.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            if key in updates:
                result.append(f"{key}={updates[key]}")
                seen.add(key)
                continue
        result.append(raw)
    for key, value in updates.items():
        if key not in seen:
            result.append(f"{key}={value}")
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text("\n".join(result) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def _mask_key(value: str | None) -> dict[str, object]:
    value = value or ""
    if not value:
        return {"set": False, "hint": ""}
    hint = f"{value[:4]}…{value[-4:]}" if len(value) >= 12 else "已设置"
    return {"set": True, "hint": hint}


def _settings(request: Request):
    return request.app.state.settings


def _view(request: Request) -> dict[str, object]:
    settings = _settings(request)
    transport = model_transport()
    env = _read_env(_env_file())
    return {
        "transport": transport,
        "transport_label": TRANSPORT_LABELS.get(transport, transport),
        "transport_note": TRANSPORT_NOTES.get(transport, ""),
        "transports": [{"value": value, "label": TRANSPORT_LABELS[value], "note": TRANSPORT_NOTES[value]}
                       for value in TRANSPORTS],
        "api": {
            "base_url": settings.openai_base_url or "",
            "model": getattr(settings, "gpt_model", "") or "",
            "api_key": _mask_key(getattr(settings, "openai_api_key", None) or env.get("OPENAI_API_KEY")),
        },
        "env_file": str(_env_file()),
        "model_ready": bool((getattr(settings, "openai_api_key", None) or env.get("OPENAI_API_KEY"))
                            and (settings.openai_base_url or env.get("OPENAI_BASE_URL"))
                            and (getattr(settings, "gpt_model", "") or env.get("GPT_MODEL"))),
    }


@router.get("/model-config")
def get_model_config(request: Request, member=Depends(current_member)):
    """所有登录用户可读状态；只有管理员能改（前端据此显示不同界面）。"""
    view = _view(request)
    view["editable"] = member.role == "admin"
    return view


def _validate(payload: ModelConfigInput) -> None:
    if not payload.base_url.startswith(("http://", "https://")):
        raise AppError(422, "MODEL_BASE_URL_INVALID", "服务地址必须以 http:// 或 https:// 开头")
    if not payload.model.strip():
        raise AppError(422, "MODEL_NAME_INVALID", "模型名不能为空")
    if payload.api_key is not None and payload.api_key.strip() and len(payload.api_key.strip()) < 8:
        raise AppError(422, "MODEL_API_KEY_INVALID", "API Key 看起来过短，请检查是否复制完整")


def _apply_runtime(request: Request, payload: ModelConfigInput) -> None:
    settings = _settings(request)
    key = (payload.api_key or "").strip()
    base_url = payload.base_url.strip().rstrip("/")
    model = payload.model.strip()
    os.environ["JINKE_MODEL_TRANSPORT"] = payload.transport
    os.environ["OPENAI_BASE_URL"] = base_url
    os.environ["GPT_MODEL"] = model
    os.environ["DEEPSEEK_BASE_URL"] = base_url
    os.environ["DEEPSEEK_MODEL"] = model
    settings.openai_base_url = base_url
    settings.gpt_model = model
    settings.deepseek_base_url = base_url
    settings.deepseek_model = model
    if key:
        os.environ["OPENAI_API_KEY"] = key
        os.environ["DEEPSEEK_API_KEY"] = key
        settings.openai_api_key = key
        settings.deepseek_api_key = key


@router.put("/model-config")
def save_model_config(payload: ModelConfigInput, request: Request,
                      member=Depends(require_roles("admin"))):
    _validate(payload)
    updates = {
        "JINKE_MODEL_TRANSPORT": payload.transport,
        "OPENAI_BASE_URL": payload.base_url.strip().rstrip("/"),
        "GPT_MODEL": payload.model.strip(),
        "DEEPSEEK_BASE_URL": payload.base_url.strip().rstrip("/"),
        "DEEPSEEK_MODEL": payload.model.strip(),
    }
    key = (payload.api_key or "").strip()
    if key:
        updates["OPENAI_API_KEY"] = key
        updates["DEEPSEEK_API_KEY"] = key
    update_env_file(_env_file(), updates)
    _apply_runtime(request, payload)
    view = _view(request)
    view["editable"] = True
    view["saved"] = True
    view["restart_recommended"] = payload.transport != "api"
    return view


@router.post("/model-config/test")
def test_model_config(request: Request, member=Depends(require_roles("admin"))):
    """只测当前已保存的 api 通道配置；dsh/bl 通道由运行时提供，不在这里假装成功。"""
    settings = _settings(request)
    transport = model_transport()
    if transport != "api":
        return {
            "ok": False,
            "skipped": True,
            "message": f"当前模型通道为「{TRANSPORT_LABELS.get(transport, transport)}」，"
                       "模型由运行时提供，无需在此测试。切换到 OpenAI 兼容 API 后可测试直连。",
        }
    api_key = (getattr(settings, "openai_api_key", None) or "").strip()
    base_url = (settings.openai_base_url or "").strip().rstrip("/")
    model = (getattr(settings, "gpt_model", "") or "").strip()
    if not (api_key and base_url and model):
        raise AppError(422, "MODEL_CONFIG_INCOMPLETE", "服务地址、模型名或 API Key 尚未填全")
    started = time.monotonic()
    try:
        response = httpx.post(
            f"{base_url}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={"model": model, "messages": [{"role": "user", "content": "只回复：OK"}],
                  "max_tokens": 8, "temperature": 0},
            timeout=20.0,
        )
    except httpx.HTTPError as error:
        raise AppError(502, "MODEL_TEST_NETWORK", f"连接模型服务失败：{type(error).__name__}") from error
    latency_ms = int((time.monotonic() - started) * 1000)
    if response.status_code >= 400:
        detail = response.text[:300].replace("\n", " ")
        raise AppError(502, "MODEL_TEST_REJECTED",
                       f"模型服务返回 {response.status_code}：{detail}")
    return {"ok": True, "latency_ms": latency_ms, "model": model,
            "message": f"连接成功，模型 {model} 在 {latency_ms} ms 内返回。"}
