"""Partial previews preserve source ordering without changing saved lessons."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path

import pytest

from app.qmd import QmdBlock, QmdDocument

spec = importlib.util.spec_from_file_location("preview_qmd", Path(__file__).parents[2] / "tools/preview_qmd.py")
preview = importlib.util.module_from_spec(spec)
spec.loader.exec_module(preview)


def item():
    headings = [("intro", "6.0 开篇", 2), ("one", "6.1 认知与分解", 2),
                ("sub", "6.1.1 趋势", 3), ("two", "6.2 评估与基准", 2),
                ("three", "6.3 自相关", 2), ("ten", "6.10 综合", 2)]
    blocks = []
    for block_id, title, level in headings:
        blocks.extend([QmdBlock(block_id=block_id, block_type="heading", content=title, heading_level=level,
                                source_anchor=["fixture:" + block_id]),
                       QmdBlock(block_id=block_id + "_text", block_type="paragraph", content="原文 " + title,
                                source_anchor=["fixture:" + block_id + "_text"])])
    return {"qmd": QmdDocument(source_document_version="fixture", blocks=blocks),
            "head_revision_id": "revision_fixture",
            "resources": {"resources": [{"id": block.block_id, "type": "quiz",
                                        "source_block_id": block.block_id, "questions": []} for block in blocks]}}


def test_select_first_two_sections_keeps_subsections_and_resource_anchors():
    original = item()
    before = deepcopy(original)
    selected, titles = preview.select_sections(original, ["6.2", "6.1"])
    expected = ["one", "one_text", "sub", "sub_text", "two", "two_text"]
    assert [block.block_id for block in selected["qmd"].blocks] == expected
    assert [resource["source_block_id"] for resource in selected["resources"]["resources"]] == expected
    assert titles == ["6.1 认知与分解", "6.2 评估与基准"]
    selected["qmd"].blocks[0].content = "Changed preview"
    selected["resources"]["resources"][0]["title"] = "Changed preview"
    assert original == before


def test_nested_selection_does_not_truncate_its_parent_or_match_six_ten():
    selected, _ = preview.select_sections(item(), ["6.1", "6.1.1"])
    assert [block.block_id for block in selected["qmd"].blocks] == ["one", "one_text", "sub", "sub_text"]


def test_partial_preview_keeps_only_prior_python_source_as_labeled_prerequisites():
    original = item()
    code = QmdBlock(block_id="setup", block_type="paragraph", source_anchor=["fixture:setup"],
                    content={"text": "sales = [1, 2, 3]", "language": "python",
                             "code_role": "source", "code_group": "setup"})
    output = code.model_copy(deep=True, update={"block_id": "setup_output",
                                               "content": {"text": "[1, 2, 3]", "language": "python", "code_role": "output"}})
    original["qmd"].blocks[2:2] = [code, output]
    selected, _ = preview.select_sections(original, ["6.1", "6.2"])
    assert [block.block_id for block in selected["preview_prerequisite_blocks"]] == ["setup"]
    assert selected["preview_prerequisite_blocks"][0].model_dump() == code.model_dump()
    assert all(block.block_id not in {"setup", "setup_output"} for block in selected["qmd"].blocks)


@pytest.mark.parametrize("sections", [[], ["6.9"], ["6"], ["../6.1"], ["6.1."]])
def test_unknown_or_unsafe_section_identifiers_fail_explicitly(sections):
    with pytest.raises(ValueError):
        preview.select_sections(item(), sections)


def test_preview_reader_does_not_recover_or_rewrite_running_jobs(tmp_path):
    # Only snapshot models are read; unrelated in-progress jobs stay untouched.
    job = tmp_path / "job_fixture.json"
    job.write_text('{"status":"running"}', encoding="utf-8")
    value = item()
    value["qmd"] = value["qmd"].model_dump(mode="json")
    value["source"] = {"source_document_id": "src_fixture", "filename": "fixture.docx",
                       "source_sha256": "a" * 64, "blocks": [],
                       "media_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                       "file_bytes": 1, "parsed_at": "2026-09-25T00:00:00+00:00"}
    source = tmp_path / "src_fixture.json"
    source.write_text(json.dumps(value), encoding="utf-8")
    before = {path.name: path.read_bytes() for path in tmp_path.iterdir()}
    preview.read_saved_item(source)
    assert {path.name: path.read_bytes() for path in tmp_path.iterdir()} == before
