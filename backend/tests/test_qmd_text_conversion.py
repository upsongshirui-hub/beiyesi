"""Minimal text conversion cannot rewrite provenance or omit source content."""
from copy import deepcopy
import json

import pytest

from app.core import AppError
from app.qmd import QmdBlock, QmdDocument, _validate_model_qmd
from app.qmd_conversion import conversion_payload, conversion_schema, validate_conversion


def block(index, content, kind="paragraph", **metadata):
    return QmdBlock(
        block_id=f"source_{index}", block_type=kind, content=content,
        source_anchor=[f"fixture:p{index}"], source_hash="a" * 64,
        **metadata,
    )


def document(*blocks):
    return QmdDocument(
        source_document_version="b" * 64,
        course_title="Confirmed course", chapter_title="Confirmed chapter",
        audience="Confirmed students", learning_objectives=["Keep textbook facts"],
        style_profile="confirmed-style", warnings=["Original source warning"],
        generated_at="2026-09-26T00:00:00+00:00", blocks=list(blocks),
    )


@pytest.fixture
def mixed():
    return document(
        block(0, "6.1 数据分解", "heading", heading_level=2, component="section-heading"),
        block(1, {"text": "原图", "image_refs": [{"asset_id": "fixture-image"}]}, "figure"),
        block(2, "预测误差为 10%，保留原文事实。", needs_review=True),
        block(3, {"native_math": [{"omml": "<m:oMath/>", "structure": {"kind": "fraction"}}]}, "formula"),
        block(4, [["year", "revenue"], ["2026", "10"]], "table"),
        block(5, {"text": "print(10)", "language": "python", "code_role": "source"}),
        block(6, "结论必须建立在验证结果上。"),
    )


def test_payload_contains_only_editable_ids_and_text_without_source_metadata(mixed):
    before = mixed.model_dump(mode="json")
    payload = conversion_payload(mixed)

    assert payload == {"blocks": [
        {"block_id": "source_0", "content": "6.1 数据分解"},
        {"block_id": "source_2", "content": "预测误差为 10%，保留原文事实。"},
        {"block_id": "source_6", "content": "结论必须建立在验证结果上。"},
    ]}
    assert "source_document_version" not in json.dumps(payload)
    assert "fixture-image" not in json.dumps(payload)
    assert "native_math" not in json.dumps(payload)
    assert "print(10)" not in json.dumps(payload)
    assert mixed.model_dump(mode="json") == before


def test_schema_limits_output_to_the_minimal_closed_contract():
    schema = conversion_schema()
    assert schema["type"] == "object"
    assert schema["additionalProperties"] is False
    assert set(schema["properties"]) == set(schema["required"]) == {"blocks"}
    rows = schema["properties"]["blocks"]
    assert rows["type"] == "array"
    row = rows["items"]
    assert row["additionalProperties"] is False
    assert set(row["properties"]) == set(row["required"]) == {"block_id", "content"}
    assert row["properties"]["content"]["type"] == "string"
    assert row["properties"]["block_id"]["minLength"] == 3
    assert row["properties"]["block_id"]["maxLength"] == 120


def test_minimal_response_merges_text_in_place_and_keeps_source_metadata(mixed):
    before = deepcopy(mixed.model_dump(mode="json"))
    response = conversion_payload(mixed)
    response["blocks"][0]["content"] = "6.1 **数据分解**"
    response["blocks"][1]["content"] = "预测误差为 **10%**，保留原文事实。"

    result = validate_conversion(response, mixed)

    assert isinstance(result, QmdDocument)
    metadata_exclusions = {"blocks", "generated_at"}
    assert result.model_dump(exclude=metadata_exclusions) == mixed.model_dump(exclude=metadata_exclusions)
    assert [row.block_id for row in result.blocks] == [row.block_id for row in mixed.blocks]
    for updated, original in zip(result.blocks, mixed.blocks):
        assert updated.model_dump(exclude={"content", "origin", "needs_review"}) == original.model_dump(
            exclude={"content", "origin", "needs_review"}
        )
        if not isinstance(original.content, str):
            assert updated.model_dump() == original.model_dump()
    assert result.blocks[0].origin == "ai" and result.blocks[0].needs_review is True
    assert result.blocks[2].needs_review is True
    assert result.blocks[6].origin == "source"
    assert result.blocks[6].needs_review is False
    assert mixed.model_dump(mode="json") == before
    # A minimal response must still produce a complete, source-bound QMD.
    checked = _validate_model_qmd(result.model_dump(mode="json"), mixed)
    assert [row.content for row in checked.blocks] == [row.content for row in result.blocks]


@pytest.mark.parametrize("field", [
    "source_document_version", "course_title", "chapter_title", "audience",
    "learning_objectives", "schema", "schema_version", "generated_at",
])
def test_model_cannot_inject_document_metadata(mixed, field):
    response = conversion_payload(mixed)
    response[field] = "private-injected-value"
    with pytest.raises(AppError):
        validate_conversion(response, mixed)


@pytest.mark.parametrize("field", [
    "block_type", "source_anchor", "source_hash", "heading_level", "component", "origin", "needs_review",
])
def test_model_cannot_inject_block_provenance_or_structure(mixed, field):
    response = conversion_payload(mixed)
    response["blocks"][0][field] = "private-injected-value"
    with pytest.raises(AppError):
        validate_conversion(response, mixed)


@pytest.mark.parametrize("location", ["root", "row"])
def test_contract_errors_do_not_expose_unrecognized_keys_or_values(mixed, location):
    response = conversion_payload(mixed)
    target = response if location == "root" else response["blocks"][0]
    target["private-field-name"] = "private-field-value"
    with pytest.raises(AppError) as caught:
        validate_conversion(response, mixed)
    details = json.dumps(caught.value.details, ensure_ascii=False)
    assert "private-field" not in details
    assert "private-field" not in caught.value.message


@pytest.mark.parametrize("mutation", ["missing", "duplicate", "reordered", "new", "structured_id", "wrong_id"])
def test_text_block_ids_must_cover_exactly_the_requested_rows_in_order(mixed, mutation):
    response = conversion_payload(mixed)
    rows = response["blocks"]
    if mutation == "missing":
        rows.pop(1)
    elif mutation == "duplicate":
        rows[1] = deepcopy(rows[0])
    elif mutation == "reordered":
        rows.reverse()
    elif mutation == "new":
        rows.append({"block_id": "unknown_source", "content": "Invented content"})
    elif mutation == "structured_id":
        rows.insert(1, {"block_id": "source_1", "content": "Original diagram"})
    else:
        rows[0]["block_id"] = "unknown_source"
    with pytest.raises(AppError):
        validate_conversion(response, mixed)


@pytest.mark.parametrize("response", [
    None, [], "private-invalid-response", {}, {"blocks": None}, {"blocks": {}},
    {"blocks": [None]}, {"blocks": [{"block_id": "source_0"}]},
    {"blocks": [{"content": "原始正文"}]},
    {"blocks": [{"block_id": "source_0", "content": None}]},
    {"blocks": [{"block_id": "source_0", "content": 10}]},
    {"blocks": [{"block_id": "source_0", "content": {"text": "原始正文"}}]},
])
def test_missing_fields_and_non_text_responses_are_rejected(response):
    baseline = document(block(0, "原始正文"))
    with pytest.raises(AppError):
        validate_conversion(response, baseline)


@pytest.mark.parametrize("replacement", [
    "", " \n\t ", "[SOURCE_PAYLOAD_PRESERVED]", " [SOURCE_PAYLOAD_PRESERVED] ",
    "```\n[SOURCE_PAYLOAD_PRESERVED]\n```", "**[SOURCE_PAYLOAD_PRESERVED]**",
])
def test_plain_text_cannot_be_replaced_with_empty_content_or_markers(replacement):
    baseline = document(block(0, "完整教材正文需要保留。"))
    response = {"blocks": [{"block_id": "source_0", "content": replacement}]}
    with pytest.raises(AppError):
        validate_conversion(response, baseline)


@pytest.mark.parametrize("original,replacement", [
    ("先划分训练集，然后仅使用训练集估计模型，最后在测试集评估。", "先训练模型，再评估。"),
    ("Revenue increases by 10 percent.", "Revenue decreases by 10 percent."),
    ("MAE 等于 10。", "MAE 等于 11。"),
    ("误差率为 10%。", "误差率为 10。"),
    ("误差率为 10‰。", "误差率为 10%。"),
    ("净变化 -10。", "净变化 +10。"),
    ("净变化 −10。", "净变化 10。"),
    ("容差 ±2。", "容差 2。"),
    ("公式 a + b = c。", "公式 a - b = c。"),
    ("公式 a × b = c。", "公式 a ÷ b = c。"),
    ("公式 a / b = c。", "公式 a b = c。"),
    ("公式 x^2 = y。", "公式 x2 = y。"),
    ("阈值 x ≤ 10。", "阈值 x ≥ 10。"),
    ("阈值 x < 10。", "阈值 x > 10。"),
    ("参数为 3.14。", "参数为 31.4。"),
    ("A 为 10%，B 为 20。", "A 为 10，B 为 20%。"),
    ("计算 2 * 3 = 6。", "计算 2 3 = 6。"),
    ("- x + y = z", "x + y = z"),
    ("+ α = β", "α = β"),
    ("x**2 = y", "x2 = y"),
    ("x**2 + y**2", "x2 + y2"),
    ("α**2 + β**2", "α2 + β2"),
])
def test_text_edits_cannot_summarize_or_change_numbers_and_mathematics(original, replacement):
    baseline = document(block(0, original))
    response = {"blocks": [{"block_id": "source_0", "content": replacement}]}
    with pytest.raises(AppError):
        validate_conversion(response, baseline)


@pytest.mark.parametrize("original,replacement", [
    ("保留完整教材正文。", "**保留完整教材正文**。"),
    ("目标：先训练，再验证。", "目标：**先训练**，再验证。"),
    ('研究"趋势"与\'季节性\'。', "研究“趋势”与‘季节性’。"),
    ("甲乙丙", "甲 乙\n丙"),
    ("增长率为 -3.14%，误差 ±2。", "增长率为 **-3.14%**，误差 **±2**。"),
    ("x + y = z", "**x** + **y** = **z**"),
    ("计算 2 * 3 = 6。", "计算 **2 * 3 = 6**。"),
    ("### 6.1 数据分解", "### 6.1 **数据分解**"),
    ("本章的微观主线是预测。", "本章的**微观主线**是预测。"),
    ("什么是时间序列？按时间排列的观测值。", "**什么是时间序列？**按时间排列的观测值。"),
])
def test_markdown_quotes_and_whitespace_changes_keep_full_text(original, replacement):
    baseline = document(block(0, original))
    response = {"blocks": [{"block_id": "source_0", "content": replacement}]}
    result = validate_conversion(response, baseline)
    assert result.blocks[0].content == replacement
    assert result.blocks[0].source_anchor == baseline.blocks[0].source_anchor
    assert result.blocks[0].origin == "ai"
    assert result.blocks[0].needs_review is True


def test_all_structured_document_needs_no_model_text_edits(mixed):
    baseline = mixed.model_copy(update={"blocks": [row for row in mixed.blocks if not isinstance(row.content, str)]})
    before = deepcopy(baseline.model_dump(mode="json"))
    assert conversion_payload(baseline) == {"blocks": []}
    result = validate_conversion({"blocks": []}, baseline)
    assert result.model_dump(exclude={"generated_at"}) == baseline.model_dump(exclude={"generated_at"})
    assert baseline.model_dump(mode="json") == before


def test_empty_original_text_is_preserved_without_inventing_content():
    baseline = document(block(0, ""))
    response = conversion_payload(baseline)
    result = validate_conversion(response, baseline)
    assert result.blocks[0].content == ""
    assert result.blocks[0].origin == "source"
    assert result.blocks[0].needs_review is False
