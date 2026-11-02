"""生成预设（T2.6 / §2.9 F4）。

预设把「教学对象 / 资源数量 / 难度」打包成一次选择。它**必须真的影响生成**，
不能只是装饰性下拉：
- `resource_target` 会替换规划提示词里**硬编码的"12 至 24 项"**；
- `difficulty` 追加一段面向该类学习者的编写要求；
- 两者都随请求进入**检查点缓存身份**（`model_stage` 的 identity 含 system 与 user），
  所以换了预设不会复用上一套方案的缓存；
- 选用结果写入 `generation_evidence.preset`（含版本），事后可追溯——F4 要求的
  "可版本化并写入 evidence"。

**默认预设的区间刻意与旧的硬编码值逐字相同**（12–24）：不选预设时行为不变，
避免"加了个新功能顺手改了标准"。
"""
from __future__ import annotations

from typing import Any

from .core import AppError

# 预设集合本身是版本化对象：改了区间或措辞就要升版本，evidence 里记的就是它。
PRESET_VERSION = "teaching-presets-v1"
DEFAULT_PRESET_ID = "undergrad-standard"

# 难度 → 面向该类学习者的编写要求。放进规划提示词，影响的是真实的规划行为。
DIFFICULTY_GUIDANCE = {
    "intro": "面向入门学习者：先讲清概念与直觉，公式与推导从简；每个活动的可调参数不超过 2 个，"
             "反馈要直接点明观察到的现象。",
    "standard": "面向常规本科教学：概念与过程并重，保留必要的中间量、残差或对照。",
    "advanced": "面向进阶学习者：保留推导、残差与诊断，鼓励多步过程与多种方法的对照。",
    "practice": "面向实操导向课程：优先「可动手改、马上看到结果」的活动，参数与实际业务口径对齐。",
}

PRESETS: dict[str, dict[str, Any]] = {
    "undergrad-standard": {
        "id": "undergrad-standard", "label": "本科 · 常规（默认）",
        "subject": "通用", "audience": "本科生 · 常规", "difficulty": "standard",
        "resource_target": {"min": 12, "max": 24},
        "notes": "与平台既有默认一致：少而深入，分布在相关小节。",
    },
    "undergrad-intro": {
        "id": "undergrad-intro", "label": "本科 · 入门（解释优先）",
        "subject": "通用", "audience": "本科生 · 入门", "difficulty": "intro",
        "resource_target": {"min": 8, "max": 16},
        "notes": "适合第一次接触该主题的班级：活动更少、参数更简单。",
    },
    "graduate-advanced": {
        "id": "graduate-advanced", "label": "研究生 · 进阶（推导与诊断）",
        "subject": "通用", "audience": "研究生 · 进阶", "difficulty": "advanced",
        "resource_target": {"min": 16, "max": 30},
        "notes": "保留推导、残差与多种方法对照，适合方法与机制类章节。",
    },
    "vocational-practice": {
        "id": "vocational-practice", "label": "职业 / 实训（动手优先）",
        "subject": "通用", "audience": "高职 · 实训", "difficulty": "practice",
        "resource_target": {"min": 10, "max": 20},
        "notes": "面向实操导向课程：参数贴近业务口径，强调改完马上看到结果。",
    },
}


def list_presets() -> list[dict[str, Any]]:
    """给教师端的选择列表。默认预设排在最前。"""
    ordered = [PRESETS[DEFAULT_PRESET_ID]] + [item for key, item in PRESETS.items()
                                             if key != DEFAULT_PRESET_ID]
    return [{**preset, "default": preset["id"] == DEFAULT_PRESET_ID} for preset in ordered]


def resolve_preset(preset_id: str | None) -> dict[str, Any]:
    """把请求里的 preset_id 解析成预设；空值取默认，未知 id 明确报错。"""
    if preset_id is None or not str(preset_id).strip():
        return PRESETS[DEFAULT_PRESET_ID]
    key = str(preset_id).strip()
    if key not in PRESETS:
        raise AppError(422, "UNKNOWN_PRESET", "不存在的生成预设",
                       {"preset_id": key, "available": sorted(PRESETS)})
    return PRESETS[key]


def planning_instruction(preset: dict[str, Any]) -> str:
    """规划阶段那句"设计 N 至 M 项"的要求。

    默认预设输出的文字与旧的硬编码完全一致（12 至 24），所以不选预设时行为不变。
    """
    low = int(preset["resource_target"]["min"])
    high = int(preset["resource_target"]["max"])
    return f"优先设计{low}至{high}项少而深入、分布在相关小节的高价值活动；" \
           "篇幅短或可支持主题少时允许更少，不能为了数量机械铺满。"


def preset_evidence(preset: dict[str, Any]) -> dict[str, Any]:
    """写进 `generation_evidence.preset` 的内容：选了什么、什么时候的版本。"""
    return {"id": preset["id"], "version": PRESET_VERSION, "label": preset["label"],
            "audience": preset["audience"], "difficulty": preset["difficulty"],
            "resource_target": dict(preset["resource_target"])}


def planning_scope_warning(preset: dict[str, Any], planned_items: int) -> str | None:
    """计划项数落在目标区间外时给一条**提醒**，而不是硬失败。

    不硬失败是刻意的：教材本身可能只支持更少的互动（`capability_gaps` 就是干这个的），
    把它判成错误会让教师被迫为了凑数塞进低价值活动。
    """
    low = int(preset["resource_target"]["min"])
    high = int(preset["resource_target"]["max"])
    if low <= planned_items <= high:
        return None
    return (f"本次预设「{preset['label']}」的目标是 {low}–{high} 项互动，"
            f"实际规划 {planned_items} 项；若因教材可支持主题有限而偏少，属正常。")
