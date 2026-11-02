# -*- coding: utf-8 -*-
"""教师改动 diff 与学习事件白名单测试。"""
import json

from app.authoring_diff import resource_diff
from app.learning_events import record_event


def test_resource_diff_captures_changed_fields_and_snippets():
    before = {"id": "r1", "title": "旧标题", "description": "旧说明", "template_id": "chart-v1",
              "params": {"series": [1, 2]}}
    after = {"id": "r1", "title": "新标题", "description": "旧说明", "template_id": "chart-v1",
             "params": {"series": [1, 3]}}
    diff = resource_diff(before, after)
    assert set(diff["changed_fields"]) == {"title", "params"}
    assert diff["changed_count"] == 2
    assert diff["template_changed"] is False and diff["type_changed"] is False
    title_change = next(row for row in diff["changes"] if row["field"] == "title")
    assert title_change["before"].startswith("旧标题") and title_change["after"].startswith("新标题")


def test_resource_diff_reports_added_removed_and_template_change():
    diff = resource_diff({"id": "r1", "template_id": "chart-v1", "old": 1},
                         {"id": "r1", "template_id": "quiz", "new": 2})
    assert diff["added_fields"] == ["new"]
    assert diff["removed_fields"] == ["old"]
    assert diff["template_changed"] is True


def test_resource_diff_without_before_treats_everything_as_changed():
    diff = resource_diff(None, {"id": "r1", "title": "新增"})
    assert diff["changed_count"] >= 1
    assert diff["removed_fields"] == []


def test_learning_event_drops_non_whitelisted_payload(tmp_path):
    record_event(tmp_path, {"kind": "teacher_edit", "resource_id": "r1", "changed_fields": ["title"],
                            "textbook_text": "教材全文不应落进学习事件", "student_name": "张三"})
    row = json.loads((tmp_path / "_learning" / "events.jsonl").read_text(encoding="utf-8").strip())
    assert row["kind"] == "teacher_edit" and row["resource_id"] == "r1"
    assert "textbook_text" not in row and "student_name" not in row
