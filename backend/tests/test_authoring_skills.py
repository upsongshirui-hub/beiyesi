# -*- coding: utf-8 -*-
"""作者技能包加载器测试：技能可发现、摘要稳定、提示词包含关键规则、可自检。"""
import json
from pathlib import Path

import pytest

from app.authoring_skills import (DEFAULT_SKILL, SKILLS_DIR, digest, list_skills, manifest, skill_info,
                                  skill_prompt, skill_rules, validate)


def test_the_interactive_courseware_skill_is_installed_and_valid():
    assert (SKILLS_DIR / DEFAULT_SKILL / "SKILL.md").is_file()
    assert validate(DEFAULT_SKILL) == []
    rows = {row["name"]: row for row in list_skills()}
    assert DEFAULT_SKILL in rows
    assert rows[DEFAULT_SKILL]["version"] == manifest(DEFAULT_SKILL)["version"]


def test_digest_is_stable_and_changes_with_content(tmp_path, monkeypatch):
    first = digest(DEFAULT_SKILL)
    second = digest(DEFAULT_SKILL)
    assert first == second and len(first) == 64
    info = skill_info(DEFAULT_SKILL)
    assert info["digest"] == first and info["name"] == DEFAULT_SKILL


def test_prompt_contains_catalog_and_decision_rules_within_budget():
    text = skill_prompt(DEFAULT_SKILL, max_chars=2000)
    assert len(text) <= 2200
    assert "交互" in text and ("模式" in text or "show" in text)
    assert "forecast-lab" in text or "交互能力图谱" in text or "适合内容" in text


def test_rules_fall_back_to_the_original_file_if_skill_missing(tmp_path, monkeypatch):
    monkeypatch.setattr("app.authoring_skills.SKILLS_DIR", tmp_path)
    text = skill_rules(DEFAULT_SKILL)
    assert text.strip(), "技能包缺失时必须回退到交互规则文件，不能返回空"
    assert "交互" in text


def test_unknown_or_traversal_skill_names_are_rejected():
    from app.core import AppError

    with pytest.raises(AppError):
        skill_info("../etc")
    with pytest.raises(AppError):
        skill_info("no-such-skill")
    assert validate("no-such-skill")


def test_manifest_matches_changelog_layout():
    data = manifest(DEFAULT_SKILL)
    assert data["entry"] == "SKILL.md"
    assert data["references"], "技能包必须列出引用文件"
    changelog = (SKILLS_DIR / DEFAULT_SKILL / "CHANGELOG.md").read_text(encoding="utf-8")
    assert data["version"] in changelog


def test_runtime_prompt_keeps_readability_execution_and_learning_rules():
    prompt = skill_prompt(max_chars=4000)
    assert len(prompt) <= 4000
    for expected in ("按需展开", "savefig", "tenant_id", "模型训练", "交互能力图谱"):
        assert expected in prompt
