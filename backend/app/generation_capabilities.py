"""Authenticated configuration checks; never expose credentials or probe providers."""
from fastapi import APIRouter, Depends, Request

from .capabilities import CAPABILITY_VERSION, catalog, implemented_capabilities
from .core import AppError, require_roles
from .credentials import resolve_credential
from .lesson_pipeline import PARAM_SCHEMA, REGISTRY
from .presets import DEFAULT_PRESET_ID, PRESET_VERSION, list_presets
from .model_providers import model_transport, transport_status


router = APIRouter(tags=["教材与 QMD"])


def _configured(settings, capability_id: str, setting_name: str) -> bool:
    """直接环境变量有值，**或者凭据链能供上**（T7.2）。

    只认 `settings.*` 会漏报：走阿里之后密钥由覆盖表指向 `DASHSCOPE_API_KEY`，
    若这里仍只看 `OPENAI_API_KEY`，界面会显示"模型服务待配置"——**明明能跑却说没配**。
    """
    if (getattr(settings, setting_name, "") or "").strip():
        return True
    try:
        return bool(resolve_credential(capability_id, settings=settings, actor_role="teacher",
                                       candidates=[], required=False))
    except AppError:
        # 状态接口要能如实回答"未就绪"，不该 500。
        return False


@router.get("/generation-capabilities")
def generation_capabilities(request: Request, actor=Depends(require_roles("teacher", "admin"))):
    settings = request.app.state.settings
    gpt = _configured(settings, "qmd.design", "openai_api_key")
    deepseek = _configured(settings, "lesson.draft", "deepseek_api_key")
    execution = transport_status()
    text_model, draft_model = settings.gpt_model, settings.deepseek_model
    required_env = ([] if gpt else ["OPENAI_API_KEY"]) + ([] if deepseek else ["DEEPSEEK_API_KEY"])
    if model_transport() == "dsh":
        gpt = deepseek = execution["ready"]
        text_model = draft_model = execution.get("model", "")
        required_env = [] if gpt else [execution.get("credential_ref") or "JINKE_DSH_CONFIG_HOME"]
    missing = []
    if not gpt:
        missing.append("正文整理服务")
    if not deepseek:
        missing.append("初稿生成服务")
    return {
        "default_pipeline_version": "design-review-v1",
        "providers": {
            "gpt": {"configured": gpt, "model": text_model},
            "deepseek": {"configured": deepseek, "model": draft_model},
        },
        "qmd_generation_ready": gpt,
        "resource_generation_ready": gpt and deepseek,
        # 界面看的说法用**产品语言**（教师不需要知道环境变量名与厂商）；
        # 运维需要的名字单独放在 operations 里。
        "missing_configuration": missing,
        "operations": {"required_env": required_env,
                       "models": {"text": text_model, "draft": draft_model}},
        "execution": execution,
        "network_verified": False,
        # 生成预设（T2.6 / §2.9 F4）：教学对象 / 资源数量 / 难度。教师端据此渲染选择项，
        # 与流水线用的是同一份注册表；版本随 evidence 一起落盘，事后可追溯。
        "generation_presets": list_presets(),
        "default_preset_id": DEFAULT_PRESET_ID,
        "preset_version": PRESET_VERSION,
        # 能力注册表（T7.1 / §4.2）：教师**不可选**，这里只读展示平台内部用什么实现，
        # 以及哪些能力还没做（implemented=false + blocked_by）。不含任何密钥。
        "capabilities": catalog(),
        "capability_version": CAPABILITY_VERSION,
        "implemented_capabilities": implemented_capabilities(),
        # 交互模板与它们的参数 schema：教师端据此渲染表单，与流水线 REGISTRY 同源。
        "interaction_templates": {
            template_id: {"purpose": entry["purpose"],
                          "param_schema": PARAM_SCHEMA.get(template_id, {})}
            for template_id, entry in REGISTRY.items()
        },
    }
