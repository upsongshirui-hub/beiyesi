# -*- coding: utf-8 -*-
"""教师话术与学习事件测试。"""
import json

from app.learning_events import record_event, record_job_terminal
from app.teacher_messages import failure_hint


def test_known_error_codes_get_teacher_hints():
    hint = failure_hint("PIPELINE_REVIEW_FAILED")
    assert hint and "自动修订" in hint["what_happened"]
    assert "草稿" in hint["next_step"]
    assert hint["error_code"] == "PIPELINE_REVIEW_FAILED"


def test_unknown_and_empty_error_codes_are_handled():
    assert failure_hint(None) is None
    hint = failure_hint("SOMETHING_NEW")
    assert hint and hint["error_code"] == "SOMETHING_NEW"
    assert "重试" in hint["next_step"]


def test_terminal_job_writes_one_learning_event(tmp_path):
    record_job_terminal(tmp_path, {"job_id": "j1", "status": "failed", "operation": "qmd_to_resources",
                                   "error_code": "MODEL_TIMEOUT", "stage": "drafting",
                                   "pipeline_version": "design-review-v1"})
    lines = (tmp_path / "_learning" / "events.jsonl").read_text(encoding="utf-8").strip().splitlines()
    row = json.loads(lines[0])
    assert row["kind"] == "job_terminal" and row["status"] == "failed"
    assert row["error_code"] == "MODEL_TIMEOUT"


def test_non_terminal_job_does_not_write_events(tmp_path):
    record_job_terminal(tmp_path, {"job_id": "j2", "status": "running"})
    assert not (tmp_path / "_learning" / "events.jsonl").exists()


def test_event_write_failure_does_not_raise(tmp_path):
    blocker = tmp_path / "_learning"
    blocker.write_text("not a directory", encoding="utf-8")
    record_event(tmp_path, {"kind": "probe"})  # 不应抛错
