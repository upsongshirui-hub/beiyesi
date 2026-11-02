"""Audit saved QMD acceptance artifacts without model/network calls.

Read report.json and materials through the same QMD models as the application.
Only audit.json is written; source records, jobs and revisions are never changed.
The report contains metadata/counts/block IDs, never source text or credentials.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.qmd import DirectoryConfirmation, QmdDocument, QmdStore, _validate_resources, build_qmd, validate_qmd


class ReadOnlyQmdStore(QmdStore):
    """Suppress startup's interrupted-job migration; inspect original jobs below."""

    def _write_json(self, path: Path, data: Any) -> None:
        return


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def lexical_text(value: str) -> str:
    # Keeps Chinese and all other Unicode letters/digits; removes Markdown
    # punctuation and whitespace. This is a retention check, not semantic QA.
    return "".join(char for char in value if char.isalnum())


def checksum(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def compare_qmd(baseline: QmdDocument, candidate: QmdDocument) -> dict[str, Any]:
    old_ids = [block.block_id for block in baseline.blocks]
    new_ids = [block.block_id for block in candidate.blocks]
    old_by_id = {block.block_id: block for block in baseline.blocks}
    counts = Counter(text_blocks=0, text_exact=0, text_lexical_equal=0,
                     text_characters_before=0, text_characters_after=0,
                     structured_blocks=0, structured_exact=0)
    differences: list[dict[str, Any]] = []
    fields = ("block_type", "heading_level", "source_anchor", "source_hash")
    mismatched = {field: [] for field in fields}
    for block in candidate.blocks:
        old = old_by_id.get(block.block_id)
        if old is None:
            continue
        for field in fields:
            if getattr(old, field) != getattr(block, field):
                mismatched[field].append(block.block_id)
        if isinstance(old.content, str):
            counts["text_blocks"] += 1
            counts["text_characters_before"] += len(old.content)
            if isinstance(block.content, str):
                counts["text_characters_after"] += len(block.content)
                counts["text_exact"] += old.content == block.content
                before, after = lexical_text(old.content), lexical_text(block.content)
                counts["text_lexical_equal"] += before == after
                if before != after:
                    differences.append({"block_id": block.block_id, "kind": "text_lexical_difference",
                                        "before_characters": len(old.content), "after_characters": len(block.content),
                                        "before_lexical_characters": len(before), "after_lexical_characters": len(after),
                                        "before_sha256": checksum(before), "after_sha256": checksum(after)})
            else:
                differences.append({"block_id": block.block_id, "kind": "text_changed_to_structure"})
        else:
            counts["structured_blocks"] += 1
            counts["structured_exact"] += old.content == block.content
            if old.content != block.content:
                differences.append({"block_id": block.block_id, "kind": "structured_content_changed"})
    missing = sorted(set(old_ids) - set(new_ids))
    added = sorted(set(new_ids) - set(old_ids))
    duplicate_ids = sorted(key for key, count in Counter(new_ids).items() if count > 1)
    exact_structure = old_ids == new_ids and not any(mismatched.values()) and not duplicate_ids
    return {"baseline_blocks": len(old_ids), "candidate_blocks": len(new_ids),
            "block_ids_and_order_equal": old_ids == new_ids, "missing_block_ids": missing,
            "added_block_ids": added, "duplicate_block_ids": duplicate_ids,
            "metadata_mismatches": mismatched, "counts": dict(counts), "content_differences": differences,
            "source_coverage_passed": exact_structure,
            "content_retention_passed": exact_structure and not differences}


def inventory(qmd: QmdDocument) -> dict[str, Any]:
    counts = Counter()
    image_paths: set[str] = set()
    python_groups: set[str] = set()
    output_groups: set[str] = set()

    def visit(value: Any) -> None:
        if isinstance(value, list):
            for child in value:
                visit(child)
        elif isinstance(value, dict):
            native_math = value.get("native_math")
            # Table cells aggregate the same objects already stored inside
            # paragraphs. Count the paragraph representation exactly once.
            if isinstance(native_math, list) and not value.get("paragraphs"):
                counts["native_math_objects"] += len(native_math)
            for ref in value.get("image_refs", []):
                if isinstance(ref, dict):
                    counts["image_references"] += 1
                    if ref.get("asset_path"):
                        image_paths.add(str(ref["asset_path"]))
            if value.get("code_group"):
                if value.get("language") == "python" and value.get("code_role") == "source":
                    python_groups.add(str(value["code_group"]))
                if value.get("code_role") == "output":
                    output_groups.add(str(value["code_group"]))
            for key, child in value.items():
                if key not in {"native_math", "image_refs"}:
                    visit(child)

    for block in qmd.blocks:
        visit(block.content)
    return {"blocks": len(qmd.blocks), "by_block_type": dict(Counter(block.block_type for block in qmd.blocks)),
            "native_math_objects": counts["native_math_objects"], "image_references": counts["image_references"],
            "unique_image_assets": len(image_paths), "python_code_groups": len(python_groups),
            "code_output_groups": len(output_groups)}


def numeric_usage(value: Any, prefix: str = "") -> dict[str, int | float]:
    result = {}
    if isinstance(value, dict):
        for key, child in value.items():
            if key in {"chunk", "reused_checkpoint", "attempt", "repair_count", "from_checkpoint", "attribution", "elapsed_seconds"}:
                continue
            name = f"{prefix}.{key}" if prefix else key
            if isinstance(child, (int, float)) and not isinstance(child, bool):
                result[name] = child
            elif isinstance(child, dict):
                result.update(numeric_usage(child, name))
    return result


def stage_metadata(job: dict[str, Any]) -> dict[str, Any]:
    elapsed = None
    if job.get("created_at") and job.get("completed_at"):
        try:
            elapsed = round((datetime.fromisoformat(job["completed_at"]) - datetime.fromisoformat(job["created_at"])).total_seconds(), 3)
        except (ValueError, TypeError):
            pass
    usage = job.get("usage") or []
    validation_usage = job.get("resource_validation_usage") or []
    pipeline_usage = job.get("pipeline_usage") or []
    # Successful corrections are already present in usage. Only rejected
    # responses are recorded separately in resource_validation_usage.
    completed_totals, validation_totals = Counter(), Counter()
    for entry in usage:
        if not entry.get("reused_checkpoint"):
            completed_totals.update(numeric_usage(entry))
    for entry in validation_usage:
        validation_totals.update(numeric_usage(entry))
    # The interaction pipeline records every returned response before schema
    # validation, including rejected candidates and one correction. These are
    # separate from the legacy usage fields and must each be counted once.
    # Validation events are evidence, not additional model usage records.
    pipeline_totals = Counter()
    pipeline_by_stage: dict[str, Counter] = {}
    pipeline_by_provider: dict[str, Counter] = {}
    pipeline_responses = [entry for entry in pipeline_usage if not entry.get("reused_checkpoint")]
    for entry in pipeline_responses:
        numbers = numeric_usage(entry)
        pipeline_totals.update(numbers)
        pipeline_by_stage.setdefault(entry.get("stage") or "unknown", Counter()).update(numbers)
        pipeline_by_provider.setdefault(entry.get("provider") or "unknown", Counter()).update(numbers)
    totals = completed_totals + validation_totals + pipeline_totals
    new_responses = sum(entry.get("reused_checkpoint") is not True for entry in usage)
    return {"job_id": job.get("job_id"), "operation": job.get("operation"), "status": job.get("status"),
            "provider": job.get("provider"), "dry_run": job.get("dry_run"),
            "created_at": job.get("created_at"), "completed_at": job.get("completed_at"),
            "elapsed_seconds": elapsed, "total_batches": job.get("total_items"),
            "completed_batches": job.get("completed_items"), "usage_records": len(usage),
            "resource_validation_usage_records": len(validation_usage),
            "pipeline_usage_records": len(pipeline_usage),
            "pipeline_recorded_model_responses": len(pipeline_responses),
            "pipeline_reused_checkpoint_stages": sum(entry.get("reused_checkpoint") is True for entry in pipeline_usage),
            "pipeline_response_usage_totals": dict(pipeline_totals),
            "pipeline_usage_by_stage": {stage: dict(values) for stage, values in pipeline_by_stage.items()},
            "pipeline_usage_by_provider": {provider: dict(values) for provider, values in pipeline_by_provider.items()},
            "recorded_model_responses": new_responses + len(validation_usage) + len(pipeline_responses),
            "responses_with_numeric_usage": sum(bool(numeric_usage(entry)) for entry in usage if not entry.get("reused_checkpoint")) +
                                            sum(bool(numeric_usage(entry)) for entry in validation_usage) +
                                            sum(bool(numeric_usage(entry)) for entry in pipeline_responses),
            "reused_checkpoint_batches": sum(entry.get("reused_checkpoint") is True for entry in usage),
            "newly_completed_batches": sum(entry.get("reused_checkpoint") is False for entry in usage),
            "completed_response_usage_totals": dict(completed_totals),
            "rejected_response_usage_totals": dict(validation_totals),
            "resource_repair_count": job.get("resource_repair_count", 0),
            "validation_event_statuses": dict(Counter(event.get("status", "unknown") for event in job.get("resource_validation_events", []))),
            "pipeline_validation_event_statuses": dict(Counter(event.get("status", "unknown") for event in job.get("pipeline_validation_events", []))),
            "usage_totals": dict(totals), "error_code": job.get("error_code"),
            "output_sha256": job.get("output_sha256")}


def aggregate_usage(stages: list[dict[str, Any]]) -> dict[str, Any]:
    totals = Counter()
    by_operation: dict[str, Counter] = {}
    pipeline_by_stage: dict[str, Counter] = {}
    pipeline_by_provider: dict[str, Counter] = {}
    for stage in stages:
        totals.update(stage["usage_totals"])
        by_operation.setdefault(stage.get("operation") or "unknown", Counter()).update(stage["usage_totals"])
        for name, values in stage.get("pipeline_usage_by_stage", {}).items():
            pipeline_by_stage.setdefault(name, Counter()).update(values)
        for name, values in stage.get("pipeline_usage_by_provider", {}).items():
            pipeline_by_provider.setdefault(name, Counter()).update(values)
    return {"totals": dict(totals), "by_operation": {operation: dict(values) for operation, values in by_operation.items()},
            "recorded_model_responses": sum(stage["recorded_model_responses"] for stage in stages),
            "responses_with_numeric_usage": sum(stage["responses_with_numeric_usage"] for stage in stages),
            "rejected_response_usage_records": sum(stage["resource_validation_usage_records"] for stage in stages),
            "pipeline_recorded_model_responses": sum(stage.get("pipeline_recorded_model_responses", 0) for stage in stages),
            "pipeline_reused_checkpoint_stages": sum(stage.get("pipeline_reused_checkpoint_stages", 0) for stage in stages),
            "pipeline_usage_by_stage": {name: dict(values) for name, values in pipeline_by_stage.items()},
            "pipeline_usage_by_provider": {name: dict(values) for name, values in pipeline_by_provider.items()},
            "scope": "All recorded successful and rejected responses across all jobs, including failed jobs and corrections in legacy usage fields and pipeline_usage. Pipeline response totals include both accepted and rejected candidates; rejected_response_usage_records covers only separately recorded legacy rejections. Checkpoint reuse, timing and per-message attribution diagnostics are excluded. Token detail fields are subsets and must not be added to total_tokens. Missing provider usage and unrecorded transport retries cannot be reconstructed; this is not a provider billing total."}


def workflow_evidence(sample: dict[str, Any], item: dict[str, Any], word_job: dict[str, Any] | None,
                      resources_job: dict[str, Any] | None, materials: Path, models: dict[str, str]) -> dict[str, Any]:
    def live(job, model):
        return bool(job and job.get("status") == "succeeded" and job.get("dry_run") is False and
                    job.get("provider") and job.get("provider") != "local-deterministic" and
                    (not model or job.get("provider") == model))

    def revision(revision_id):
        if not isinstance(revision_id, str) or not revision_id.startswith("rev_") or not revision_id.replace("_", "").isalnum():
            return None
        path = materials / f"{revision_id}.json"
        try:
            payload = read_json(path) if path.is_file() else None
            return payload if isinstance(payload, dict) else None
        except (OSError, ValueError):
            return None

    word_output = (word_job or {}).get("result") or {}
    resources_output = (resources_job or {}).get("result") or {}
    word_revision = word_output.get("head_revision_id") or word_output.get("revision_id")
    resources_revision = resources_output.get("head_revision_id") or resources_output.get("revision_id")
    resource_input = revision((resources_job or {}).get("input_revision_id"))
    same_qmd = bool(word_output.get("qmd") and resource_input and resource_input.get("qmd") == word_output["qmd"])
    revision_linked = bool(word_revision and (resources_job or {}).get("input_revision_id") == word_revision and same_qmd)
    teacher_id = sample.get("teacher_revision_id")
    teacher_revision = revision(teacher_id)
    final = item.get("qmd")
    teacher_snapshot_matches = bool(teacher_revision and final and teacher_revision.get("qmd") == final.model_dump(mode="json") and
                                    teacher_revision.get("resources") == item.get("resources"))
    teacher_kinds = {"teacher_edit", "teacher_resource_edit"}
    teacher_edit_persisted = bool(teacher_id and teacher_id == item.get("head_revision_id") and teacher_revision and
                                 teacher_revision.get("revision_id") == teacher_id and
                                 teacher_revision.get("kind") in teacher_kinds and
                                 teacher_revision.get("source_document_id") == sample.get("source_document_id") and
                                 teacher_snapshot_matches)
    # Subsequent teacher saves may edit resources and goals separately. Accept
    # only a continuous chain of teacher edits back to this generation result;
    # an unrelated regeneration, missing snapshot or cycle cannot prove it.
    teacher_follows_generation = False
    teacher_edit_depth = 0
    if teacher_edit_persisted and resources_revision:
        current_id, seen = teacher_id, set()
        while isinstance(current_id, str) and current_id not in seen and len(seen) < 10000:
            seen.add(current_id)
            current = revision(current_id)
            if not current or current.get("revision_id") != current_id or current.get("source_document_id") != sample.get("source_document_id"):
                break
            if current_id == resources_revision:
                teacher_follows_generation = current.get("kind") == "resources_generated"
                break
            if current.get("kind") not in teacher_kinds:
                break
            teacher_edit_depth += 1
            current_id = current.get("parent_revision_id")
    gpt_succeeded, deepseek_succeeded = live(word_job, models.get("gpt")), live(resources_job, models.get("deepseek"))
    live_chain = gpt_succeeded and deepseek_succeeded and revision_linked
    return {"gpt_live_succeeded": gpt_succeeded, "deepseek_live_succeeded": deepseek_succeeded,
            "generated_qmd_revision_matches_resource_input": revision_linked,
            "teacher_edit_persisted": teacher_edit_persisted,
            "teacher_edit_follows_resource_generation": teacher_follows_generation,
            "verified_teacher_edits_since_generation": teacher_edit_depth if teacher_follows_generation else None,
            "restart_recovered_reported": sample.get("restart_recovered") is True,
            "teacher_save_and_recovery_verified": teacher_follows_generation and sample.get("restart_recovered") is True,
            "live_chain_completed": live_chain,
            "full_live_workflow_completed": live_chain and teacher_follows_generation and sample.get("restart_recovered") is True}


def resource_inventory(resources: list[dict[str, Any]], qmd: QmdDocument) -> dict[str, Any]:
    canonical = [r for r in resources if r.get("type") == "interactive_content" and not r.get("template_id")]
    supplements = [r for r in resources if r.get("type") != "interactive_content" or r.get("template_id")]
    counts = Counter(r.get("origin", "unknown") for r in supplements)
    empty_quiz_ids = [r.get("id") for r in supplements if r.get("type") in {"quiz", "assessment"} and not r.get("questions")]
    return {"total": len(resources), "canonical_source_records": len(canonical),
            "canonical_source_records_by_origin": dict(Counter(r.get("origin", "unknown") for r in canonical)),
            "supplemental_resources": len(supplements), "ai_supplements": counts["ai"],
            "platform_template_supplements": counts["template"], "teacher_supplements": counts["teacher"],
            "supplements_by_origin": dict(counts), "supplements_by_type": dict(Counter(r.get("type", "unknown") for r in supplements)),
            "teaching_simulation_supplements": sum(r.get("data_origin") == "teaching-simulation" for r in supplements),
            "registered_template_counts": dict(Counter(r["template_id"] for r in supplements if r.get("template_id"))),
            "quiz_questions": sum(len(r.get("questions") or []) for r in supplements if r.get("type") in {"quiz", "assessment"}),
            "empty_quiz_resource_ids": empty_quiz_ids,
            "canonical_source_coverage_equal": Counter(r.get("source_block_id") for r in canonical) == Counter(b.block_id for b in qmd.blocks),
            "validation_errors": _validate_resources({"resources": resources}, qmd)}


def audit_directory(output: Path) -> dict[str, Any]:
    output = output.resolve()
    report_path, materials = output / "report.json", output / "materials"
    if not report_path.is_file() or not materials.is_dir():
        raise ValueError("Expected an existing report.json and materials directory")
    report = read_json(report_path)
    store = ReadOnlyQmdStore(materials)
    # ReadOnlyQmdStore prevents persistence, but its startup migration can alter
    # an in-memory job state. Read original job JSON to preserve observed status.
    all_jobs = [read_json(path) for path in materials.glob("job_*.json")]
    samples = []
    for sample in report.get("samples", []):
        source_id = sample["source_document_id"]
        item = store.get(source_id)
        jobs = sorted((j for j in all_jobs if j.get("source_document_id") == source_id), key=lambda j: j.get("created_at", ""))
        word_job = next((j for j in reversed(jobs) if j.get("operation") == "word_to_qmd" and j.get("status") == "succeeded"), None)
        resources_job = next((j for j in reversed(jobs) if j.get("operation") == "qmd_to_resources" and j.get("status") == "succeeded"), None)
        baseline = item.get("confirmed_qmd")
        confirmation = item.get("confirmation")
        if word_job:
            revision = read_json(materials / f"{word_job['input_revision_id']}.json")
            baseline = QmdDocument.model_validate(revision["confirmed_qmd"])
            if revision.get("confirmation"):
                confirmation = DirectoryConfirmation.model_validate(revision["confirmation"])
        final = item.get("qmd")
        generated_payload = (word_job or {}).get("result", {}).get("qmd")
        generated = QmdDocument.model_validate(generated_payload) if generated_payload else None
        entry: dict[str, Any] = {"chapter": sample.get("chapter"), "source_document_id": source_id,
                                "source_sha256": item["source"].source_sha256,
                                "source_hash_matches_report": item["source"].source_sha256 == sample.get("source_sha256"),
                                "head_revision_id": item.get("head_revision_id"),
                                "teacher_revision_matches_head": sample.get("teacher_revision_id") == item.get("head_revision_id") if sample.get("teacher_revision_id") else None,
                                "stages": [stage_metadata(job) for job in jobs]}
        entry["source_inventory"] = {key: item["source"].summary.get(key) for key in (
            "paragraphs", "main_document_paragraphs", "tables", "media_files", "preserved_math_objects",
            "python_code_groups", "code_output_groups", "unaccounted_paragraphs")}
        # Keep the original full-document inventory field for older report
        # consumers, while explicitly naming what the saved output is checked
        # against. A section selection must not inherit full-chapter totals.
        selected_scope = confirmation is not None and confirmation.include_full_text is False
        entry["full_source_inventory"] = {**entry["source_inventory"], "blocks": len(item["source"].blocks)}
        entry["source_inventory_comparison_scope"] = "selected_source" if selected_scope else "full_source"
        entry["confirmed_source_scope"] = {
            "include_full_text": confirmation.include_full_text if confirmation else True,
            "selected_node_ids": confirmation.selected_node_ids if confirmation else []}
        entry["usage"] = aggregate_usage(entry["stages"])
        entry.update(workflow_evidence(sample, item, word_job, resources_job, materials, report.get("models") or {}))
        if baseline:
            entry["baseline_inventory"] = inventory(baseline)
            entry["baseline_validation_errors"] = validate_qmd(baseline)
            if selected_scope:
                # Rebuild the confirmed range from original source blocks as
                # well, so a damaged baseline cannot hide content loss.
                selected_source = build_qmd(item["source"], confirmation)
                entry["selected_source_inventory"] = inventory(selected_source)
                entry["confirmed_vs_selected_source"] = compare_qmd(selected_source, baseline)
        if baseline and generated:
            entry["generated_vs_confirmed"] = compare_qmd(baseline, generated)
            entry["generated_inventory"] = inventory(generated)
            entry["generated_validation_errors"] = validate_qmd(generated)
        if final:
            entry["saved_inventory"] = inventory(final)
            full_inventory_matches = all(
                expected is None or actual == expected for actual, expected in (
                    (entry["saved_inventory"]["native_math_objects"], entry["source_inventory"]["preserved_math_objects"]),
                    (entry["saved_inventory"]["by_block_type"].get("table", 0), entry["source_inventory"]["tables"]),
                    (entry["saved_inventory"]["python_code_groups"], entry["source_inventory"]["python_code_groups"]),
                    (entry["saved_inventory"]["code_output_groups"], entry["source_inventory"]["code_output_groups"])))
            entry["source_inventory_matches_saved"] = (
                bool(baseline and entry["confirmed_vs_selected_source"]["content_retention_passed"] and
                     entry["saved_inventory"] == entry["baseline_inventory"])
                if selected_scope else full_inventory_matches)
            entry["saved_validation_errors"] = validate_qmd(final)
            entry["resources"] = resource_inventory((item.get("resources") or {}).get("resources", []), final)
            if baseline:
                entry["saved_vs_confirmed"] = compare_qmd(baseline, final)
            if generated:
                entry["saved_vs_generated"] = compare_qmd(generated, final)
        entry["audit_passed"] = bool(
            generated and final and entry["source_hash_matches_report"] and
            entry["generated_vs_confirmed"]["content_retention_passed"] and
            entry["saved_vs_confirmed"]["content_retention_passed"] and
            not entry["generated_validation_errors"] and not entry["saved_validation_errors"] and
            not entry["resources"]["validation_errors"] and not entry["resources"]["empty_quiz_resource_ids"] and
            entry["source_inventory_matches_saved"] and
            entry["resources"]["canonical_source_coverage_equal"])
        samples.append(entry)
    return {"audit_schema": "jinke-qmd-acceptance-audit-v2", "created_at": datetime.now(timezone.utc).isoformat(),
            "mode": report.get("mode"), "network_requests": 0,
            "usage": aggregate_usage([stage for sample in samples for stage in sample["stages"]]),
            "method": "Structural values compare exactly; text compares Unicode letters/digits after removing formatting, punctuation and whitespace. Differences require review; this is not a semantic equivalence proof.",
            "all_samples_passed": bool(samples) and all(s["audit_passed"] for s in samples),
            "all_live_chains_completed": bool(samples) and all(s["live_chain_completed"] for s in samples),
            "all_teacher_saves_recovered": bool(samples) and all(s["teacher_save_and_recovery_verified"] for s in samples),
            "all_full_live_workflows_completed": bool(samples) and all(s["full_live_workflow_completed"] for s in samples),
            "samples": samples}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="Existing acceptance directory containing report.json and materials/")
    args = parser.parse_args()
    audit = audit_directory(args.output)
    path = args.output.resolve() / "audit.json"
    path.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"audit_path": str(path), "all_samples_passed": audit["all_samples_passed"],
                      "all_live_chains_completed": audit["all_live_chains_completed"],
                      "all_teacher_saves_recovered": audit["all_teacher_saves_recovered"],
                      "all_full_live_workflows_completed": audit["all_full_live_workflows_completed"],
                      "samples": [{"chapter": s["chapter"], "audit_passed": s["audit_passed"]} for s in audit["samples"]]}, ensure_ascii=False))
    passed = audit["all_samples_passed"] and audit["all_teacher_saves_recovered"]
    if audit["mode"] == "live":
        passed = passed and audit["all_full_live_workflows_completed"]
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
