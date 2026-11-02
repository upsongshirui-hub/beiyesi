"""Narration data structures and validation (白名单约束，模型不能输出 HTML/JS)."""
from __future__ import annotations

import re

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class NarrationAction(BaseModel):
    """画面动作，绑定到句子，句首触发。拖动时按"从初始状态重放到目标句"重建画面。"""
    type: Literal["show", "highlight", "spotlight", "reveal", "set_value", "box", "arrow", "mark", "pause_quiz",
                    "zoom", "underline", "laser", "compare", "callout"]
    element_id: str | None = None  # show/highlight/spotlight/reveal/set_value/mark/zoom/underline/laser/compare/callout 引用的元素 ID
    second_element_id: str | None = None  # compare：对比的第二个元素
    text: str | None = Field(None, max_length=60)  # mark：要用荧光笔标出的元素原文片段
    at: str | None = Field(None, max_length=60)  # mark：朗读到这几个字时标出（取自 speak）
    at_ms: int | None = Field(None, ge=0)  # 平台按逐字时间戳算出的触发时刻（句内毫秒）
    from_value: float | None = None  # set_value 起始值
    to_value: float | None = None  # set_value 终止值
    # box/arrow 归一化坐标 (figure 相对)
    x: float | None = Field(None, ge=0, le=1)
    y: float | None = Field(None, ge=0, le=1)
    width: float | None = Field(None, ge=0, le=1)
    height: float | None = Field(None, ge=0, le=1)


class NarrationSentence(BaseModel):
    """一句话 = 朗读文本 + 字幕 + 画面动作 + 音频。"""
    id: str = Field(min_length=1, max_length=120)
    speak: str = Field(min_length=1, max_length=500, description="朗读文本，公式读法、英文缩写读法在此改")
    caption: str = Field(min_length=1, max_length=500, description="字幕文本")
    actions: list[NarrationAction] = Field(default_factory=list, max_length=20)
    audio_hash: str | None = Field(None, pattern=r"^[0-9a-f]{64}$")
    duration_ms: int | None = Field(None, ge=1)
    # 逐字高亮关键帧 [[句内毫秒, 已读比例 0-1], ...]，由配音服务的字级时间戳生成
    timing: list[list[float]] | None = Field(None, max_length=600)


class ThinkingQuiz(BaseModel):
    """暂停思考题：单选，学生作答后显示解析再继续，可跳过。"""
    question: str = Field(min_length=1, max_length=300)
    options: list[str] = Field(min_length=2, max_length=4)
    answer_index: int = Field(ge=0, lt=4)
    explanation: str = Field(max_length=500)

    @field_validator("options")
    @classmethod
    def non_empty_options(cls, value: list[str]) -> list[str]:
        if not all(opt.strip() for opt in value):
            raise ValueError("选项不能为空")
        return value


class NarrationScene(BaseModel):
    """一个场景 = 标题 + 版式 + 元素 + 句子列表 + 可选思考题。"""
    id: str = Field(min_length=1, max_length=120)
    title: str = Field(min_length=1, max_length=120)
    layout: Literal["question", "statement", "formula", "points", "compare", "steps", "figure", "chart", "table", "summary"]
    elements: list[dict[str, Any]] = Field(default_factory=list, max_length=200,
                                           description="版式元素，每个元素带 id，结构由前端约定")
    sentences: list[NarrationSentence] = Field(min_length=1, max_length=200)
    pause: ThinkingQuiz | None = None

    @field_validator("elements")
    @classmethod
    def element_ids(cls, value: list[dict[str, Any]]) -> list[dict[str, Any]]:
        seen = set()
        for elem in value:
            if not isinstance(elem, dict) or "id" not in elem:
                raise ValueError("元素必须包含 id 字段")
            if elem["id"] in seen:
                raise ValueError(f"元素 ID 重复: {elem['id']}")
            seen.add(elem["id"])
        return value


class NarrationDraft(BaseModel):
    """模型返回的讲解内容：只有场景，其余字段由平台生成。"""
    scenes: list[NarrationScene] = Field(min_length=4, max_length=8)


class Narration(NarrationDraft):
    """一个小节的完整讲解 = 场景列表 + 配音设置 + 指纹与状态。"""
    id: str = Field(min_length=1, max_length=120)
    course_id: str
    source_document_id: str
    section_block_id: str  # 小节开头的 heading 块 ID
    section_title: str
    qmd_revision: str  # 生成时的 QMD head_revision_id
    content_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$", description="小节内容哈希，教材变更后对比")
    status: Literal["draft", "generating", "review_required", "ready", "stale", "failed"] = "draft"
    voice: dict[str, Any] = Field(default_factory=dict)  # {model, voice, speed, instructions}
    scenes: list[NarrationScene] = Field(min_length=1, max_length=20)
    created_at: str
    updated_at: str

    @field_validator("scenes")
    @classmethod
    def scene_ids_unique(cls, value: list[NarrationScene]) -> list[NarrationScene]:
        ids = [scene.id for scene in value]
        if len(ids) != len(set(ids)):
            raise ValueError("场景 ID 重复")
        return value


class NarrationManifest(BaseModel):
    """发布到学生端的清单：只放 ready 的讲解，只包含必要字段。"""
    section_block_id: str
    section_title: str
    total_duration_ms: int
    scenes: list[dict[str, Any]]  # 场景简化：title, layout, elements, sentences (每句带 audio_hash, duration_ms, caption, actions), pause


# Characters a Chinese TTS voice cannot read reliably; speak text must spell them out.
SPOKEN_SYMBOLS = re.compile(r"[Ͱ-Ͽ_^\=<>≤≥≠±×÷∑Σ∆Δ√∞∈→$]")


def _han(text: str) -> int:
    return sum(1 for ch in text if "一" <= ch <= "鿿")


# 中文读法出现在"朗读文本"里是对的，出现在字幕里就成了学生看不懂的注音
# （真跑样本："阿 C F 观察相隔 k 期的两期有多相关。" 被原样当成字幕）。
PHONETIC_CAPTION_HINTS = re.compile(
    r"阿\s*[A-Z]号?|帕\s*[A-Z]|阿\s*C\s*F|帕\s*C\s*F|[斐贝伽德缪兰欧阿伊][尔塔姆米]?"
    r"|西格玛|贝塔|伽马|德尔塔|兰姆达|拉姆达|欧米伽|阿尔法|伊普西龙|缪"
    r"|[A-Z](?:\s+[A-Z]){2,}")


def caption_needs_symbols(speak: str, caption: str) -> bool:
    """字幕与朗读文本完全相同、且含中文读法时，字幕必须换回符号。"""
    if speak.strip() != caption.strip():
        return False
    return bool(PHONETIC_CAPTION_HINTS.search(speak))


def validate_narration_structure(narration: dict[str, Any], section_block_ids: set[str],
                                  section_images: set[str], *, single_scene: bool = False) -> list[str]:
    """结构校验：场景数与 ID、动作引用的元素存在、图片属于本节、单场景篇幅。

    Only platform-owned facts are used: the model never chooses which blocks or
    images exist.
    """
    errors = []
    try:
        if single_scene:
            # Editing one scene must not re-check the 4-8 scene count.
            parsed = NarrationDraft.model_construct(
                scenes=[NarrationScene.model_validate(scene) for scene in narration.get("scenes", [])])
        else:
            parsed = NarrationDraft.model_validate(narration)
    except Exception as exc:
        return [f"讲解数据格式错误：{str(exc)[:400]}"]

    if not single_scene and not (4 <= len(parsed.scenes) <= 8):
        errors.append(f"场景数 {len(parsed.scenes)} 不在 4-8 范围")
    if len({scene.id for scene in parsed.scenes}) != len(parsed.scenes):
        errors.append("场景 ID 重复")

    for scene in parsed.scenes:
        element_ids = {elem["id"] for elem in scene.elements}
        elements = {elem["id"]: elem for elem in scene.elements}
        if len(scene.elements) > 9:
            errors.append(f"场景 {scene.id} 画面元素 {len(scene.elements)} 个，一张幻灯片不超过 9 个")
        for elem in scene.elements:
            for key in ("text", "detail"):
                if len(str(elem.get(key) or "")) > 90:
                    errors.append(f"场景 {scene.id} 元素 {elem['id']} 的文字过长，幻灯片上每段不超过 90 字")
        if scene.layout == "chart":
            bars = [elem for elem in scene.elements if elem.get("kind") == "bar"]
            if len(bars) < 2 or any(not isinstance(elem.get("value"), (int, float)) for elem in bars):
                errors.append(f"场景 {scene.id} 使用 chart 版式，需要至少 2 个带数值 value 的 bar 元素")
        for sentence in scene.sentences:
            if caption_needs_symbols(sentence.speak, sentence.caption):
                errors.append(f"场景 {scene.id} 句子 {sentence.id} 的字幕直接复制了朗读文本（含中文读法），"
                              "字幕必须把读法换回符号（例如 ACF、φ、TF-IDF）")
            for action in sentence.actions:
                if action.type in {"show", "highlight", "spotlight", "reveal", "set_value", "zoom", "underline", "laser",
                               "compare", "callout"} and not action.element_id:
                    errors.append(f"场景 {scene.id} 句子 {sentence.id} 的 {action.type} 动作缺少 element_id")
                elif action.element_id and action.element_id not in element_ids:
                    errors.append(f"场景 {scene.id} 句子 {sentence.id} 动作引用了不存在的元素 {action.element_id}")
                if action.type == "set_value" and (action.from_value is None or action.to_value is None):
                    errors.append(f"场景 {scene.id} 句子 {sentence.id} 的 set_value 动作缺少 from_value/to_value")
                if action.type in {"box", "arrow"} and (action.x is None or action.y is None):
                    errors.append(f"场景 {scene.id} 句子 {sentence.id} 的 {action.type} 动作缺少坐标")
                if action.type == "compare":
                    if not action.second_element_id:
                        errors.append(f"场景 {scene.id} 句子 {sentence.id} 的 compare 动作缺少 second_element_id")
                    elif action.second_element_id not in element_ids:
                        errors.append(f"场景 {scene.id} 句子 {sentence.id} 的 compare 引用了不存在的元素 {action.second_element_id}")
                if action.type == "callout" and not (action.text or "").strip():
                    errors.append(f"场景 {scene.id} 句子 {sentence.id} 的 callout 动作缺少批注文字")
                if action.type == "mark":
                    target = elements.get(action.element_id or "", {})
                    words = " ".join(str(target.get(key) or "") for key in ("text", "label", "detail"))
                    if not action.text or action.text not in words:
                        errors.append(f"场景 {scene.id} 句子 {sentence.id} 的 mark 文字“{action.text}”不在元素 {action.element_id} 的文字里")
                    if action.at and action.at not in sentence.speak:
                        errors.append(f"场景 {scene.id} 句子 {sentence.id} 的 mark 时机“{action.at}”不在朗读文本里")
        if scene.layout == "figure":
            used = [elem.get("asset_path") for elem in scene.elements if elem.get("asset_path")]
            if not used:
                errors.append(f"场景 {scene.id} 使用 figure 版式但没有引用教材图片")
            for path in used:
                if path not in section_images:
                    errors.append(f"场景 {scene.id} 引用的图片 {path} 不属于本节")
        for sentence in scene.sentences:
            symbols = sorted(set(SPOKEN_SYMBOLS.findall(sentence.speak)))
            if symbols:
                errors.append(f"场景 {scene.id} 句子 {sentence.id} 的朗读文本含符号 {''.join(symbols)}，请写成中文读法")
            if _han(sentence.speak) >= 8 and _han(sentence.caption) * 3 < _han(sentence.speak):
                errors.append(f"场景 {scene.id} 句子 {sentence.id} 的字幕不是朗读内容（字幕应逐字对应这句话，公式放进画面元素）")
        total_chars = sum(len(sentence.speak) for sentence in scene.sentences)
        if total_chars > 1600:
            errors.append(f"场景 {scene.id} 讲稿过长（{total_chars} 字），建议拆分")
    return errors

