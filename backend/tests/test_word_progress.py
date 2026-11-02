"""Checkpoint progress uses actual, current tool evidence; no model calls."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

import pytest

from app.word_progress import progress_snapshot


NOW = "2026-10-21T12:30:00+00:00"


def write(root: Path, path: str, content: str | bytes = "test") -> Path:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content.encode() if isinstance(content, str) else content)
    return target


def digest(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def record(root: Path, tool: str, fields: dict, name: str | None = None, run="run") -> str:
    reference = f"evidence/{run}/{name or tool}.json"
    target = write(root, reference, json.dumps({"tool": tool, "at": NOW, **fields}))
    with (target.parent / "tools.jsonl").open("a", encoding="utf-8") as ledger:
        ledger.write(json.dumps({"tool": tool, "ok": True, "evidence_path": reference}) + "\n")
    return reference


def group(snapshot: dict, name: str) -> dict:
    return next(row for row in snapshot["work_progress"]["groups"] if row["id"] == name)


@pytest.fixture
def work(tmp_path):
    root = tmp_path / "中文 任务"
    root.mkdir()
    write(root, "input/source.docx", "original textbook")
    lesson = root / "output/lesson.docx"
    lesson.parent.mkdir()
    with ZipFile(lesson, "w") as document:
        document.writestr("word/document.xml", "<document>produced lesson</document>")
    write(root, "output/site/index.html", "<!doctype html><html><body>lesson</body></html>")
    write(root, "output/labs/one.py", "print(1)\n")
    job = {"status": "running", "stage": "making", "artifacts": [
        {"kind": "lesson", "path": "lesson.docx"}, {"kind": "site", "path": "site/index.html"},
        {"kind": "labs", "path": "labs/one.py"}]}
    return root, job


def source(root: Path) -> str:
    return record(root, "read_docx", {"source": "input/source.docx", "source_sha256": digest(root / "input/source.docx"),
                                     "exit_code": 0, "timed_out": False, "extraction": {"blocks": 10}})


def rendered(root: Path, pages=2) -> str:
    images = []
    for number in range(1, pages + 1):
        image = f"output/analysis/word_render/run/pages/page-{number}.png"
        write(root, image, f"page {number}")
        images.append({"page": number, "image": image})
    return record(root, "render_docx", {"source": "output/lesson.docx", "source_sha256": digest(root / "output/lesson.docx"),
                                       "exported": True, "page_render": {"rendered": True, "pages": images}})


def observe(root: Path, number: int) -> str:
    image = f"output/analysis/word_render/run/pages/page-{number}.png"
    return record(root, "inspect_image", {"path": image, "image_sha256": digest(root / image),
                                         "transport": "existing-bailian-cli", "model": "vision-fixture",
                                         "observation": "Actually observed this page."}, f"visual-{number}")


def site(root: Path) -> str:
    hashes = {path.relative_to(root / "output/site").as_posix(): digest(path)
              for path in (root / "output/site").rglob("*") if path.is_file()}
    return record(root, "check_site", {"passed": True, "browser": "Edge", "site_hashes": hashes})


def lab(root: Path, path="output/labs/one.py", **overrides) -> str:
    return record(root, "run_python", {"script": path, "script_sha256": digest(root / path),
                                      "exit_code": 0, "timed_out": False, **overrides}, Path(path).stem)


def assessed(root: Path, job: dict) -> dict:
    extracted, render, browser, python = source(root), rendered(root), site(root), lab(root)
    observe(root, 1)
    observe(root, 2)
    refs = {"source_coverage": extracted, "formulas": extracted, "word_render": render,
            "web_runtime": browser, "labs_runtime": python}
    job["review"] = {"verdict": "pass", "passed": True, "checks": [
        {"id": name, "required": True, "status": "passed", "evidence_path": reference}
        for name, reference in refs.items()]}
    return job


def test_files_and_elapsed_time_do_not_invent_progress(work):
    root, job = work
    job.update(created_at="2000-01-01T00:00:00Z", progress=90)
    result = progress_snapshot(root, job)
    assert result["progress"] == 0.0
    assert result["progress_basis"] == "checkpoints"
    assert [row["weight"] for row in result["work_progress"]["groups"]] == [5, 25, 25, 20, 25]


def test_source_requires_ledger_and_current_original_hash(work):
    root, job = work
    reference = source(root)
    assert progress_snapshot(root, job)["progress"] == 5.0
    (root / "evidence/run/tools.jsonl").write_text("", encoding="utf-8")
    assert progress_snapshot(root, job)["progress"] == 0.0
    with (root / "evidence/run/tools.jsonl").open("a") as ledger:
        ledger.write(json.dumps({"tool": "read_docx", "ok": True, "evidence_path": reference}))
    write(root, "input/source.docx", "changed original")
    assert progress_snapshot(root, job)["progress"] == 0.0


def test_word_visual_checkpoint_progresses_per_actual_page(work):
    root, job = work
    source(root)
    rendered(root)
    observe(root, 1)
    first = progress_snapshot(root, job)
    visual = next(item for item in group(first, "lesson")["items"] if item["unit"] == "lesson_visual")
    assert visual["fraction"] == 0.5 and visual["completed"] is False
    assert first["progress"] == 25.8
    observe(root, 2)
    assert progress_snapshot(root, job)["progress"] == 30.0
    write(root, "output/analysis/word_render/run/pages/page-1.png", "modified image")
    assert progress_snapshot(root, job)["progress"] == 25.8


def test_stale_word_render_is_invalidated_when_lesson_changes(work):
    root, job = work
    rendered(root)
    observe(root, 1)
    observe(root, 2)
    assert group(progress_snapshot(root, job), "lesson")["percent"] == 100
    with ZipFile(root / "output/lesson.docx", "a") as document:
        document.writestr("changed.xml", "changed bytes")
    assert group(progress_snapshot(root, job), "lesson")["percent"] == 0


def test_site_uses_exact_current_hashes_including_new_files(work):
    root, job = work
    site(root)
    assert group(progress_snapshot(root, job), "site")["percent"] == 100
    write(root, "output/site/new.js", "console.log(1)")
    assert group(progress_snapshot(root, job), "site")["percent"] == 0


def test_each_experiment_must_have_its_own_successful_current_execution(work):
    root, job = work
    write(root, "output/labs/two.py", "print(2)")
    job["artifacts"][-1] = {"kind": "labs", "path": "labs"}
    lab(root)
    result = progress_snapshot(root, job)
    assert group(result, "labs")["percent"] == 50
    lab(root, "output/labs/two.py", exit_code=1)
    assert group(progress_snapshot(root, job), "labs")["percent"] == 50
    lab(root, "output/labs/two.py")
    assert group(progress_snapshot(root, job), "labs")["percent"] == 100
    write(root, "output/labs/one.py", "print('new bytes')")
    assert group(progress_snapshot(root, job), "labs")["percent"] == 50


def test_recorded_creation_is_a_checkpoint_not_an_audit_pass(work):
    root, job = work
    record(root, "record_outputs", {"files": [
        {"path": "output/lesson.docx", "sha256": digest(root / "output/lesson.docx"), "bytes": 100},
        {"path": "output/site/index.html", "sha256": digest(root / "output/site/index.html"), "bytes": 100},
        {"path": "output/labs/one.py", "sha256": digest(root / "output/labs/one.py"), "bytes": 10}]})
    snapshot = progress_snapshot(root, job)
    assert snapshot["progress"] == 30.8
    assert group(snapshot, "review")["percent"] == 0
    assert not any(item["completed"] for item in group(snapshot, "lesson")["items"] if item["unit"] != "lesson_created")


def test_written_html_requires_tool_provenance_and_valid_markup(work):
    root, job = work
    record(root, "write_text", {"path": "output/site/index.html", "sha256": digest(root / "output/site/index.html"), "bytes": 60})
    assert group(progress_snapshot(root, job), "site")["percent"] == 50
    write(root, "output/site/index.html", "plain text")
    record(root, "write_text", {"path": "output/site/index.html", "sha256": digest(root / "output/site/index.html"), "bytes": 10}, "new-text")
    assert group(progress_snapshot(root, job), "site")["percent"] == 0


def test_review_needs_backend_assessment_and_final_acceptance(work):
    root, job = work
    assessed(root, job)
    running = progress_snapshot(root, job)
    assert running["progress"] == 97.5
    assert group(running, "review")["percent"] == 90
    job["status"] = "succeeded"
    assert progress_snapshot(root, job)["progress"] == 100.0
    del job["review"]["passed"]
    assert group(progress_snapshot(root, job), "review")["percent"] == 0
    assert progress_snapshot(root, job)["progress"] == 75.0


def test_claimed_success_does_not_reuse_invalidated_review_evidence(work):
    root, job = work
    assessed(root, job)
    job["status"] = "succeeded"
    write(root, "output/labs/one.py", "print('changed after review')")
    result = progress_snapshot(root, job)
    assert result["progress"] < 100
    check = next(item for item in group(result, "review")["items"] if item.get("check_id") == "labs_runtime")
    assert check["completed"] is False


@pytest.mark.parametrize("status", ["failed", "paused", "interrupted"])
def test_stopped_jobs_keep_actual_checkpoint_progress(work, status):
    root, job = work
    source(root)
    before = progress_snapshot(root, job)
    job["status"] = status
    assert progress_snapshot(root, job)["progress"] == before["progress"] == 5.0


def test_plan_keeps_fixed_groups_and_supports_declared_experiment_units(work):
    root, job = work
    write(root, "output/labs/two.py", "print(2)")
    plan = {"version": 1, "tasks": [
        {"id": "first", "group": "labs", "unit": "lab_runtime", "path": "output/labs/one.py"},
        {"id": "second", "group": "labs", "unit": "lab_runtime", "path": "output/labs/two.py"},
        {"id": "escape", "group": "labs", "unit": "lab_runtime", "path": "../outside.py"},
        {"id": "bad", "group": "source", "unit": "lab_runtime"},
        {"id": "first", "group": "labs", "unit": "lab_runtime", "path": "output/labs/two.py"}]}
    write(root, "work-plan.json", json.dumps(plan))
    lab(root)
    snapshot = progress_snapshot(root, job)
    labs = group(snapshot, "labs")
    assert labs["total_items"] == 3  # Two planned runtime units plus the mandatory creation unit.
    assert len(group(snapshot, "review")["items"]) == 6
    assert len(group(snapshot, "source")["items"]) == 1
    assert not any(item["id"] in {"escape", "bad"} for row in snapshot["work_progress"]["groups"] for item in row["items"])


def test_malformed_live_files_do_not_disrupt_status_polling(work):
    root, job = work
    source(root)
    with (root / "evidence/run/tools.jsonl").open("a") as ledger:
        ledger.write("\n{partial json")
    write(root, "runtime-status.json", "{partial")
    write(root, "work-plan.json", "{partial")
    result = progress_snapshot(root, job)
    assert result["progress"] == 5.0 and result["runtime_activity"] == {}


def test_evidence_cannot_reference_another_runs_record_or_escape_workspace(work):
    root, job = work
    reference = source(root)
    (root / "evidence/run/tools.jsonl").write_text("", encoding="utf-8")
    write(root, "evidence/another/tools.jsonl", "\n".join(json.dumps(row) for row in [
        {"tool": "read_docx", "ok": True, "evidence_path": reference},
        {"tool": "read_docx", "ok": True, "evidence_path": "../../outside.json"}]))
    assert progress_snapshot(root, job)["progress"] == 0


def test_runtime_reports_real_activity_only_and_ignores_stale_stage(work):
    root, job = work
    runtime = {"version": 1, "stage": "making", "session_id": "word-test", "action": "model_response",
               "label": "已收到模型响应", "started_at": NOW, "last_activity_at": NOW,
               "model_response_count": 2, "tool_call_count": 4, "tool_completed_count": 3,
               "network_verified": True, "prompt": "private textbook", "credentials": "do not expose"}
    write(root, "runtime-status.json", json.dumps(runtime))
    first = progress_snapshot(root, job)
    second = progress_snapshot(root, job)
    assert first["runtime_activity"] == second["runtime_activity"]
    assert first["runtime_activity"]["last_activity_at"] == NOW
    assert first["runtime_activity"]["model_response_count"] == 2
    assert "prompt" not in first["runtime_activity"] and "credentials" not in first["runtime_activity"]
    job["stage"] = "reviewing"
    assert progress_snapshot(root, job)["runtime_activity"] == {}


def test_runtime_rejects_secret_like_labels_and_invalid_counters(work):
    root, job = work
    write(root, "runtime-status.json", json.dumps({"version": 1, "stage": "making", "label": "Bearer secret",
        "action": "api_key=secret", "model_response_count": -1, "tool_call_count": True, "last_activity_at": "invalid"}))
    value = progress_snapshot(root, job)["runtime_activity"]
    assert value == {"stage": "making"}


def test_snapshot_never_mutates_job_or_writes_progress_files(work):
    root, job = work
    source(root)
    original = deepcopy(job)
    before = {path.relative_to(root): path.read_bytes() for path in root.rglob("*") if path.is_file()}
    progress_snapshot(root, job)
    after = {path.relative_to(root): path.read_bytes() for path in root.rglob("*") if path.is_file()}
    assert job == original and after == before


def test_generation_scripts_cannot_be_planned_as_delivered_experiments(work):
    root, job = work
    write(root, "output/analysis/generate.py", "print('build lesson')")
    lab(root, "output/analysis/generate.py")
    write(root, "work-plan.json", json.dumps({"version": 1, "tasks": [
        {"id": "generator", "group": "labs", "unit": "lab_runtime", "path": "output/analysis/generate.py"}]}))
    result = progress_snapshot(root, job)
    assert group(result, "labs")["percent"] == 0
    assert not any(item["id"] == "generator" for item in group(result, "labs")["items"])


def test_invalid_plan_and_review_field_types_are_ignored(work):
    root, job = work
    write(root, "work-plan.json", json.dumps({"version": 1, "tasks": [
        {"id": "invalid", "group": "labs", "unit": []},
        {"id": "invalid-review", "group": "review", "unit": "review_check", "check_id": []}]}))
    job["review"] = {"passed": False, "checks": [{"id": [], "status": "passed"}]}
    assert progress_snapshot(root, job)["progress"] == 0


def test_missing_rendered_pages_do_not_claim_a_render_checkpoint(work):
    root, job = work
    rendered(root)
    (root / "output/analysis/word_render/run/pages/page-2.png").unlink()
    assert group(progress_snapshot(root, job), "lesson")["percent"] == 0
