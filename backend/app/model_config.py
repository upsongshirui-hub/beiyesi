"""平台模型与全站外部 API 服务配置：管理控制台「平台 API 配置」中心。

- 平台级配置（仅管理员可读写），持久化到 `backend/.env`（或 `JINKE_MODEL_ENV_FILE`）；
- 保存时同步更新进程环境变量、`Settings` 与 `ZhujiaoSettings`，绝大多数接口修改后立即生效；
- 所有 API Key / Secret 永远只返回是否已设置与脱敏尾号提示，绝不回传明文；
- 准确区分 `api` / `bl` / `dsh` 三类核心模型通道的就绪状态，避免 DSH / 百炼模式下误报红色缺省错误。
"""
from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, field_validator

from fastapi import APIRouter, Depends, Request

from ai_zhujiao.peizhi import LLM_PRESETS, ZhujiaoSettings, llm_provider
from .core import AppError, audit, current_member, get_db, require_roles
from .model_providers import TRANSPORTS, model_transport, transport_status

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

ALLOWED_TUTOR_PROVIDERS = tuple(LLM_PRESETS.keys())


class CleanModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ModelConfigInput(BaseModel):
    transport: Literal["api", "bl", "dsh"] = "api"
    base_url: str = Field(default="", max_length=500)
    model: str = Field(default="", max_length=200)
    api_key: str | None = Field(default=None, max_length=500)


class CoreLlmValues(CleanModel):
    transport: Literal["api", "bl", "dsh"] = "api"
    openai_base_url: str = Field(default="", max_length=500)
    gpt_model: str = Field(default="", max_length=200)
    openai_api_key: str | None = Field(default=None, max_length=500)
    deepseek_base_url: str = Field(default="", max_length=500)
    deepseek_model: str = Field(default="", max_length=200)
    deepseek_api_key: str | None = Field(default=None, max_length=500)
    request_timeout_seconds: int = Field(default=900, ge=30, le=3600)


class TutorLlmValues(CleanModel):
    providers_order: str = Field(default="custom,deepseek,qwen,glm,kimi,doubao,openai", max_length=240)
    custom_base_url: str = Field(default="", max_length=500)
    custom_model: str = Field(default="", max_length=200)
    custom_api_key: str | None = Field(default=None, max_length=500)
    dashscope_api_key: str | None = Field(default=None, max_length=500)
    qwen_model: str = Field(default="qwen-plus", max_length=200)
    zhipu_api_key: str | None = Field(default=None, max_length=500)
    glm_model: str = Field(default="glm-4-flash", max_length=200)
    moonshot_api_key: str | None = Field(default=None, max_length=500)
    kimi_model: str = Field(default="moonshot-v1-8k", max_length=200)
    ark_api_key: str | None = Field(default=None, max_length=500)
    ark_model: str = Field(default="", max_length=200)
    review_enabled: bool = True
    llm_timeout: float = Field(default=40.0, ge=5.0, le=300.0)


class TtsValues(CleanModel):
    dashscope_api_key: str | None = Field(default=None, max_length=500)
    dashscope_ws_url: str = Field(default="", max_length=500)
    tts_model: str = Field(default="cosyvoice-v2", max_length=200)
    tts_voice: str = Field(default="longxiaochun_v2", max_length=200)
    aliyun_voice_male: str = Field(default="longcheng_v2", max_length=200)
    edge_tts_enabled: bool = True
    edge_voice_female: str = Field(default="zh-CN-XiaoxiaoNeural", max_length=200)
    edge_voice_male: str = Field(default="zh-CN-YunxiNeural", max_length=200)
    xfyun_app_id: str = Field(default="", max_length=200)
    xfyun_api_key: str | None = Field(default=None, max_length=500)
    xfyun_api_secret: str | None = Field(default=None, max_length=500)
    tencent_secret_id: str | None = Field(default=None, max_length=500)
    tencent_secret_key: str | None = Field(default=None, max_length=500)
    tencent_region: str = Field(default="ap-guangzhou", max_length=100)


class VisionMediaValues(CleanModel):
    ocr_model: str = Field(default="qwen3-vl-32b-instruct", max_length=200)
    media_transport: Literal["auto", "api", "bl"] = "auto"
    video_model: str = Field(default="wanx2.1-t2v-turbo", max_length=200)
    video_size: Literal["1280*720", "1920*1080", "720*1280", "1080*1920"] = "1280*720"
    web_search_enabled: bool = True


class ApiSectionUpdate(CleanModel):
    section: Literal["core_llm", "tutor_llm", "tts", "vision_media"]
    values: dict[str, Any]
    clear_keys: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("clear_keys")
    @classmethod
    def clean_clear_keys(cls, items: list[str]) -> list[str]:
        return [str(x).strip() for x in items if str(x).strip()]


class ApiTestTarget(CleanModel):
    target: Literal[
        "core_openai",
        "core_deepseek",
        "tutor_custom",
        "tutor_qwen",
        "tutor_glm",
        "tutor_kimi",
        "tutor_doubao",
    ]


SECTION_CLEARABLE_SECRETS: dict[str, set[str]] = {
    "core_llm": {"OPENAI_API_KEY", "DEEPSEEK_API_KEY"},
    "tutor_llm": {"AI_ZHUJIAO_LLM_API_KEY", "DASHSCOPE_API_KEY", "ZHIPU_API_KEY", "MOONSHOT_API_KEY", "ARK_API_KEY"},
    "tts": {"DASHSCOPE_API_KEY", "XFYUN_API_KEY", "XFYUN_API_SECRET", "TENCENTCLOUD_SECRET_ID", "TENCENTCLOUD_SECRET_KEY"},
    "vision_media": set(),
}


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


def _clean_env_value(value: str) -> str:
    text = str(value)
    if any(ch in text for ch in ("\r", "\n", "\x00")):
        raise AppError(422, "INVALID_ENV_VALUE", "配置内容不能包含换行符或空字符")
    return text.strip()


def update_env_file(path: Path, updates: dict[str, str]) -> None:
    """只改指定键，保留注释与其他行；临时文件 + 原子替换。"""
    sanitized = {k: _clean_env_value(v) for k, v in updates.items()}
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.is_file() else []
    seen: set[str] = set()
    result: list[str] = []
    for raw in lines:
        stripped = raw.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            if key in sanitized:
                result.append(f"{key}={sanitized[key]}")
                seen.add(key)
                continue
        result.append(raw)
    for key, value in sanitized.items():
        if key not in seen:
            result.append(f"{key}={value}")
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text("\n".join(result) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def _mask_key(value: str | None) -> dict[str, object]:
    value = (value or "").strip()
    if not value:
        return {"set": False, "hint": ""}
    hint = f"{value[:4]}…{value[-4:]}" if len(value) >= 12 else "已设置"
    return {"set": True, "hint": hint}


def _settings(request: Request):
    return request.app.state.settings


def _env_or(env: dict[str, str], key: str, fallback: str = "") -> str:
    val = os.getenv(key)
    if val is not None:
        return val.strip()
    if key in env:
        return env[key].strip()
    return fallback


def _bool_env(env: dict[str, str], key: str, default: bool) -> bool:
    raw = _env_or(env, key, "")
    if not raw:
        return default
    return raw.lower() in {"1", "true", "yes", "on"}


def _core_status(request: Request, env: dict[str, str]) -> dict[str, Any]:
    settings = _settings(request)
    transport = model_transport()
    ts = transport_status()
    api_key = (getattr(settings, "openai_api_key", None) or env.get("OPENAI_API_KEY") or "").strip()
    base_url = (getattr(settings, "openai_base_url", "") or env.get("OPENAI_BASE_URL") or "").strip()
    model = (getattr(settings, "gpt_model", "") or env.get("GPT_MODEL") or "").strip()

    if transport == "dsh":
        ready = bool(ts.get("ready"))
        runtime_model = ts.get("model") or ""
        runtime_provider = ts.get("provider") or ""
        detail = " / ".join(x for x in (runtime_provider, runtime_model) if x)
        if ready:
            msg = f"当前由「DSH 运行时」提供核心模型服务（已就绪{f'：{detail}' if detail else ''}），无需额外配置 OpenAI 直连密钥。"
            level = "ok"
        else:
            missing = "、".join(ts.get("missing_configuration") or ["DSH 运行时配置"])
            msg = f"当前通道为「DSH 运行时」，未检测到就绪状态（{missing}）；可在服务器检查 DSH，或切至「OpenAI 兼容 API」。"
            level = "warning"
    elif transport == "bl":
        ready = bool(ts.get("ready"))
        if ready:
            msg = "当前由「百炼 CLI（bl）」提供核心模型服务（已就绪），无需填写 OpenAI 直连密钥。"
            level = "ok"
        else:
            msg = "当前通道为「百炼 CLI（bl）」，服务器未检测到 `bl` 命令；请检查百炼 CLI 安装或切至「OpenAI 兼容 API」。"
            level = "warning"
    else:
        ready = bool(api_key and base_url and model)
        if ready:
            msg = f"「OpenAI 兼容 API」已配置完整，当前核心模型为 {model}。"
            level = "ok"
        else:
            msg = "当前通道为「OpenAI 兼容 API」，请填写服务地址、模型名与 API Key 后保存。"
            level = "warning"

    return {
        "transport": transport,
        "ready": ready,
        "status_level": level,
        "status_message": msg,
        "runtime_detail": ts,
        "api_key": api_key,
        "base_url": base_url,
        "model": model,
    }


def _view(request: Request) -> dict[str, object]:
    settings = _settings(request)
    env = _read_env(_env_file())
    core = _core_status(request, env)
    transport = core["transport"]
    return {
        "transport": transport,
        "transport_label": TRANSPORT_LABELS.get(transport, transport),
        "transport_note": TRANSPORT_NOTES.get(transport, ""),
        "transports": [{"value": value, "label": TRANSPORT_LABELS[value], "note": TRANSPORT_NOTES[value]}
                       for value in TRANSPORTS],
        "api": {
            "base_url": settings.openai_base_url or "",
            "model": getattr(settings, "gpt_model", "") or "",
            "api_key": _mask_key(core["api_key"]),
        },
        "env_file": str(_env_file()),
        "model_ready": core["ready"],
        "status_level": core["status_level"],
        "status_message": core["status_message"],
        "runtime_detail": core["runtime_detail"],
    }


def _all_api_settings_view(request: Request) -> dict[str, Any]:
    settings = _settings(request)
    env = _read_env(_env_file())
    core = _core_status(request, env)
    zhujiao: ZhujiaoSettings = getattr(request.app.state, "ai_zhujiao_settings", None) or ZhujiaoSettings()
    active_providers = zhujiao.llm_providers(settings)

    dashscope_key = (getattr(settings, "dashscope_api_key", None) or _env_or(env, "DASHSCOPE_API_KEY")).strip()
    xfyun_app = _env_or(env, "XFYUN_APP_ID")
    xfyun_key = _env_or(env, "XFYUN_API_KEY")
    xfyun_secret = _env_or(env, "XFYUN_API_SECRET")
    tencent_id = _env_or(env, "TENCENTCLOUD_SECRET_ID")
    tencent_key = _env_or(env, "TENCENTCLOUD_SECRET_KEY")
    edge_enabled = _bool_env(env, "AI_ZHUJIAO_EDGE_TTS", True)
    tts_ready = bool(dashscope_key or edge_enabled or (xfyun_app and xfyun_key and xfyun_secret) or (tencent_id and tencent_key))

    media_transport_val = _env_or(env, "JINKE_MEDIA_TRANSPORT", "auto").lower()
    if media_transport_val not in {"auto", "api", "bl"}:
        media_transport_val = "auto"

    vision_ready = bool(dashscope_key or core["transport"] in {"bl", "dsh"})

    groups = {
        "core_llm": {
            "transport": core["transport"],
            "transport_label": TRANSPORT_LABELS.get(core["transport"], core["transport"]),
            "transport_note": TRANSPORT_NOTES.get(core["transport"], ""),
            "transports": [{"value": v, "label": TRANSPORT_LABELS[v], "note": TRANSPORT_NOTES[v]} for v in TRANSPORTS],
            "ready": core["ready"],
            "status_level": core["status_level"],
            "status_message": core["status_message"],
            "runtime_detail": core["runtime_detail"],
            "openai_base_url": getattr(settings, "openai_base_url", "") or _env_or(env, "OPENAI_BASE_URL", "https://api.openai.com/v1"),
            "gpt_model": getattr(settings, "gpt_model", "") or _env_or(env, "GPT_MODEL", ""),
            "openai_api_key": _mask_key(getattr(settings, "openai_api_key", None) or _env_or(env, "OPENAI_API_KEY")),
            "deepseek_base_url": getattr(settings, "deepseek_base_url", "") or _env_or(env, "DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1"),
            "deepseek_model": getattr(settings, "deepseek_model", "") or _env_or(env, "DEEPSEEK_MODEL", "deepseek-v4-flash"),
            "deepseek_api_key": _mask_key(getattr(settings, "deepseek_api_key", None) or _env_or(env, "DEEPSEEK_API_KEY")),
            "request_timeout_seconds": int(float(_env_or(env, "MODEL_REQUEST_TIMEOUT_SECONDS", "900") or 900)),
        },
        "tutor_llm": {
            "ready": bool(active_providers),
            "active_providers": [p.label for p in active_providers],
            "providers_order": _env_or(env, "AI_ZHUJIAO_LLM_PROVIDERS", "custom,deepseek,qwen,glm,kimi,doubao,openai"),
            "custom_base_url": _env_or(env, "AI_ZHUJIAO_LLM_BASE_URL"),
            "custom_model": _env_or(env, "AI_ZHUJIAO_LLM_MODEL"),
            "custom_api_key": _mask_key(_env_or(env, "AI_ZHUJIAO_LLM_API_KEY")),
            "dashscope_api_key": _mask_key(dashscope_key),
            "qwen_model": _env_or(env, "AI_ZHUJIAO_QWEN_MODEL", "qwen-plus"),
            "zhipu_api_key": _mask_key(_env_or(env, "ZHIPU_API_KEY")),
            "glm_model": _env_or(env, "AI_ZHUJIAO_GLM_MODEL", "glm-4-flash"),
            "moonshot_api_key": _mask_key(_env_or(env, "MOONSHOT_API_KEY")),
            "kimi_model": _env_or(env, "AI_ZHUJIAO_KIMI_MODEL", "moonshot-v1-8k"),
            "ark_api_key": _mask_key(_env_or(env, "ARK_API_KEY")),
            "ark_model": _env_or(env, "ARK_MODEL"),
            "review_enabled": _bool_env(env, "AI_ZHUJIAO_REVIEW", True),
            "llm_timeout": float(_env_or(env, "AI_ZHUJIAO_LLM_TIMEOUT", "40") or 40),
        },
        "tts": {
            "ready": tts_ready,
            "dashscope_api_key": _mask_key(dashscope_key),
            "dashscope_ws_url": getattr(settings, "dashscope_ws_url", "") or _env_or(env, "DASHSCOPE_WS_URL"),
            "tts_model": getattr(settings, "tts_model", "") or _env_or(env, "TTS_MODEL", "cosyvoice-v2"),
            "tts_voice": getattr(settings, "tts_voice", "") or _env_or(env, "TTS_VOICE", "longxiaochun_v2"),
            "aliyun_voice_male": _env_or(env, "AI_ZHUJIAO_ALIYUN_VOICE_MALE", "longcheng_v2"),
            "edge_tts_enabled": edge_enabled,
            "edge_voice_female": _env_or(env, "AI_ZHUJIAO_EDGE_VOICE_FEMALE", "zh-CN-XiaoxiaoNeural"),
            "edge_voice_male": _env_or(env, "AI_ZHUJIAO_EDGE_VOICE_MALE", "zh-CN-YunxiNeural"),
            "xfyun_app_id": xfyun_app,
            "xfyun_api_key": _mask_key(xfyun_key),
            "xfyun_api_secret": _mask_key(xfyun_secret),
            "tencent_secret_id": _mask_key(tencent_id),
            "tencent_secret_key": _mask_key(tencent_key),
            "tencent_region": _env_or(env, "TENCENTCLOUD_REGION", "ap-guangzhou"),
        },
        "vision_media": {
            "ready": vision_ready,
            "ocr_model": _env_or(env, "JINKE_OCR_MODEL", "qwen3-vl-32b-instruct"),
            "media_transport": media_transport_val,
            "video_model": getattr(settings, "video_model", "") or _env_or(env, "VIDEO_MODEL", "wanx2.1-t2v-turbo"),
            "video_size": getattr(settings, "video_size", "") or _env_or(env, "VIDEO_SIZE", "1280*720"),
            "web_search_enabled": _bool_env(env, "JINKE_WEB_SEARCH", True),
        },
    }
    configured_groups = sum(1 for g in groups.values() if g["ready"])
    return {
        "summary": {
            "configured_groups": configured_groups,
            "total_groups": len(groups),
            "env_file": str(_env_file()),
        },
        **groups,
    }


@router.get("/model-config")
def get_model_config(request: Request, member=Depends(current_member)):
    """所有登录用户可读状态；只有管理员能改（前端据此显示不同界面）。"""
    view = _view(request)
    view["editable"] = member.role == "admin"
    return view


def _validate_url(url: str, label: str, *, required: bool = False) -> str:
    cleaned = url.strip().rstrip("/")
    if not cleaned:
        if required:
            raise AppError(422, "MODEL_BASE_URL_INVALID", f"{label}不能为空")
        return ""
    if not cleaned.startswith(("http://", "https://", "wss://", "ws://")):
        raise AppError(422, "MODEL_BASE_URL_INVALID", f"{label}必须以 http:// 或 https:// 开头")
    return cleaned


def _validate_secret(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    if not stripped:
        return None
    if len(stripped) < 8:
        raise AppError(422, "MODEL_API_KEY_INVALID", "密钥看起来过短（至少 8 位），请检查是否复制完整")
    return _clean_env_value(stripped)


def _validate(payload: ModelConfigInput) -> None:
    if payload.transport == "api":
        if not payload.base_url.strip().startswith(("http://", "https://")):
            raise AppError(422, "MODEL_BASE_URL_INVALID", "服务地址必须以 http:// 或 https:// 开头")
        if not payload.model.strip():
            raise AppError(422, "MODEL_NAME_INVALID", "模型名不能为空")
    elif payload.base_url.strip() and not payload.base_url.strip().startswith(("http://", "https://")):
        raise AppError(422, "MODEL_BASE_URL_INVALID", "服务地址必须以 http:// 或 https:// 开头")
    _validate_secret(payload.api_key)


def _apply_runtime(request: Request, payload: ModelConfigInput) -> None:
    settings = _settings(request)
    key = (payload.api_key or "").strip()
    base_url = payload.base_url.strip().rstrip("/")
    model = payload.model.strip()
    os.environ["JINKE_MODEL_TRANSPORT"] = payload.transport
    if base_url:
        os.environ["OPENAI_BASE_URL"] = base_url
        os.environ["DEEPSEEK_BASE_URL"] = base_url
        settings.openai_base_url = base_url
        settings.deepseek_base_url = base_url
    if model:
        os.environ["GPT_MODEL"] = model
        os.environ["DEEPSEEK_MODEL"] = model
        settings.gpt_model = model
        settings.deepseek_model = model
    if key:
        os.environ["OPENAI_API_KEY"] = key
        os.environ["DEEPSEEK_API_KEY"] = key
        settings.openai_api_key = key
        settings.deepseek_api_key = key
    request.app.state.ai_zhujiao_settings = ZhujiaoSettings()


@router.put("/model-config")
def save_model_config(payload: ModelConfigInput, request: Request,
                      member=Depends(require_roles("admin"))):
    _validate(payload)
    updates: dict[str, str] = {"JINKE_MODEL_TRANSPORT": payload.transport}
    base_url = payload.base_url.strip().rstrip("/")
    model = payload.model.strip()
    if base_url:
        updates["OPENAI_BASE_URL"] = base_url
        updates["DEEPSEEK_BASE_URL"] = base_url
    if model:
        updates["GPT_MODEL"] = model
        updates["DEEPSEEK_MODEL"] = model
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


@router.get("/admin/api-settings")
def get_admin_api_settings(request: Request, member=Depends(require_roles("admin"))):
    return _all_api_settings_view(request)


def _apply_env_updates(request: Request, updates: dict[str, str]) -> None:
    settings = _settings(request)
    for key, val in updates.items():
        if val == "":
            os.environ.pop(key, None)
        else:
            os.environ[key] = val

    if "OPENAI_BASE_URL" in updates:
        settings.openai_base_url = updates["OPENAI_BASE_URL"] or "https://api.openai.com/v1"
    if "GPT_MODEL" in updates:
        settings.gpt_model = updates["GPT_MODEL"]
    if "OPENAI_API_KEY" in updates:
        settings.openai_api_key = updates["OPENAI_API_KEY"] or None
    if "DEEPSEEK_BASE_URL" in updates:
        settings.deepseek_base_url = updates["DEEPSEEK_BASE_URL"] or "https://api.deepseek.com/v1"
    if "DEEPSEEK_MODEL" in updates:
        settings.deepseek_model = updates["DEEPSEEK_MODEL"] or "deepseek-v4-flash"
    if "DEEPSEEK_API_KEY" in updates:
        settings.deepseek_api_key = updates["DEEPSEEK_API_KEY"] or None
    if "DASHSCOPE_API_KEY" in updates:
        settings.dashscope_api_key = updates["DASHSCOPE_API_KEY"] or None
    if "DASHSCOPE_WS_URL" in updates:
        settings.dashscope_ws_url = updates["DASHSCOPE_WS_URL"]
    if "TTS_MODEL" in updates:
        settings.tts_model = updates["TTS_MODEL"] or "cosyvoice-v2"
    if "TTS_VOICE" in updates:
        settings.tts_voice = updates["TTS_VOICE"] or "longxiaochun_v2"
    if "VIDEO_MODEL" in updates:
        settings.video_model = updates["VIDEO_MODEL"] or "wanx2.1-t2v-turbo"
    if "VIDEO_SIZE" in updates:
        settings.video_size = updates["VIDEO_SIZE"] or "1280*720"

    request.app.state.ai_zhujiao_settings = ZhujiaoSettings()


@router.put("/admin/api-settings")
def save_admin_api_settings(
    payload: ApiSectionUpdate,
    request: Request,
    member=Depends(require_roles("admin")),
    db=Depends(get_db),
):
    allowed_clears = SECTION_CLEARABLE_SECRETS[payload.section]
    for ck in payload.clear_keys:
        if ck not in allowed_clears:
            raise AppError(422, "INVALID_CLEAR_KEY", f"不允许在此模块清空字段 {ck}")

    updates: dict[str, str] = {}
    restart_recommended = False

    try:
        if payload.section == "core_llm":
            v = CoreLlmValues.model_validate(payload.values)
            openai_url = _validate_url(v.openai_base_url, "OpenAI 服务地址", required=(v.transport == "api"))
            ds_url = _validate_url(v.deepseek_base_url, "DeepSeek 服务地址", required=False)
            if v.transport == "api" and not v.gpt_model.strip():
                raise AppError(422, "MODEL_NAME_INVALID", "OpenAI 兼容 API 模式下必须填写主模型名")
            updates["JINKE_MODEL_TRANSPORT"] = v.transport
            updates["OPENAI_BASE_URL"] = openai_url or "https://api.openai.com/v1"
            updates["GPT_MODEL"] = _clean_env_value(v.gpt_model)
            updates["DEEPSEEK_BASE_URL"] = ds_url or "https://api.deepseek.com/v1"
            updates["DEEPSEEK_MODEL"] = _clean_env_value(v.deepseek_model or "deepseek-v4-flash")
            updates["MODEL_REQUEST_TIMEOUT_SECONDS"] = str(v.request_timeout_seconds)
            if (ok_key := _validate_secret(v.openai_api_key)) is not None:
                updates["OPENAI_API_KEY"] = ok_key
            if (ds_key := _validate_secret(v.deepseek_api_key)) is not None:
                updates["DEEPSEEK_API_KEY"] = ds_key
            restart_recommended = v.transport != "api"

        elif payload.section == "tutor_llm":
            v = TutorLlmValues.model_validate(payload.values)
            parts = [p.strip().lower() for p in v.providers_order.split(",") if p.strip()]
            bad = [p for p in parts if p not in ALLOWED_TUTOR_PROVIDERS]
            if not parts or bad:
                raise AppError(422, "INVALID_PROVIDER_ORDER", f"模型优先级列表包含未支持项：{', '.join(bad) or '空'}")
            custom_url = _validate_url(v.custom_base_url, "自定义智能助教服务地址", required=False)
            updates["AI_ZHUJIAO_LLM_PROVIDERS"] = ",".join(dict.fromkeys(parts))
            updates["AI_ZHUJIAO_LLM_BASE_URL"] = custom_url
            updates["AI_ZHUJIAO_LLM_MODEL"] = _clean_env_value(v.custom_model)
            updates["AI_ZHUJIAO_QWEN_MODEL"] = _clean_env_value(v.qwen_model or "qwen-plus")
            updates["AI_ZHUJIAO_GLM_MODEL"] = _clean_env_value(v.glm_model or "glm-4-flash")
            updates["AI_ZHUJIAO_KIMI_MODEL"] = _clean_env_value(v.kimi_model or "moonshot-v1-8k")
            updates["ARK_MODEL"] = _clean_env_value(v.ark_model)
            updates["AI_ZHUJIAO_REVIEW"] = "true" if v.review_enabled else "false"
            updates["AI_ZHUJIAO_LLM_TIMEOUT"] = str(v.llm_timeout)
            secret_pairs = (
                ("AI_ZHUJIAO_LLM_API_KEY", v.custom_api_key),
                ("DASHSCOPE_API_KEY", v.dashscope_api_key),
                ("ZHIPU_API_KEY", v.zhipu_api_key),
                ("MOONSHOT_API_KEY", v.moonshot_api_key),
                ("ARK_API_KEY", v.ark_api_key),
            )
            for env_key, raw_secret in secret_pairs:
                if (cleaned := _validate_secret(raw_secret)) is not None:
                    updates[env_key] = cleaned

        elif payload.section == "tts":
            v = TtsValues.model_validate(payload.values)
            ws_url = _validate_url(v.dashscope_ws_url, "DashScope WebSocket 地址", required=False)
            updates["DASHSCOPE_WS_URL"] = ws_url
            updates["TTS_MODEL"] = _clean_env_value(v.tts_model or "cosyvoice-v2")
            updates["TTS_VOICE"] = _clean_env_value(v.tts_voice or "longxiaochun_v2")
            updates["AI_ZHUJIAO_ALIYUN_VOICE_MALE"] = _clean_env_value(v.aliyun_voice_male or "longcheng_v2")
            updates["AI_ZHUJIAO_EDGE_TTS"] = "true" if v.edge_tts_enabled else "false"
            updates["AI_ZHUJIAO_EDGE_VOICE_FEMALE"] = _clean_env_value(v.edge_voice_female or "zh-CN-XiaoxiaoNeural")
            updates["AI_ZHUJIAO_EDGE_VOICE_MALE"] = _clean_env_value(v.edge_voice_male or "zh-CN-YunxiNeural")
            updates["XFYUN_APP_ID"] = _clean_env_value(v.xfyun_app_id)
            updates["TENCENTCLOUD_REGION"] = _clean_env_value(v.tencent_region or "ap-guangzhou")
            secret_pairs = (
                ("DASHSCOPE_API_KEY", v.dashscope_api_key),
                ("XFYUN_API_KEY", v.xfyun_api_key),
                ("XFYUN_API_SECRET", v.xfyun_api_secret),
                ("TENCENTCLOUD_SECRET_ID", v.tencent_secret_id),
                ("TENCENTCLOUD_SECRET_KEY", v.tencent_secret_key),
            )
            for env_key, raw_secret in secret_pairs:
                if (cleaned := _validate_secret(raw_secret)) is not None:
                    updates[env_key] = cleaned

        elif payload.section == "vision_media":
            v = VisionMediaValues.model_validate(payload.values)
            updates["JINKE_OCR_MODEL"] = _clean_env_value(v.ocr_model or "qwen3-vl-32b-instruct")
            if v.media_transport == "auto":
                updates["JINKE_MEDIA_TRANSPORT"] = ""
            else:
                updates["JINKE_MEDIA_TRANSPORT"] = v.media_transport
            updates["VIDEO_MODEL"] = _clean_env_value(v.video_model or "wanx2.1-t2v-turbo")
            updates["VIDEO_SIZE"] = v.video_size
            updates["JINKE_WEB_SEARCH"] = "1" if v.web_search_enabled else "0"

    except AppError:
        raise
    except Exception as exc:
        raise AppError(422, "INVALID_API_SETTINGS", "API 配置字段格式不符合要求，请检查后再试") from exc

    for ck in payload.clear_keys:
        updates[ck] = ""

    update_env_file(_env_file(), updates)
    _apply_env_updates(request, updates)
    audit(db, member, "platform_api.updated", "model_config", payload.section, {"fields": sorted(updates.keys())})
    db.commit()

    result = _all_api_settings_view(request)
    result["saved"] = True
    result["section"] = payload.section
    result["restart_recommended"] = restart_recommended
    return result


def _probe_chat_endpoint(base_url: str, model: str, api_key: str, *, missing_msg: str) -> dict[str, Any]:
    base_url = (base_url or "").strip().rstrip("/")
    model = (model or "").strip()
    api_key = (api_key or "").strip()
    if not (base_url and model and api_key):
        raise AppError(422, "MODEL_CONFIG_INCOMPLETE", missing_msg)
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
        raise AppError(502, "MODEL_TEST_REJECTED", f"模型服务返回 {response.status_code}：{detail}")
    return {
        "ok": True,
        "latency_ms": latency_ms,
        "model": model,
        "message": f"连接成功，模型 {model} 在 {latency_ms} ms 内返回。",
    }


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
    return _probe_chat_endpoint(
        settings.openai_base_url or "",
        getattr(settings, "gpt_model", "") or "",
        getattr(settings, "openai_api_key", None) or "",
        missing_msg="服务地址、模型名或 API Key 尚未填全",
    )


@router.post("/admin/api-settings/test")
def test_admin_api_target(
    payload: ApiTestTarget,
    request: Request,
    member=Depends(require_roles("admin")),
):
    settings = _settings(request)
    transport = model_transport()
    if payload.target == "core_openai":
        if transport != "api":
            return {
                "ok": False,
                "skipped": True,
                "message": f"当前核心通道为「{TRANSPORT_LABELS.get(transport, transport)}」，无需测试 OpenAI 直连接口。",
            }
        return _probe_chat_endpoint(
            settings.openai_base_url or "",
            getattr(settings, "gpt_model", "") or "",
            getattr(settings, "openai_api_key", None) or "",
            missing_msg="OpenAI 兼容主模型的服务地址、模型名或 API Key 尚未填全",
        )
    if payload.target == "core_deepseek":
        if transport != "api":
            return {
                "ok": False,
                "skipped": True,
                "message": f"当前核心通道为「{TRANSPORT_LABELS.get(transport, transport)}」，代码实现侧也由对应运行时接管。",
            }
        return _probe_chat_endpoint(
            settings.deepseek_base_url or "",
            getattr(settings, "deepseek_model", "") or "",
            getattr(settings, "deepseek_api_key", None) or "",
            missing_msg="DeepSeek / 代码实现侧模型的服务地址、模型名或 API Key 尚未填全",
        )

    tutor_map = {
        "tutor_custom": "custom",
        "tutor_qwen": "qwen",
        "tutor_glm": "glm",
        "tutor_kimi": "kimi",
        "tutor_doubao": "doubao",
    }
    provider_name = tutor_map[payload.target]
    p = llm_provider(provider_name, settings)
    if not p or not p.ready:
        raise AppError(422, "MODEL_CONFIG_INCOMPLETE", f"{LLM_PRESETS[provider_name][0]} 的服务地址、模型名或 API Key 尚未填全")
    return _probe_chat_endpoint(p.base_url, p.model, p.api_key, missing_msg="模型参数未填全")
