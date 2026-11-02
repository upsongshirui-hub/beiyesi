"""能力注册表与任务级模型路由（T7.1 / §4.2、§2.8 E4）。

**教师不可选模型**（E4 已确认）：能力→实现的映射由平台决定，接口层用
`extra="forbid"` 堵住任何 provider/model 入参。注册表要把"平台内部多模型"
从散落各处的 if 变成**有版本、可回填证据、可回退**的一份目录。

三个刻意的设计：

1. **`implemented` 如实标注**。目录里既有已经跑通的（docx 解析、OMML→LaTeX、
   配音），也有**还没做**的（PDF 的 OCR、视频），后者写明 `blocked_by`。
   一份把"计划"当"现状"的能力目录会让所有人误判平台能力。
2. **`version` 必须进 evidence 与检查点缓存身份**。同输入产物一致的前提是：
   实现升级后**不能**复用旧检查点。这一点不是理论——T1.3 刚把公式从"线性文本"
   换成 LaTeX，若版本不进缓存身份，旧检查点会被静默复用。
3. **provider 只描述"从哪个配置项取"**，不存密钥本身。
"""
from __future__ import annotations

from typing import Any

from .core import AppError

# 目录自身的版本：字段含义或分类发生变化时递增。
CAPABILITY_VERSION = "capabilities-v1"

# 每个 cap 的 version 独立：它变 = 该能力的产物可能变 = 检查点必须失效。
CAPABILITIES: dict[str, dict[str, Any]] = {
    "doc.parse.docx": {
        "version": "1", "kind": "deterministic", "implemented": True,
        "implementation": "app.source_parser._parse_docx",
        "providers": [{"name": "lxml-ooxml", "domestic": True, "external": False}],
        "fallback": {"order": [], "triggers": []},
        "sandbox": "none", "cost_model": "free",
        "evidence_fields": ["paragraphs", "tables", "blocks", "native_math_objects"],
        "licence": "标准库 + lxml（BSD）",
        "notes": "样式层级、表格单元格、原生公式与代码块都保留来源锚点。",
    },
    "doc.parse.pdf": {
        "version": "1", "kind": "deterministic", "implemented": True,
        "implementation": "app.source_parser.parse_pdf",
        "providers": [{"name": "pypdf", "domestic": True, "external": False}],
        "fallback": {"order": [], "triggers": []},
        "sandbox": "none", "cost_model": "free",
        "evidence_fields": ["pages", "blocks", "ocr_required_pages"],
        "licence": "pypdf（BSD）",
        "notes": "逐页检测有无文字层；没有文字层的页只列出、不臆造内容。",
    },
    "doc.parse.pdf.ocr": {
        "version": "0", "kind": "hybrid", "implemented": False,
        "implementation": None, "blocked_by": "T1.1",
        "providers": [{"name": "bailian-qwen-vl-ocr", "domestic": True, "external": True,
                       "transport": "mcp", "model_hint": "qwen-vl-ocr-latest"}],
        "fallback": {"order": ["bailian-qwen-vl-ocr"], "triggers": ["no_text_layer"]},
        "sandbox": "process", "cost_model": "token",
        "evidence_fields": ["pages", "provider", "model", "capability_version"],
        "licence": "百炼按量计费",
        "notes": "按需触发（仅无文字层的页）。S2 已证明自写 MCP server 能被 DSH 注册并调用；"
                 "尚缺真实扫描样张以给出质量结论。",
    },
    "math.omml_latex": {
        "version": "1", "kind": "deterministic", "implemented": True,
        "implementation": "app.omml_latex.omml_to_latex",
        "providers": [{"name": "python-omml-latex", "domestic": True, "external": False}],
        "fallback": {"order": [], "triggers": []},
        "sandbox": "none", "cost_model": "free",
        "evidence_fields": ["latex", "latex_supported"],
        "licence": "本仓库自研",
        "notes": "不依赖本机 Office；不认识的构造不猜，交由教师复核。",
    },
    "qmd.design": {
        "version": "1", "kind": "generative", "implemented": True,
        "implementation": "app.qmd.OpenAIProvider+design-review-v1",
        "providers": [{"name": "openai-relay", "domestic": False, "external": True,
                       "model_setting": "gpt_model", "base_url_setting": "openai_base_url",
                       "key_setting": "openai_api_key"}],
        "fallback": {"order": ["openai-relay"], "triggers": ["timeout", "rate_limited", "validation_failed"]},
        "sandbox": "none", "cost_model": "token",
        "evidence_fields": ["pipeline_version", "registry_version", "provider", "capability_version"],
        "licence": "按供应商条款",
        "notes": "把已确认范围的教材正文整理成 QMD；结构块在本地保留，不交给模型改写。",
    },
    "lesson.plan": {
        "version": "1", "kind": "generative", "implemented": True,
        "implementation": "app.lesson_pipeline.validate_blueprint",
        "providers": [{"name": "openai-relay", "domestic": False, "external": True,
                       "model_setting": "gpt_model", "base_url_setting": "openai_base_url",
                       "key_setting": "openai_api_key"}],
        "fallback": {"order": ["openai-relay"], "triggers": ["timeout", "rate_limited", "validation_failed"]},
        "sandbox": "none", "cost_model": "token",
        "evidence_fields": ["preset", "design_blueprint", "capability_version"],
        "licence": "按供应商条款",
        "notes": "全章交互任务书；资源数量与难度由生成预设（T2.6）决定。"
                 "阶段本身由模型产出，平台侧的可执行实体是蓝图契约与 validate_blueprint 校验。",
    },
    "lesson.draft": {
        "version": "1", "kind": "generative", "implemented": True,
        "implementation": "app.lesson_pipeline.validate_implementation",
        "providers": [{"name": "deepseek-official", "domestic": True, "external": True,
                       "model_setting": "deepseek_model", "base_url_setting": "deepseek_base_url",
                       "key_setting": "deepseek_api_key"}],
        "fallback": {"order": ["deepseek-official"], "triggers": ["timeout", "rate_limited", "validation_failed"]},
        "sandbox": "none", "cost_model": "token",
        "evidence_fields": ["resources", "capability_version"],
        "licence": "按供应商条款",
        "notes": "按任务书逐条实现资源；与审核阶段异构（生成与审核不同供应商）。"
                 "平台侧的可执行实体是 validate_implementation 校验。",
    },
    "lesson.review": {
        "version": "1", "kind": "generative", "implemented": True,
        "implementation": "app.lesson_pipeline.validate_review",
        "providers": [{"name": "openai-relay", "domestic": False, "external": True,
                       "model_setting": "gpt_model", "base_url_setting": "openai_base_url",
                       "key_setting": "openai_api_key"}],
        "fallback": {"order": ["openai-relay"], "triggers": ["timeout", "rate_limited", "validation_failed"]},
        "sandbox": "none", "cost_model": "token",
        "evidence_fields": ["review_report", "final_review_report", "capability_version"],
        "licence": "按供应商条款",
        "notes": "异构审核：不通过则修订一次并复核，阻塞项必须逐条解决。"
                 "平台侧的可执行实体是 validate_review 校验。",
    },
    "eval.python": {
        "version": "1", "kind": "deterministic", "implemented": True,
        "implementation": "app.lesson_pipeline.execute_resources",
        "providers": [{"name": "registered-python-reference", "domestic": True, "external": False}],
        "fallback": {"order": [], "triggers": []},
        "sandbox": "process", "cost_model": "free",
        "evidence_fields": ["execution_report"],
        "licence": "本仓库自研",
        "notes": "只跑四个固定参考算法，不执行模型产出的代码。",
    },
    "media.tts": {
        "version": "1", "kind": "hybrid", "implemented": True,
        "implementation": "app.narration_tts.CosyVoiceProvider",
        "providers": [{"name": "bailian-cosyvoice", "domestic": True, "external": True,
                       "model_setting": "tts_model", "voice_setting": "tts_voice",
                       "key_setting": "dashscope_api_key"}],
        "fallback": {"order": ["bailian-cosyvoice", "browser-speech"], "triggers": ["not_configured", "synthesis_failed"]},
        "sandbox": "none", "cost_model": "char",
        "evidence_fields": ["provider", "model", "voice", "duration_ms", "capability_version"],
        "licence": "百炼按量计费",
        "notes": "已用真实密钥实测（14 字 4.06 秒 / 逐字时间轴 14 条；同文本二次调用命中缓存不重复计费）。",
    },
    "media.video": {
        "version": "0", "kind": "hybrid", "implemented": False,
        "implementation": None, "blocked_by": "T5.7",
        "providers": [{"name": "openmaic-producer", "domestic": True, "external": False,
                       "licence": "Apache-2.0"}],
        "fallback": {"order": ["openmaic-producer"], "triggers": ["render_unavailable", "queue_full"]},
        "sandbox": "container", "cost_model": "second",
        "evidence_fields": ["provider", "render_ms", "capability_version"],
        "licence": "@hyperframes/producer 为 Apache-2.0；Remotion 自定义许可不作首选",
        "notes": "前置是独立媒体存储层（§2.9 补记），不是必须上对象存储。",
    },
}

REQUIRED_FIELDS = ("version", "kind", "implemented", "implementation", "providers",
                   "fallback", "sandbox", "cost_model", "evidence_fields", "licence")


def capability_versions() -> dict[str, str]:
    """capability_id → version。写进 evidence，也进检查点缓存身份。"""
    return {capability_id: str(entry["version"]) for capability_id, entry in CAPABILITIES.items()}


def implemented_capabilities() -> list[str]:
    return sorted(cap for cap, entry in CAPABILITIES.items() if entry["implemented"])


def catalog() -> list[dict[str, Any]]:
    """给教师端/运维看的只读目录（不含任何密钥）。"""
    return [{"capability_id": capability_id, **{key: entry.get(key) for key in REQUIRED_FIELDS},
             "blocked_by": entry.get("blocked_by"), "notes": entry.get("notes")}
            for capability_id, entry in CAPABILITIES.items()]


def resolve_capability(capability_id: str, settings, *, failure: str | None = None) -> dict[str, Any]:
    """任务级路由：选定这次用哪个实现。

    `failure` 是**回退触发条件**（timeout / rate_limited / validation_failed / …）。
    目录里给了 fallback 顺序，但今天每个生成能力只有一个真实 provider，
    所以这里会**如实说明没有第二实现**，而不是假装切到了别家。
    """
    entry = CAPABILITIES.get(capability_id)
    if entry is None:
        raise AppError(422, "UNKNOWN_CAPABILITY", "未知能力", {"capability_id": capability_id,
                                                            "available": sorted(CAPABILITIES)})
    if not entry["implemented"]:
        raise AppError(503, "CAPABILITY_NOT_IMPLEMENTED", "该能力尚未实现",
                       {"capability_id": capability_id, "blocked_by": entry.get("blocked_by")})
    order = list(entry["fallback"]["order"]) or [entry["providers"][0]["name"]]
    chosen_name = order[0]
    if failure is not None:
        triggers = entry["fallback"]["triggers"]
        if failure in triggers and len(order) > 1:
            chosen_name = order[1]
        elif failure in triggers:
            raise AppError(503, "NO_FALLBACK_PROVIDER", "该能力没有第二实现可回退",
                           {"capability_id": capability_id, "failure": failure, "order": order})
    provider = next((item for item in entry["providers"] if item["name"] == chosen_name), entry["providers"][0])
    resolved = {"capability_id": capability_id, "version": str(entry["version"]), "kind": entry["kind"],
                "provider": provider["name"], "external": provider.get("external", False),
                "sandbox": entry["sandbox"], "cost_model": entry["cost_model"]}
    for field in ("model_setting", "base_url_setting", "voice_setting"):
        setting_name = provider.get(field)
        if setting_name:
            resolved[field.replace("_setting", "")] = getattr(settings, setting_name, None)
    return resolved
