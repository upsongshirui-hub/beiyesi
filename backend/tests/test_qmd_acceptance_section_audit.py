"""Offline section audits use the confirmed scope without hiding content loss."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path

import pytest

from app.qmd import DirectoryConfirmation, DirectoryNode, SourceBlock, SourceDocument, build_qmd


spec = importlib.util.spec_from_file_location("audit_qmd_sections", Path(__file__).parents[2] / "tools/audit_qmd_acceptance.py")
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


@pytest.fixture
def saved_workflow(tmp_path):
    def create(*, full_text=False):
        source_hash = "a" * 64
        blocks, directory = [], []
        for section in (1, 2):
            stem = f"section_{section}"
            heading = SourceBlock(block_id=stem, block_type="heading", text=f"6.{section} 教材小节",
                                  source_anchor=f"word:{stem}", source_hash=source_hash, outline_level=1)
            blocks.append(heading)
            directory.append(DirectoryNode(node_id=stem, title=heading.text, level=1, source_anchor=heading.source_anchor))
            for suffix, kind, payload in [
                ("text", "paragraph", {}),
                ("table", "table", {"rows": [["数值"]], "native_math": [{"text": "x"}]}),
                ("code", "code", {"language": "python", "code_role": "source", "code_group": stem}),
                ("output", "paragraph", {"code_role": "output", "code_group": stem}),
                ("figure", "figure", {"image_refs": [{"asset_path": f"word/media/{stem}.png"}]}),
            ]:
                blocks.append(SourceBlock(block_id=f"{stem}_{suffix}", block_type=kind,
                                          text="完整教材内容", source_anchor=f"word:{stem}:{suffix}",
                                          source_hash=source_hash, payload=payload))
        source = SourceDocument(source_document_id="src_fixture", filename="第6章.docx", media_type="docx",
                                source_sha256=source_hash, file_bytes=100, parsed_at="2026-09-25T00:00:00+00:00",
                                blocks=blocks, directory=directory,
                                summary={"tables": 2, "preserved_math_objects": 2, "python_code_groups": 2,
                                         "code_output_groups": 2, "media_files": 2})
        confirmation = DirectoryConfirmation(selected_node_ids=[node.node_id for node in directory] if full_text else ["section_1"],
                                             include_full_text=full_text)
        baseline = build_qmd(source, confirmation).model_dump(mode="json")
        item = {"source": source.model_dump(mode="json"), "confirmation": confirmation.model_dump(mode="json"),
                "confirmed_qmd": deepcopy(baseline), "qmd": deepcopy(baseline), "head_revision_id": "rev_generated"}
        revision = {"revision_id": "rev_confirmed", "confirmation": item["confirmation"], "confirmed_qmd": deepcopy(baseline)}
        job = {"job_id": "job_word", "source_document_id": source.source_document_id, "status": "succeeded",
               "operation": "word_to_qmd", "dry_run": True, "provider": "local-deterministic",
               "input_revision_id": "rev_confirmed", "result": {"qmd": deepcopy(baseline), "head_revision_id": "rev_generated"}}
        materials = tmp_path / "materials"
        materials.mkdir(exist_ok=True)
        write_json(tmp_path / "report.json", {"mode": "local", "samples": [{"chapter": 6,
                   "source_document_id": source.source_document_id, "source_sha256": source_hash}]})

        def save():
            item["resources"] = {"resources": [{"id": f"canonical_{index}", "type": "interactive_content",
                                  "source_block_id": block["block_id"], "origin": "source"}
                                 for index, block in enumerate(item["qmd"]["blocks"])]}
            write_json(materials / "src_fixture.json", item)
            write_json(materials / "rev_confirmed.json", revision)
            write_json(materials / "job_word.json", job)
        save()
        return tmp_path, item, revision, job, save
    return create


def test_valid_section_uses_selected_inventory_and_retains_full_source_totals(saved_workflow):
    output, _, _, _, _ = saved_workflow()
    before = {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in output.rglob("*.json")}
    result = audit.audit_directory(output)
    sample = result["samples"][0]
    assert result["all_samples_passed"]
    assert sample["source_inventory_comparison_scope"] == "selected_source"
    assert sample["confirmed_source_scope"] == {"include_full_text": False, "selected_node_ids": ["section_1"]}
    assert sample["full_source_inventory"]["blocks"] == 12
    assert sample["full_source_inventory"]["preserved_math_objects"] == 2
    assert sample["source_inventory"]["preserved_math_objects"] == 2
    assert sample["selected_source_inventory"]["blocks"] == 6
    assert sample["selected_source_inventory"]["native_math_objects"] == 1
    assert sample["selected_source_inventory"] == sample["baseline_inventory"] == sample["saved_inventory"]
    assert sample["confirmed_vs_selected_source"]["content_retention_passed"]
    assert sample["source_inventory_matches_saved"]
    assert before == {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in output.rglob("*.json")}


@pytest.mark.parametrize("damage", ["table", "math", "code", "output", "figure", "text"])
def test_selected_content_loss_still_fails_audit(saved_workflow, damage):
    output, item, _, _, save = saved_workflow()
    blocks = item["qmd"]["blocks"]
    if damage in {"table", "code", "output", "figure"}:
        item["qmd"]["blocks"] = [block for block in blocks if block["block_id"] != f"section_1_{damage}"]
    elif damage == "math":
        next(block for block in blocks if block["block_type"] == "table")["content"]["native_math"] = []
    else:
        next(block for block in blocks if block["block_id"] == "section_1_text")["content"] = "教材"
    save()
    result = audit.audit_directory(output)
    sample = result["samples"][0]
    assert not result["all_samples_passed"]
    assert not sample["saved_vs_confirmed"]["content_retention_passed"]
    # Text loss is caught even when every inventory count remains equal.
    assert sample["source_inventory_matches_saved"] is (damage == "text")
    assert sample["resources"]["canonical_source_coverage_equal"]


def test_damaged_confirmed_baseline_cannot_hide_selected_source_loss(saved_workflow):
    output, item, revision, job, save = saved_workflow()
    for document in (item["qmd"], item["confirmed_qmd"], revision["confirmed_qmd"], job["result"]["qmd"]):
        document["blocks"] = [block for block in document["blocks"] if block["block_id"] != "section_1_table"]
    save()
    result = audit.audit_directory(output)
    sample = result["samples"][0]
    assert sample["generated_vs_confirmed"]["content_retention_passed"]
    assert sample["saved_vs_confirmed"]["content_retention_passed"]
    assert sample["confirmed_vs_selected_source"]["missing_block_ids"] == ["section_1_table"]
    assert not sample["source_inventory_matches_saved"]
    assert not result["all_samples_passed"]


def test_full_document_keeps_original_summary_inventory_rule(saved_workflow):
    output, item, _, _, save = saved_workflow(full_text=True)
    result = audit.audit_directory(output)
    sample = result["samples"][0]
    assert result["all_samples_passed"]
    assert sample["source_inventory_comparison_scope"] == "full_source"
    assert sample["source_inventory_matches_saved"]
    assert "selected_source_inventory" not in sample
    # Legacy unknown summary counts remain optional, as before this change.
    item["source"]["summary"] = {}
    save()
    assert audit.audit_directory(output)["all_samples_passed"]


@pytest.mark.parametrize("field", ["tables", "preserved_math_objects", "python_code_groups", "code_output_groups"])
def test_full_document_still_rejects_summary_mismatch(saved_workflow, field):
    output, item, _, _, save = saved_workflow(full_text=True)
    item["source"]["summary"][field] = 99
    save()
    result = audit.audit_directory(output)
    sample = result["samples"][0]
    assert sample["saved_vs_confirmed"]["content_retention_passed"]
    assert not sample["source_inventory_matches_saved"]
    assert not result["all_samples_passed"]
