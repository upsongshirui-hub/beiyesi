# -*- coding: utf-8 -*-
"""平台内技能注册表：技能包可被读取、提案改进、审批升版、回滚。

存在两套技能包，都能被模型"调用"：
* **DSH 适配层技能**：`tools/dsh/skills/lesson-authoring/`（`tools/dsh/authoring_skill.mjs`
  按任务阶段（规划/起草/修订/审核/讲解）把对应 references 注入模型提示词，并记录 name/version/sha256）；
* **平台设计层技能**：`docs/skills/interactive-courseware/`（`lesson_pipeline` 在设计阶段注入摘要，
  证据里记录版本与摘要）。

本模块补上"**升级迭代也在平台内完成**"：
技能条目可读 → 教师/教研提交提案（改哪一节、改成什么）→ 管理员审批 →
生成新版本（semver 升位 + CHANGELOG + 快照）→ 下一次生成自动用新版本；支持回滚。
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .core import AppError

ROOT = Path(__file__).resolve().parents[2]
PLATFORM_SKILLS_DIR = ROOT / "docs" / "skills"
DSH_SKILLS_DIR = ROOT / "tools" / "dsh" / "skills"
DATA_DIR = ROOT / "backend" / "data" / "skills"

MAX_SECTION_BYTES = 200_000
_TRAVERSAL = re.compile(r"(^|[/\\])\.\.([/\\]|$)")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _skill_dir(name: str) -> tuple[str, Path]:
    """返回 (kind, 目录)：平台技能优先，其次 DSH 技能。"""
    if not name or _TRAVERSAL.search(name) or name.startswith("."):
        raise AppError(422, "SKILL_NAME_INVALID", "技能名称不合法。")
    platform = PLATFORM_SKILLS_DIR / name
    if (platform / "manifest.json").is_file():
        return "platform", platform
    dsh = DSH_SKILLS_DIR / name
    if (dsh / "SKILL.md").is_file():
        return "dsh", dsh
    raise AppError(404, "SKILL_NOT_FOUND", f"没有找到技能包：{name}")


def _frontmatter(text: str) -> dict[str, Any]:
    match = re.match(r"^---\r?\n([\s\S]*?)\r?\n---", text)
    if not match:
        return {}
    data: dict[str, Any] = {}
    for line in match.group(1).splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            data[key.strip()] = value.strip().strip('"')
    metadata = data.pop("metadata", None)
    if metadata is not None and isinstance(metadata, dict):
        data.update(metadata)
    elif isinstance(metadata, str):
        data["metadata_raw"] = metadata
    return data


def _version_of(kind: str, directory: Path) -> tuple[str, dict[str, Any]]:
    if kind == "platform":
        try:
            data = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise AppError(503, "SKILL_BROKEN", "技能清单无法读取。") from exc
        return str(data.get("version") or "0.0.0"), data
    text = (directory / "SKILL.md").read_text(encoding="utf-8")
    return str(_frontmatter(text).get("version") or "0"), {}


def _digest(directory: Path) -> str:
    hasher = hashlib.sha256()
    for path in sorted(p for p in directory.rglob("*") if p.is_file() and "versions" not in p.parts):
        hasher.update(path.relative_to(directory).as_posix().encode("utf-8"))
        hasher.update(b"\0")
        hasher.update(path.read_bytes())
        hasher.update(b"\0")
    return hasher.hexdigest()


def _sections(kind: str, directory: Path) -> list[dict[str, Any]]:
    rows = []
    for path in sorted(directory.rglob("*")):
        if not path.is_file() or "versions" in path.parts:
            continue
        if path.suffix not in {".md", ".json", ".mjs", ".html"}:
            continue
        rows.append({"section_id": path.relative_to(directory).as_posix(),
                     "bytes": path.stat().st_size})
    return rows


def list_skills() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for kind, base in (("platform", PLATFORM_SKILLS_DIR), ("dsh", DSH_SKILLS_DIR)):
        if not base.is_dir():
            continue
        for directory in sorted(base.iterdir()):
            if not directory.is_dir():
                continue
            try:
                version, _ = _version_of(kind, directory)
            except AppError:
                continue
            rows.append({"name": directory.name, "kind": kind, "version": version,
                         "digest": _digest(directory),
                         "updated_at": datetime.fromtimestamp(directory.stat().st_mtime, timezone.utc).isoformat()})
    return rows


def get_skill(name: str) -> dict[str, Any]:
    kind, directory = _skill_dir(name)
    version, manifest = _version_of(kind, directory)
    return {"name": name, "kind": kind, "version": version, "digest": _digest(directory),
            "manifest": manifest, "sections": _sections(kind, directory),
            "changelog": _read_optional(directory / "CHANGELOG.md")}


def _read_optional(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return None


def read_section(name: str, section_id: str) -> str:
    kind, directory = _skill_dir(name)
    if _TRAVERSAL.search(section_id) or section_id.startswith("/"):
        raise AppError(422, "SKILL_SECTION_INVALID", "技能章节路径不合法。")
    allowed = {row["section_id"] for row in _sections(kind, directory)}
    if section_id not in allowed:
        raise AppError(404, "SKILL_SECTION_NOT_FOUND", f"技能包里没有这个章节：{section_id}")
    path = directory / section_id
    data = path.read_bytes()
    if len(data) > MAX_SECTION_BYTES:
        raise AppError(413, "SKILL_SECTION_TOO_LARGE", "该章节超过单次读取上限。")
    return data.decode("utf-8", errors="replace")


def _proposal_dir(name: str) -> Path:
    directory = DATA_DIR / "proposals" / name
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def create_proposal(actor, name: str, *, title: str, rationale: str,
                    edits: list[dict[str, str]]) -> dict[str, Any]:
    kind, directory = _skill_dir(name)
    known = {row["section_id"] for row in _sections(kind, directory)}
    if not edits:
        raise AppError(422, "SKILL_PROPOSAL_EMPTY", "提案至少需要修改一个章节。")
    normalized = []
    for edit in edits:
        section_id = str(edit.get("section_id") or "")
        content = str(edit.get("content") or "")
        if section_id not in known:
            raise AppError(422, "SKILL_SECTION_INVALID", f"技能包里没有这个章节：{section_id}")
        if not content.strip():
            raise AppError(422, "SKILL_PROPOSAL_EMPTY", f"章节 {section_id} 的新内容为空。")
        if len(content.encode("utf-8")) > MAX_SECTION_BYTES:
            raise AppError(413, "SKILL_SECTION_TOO_LARGE", f"章节 {section_id} 超过单次修改上限。")
        normalized.append({"section_id": section_id, "content": content})
    proposal = {
        "proposal_id": hashlib.sha256(f"{name}:{_now()}:{title}".encode()).hexdigest()[:16],
        "skill": name, "kind": kind, "title": title.strip()[:120], "rationale": rationale.strip()[:2000],
        "edits": normalized, "status": "pending", "created_at": _now(),
        "created_by": getattr(actor, "id", None), "created_by_name": getattr(actor, "display_name", None),
        "approved_by": None, "approved_at": None, "new_version": None,
    }
    path = _proposal_dir(name) / f"{proposal['proposal_id']}.json"
    path.write_text(json.dumps(proposal, ensure_ascii=False, indent=2), encoding="utf-8")
    return proposal


def list_proposals(name: str) -> list[dict[str, Any]]:
    _skill_dir(name)
    rows = []
    for path in sorted(_proposal_dir(name).glob("*.json")):
        try:
            rows.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    rows.sort(key=lambda row: row.get("created_at") or "", reverse=True)
    return rows


def _bump(version: str) -> str:
    parts = [int(p) for p in re.findall(r"\d+", version)[:3]] or [0]
    while len(parts) < 3:
        parts.append(0)
    parts[1] += 1
    parts[2] = 0
    return ".".join(str(p) for p in parts)


def _snapshot_dir(name: str) -> Path:
    directory = DATA_DIR / "versions" / name
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _snapshot(name: str, version: str, directory: Path) -> Path:
    target = _snapshot_dir(name) / version
    if target.exists():
        raise AppError(409, "SKILL_VERSION_EXISTS", f"版本 {version} 已存在，不能覆盖。")
    shutil.copytree(directory, target,
                    ignore=shutil.ignore_patterns("__pycache__", ".git"))
    return target


def _write_text(path: Path, text: str) -> None:
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(text, encoding="utf-8")
    temp.replace(path)


def _apply_frontmatter_version(text: str, version: str) -> str:
    if not re.match(r"^---\r?\n", text):
        return text
    head, separator, body = text.partition("---\n")
    if not separator:
        return text
    block = re.sub(r"version:\s*\"?[^\r\n\"]+\"?", f'version: "{version}"', head, count=1)
    return block + separator + body


def approve_proposal(actor, name: str, proposal_id: str, *, require_admin: bool = True) -> dict[str, Any]:
    if require_admin and getattr(actor, "role", None) not in {"admin"}:
        raise AppError(403, "SKILL_APPROVAL_FORBIDDEN", "只有管理员可以审批技能升级。")
    kind, directory = _skill_dir(name)
    path = _proposal_dir(name) / f"{proposal_id}.json"
    if not path.is_file():
        raise AppError(404, "SKILL_PROPOSAL_NOT_FOUND", "没有找到这个提案。")
    proposal = json.loads(path.read_text(encoding="utf-8"))
    if proposal.get("status") != "pending":
        raise AppError(409, "SKILL_PROPOSAL_CLOSED", "这个提案已经处理过。")
    version, manifest = _version_of(kind, directory)
    new_version = _bump(version)
    # 升版前跑固定回归（确定性、不花钱）：覆盖/模式数下降就阻止，防止"越改越差"。
    try:
        from .golden_regression import run as golden_run
        regression = golden_run()
    except Exception as exc:  # 回归本身不可用时不阻塞（但要记录原因）
        regression = {"available": False, "error": str(exc), "regressions": []}
    if regression.get("regressions"):
        raise AppError(409, "SKILL_REGRESSION_REJECTED", "技能升版会让固定回归集变差，已阻止。",
                       {"regressions": regression["regressions"]})

    # 先快照当前版本，再写新内容，失败可回滚
    _snapshot(name, version, directory)
    for edit in proposal["edits"]:
        _write_text(directory / edit["section_id"], edit["content"])
    if kind == "platform":
        manifest["version"] = new_version
        manifest["updated_at"] = _now()[:10]
        _write_text(directory / "manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    else:
        skill_md = (directory / "SKILL.md").read_text(encoding="utf-8")
        _write_text(directory / "SKILL.md", _apply_frontmatter_version(skill_md, new_version))
    changelog = directory / "CHANGELOG.md"
    existing = _read_optional(changelog) or "# CHANGELOG\n"
    entry = (f"\n## {new_version}（{_now()[:10]}）\n\n- {proposal['title']}\n"
             f"- 原因：{proposal['rationale'] or '未填写'}\n"
             f"- 提案人：{proposal.get('created_by_name') or proposal.get('created_by') or '未知'}\n")
    _write_text(changelog, existing.rstrip() + "\n" + entry)

    proposal.update(status="approved", approved_by=getattr(actor, "id", None),
                    approved_at=_now(), new_version=new_version, regression=regression)
    _write_text(path, json.dumps(proposal, ensure_ascii=False, indent=2))
    return {"proposal": proposal, "version": new_version, "digest": _digest(directory)}


def versions(name: str) -> list[dict[str, Any]]:
    _skill_dir(name)
    rows = []
    base = DATA_DIR / "versions" / name
    if base.is_dir():
        for directory in sorted(base.iterdir()):
            if directory.is_dir():
                rows.append({"version": directory.name,
                             "created_at": datetime.fromtimestamp(directory.stat().st_mtime, timezone.utc).isoformat(),
                             "digest": _digest(directory)})
    return rows


def rollback(actor, name: str, version: str, *, require_admin: bool = True) -> dict[str, Any]:
    if require_admin and getattr(actor, "role", None) not in {"admin"}:
        raise AppError(403, "SKILL_ROLLBACK_FORBIDDEN", "只有管理员可以回滚技能版本。")
    kind, directory = _skill_dir(name)
    source = DATA_DIR / "versions" / name / version
    if not source.is_dir():
        raise AppError(404, "SKILL_VERSION_NOT_FOUND", f"没有找到版本快照：{version}")
    current_version, _ = _version_of(kind, directory)
    _snapshot(name, f"{current_version}-rollback-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}", directory)
    for path in sorted(source.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(source)
        target = directory / relative
        if not target.parent.is_dir():
            continue
        _write_text(target, path.read_text(encoding="utf-8") if relative.suffix in {".md", ".json", ".mjs", ".html"}
                    else path.read_text(encoding="utf-8", errors="replace"))
    return {"name": name, "version": version, "digest": _digest(directory)}
