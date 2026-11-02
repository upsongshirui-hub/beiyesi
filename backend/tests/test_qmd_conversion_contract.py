"""Source-bound Word conversion contracts, without live model requests."""
from copy import deepcopy
import json

import pytest

from app.core import AppError
from app.qmd import (
    QmdBlock,
    QmdDocument,
    _provider_qmd,
    _qmd_chunks,
    _qmd_schema_for_provider,
    _validate_model_qmd,
)


def document(*blocks, **metadata):
    return QmdDocument(
        source_document_version="source_fixture",
        course_title="Confirmed course",
        chapter_title="Confirmed chapter",
        audience="Confirmed audience",
        learning_objectives=["Preserve the selected textbook content"],
        blocks=list(blocks),
        **metadata,
    )


def block(index=0, *, content="Source paragraph", kind="paragraph", **metadata):
    return QmdBlock(
        block_id=f"source_{index}",
        block_type=kind,
        content=content,
        source_anchor=[f"fixture:p{index}"],
        source_hash="a" * 64,
        **metadata,
    )


def test_provider_contract_disallows_empty_source_anchors_and_invalid_ids():
    fields = _qmd_schema_for_provider()["properties"]["blocks"]["items"]["properties"]
    assert fields["block_id"]["minLength"] == 3
    assert fields["block_id"]["maxLength"] == 120
    assert fields["source_anchor"]["minItems"] == 1


@pytest.mark.parametrize(
    "field,value",
    [
        ("block_id", "x"),
        ("block_id", "x" * 121),
        ("source_anchor", []),
        ("source_anchor", "private-invalid-source-anchor"),
        ("content", None),
        ("heading_level", 0),
        ("origin", "private-invalid-origin"),
    ],
)
def test_invalid_model_fields_have_actionable_safe_contract_errors(field, value):
    baseline = document(block())
    candidate = _provider_qmd(baseline)
    candidate["blocks"][0][field] = value

    with pytest.raises(AppError) as caught:
        _validate_model_qmd(candidate, baseline)

    assert caught.value.code == "QMD_RESPONSE_INVALID"
    details = json.dumps(caught.value.details, ensure_ascii=False)
    assert "blocks" in details and field in details
    assert "private-invalid" not in details
    assert "x" * 121 not in details
    assert baseline.blocks[0].content == "Source paragraph"


@pytest.mark.parametrize("location", ["root", "block"])
def test_unrecognized_field_names_and_values_do_not_escape_in_diagnostics(location):
    baseline = document(block())
    candidate = _provider_qmd(baseline)
    target = candidate if location == "root" else candidate["blocks"][0]
    target["private-extra-field-name"] = "private-extra-field-value"

    with pytest.raises(AppError) as caught:
        _validate_model_qmd(candidate, baseline)

    assert caught.value.code == "QMD_RESPONSE_INVALID"
    details = json.dumps(caught.value.details, ensure_ascii=False)
    assert "private-extra-field" not in details
    assert details not in {"null", "{}", "[]"}


def test_compact_conversion_preserves_original_media_math_tables_and_lists():
    baseline = document(
        block(0, content="6.1 Original section", kind="heading", heading_level=2),
        block(1, kind="figure", content={
            "image_refs": [{"asset_id": "asset_fixture", "alt": "Original diagram"}],
            "native_xml": "<w:drawing>original source</w:drawing>",
        }),
        block(2, kind="formula", content={
            "text": "x squared",
            "native_math": [{"omml": "<m:oMath/>", "structure": {"kind": "power"}}],
        }),
        block(3, kind="table", content={"rows": [["Year", "Revenue"], ["2026", "10"]]}),
        block(4, kind="table", content=[["Nested", "Rows"], ["A", "B"]]),
    )
    before = baseline.model_dump(mode="json")
    candidate = _provider_qmd(baseline, preserve_structured=True)
    candidate["course_title"] = "Model must not replace confirmed metadata"
    candidate["blocks"][0]["heading_level"] = 9
    for item in candidate["blocks"][1:]:
        assert item["content"] == "[SOURCE_PAYLOAD_PRESERVED]"

    validated = _validate_model_qmd(candidate, baseline)

    assert validated.course_title == baseline.course_title
    assert validated.blocks[0].heading_level == 2
    for actual, original in zip(validated.blocks, baseline.blocks):
        assert actual.content == original.content
        assert actual.source_anchor == original.source_anchor
        assert actual.source_hash == original.source_hash
        assert actual.origin == "source"
    assert baseline.model_dump(mode="json") == before


def test_compact_mode_skips_structured_payload_without_changing_resource_mode():
    structured = {"text": "Structured source text", "rows": [["bulky-source-cell" * 1000]]}
    baseline = document(block(0, content="The full plain paragraph stays"), block(1, content=structured))
    before = deepcopy(baseline.model_dump(mode="json"))

    conversion = _provider_qmd(baseline, preserve_structured=True)
    resources = _provider_qmd(baseline)

    assert conversion["blocks"][0]["content"] == "The full plain paragraph stays"
    assert conversion["blocks"][1]["content"] == "[SOURCE_PAYLOAD_PRESERVED]"
    assert "bulky-source-cell" not in json.dumps(conversion)
    assert "Structured source text" in resources["blocks"][1]["content"]
    assert "bulky-source-cell" in resources["blocks"][1]["content"]
    assert baseline.model_dump(mode="json") == before


def test_plain_text_edits_still_require_teacher_review():
    baseline = document(block(content="Plain original text"))
    candidate = _provider_qmd(baseline, preserve_structured=True)
    candidate["blocks"][0]["content"] = "**Plain original text**"
    result = _validate_model_qmd(candidate, baseline)
    assert result.blocks[0].content == "**Plain original text**"
    assert result.blocks[0].origin == "ai"
    assert result.blocks[0].needs_review is True


@pytest.mark.parametrize("content", ["[SOURCE_PAYLOAD_PRESERVED]", " [SOURCE_PAYLOAD_PRESERVED] ",
                                   "\n[SOURCE_PAYLOAD_PRESERVED]\n", "```\n[SOURCE_PAYLOAD_PRESERVED]\n```", " "])
def test_model_cannot_replace_plain_body_with_a_preservation_marker(content):
    baseline = document(block(content="Complete source paragraph"))
    candidate = _provider_qmd(baseline, preserve_structured=True)
    candidate["blocks"][0]["content"] = content
    with pytest.raises(AppError) as caught:
        _validate_model_qmd(candidate, baseline)
    assert caught.value.code == "QMD_COVERAGE_FAILED"


def test_compact_chunk_budget_includes_actual_serialized_metadata_and_escaping():
    baseline = document(*[
        block(index, content=('Text with "quotes" and a slash \\ ' * 4) + str(index))
        for index in range(18)
    ])
    budget = 1600
    chunks = _qmd_chunks(baseline, target_chars=budget, max_blocks=35, preserve_structured=True)

    assert len(chunks) > 1
    assert [item.block_id for chunk in chunks for item in chunk.blocks] == [
        item.block_id for item in baseline.blocks
    ]
    for chunk in chunks:
        assert len(json.dumps(_provider_qmd(chunk, preserve_structured=True), ensure_ascii=False)) <= budget


def test_structured_source_size_does_not_inflate_conversion_batch_count():
    baseline = document(*[
        block(index, kind="table", content={"rows": [["source data " * 1500]]})
        for index in range(8)
    ])
    compact = _qmd_chunks(baseline, target_chars=5000, preserve_structured=True)
    resource = _qmd_chunks(baseline, target_chars=5000)

    assert len(compact) == 1
    assert len(resource) == 8
    assert compact[0].blocks == baseline.blocks
    assert all(len(chunk.blocks) == 1 for chunk in resource)


def test_compact_chunks_keep_single_oversized_source_block_intact():
    original = block(content="one indivisible source paragraph " * 1000)
    baseline = document(original, block(1))
    chunks = _qmd_chunks(baseline, target_chars=1600, preserve_structured=True)
    assert len(chunks) == 2
    assert chunks[0].blocks == [original]
    assert chunks[1].blocks == [baseline.blocks[1]]


def test_compact_chunks_continue_to_enforce_block_limit():
    baseline = document(*[block(index, content="small") for index in range(71)])
    chunks = _qmd_chunks(baseline, target_chars=100000, max_blocks=35, preserve_structured=True)
    assert [len(chunk.blocks) for chunk in chunks] == [35, 35, 1]
