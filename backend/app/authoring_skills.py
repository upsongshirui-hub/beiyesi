# -*- coding: utf-8 -*-
"""作者技能包加载器（docs/skills/<name>/）。

技能包 = `SKILL.md`（怎么做）+ `references/*.md`（判断规则/结构/版式/验收/迭代）+ `manifest.json`（版本与清单）。
设计目标：
* **确定性**：同一文件内容 → 同一 digest，可写进生成证据，事后能说清"这章用哪一版技能做的"；
* **预算可控**：注入提示词时按字符上限截断，避免技能包变大后拖慢生成；
* **可回退**：技能包缺失/损坏时回退到原有 `docs/interaction-authoring-rules.md`，不让生成挂掉。
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from .core import AppError

ROOT = Path(__file__).resolve().parents[2]
SKILLS_DIR = ROOT / "docs" / "skills"
DEFAULT_SKILL = "interactive-courseware"


def _skill_dir(name: str) -> Path:
    if not name or "/" in name or "\\" in name or name.startswith("."):
        raise AppError(422, "SKILL_NAME_INVALID", "技能名称不合法。")
    directory = SKILLS_DIR / name
    if not (directory / "manifest.json").is_file():
        raise AppError(404, "SKILL_NOT_FOUND", f"没有找到技能包：{name}")
    return directory


def manifest(name: str = DEFAULT_SKILL) -> dict[str, Any]:
    path = _skill_dir(name) / "manifest.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise AppError(503, "SKILL_BROKEN", f"技能包清单无法读取：{name}") from exc
    if not isinstance(data, dict) or not data.get("name") or not data.get("version"):
        raise AppError(503, "SKILL_BROKEN", f"技能包清单缺少 name/version：{name}")
    return data


def _files(directory: Path) -> list[Path]:
    return sorted(path for path in directory.rglob("*") if path.is_file())


def digest(name: str = DEFAULT_SKILL) -> str:
    """技能包内容摘要：所有文件（相对路径+内容）排序后 sha256。"""
    directory = _skill_dir(name)
    hasher = hashlib.sha256()
    for path in _files(directory):
        hasher.update(path.relative_to(directory).as_posix().encode("utf-8"))
        hasher.update(b"\0")
        hasher.update(path.read_bytes())
        hasher.update(b"\0")
    return hasher.hexdigest()


def skill_info(name: str = DEFAULT_SKILL) -> dict[str, Any]:
    data = manifest(name)
    return {"name": data.get("name"), "version": data.get("version"),
            "updated_at": data.get("updated_at"), "digest": digest(name)}


def list_skills() -> list[dict[str, Any]]:
    rows = []
    if not SKILLS_DIR.is_dir():
        return rows
    for directory in sorted(SKILLS_DIR.iterdir()):
        if (directory / "manifest.json").is_file():
            try:
                rows.append(skill_info(directory.name))
            except AppError:
                rows.append({"name": directory.name, "version": None, "broken": True})
    return rows


def _read(name: str, relative: str) -> str:
    path = _skill_dir(name) / relative
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def skill_prompt(name: str = DEFAULT_SKILL, *, max_chars: int = 4000) -> str:
    """生成阶段用的技能摘要：SKILL 要点 + 判断规则 + 交互目录（按字符预算截断）。"""
    data = manifest(name)
    # Keep operational rules visible even when the entrypoint grows.
    runtime = _read(name, "references/runtime-rules.md").strip()
    if runtime:
        budget = max(0, max_chars)
        parts = [runtime[:int(budget * .60)],
                 _read(name, "references/interaction-catalog.md")[:int(budget * .15)],
                 _read(name, "references/decision-rules.md")[:int(budget * .15)],
                 _read(name, "SKILL.md")[:int(budget * .10)]]
        return "\n\n".join(part.strip() for part in parts if part.strip())[:budget]
    parts = [_read(name, "SKILL.md")]
    for reference in data.get("references") or []:
        if reference.endswith("decision-rules.md") or reference.endswith("interaction-catalog.md"):
            parts.append(_read(name, reference))
    text = "\n\n".join(part.strip() for part in parts if part.strip())
    if len(text) > max_chars:
        text = text[:max_chars].rstrip() + "\n…（技能摘要已按预算截断，完整内容见技能包）"
    return text


def skill_rules(name: str = DEFAULT_SKILL, *, max_chars: int = 6000) -> str:
    """设计阶段的完整规则块：原有交互规则 + 技能摘要；技能缺失时回退原文件。"""
    data = manifest(name) if (SKILLS_DIR / name / "manifest.json").is_file() else {}
    rules_file = data.get("rules_file") or "docs/interaction-authoring-rules.md"
    rules_path = ROOT / rules_file
    base = ""
    if rules_path.is_file():
        try:
            base = rules_path.read_text(encoding="utf-8")
        except OSError:
            base = ""
    try:
        excerpt = skill_prompt(name, max_chars=max_chars)
    except AppError:
        excerpt = ""
    return (base + ("\n\n" + excerpt if excerpt else "")).strip()


def validate(name: str = DEFAULT_SKILL) -> list[str]:
    """技能包自检：清单/入口/引用文件/版本号。供测试与发布前检查用。"""
    errors: list[str] = []
    try:
        data = manifest(name)
        directory = _skill_dir(name)
    except AppError as exc:
        return [exc.message]
    if not (directory / str(data.get("entry") or "SKILL.md")).is_file():
        errors.append("缺少入口文件 SKILL.md")
    for reference in data.get("references") or []:
        if not (directory / reference).is_file():
            errors.append(f"缺少引用文件 {reference}")
    version = str(data.get("version") or "")
    if not version.count(".") == 2:
        errors.append(f"版本号不是 semver：{version}")
    if not (directory / "CHANGELOG.md").is_file():
        errors.append("缺少 CHANGELOG.md（无法追溯技能演进）")
    return errors
