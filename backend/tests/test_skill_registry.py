# -*- coding: utf-8 -*-
"""技能注册表测试：两套技能包可读、提案→审批→升版→回滚全程可在平台内完成。"""
import json
from types import SimpleNamespace

import pytest

from app import skill_registry
from app.core import AppError


def _platform_skill(root):
    directory = root / "docs-skills" / "demo-skill"
    (directory / "references").mkdir(parents=True)
    (directory / "manifest.json").write_text(json.dumps({
        "name": "demo-skill", "version": "1.0.0", "entry": "SKILL.md",
        "references": ["references/rules.md"]}, ensure_ascii=False), encoding="utf-8")
    (directory / "SKILL.md").write_text("# 演示技能\n\n按内容选交互。\n", encoding="utf-8")
    (directory / "references" / "rules.md").write_text("# 规则 v1\n", encoding="utf-8")
    (directory / "CHANGELOG.md").write_text("# CHANGELOG\n\n## 1.0.0\n\n- 初始版本\n", encoding="utf-8")
    return directory


def _dsh_skill(root):
    directory = root / "dsh-skills" / "lesson-demo"
    (directory / "references").mkdir(parents=True)
    (directory / "SKILL.md").write_text(
        "---\nname: lesson-demo\ndescription: 演示\nmetadata:\n  version: \"3.0\"\n---\n\n# 演示\n", encoding="utf-8")
    (directory / "references" / "x.md").write_text("# X\n", encoding="utf-8")
    return directory


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    platform = _platform_skill(tmp_path)
    dsh = _dsh_skill(tmp_path)
    monkeypatch.setattr(skill_registry, "PLATFORM_SKILLS_DIR", platform.parent)
    monkeypatch.setattr(skill_registry, "DSH_SKILLS_DIR", dsh.parent)
    monkeypatch.setattr(skill_registry, "DATA_DIR", tmp_path / "runtime-skills")
    monkeypatch.setattr("app.golden_regression.run",
                        lambda *args, **kwargs: {"available": True, "regressions": []})
    return {"root": tmp_path, "platform": platform, "dsh": dsh}


def test_lists_both_kinds_of_skills(workspace):
    rows = {row["name"]: row for row in skill_registry.list_skills()}
    assert rows["demo-skill"]["kind"] == "platform" and rows["demo-skill"]["version"] == "1.0.0"
    assert rows["lesson-demo"]["kind"] == "dsh" and rows["lesson-demo"]["version"] == "3.0"


def test_reads_skill_sections(workspace):
    info = skill_registry.get_skill("demo-skill")
    assert "SKILL.md" in {row["section_id"] for row in info["sections"]}
    assert "规则 v1" in skill_registry.read_section("demo-skill", "references/rules.md")


def test_proposal_approval_bumps_version_and_keeps_snapshot(workspace):
    teacher = SimpleNamespace(id=7, role="teacher", display_name="张老师")
    admin = SimpleNamespace(id=1, role="admin", display_name="管理员")
    proposal = skill_registry.create_proposal(
        teacher, "demo-skill", title="补充滑块交互规则", rationale="4.2 节公式类内容配图不合适",
        edits=[{"section_id": "references/rules.md", "content": "# 规则 v2\n\n公式类优先滑块联动。\n"}])
    assert proposal["status"] == "pending"

    result = skill_registry.approve_proposal(admin, "demo-skill", proposal["proposal_id"])
    assert result["version"] == "1.1.0"
    directory = workspace["platform"]
    assert (directory / "manifest.json").read_text(encoding="utf-8").find("1.1.0") >= 0
    assert "公式类优先滑块联动" in (directory / "references" / "rules.md").read_text(encoding="utf-8")
    assert "补充滑块交互规则" in (directory / "CHANGELOG.md").read_text(encoding="utf-8")
    snapshots = skill_registry.versions("demo-skill")
    assert {row["version"] for row in snapshots} == {"1.0.0"}
    assert json.loads((directory / "manifest.json").read_text(encoding="utf-8"))["version"] == "1.1.0"


def test_teacher_cannot_approve_and_closed_proposal_rejected(workspace):
    teacher = SimpleNamespace(id=7, role="teacher", display_name="张老师")
    admin = SimpleNamespace(id=1, role="admin", display_name="管理员")
    proposal = skill_registry.create_proposal(
        teacher, "demo-skill", title="改规则", rationale="",
        edits=[{"section_id": "references/rules.md", "content": "# 规则 v2\n"}])
    with pytest.raises(AppError) as caught:
        skill_registry.approve_proposal(teacher, "demo-skill", proposal["proposal_id"])
    assert caught.value.code == "SKILL_APPROVAL_FORBIDDEN"
    skill_registry.approve_proposal(admin, "demo-skill", proposal["proposal_id"])
    with pytest.raises(AppError) as closed:
        skill_registry.approve_proposal(admin, "demo-skill", proposal["proposal_id"])
    assert closed.value.code == "SKILL_PROPOSAL_CLOSED"


def test_rollback_restores_previous_version(workspace):
    teacher = SimpleNamespace(id=7, role="teacher", display_name="张老师")
    admin = SimpleNamespace(id=1, role="admin", display_name="管理员")
    proposal = skill_registry.create_proposal(
        teacher, "demo-skill", title="改规则", rationale="",
        edits=[{"section_id": "references/rules.md", "content": "# 规则 v2\n"}])
    skill_registry.approve_proposal(admin, "demo-skill", proposal["proposal_id"])
    rolled = skill_registry.rollback(admin, "demo-skill", "1.0.0")
    assert rolled["version"] == "1.0.0"
    assert (workspace["platform"] / "references" / "rules.md").read_text(encoding="utf-8") == "# 规则 v1\n"
    assert json.loads((workspace["platform"] / "manifest.json").read_text(encoding="utf-8"))["version"] == "1.0.0"


def test_rejects_traversal_and_missing_targets(workspace):
    with pytest.raises(AppError) as bad_name:
        skill_registry.get_skill("../etc")
    assert bad_name.value.code == "SKILL_NAME_INVALID"
    with pytest.raises(AppError) as missing:
        skill_registry.get_skill("no-such-skill")
    assert missing.value.code == "SKILL_NOT_FOUND"
    with pytest.raises(AppError) as bad_section:
        skill_registry.read_section("demo-skill", "../manifest.json")
    assert bad_section.value.code in {"SKILL_SECTION_INVALID", "SKILL_SECTION_NOT_FOUND"}
    with pytest.raises(AppError) as edit_outside:
        skill_registry.create_proposal(
            SimpleNamespace(id=7, role="teacher", display_name="张老师"), "demo-skill",
            title="越界", rationale="", edits=[{"section_id": "no-such.md", "content": "x"}])
    assert edit_outside.value.code == "SKILL_SECTION_INVALID"


def test_real_repo_skills_are_discoverable():
    rows = {row["name"]: row for row in skill_registry.list_skills()}
    assert "interactive-courseware" in rows and rows["interactive-courseware"]["kind"] == "platform"
    assert "lesson-authoring" in rows and rows["lesson-authoring"]["kind"] == "dsh"
    info = skill_registry.get_skill("lesson-authoring")
    assert "SKILL.md" in {row["section_id"] for row in info["sections"]}
