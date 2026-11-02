"""契约校验的**形状归一**（T4.x/T7.x 落地）。

背景：真教材全流程首跑，`planning` 阶段失败在
`blueprint does not match the required strict schema` —— 而那句话既没告诉教师怎么改，
也没告诉"契约纠正"那一轮的模型该改什么（于是纠正也失败）。

这里钉住三件事：
1. **形状层面的常见偏差要能自动归一**（拆包装键、丢未知字段、根部列表包对象）——
   只动形状、不动语义；
2. **归一之后仍然要严格校验**（语义问题照旧报错，不能被归一蒙混过去）；
3. **错误必须指名道姓**（字段路径 + 原因），否则模型和教师都无从下手。

不联网、不调模型。
"""
from __future__ import annotations

from app.lesson_pipeline import _repair_blueprint_shape, validate_blueprint

PIPELINE = "design-review-v1"


def _valid_blueprint():
    return {
        "pipeline_version": PIPELINE,
        "source_document_version": "doc-v1",
        "chapter_title": "第6章 时间序列预测",
        "items": [{
            "item_id": "item-1",
            "kind": "rich",
            "title": "移动平均实验",
            "source_block_ids": ["block-1"],
            "learning_question": "窗口长度如何影响平滑程度？",
            "template_id": "forecast-lab-v1",
            "inputs": ["values"],
            "computation": "按窗口求均值",
            "intermediate_outputs": ["窗口均值"],
            "outputs": ["预测序列"],
            "feedback": "窗口越大越平滑",
            "test_cases": [{"name": "默认参数", "parameter_changes_json": "{}",
                            "expected_behavior": "给出预测值"}],
        }],
        "capability_gaps": [],
    }


class _Block:
    """校验要读的块字段：id / 内容 / 类型 / 标题层级。"""

    def __init__(self, block_id: str, text: str):
        self.block_id = block_id
        self.content = text
        self.block_type = "paragraph"
        self.heading_level = None


class _Qmd:
    source_document_version = "doc-v1"
    chapter_title = "第6章 时间序列预测"

    def __init__(self):
        self.blocks = [_Block("block-1", "移动平均法用最近若干期观测值的算术平均作为下一期的预测值。")]


def test_a_wrapped_blueprint_is_unwrapped_by_shape_normalisation():
    wrapped = {"blueprint": _valid_blueprint()}
    assert _repair_blueprint_shape(wrapped)[1], "应当记录拆掉了包装键"
    assert validate_blueprint(wrapped, _Qmd()) == [], "拆掉包装后应当完全合规"


def test_unknown_fields_are_dropped_but_semantics_stay_strict():
    payload = _valid_blueprint()
    payload["unexpected_top_level"] = "模型多写的字段"
    payload["items"][0]["unexpected_item_level"] = {"nested": True}
    notes = _repair_blueprint_shape(payload)[1]
    assert any("未知字段" in note for note in notes), notes
    assert validate_blueprint(payload, _Qmd()) == []

    # 归一**不能**掩盖语义问题：引用不存在的来源块，必须照旧报错
    broken = _valid_blueprint()
    broken["items"][0]["source_block_ids"] = ["不存在的块"]
    errors = validate_blueprint(broken, _Qmd())
    assert errors, "语义问题不能被形状归一蒙混过去"


def test_a_root_level_list_gets_wrapped_and_errors_name_the_fields():
    errors = validate_blueprint([_valid_blueprint()["items"][0]], _Qmd())
    # 包成 {items: [...]} 之后仍缺 pipeline_version 等必填字段 → 必须**指名道姓**
    assert any("pipeline_version" in error for error in errors), errors


def test_schema_errors_name_the_offending_field():
    payload = _valid_blueprint()
    payload["items"][0]["template_id"] = "不存在的模板"
    errors = validate_blueprint(payload, _Qmd())
    assert errors and errors[0].startswith("blueprint does not match"), errors
    assert any("template_id" in error for error in errors), f"错误必须点名到字段：{errors}"


def test_test_case_parameter_changes_given_as_an_object_are_serialised():
    """契约要求 parameter_changes_json 是**字符串**（内容是 JSON 对象）。

    真跑第 8 次就卡在这条：`items[0] test parameter changes must be a JSON object`。
    模型经常直接给对象 —— 形状归一应当把它序列化，而不是让整章失败 ✅。
    """
    payload = _valid_blueprint()
    payload["items"][0]["test_cases"][0]["parameter_changes_json"] = {"window": 3}
    notes = _repair_blueprint_shape(payload)[1]
    assert any("序列化" in note for note in notes), notes
    assert validate_blueprint(payload, _Qmd()) == [], "归一之后应当通过"


def test_test_case_parameter_changes_given_as_plain_text_are_parsed_loosely():
    """模型也常写 `window=3` 这种**非 JSON** 文本（真跑第 9 次 7 条全是这一条）。

    宽松解析成对象，总比让整章失败强；实在解析不出就置空并记录，交教师核对。
    """
    payload = _valid_blueprint()
    payload["items"][0]["test_cases"][0]["parameter_changes_json"] = "window=3, alpha=0.5"
    notes = _repair_blueprint_shape(payload)[1]
    assert any("宽松解析" in note for note in notes), notes
    assert validate_blueprint(payload, _Qmd()) == []

    # 解析不出来的（例如一句中文说明）→ 置空并记录，而不是抛异常
    payload = _valid_blueprint()
    payload["items"][0]["test_cases"][0]["parameter_changes_json"] = "把窗口改小一点"
    notes = _repair_blueprint_shape(payload)[1]
    assert any("置空" in note or "宽松解析" in note for note in notes), notes
