# -*- coding: utf-8 -*-
"""偏好记忆测试：常用预设可推断，无记录时返回 None。"""
from app.authoring_preferences import suggested_preset
from app.learning_events import record_event


def test_suggests_most_used_preset_for_owner(tmp_path):
    for preset in ("concise", "balanced", "balanced"):
        record_event(tmp_path, {"kind": "preset_used", "preset_id": preset, "owner_id": "teacher_1"})
    record_event(tmp_path, {"kind": "preset_used", "preset_id": "detailed", "owner_id": "teacher_2"})
    suggestion = suggested_preset(tmp_path, "teacher_1")
    assert suggestion["preset_id"] == "balanced" and suggestion["uses"] == 2
    assert "最近" in suggestion["hint"]


def test_no_history_returns_none(tmp_path):
    assert suggested_preset(tmp_path, "teacher_9") is None
    assert suggested_preset(tmp_path, None) is None
