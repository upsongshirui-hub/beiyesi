"""Read-only, evidence-backed progress for the isolated Word authoring flow.

The percentage measures declared checkpoints, not elapsed time or model calls.
It is deliberately separate from the final authoring acceptance decision.
"""
from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import stat as stat_mod
from typing import Any
from zipfile import BadZipFile, ZipFile


GROUPS = (("source", "教材内容", 5), ("lesson", "Word 教案", 25),
          ("site", "配套网页", 25), ("labs", "实验工程", 20), ("review", "独立质量审核", 25))
UNITS = {
    "source_extract": ("source", "读取原教材"),
    "lesson_created": ("lesson", "制作 Word 教案"),
    "lesson_render": ("lesson", "渲染 Word 页面"),
    "lesson_visual": ("lesson", "逐页观察 Word 排版"),
    "site_created": ("site", "制作配套网页"),
    "site_runtime": ("site", "验证网页运行"),
    "lab_created": ("labs", "制作实验工程"),
    "lab_runtime": ("labs", "运行实验"),
    "review_check": ("review", "独立审核检查"),
}
CHECKS = {"source_coverage": "教材内容覆盖", "formulas": "公式保真与一致性",
          "word_render": "Word 排版与可编辑性", "web_runtime": "网页交互与运行",
          "labs_runtime": "Python 实验运行"}
_TOOL_FOR_CHECK = {"source_coverage": "read_docx", "formulas": "read_docx",
                   "word_render": "render_docx", "web_runtime": "check_site", "labs_runtime": "run_python"}
_DEFAULT_UNITS = {"source": ["source_extract"], "lesson": ["lesson_created", "lesson_render", "lesson_visual"],
                  "site": ["site_created", "site_runtime"], "labs": ["lab_created", "lab_runtime"]}
_MAX_JSON = 8 * 1024 * 1024


def _relative(value: Any) -> str | None:
    if not isinstance(value, str) or not value or "\x00" in value or ":" in value:
        return None
    value = value.replace("\\", "/")
    path = PurePosixPath(value)
    if path.is_absolute() or PureWindowsPath(value).is_absolute() or ".." in path.parts:
        return None
    return path.as_posix()


def _safe(root: Path, value: Any) -> Path | None:
    relative = _relative(value)
    if relative is None:
        return None
    target = root / relative
    try:
        target.resolve().relative_to(root)
        cursor = root
        for part in PurePosixPath(relative).parts:
            cursor /= part
            if cursor.is_symlink() or (hasattr(cursor, "is_junction") and cursor.is_junction()):
                return None
        return target
    except (OSError, ValueError):
        return None


def _is_link_stat(st: os.stat_result) -> bool:
    if stat_mod.S_ISLNK(st.st_mode):
        return True
    reparse = getattr(st, "st_reparse_tag", 0)
    return bool(reparse)


def _safe_child_stat(safe_dir: Path, name: str) -> tuple[Path, os.stat_result] | None:
    if not name or "/" in name or "\\" in name or name in {".", ".."} or ":" in name or "\x00" in name:
        return None
    target = safe_dir / name
    try:
        st = os.lstat(target)
    except OSError:
        return None
    if _is_link_stat(st) or not stat_mod.S_ISREG(st.st_mode):
        return None
    return target, st
def _json(path: Path | None) -> dict[str, Any]:
    try:
        if path is None or path.stat().st_size > _MAX_JSON:
            return {}
        value = json.loads(path.read_text(encoding="utf-8-sig"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


@lru_cache(maxsize=4096)
def _cached_digest(path: str, size: int, modified: int, changed: int) -> str:
    del size, modified, changed  # Cache keys invalidate when current file bytes change.
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


@lru_cache(maxsize=1024)
def _cached_ledger(path: str, size: int, modified: int, changed: int) -> tuple[tuple[str, str], ...]:
    del size, modified, changed
    entries: list[tuple[str, str]] = []
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except OSError:
        return ()
    for line in text.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue  # A live writer can leave an incomplete final line.
        if not isinstance(row, dict) or row.get("ok") is not True:
            continue
        tool = row.get("tool")
        reference = _relative(row.get("evidence_path"))
        if isinstance(tool, str) and reference and len(PurePosixPath(reference).parts) == 3:
            entries.append((tool, reference))
    return tuple(entries)


@lru_cache(maxsize=4096)
def _cached_evidence_record(path: str, size: int, modified: int, changed: int) -> dict[str, Any]:
    """Parse an immutable evidence JSON once per (path, stat) and keep only progress fields."""
    del size, modified, changed
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, TypeError):
        return {}
    if not isinstance(raw, dict):
        return {}
    tool = raw.get("tool")
    at = raw.get("at")
    if not isinstance(tool, str) or not isinstance(at, str):
        return {}
    slim: dict[str, Any] = {"tool": tool, "at": at}
    if tool == "read_docx":
        slim.update(exit_code=raw.get("exit_code"), timed_out=raw.get("timed_out"),
                    source=raw.get("source"), source_sha256=raw.get("source_sha256"),
                    extraction={} if isinstance(raw.get("extraction"), dict) else None)
    elif tool == "render_docx":
        pr = raw.get("page_render")
        pages = [{"image": page.get("image")} for page in pr.get("pages", []) if isinstance(page, dict)] if isinstance(pr, dict) and isinstance(pr.get("pages"), list) else None
        slim.update(exported=raw.get("exported"), source=raw.get("source"), source_sha256=raw.get("source_sha256"),
                    page_render={"rendered": pr.get("rendered"), "pages": pages} if isinstance(pr, dict) else None)
    elif tool == "inspect_image":
        obs = raw.get("observation")
        slim.update(path=raw.get("path"), transport=raw.get("transport"), model=raw.get("model"),
                    image_sha256=raw.get("image_sha256"),
                    observation="ok" if isinstance(obs, str) and obs.strip() else "")
    elif tool == "check_site":
        hashes = raw.get("site_hashes")
        slim.update(passed=raw.get("passed"), browser=raw.get("browser"),
                    site_hashes=hashes if isinstance(hashes, dict) else None)
    elif tool == "run_python":
        slim.update(script=raw.get("script"), script_sha256=raw.get("script_sha256"),
                    exit_code=raw.get("exit_code"), timed_out=raw.get("timed_out"))
    elif tool == "write_text":
        slim.update(path=raw.get("path"), sha256=raw.get("sha256"))
    elif tool == "record_outputs":
        files = raw.get("files")
        slim["files"] = [{"path": row.get("path"), "sha256": row.get("sha256")}
                         for row in files if isinstance(row, dict)] if isinstance(files, list) else None
    return slim


@lru_cache(maxsize=512)
def _cached_valid_docx(path: str, size: int, modified: int, changed: int) -> bool:
    del size, modified, changed
    try:
        with ZipFile(path) as document:
            return "word/document.xml" in document.namelist()
    except (OSError, ValueError, TypeError, BadZipFile):
        return False


def _valid_docx(path: Path | None) -> bool:
    try:
        if path is None or not path.is_file():
            return False
        st = path.stat()
        if not st.st_size:
            return False
        return _cached_valid_docx(str(path), st.st_size, st.st_mtime_ns, st.st_ctime_ns)
    except OSError:
        return False


def _digest(path: Path | None) -> str | None:
    try:
        if path is None or not path.is_file():
            return None
        stat = path.stat()
        if not stat.st_size:
            return None
        return _cached_digest(str(path), stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
    except OSError:
        return None


class _Evidence:
    def __init__(self, root: Path):
        self.root = root
        self.records: list[dict[str, Any]] = []
        self.by_path: dict[str, dict[str, Any]] = {}
        self._observed_by_path: dict[str, set[str]] = {}
        self._created_by_path: dict[str, set[str]] = {}
        self._safe_cache: dict[str, Path | None] = {}
        self._digest_cache: dict[str, str | None] = {}
        self._site_hashes_loaded = False
        self._site_hashes: dict[str, str | None] | None = None
        evidence = _safe(root, "evidence")
        if evidence is None or not evidence.is_dir():
            return
        for ledger in evidence.glob("*/tools.jsonl"):
            run_dir = _safe(root, ledger.parent.relative_to(root).as_posix())
            if run_dir is None:
                continue
            safe_ledger_pair = _safe_child_stat(run_dir, ledger.name)
            if safe_ledger_pair is None:
                continue
            safe_ledger, lstat = safe_ledger_pair
            try:
                if lstat.st_size > _MAX_JSON:
                    continue
                run_name = run_dir.name
                entries = _cached_ledger(str(safe_ledger), lstat.st_size, lstat.st_mtime_ns, lstat.st_ctime_ns)
                for tool, reference in entries:
                    parts = PurePosixPath(reference).parts
                    if parts[0] != "evidence" or parts[1] != run_name or not parts[2].endswith(".json"):
                        continue
                    pair = _safe_child_stat(run_dir, parts[2])
                    if pair is None:
                        continue
                    target, estat = pair
                    if estat.st_size > _MAX_JSON:
                        continue
                    cached = _cached_evidence_record(str(target), estat.st_size, estat.st_mtime_ns, estat.st_ctime_ns)
                    if cached.get("tool") != tool or not isinstance(cached.get("at"), str):
                        continue
                    record = {**cached, "_evidence_path": reference, "_run": run_name}
                    self.records.append(record)
                    self.by_path[reference] = record
                    if tool == "inspect_image":
                        img_path = _relative(record.get("path"))
                        if (img_path and record.get("transport") == "existing-bailian-cli"
                                and record.get("model") and record.get("observation")
                                and isinstance(record.get("image_sha256"), str)):
                            self._observed_by_path.setdefault(img_path, set()).add(record["image_sha256"])
                    elif tool == "write_text":
                        wpath = _relative(record.get("path"))
                        if wpath and isinstance(record.get("sha256"), str):
                            self._created_by_path.setdefault(wpath, set()).add(record["sha256"])
                    elif tool == "record_outputs" and isinstance(record.get("files"), list):
                        for row in record["files"]:
                            rpath = _relative(row.get("path"))
                            if rpath and isinstance(row.get("sha256"), str):
                                self._created_by_path.setdefault(rpath, set()).add(row["sha256"])
            except OSError:
                continue

    def safe(self, relative: Any) -> Path | None:
        key = _relative(relative)
        if key is None:
            return None
        if key not in self._safe_cache:
            self._safe_cache[key] = _safe(self.root, key)
        return self._safe_cache[key]

    def digest_of(self, relative: Any) -> str | None:
        key = _relative(relative)
        if key is None:
            return None
        if key not in self._digest_cache:
            self._digest_cache[key] = _digest(self.safe(key))
        return self._digest_cache[key]

    def matching(self, relative: str, checksum: Any) -> bool:
        return isinstance(checksum, str) and bool(checksum) and self.digest_of(relative) == checksum

    def source(self, record: dict[str, Any]) -> bool:
        return (record.get("tool") == "read_docx" and record.get("exit_code") == 0
                and not record.get("timed_out") and _relative(record.get("source")) == "input/source.docx"
                and isinstance(record.get("extraction"), dict)
                and self.matching("input/source.docx", record.get("source_sha256")))

    def render(self, record: dict[str, Any], paths: set[str]) -> bool:
        page_render = record.get("page_render")
        return (record.get("tool") == "render_docx" and record.get("exported") is True
                and isinstance(page_render, dict) and page_render.get("rendered") is True
                and isinstance(page_render.get("pages"), list) and bool(page_render["pages"])
                and _relative(record.get("source")) in paths
                and self.matching(record["source"], record.get("source_sha256"))
                and all(isinstance(page, dict) and isinstance(page.get("image"), str)
                        and page["image"].replace("\\", "/").startswith("output/analysis/word_render/")
                        and self.digest_of(page["image"]) for page in page_render["pages"]))

    def visual_fraction(self, record: dict[str, Any]) -> float:
        pages = record.get("page_render", {}).get("pages", [])
        required: dict[str, str | None] = {}
        for page in pages:
            path = _relative(page.get("image")) if isinstance(page, dict) else None
            if not path or not path.startswith("output/analysis/word_render/"):
                return 0.0
            required[path] = self.digest_of(path)
        if not required:
            return 0.0
        observed = sum(1 for path, digest in required.items()
                       if digest and digest in self._observed_by_path.get(path, ()))
        return observed / len(required)

    def _current_site_hashes(self) -> dict[str, str | None] | None:
        if not self._site_hashes_loaded:
            self._site_hashes_loaded = True
            site = _safe(self.root, "output/site")
            actual = _files(self.root, site)
            self._site_hashes = {path.relative_to(site).as_posix(): _digest(path) for path in actual} if actual and site else None
        return self._site_hashes

    def site(self, record: dict[str, Any]) -> bool:
        if record.get("tool") != "check_site" or record.get("passed") is not True or not record.get("browser"):
            return False
        hashes = record.get("site_hashes")
        if not isinstance(hashes, dict) or not hashes:
            return False
        current = self._current_site_hashes()
        return current is not None and current == hashes

    def lab(self, record: dict[str, Any], paths: set[str]) -> bool:
        script = _relative(record.get("script"))
        return (record.get("tool") == "run_python" and script in paths and record.get("exit_code") == 0
                and record.get("timed_out") is False and self.matching(script, record.get("script_sha256")))

    def created(self, path: str) -> bool:
        hashes = self._created_by_path.get(path)
        if not hashes:
            return False
        current = _digest(_safe(self.root, path))
        return bool(current and current in hashes)


def _files(root: Path, directory: Path | None) -> list[Path]:
    if directory is None:
        return []
    try:
        if directory.is_file():
            return [directory] if _safe(root, directory.relative_to(root).as_posix()) else []
        if _safe(root, directory.relative_to(root).as_posix()) is None:
            return []
        result = []
        for parent, directories, names in os.walk(directory, followlinks=False):
            parent_path = Path(parent)
            kept = []
            for name in directories:
                if name.startswith(".") or name == "__pycache__":
                    continue
                try:
                    st = os.lstat(parent_path / name)
                except OSError:
                    continue
                if not _is_link_stat(st) and stat_mod.S_ISDIR(st.st_mode):
                    kept.append(name)
            directories[:] = kept
            for name in names:
                if name.startswith("."):
                    continue
                pair = _safe_child_stat(parent_path, name)
                if pair is not None:
                    result.append(pair[0])
        return result
    except OSError:
        return []


def _artifact_paths(root: Path, job: dict[str, Any], kind: str, suffixes: set[str], default: str | None = None) -> set[str]:
    rows = job.get("artifacts") or job.get("declared_artifacts") or []
    paths: set[str] = set()
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or row.get("kind") != kind:
            continue
        relative = _relative(row.get("path"))
        if relative:
            relative = relative if relative.startswith("output/") else "output/" + relative
            paths.update(path.relative_to(root).as_posix() for path in _files(root, _safe(root, relative))
                         if path.suffix.lower() in suffixes)
    if not paths and default:
        paths.update(path.relative_to(root).as_posix() for path in _files(root, _safe(root, default))
                     if path.suffix.lower() in suffixes and "analysis" not in path.relative_to(root).parts)
    return paths


def _task_paths(root: Path, task: dict[str, Any], fallback: set[str], suffixes: set[str]) -> set[str]:
    relative = task.get("path")
    if not relative:
        return fallback
    return {path.relative_to(root).as_posix() for path in _files(root, _safe(root, relative)) if path.suffix.lower() in suffixes}


def _plan(root: Path) -> list[dict[str, Any]]:
    value = _json(_safe(root, "work-plan.json"))
    tasks, seen = [], set()
    candidates = value.get("tasks", []) if value.get("version") == 1 else []
    for row in candidates[:300] if isinstance(candidates, list) else []:
        if not isinstance(row, dict):
            continue
        unit, group, task_id = row.get("unit"), row.get("group"), row.get("id")
        if not isinstance(unit, str) or unit not in UNITS or UNITS[unit][0] != group or not isinstance(task_id, str):
            continue
        if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,100}", task_id) or task_id in seen:
            continue
        path = _relative(row.get("path")) if row.get("path") is not None else None
        if row.get("path") is not None and (not path or not path.startswith("output/")):
            if not (unit == "source_extract" and path == "input/source.docx"):
                continue
        if path and ((group == "labs" and not (path == "output/labs" or path.startswith("output/labs/")))
                     or (group == "site" and not (path == "output/site" or path.startswith("output/site/")))
                     or (group == "lesson" and "analysis" in PurePosixPath(path).parts)):
            continue
        if unit == "review_check" and (not isinstance(row.get("check_id"), str) or row["check_id"] not in CHECKS):
            continue
        # The source and review denominators are server-owned, not model-sized.
        if unit in {"source_extract", "review_check"}:
            continue
        task = {"id": task_id, "group": group, "unit": unit}
        if path:
            task["path"] = path
        tasks.append(task)
        seen.add(task_id)
    for group, units in _DEFAULT_UNITS.items():
        for unit in units:
            if not any(task["unit"] == unit for task in tasks):
                tasks.append({"id": "default:" + unit, "group": group, "unit": unit})
    tasks.extend({"id": "review:" + key, "group": "review", "unit": "review_check", "check_id": key} for key in CHECKS)
    return tasks


def _references(check: dict[str, Any]) -> list[str]:
    value = check.get("evidence_path") or check.get("evidence_paths")
    evidence = check.get("evidence")
    if not value and isinstance(evidence, dict):
        value = evidence.get("path") or evidence.get("paths")
    if not value and isinstance(evidence, str):
        value = evidence
    value = [value] if isinstance(value, str) else value
    return [relative for item in value for relative in [_relative(item)] if relative] if isinstance(value, list) else []


def _review_checks(evidence: _Evidence, job: dict[str, Any], lessons: set[str], labs: set[str]) -> dict[str, bool]:
    review = job.get("review")
    result = dict.fromkeys(CHECKS, False)
    if not isinstance(review, dict) or not isinstance(review.get("passed"), bool):
        return result  # Only backend-assessed review dictionaries carry this flag.
    checks = review.get("checks")
    for check in checks if isinstance(checks, list) else []:
        if not isinstance(check, dict) or not isinstance(check.get("id"), str) or check["id"] not in CHECKS:
            continue
        check_id = check["id"]
        references = _references(check)
        records = [evidence.by_path.get(reference, {}) for reference in references]
        if check.get("status") != "passed" or check.get("required") is not True or not records:
            continue
        if any(record.get("tool") != _TOOL_FOR_CHECK[check_id] for record in records):
            continue
        if check_id in {"source_coverage", "formulas"}:
            verified = all(evidence.source(record) for record in records)
        elif check_id == "word_render":
            verified = all(evidence.render(record, lessons) and evidence.visual_fraction(record) == 1 for record in records)
        elif check_id == "web_runtime":
            verified = all(evidence.site(record) for record in records)
        else:
            verified = bool(labs) and all(evidence.lab(record, labs) for record in records)
            completed = {record.get("script") for record in evidence.records if evidence.lab(record, labs)}
            verified = verified and labs.issubset(completed)
        result[check_id] = bool(verified)
    return result


def _runtime_activity(root: Path, job: dict[str, Any]) -> dict[str, Any]:
    record = _json(_safe(root, "runtime-status.json"))
    if record.get("version") != 1 or record.get("stage") != job.get("stage"):
        return {}
    result: dict[str, Any] = {"stage": record["stage"]}
    for key in ("session_id", "action", "label"):
        value = record.get(key)
        if isinstance(value, str) and len(value) <= 180 and not re.search(r"sk-|Bearer\s|password|api[_ -]?key|token[=:]", value, re.I):
            result[key] = value
    for key in ("started_at", "last_activity_at"):
        try:
            parsed = datetime.fromisoformat(str(record.get(key, "")).replace("Z", "+00:00"))
            if parsed.tzinfo is not None:
                result[key] = parsed.astimezone(timezone.utc).isoformat()
        except (ValueError, TypeError):
            pass
    if "started_at" in result:
        result["stage_started_at"] = result["started_at"]
    for key in ("model_response_count", "tool_call_count", "tool_completed_count"):
        value = record.get(key)
        if type(value) is int and 0 <= value <= 10_000_000:
            result[key] = value
    if type(record.get("network_verified")) is bool:
        result["network_verified"] = record["network_verified"]
    terminal = record.get("terminal")
    if isinstance(terminal, str) and terminal in {"completed", "failed", "cancelled", "timeout", "error", "aborted", "max-tokens"}:
        result["terminal"] = terminal
    return result


def progress_snapshot(workspace: Path, job: dict[str, Any]) -> dict[str, Any]:
    """Return checkpoint progress without writing files or deciding acceptance."""
    root = workspace.resolve()
    evidence = _Evidence(root)
    lessons = _artifact_paths(root, job, "lesson", {".docx"}, "output")
    # Before submission there should be one unambiguous produced lesson.
    if not (job.get("artifacts") or job.get("declared_artifacts")) and len(lessons) > 1:
        lessons = set()
    sites = _artifact_paths(root, job, "site", {".html", ".htm"}, "output/site")
    labs = _artifact_paths(root, job, "labs", {".py", ".ipynb"}, "output/labs")
    scripts = {path for path in labs if path.lower().endswith(".py")}
    review = _review_checks(evidence, job, lessons, scripts)
    accepted = (job.get("status") == "succeeded" and isinstance(job.get("review"), dict)
                and job["review"].get("passed") is True and all(review.values()))

    def fraction(task: dict[str, Any]) -> float:
        unit = task["unit"]
        if unit == "source_extract":
            return float(any(evidence.source(record) for record in evidence.records))
        if unit == "review_check":
            return float(review[task["check_id"]])
        if unit.startswith("lesson_"):
            paths = _task_paths(root, task, lessons, {".docx"})
            renders = [record for record in evidence.records if evidence.render(record, paths)]
            if unit == "lesson_render":
                return len({record["source"] for record in renders}) / len(paths) if paths else 0.0
            if unit == "lesson_visual":
                best = {path: max((evidence.visual_fraction(record) for record in renders if record["source"] == path), default=0.0) for path in paths}
                return sum(best.values()) / len(paths) if paths else 0.0
            completed = set()
            for path in paths:
                valid = _valid_docx(evidence.safe(path))
                if valid and (evidence.created(path) or any(record["source"] == path for record in renders)):
                    if evidence.digest_of(path) != evidence.digest_of("input/source.docx"):
                        completed.add(path)
            return len(completed) / len(paths) if paths else 0.0
        if unit.startswith("site_"):
            paths = _task_paths(root, task, sites, {".html", ".htm"})
            checked = any(evidence.site(record) for record in evidence.records)
            if unit == "site_runtime":
                return float(checked and bool(paths))
            completed = 0
            for path in paths:
                try:
                    valid = bool(re.search(r"<(?:html|body|!doctype)\b", _safe(root, path).read_text(encoding="utf-8-sig"), re.I))
                except (OSError, ValueError, AttributeError):
                    valid = False
                completed += bool(valid and (evidence.created(path) or checked))
            return completed / len(paths) if paths else 0.0
        paths = _task_paths(root, task, labs, {".py", ".ipynb"})
        if unit == "lab_runtime":
            paths = {path for path in paths if path.endswith(".py")}
            completed = {record["script"] for record in evidence.records if evidence.lab(record, paths)}
        else:
            completed = {path for path in paths if evidence.created(path) or any(evidence.lab(record, {path}) for record in evidence.records)}
        return len(completed) / len(paths) if paths else 0.0

    tasks = _plan(root)
    groups, overall = [], 0.0
    for group_id, label, weight in GROUPS:
        items = []
        for task in tasks:
            if task["group"] != group_id:
                continue
            value = max(0.0, min(1.0, fraction(task)))
            items.append({**task, "label": CHECKS[task["check_id"]] if task.get("check_id") else UNITS[task["unit"]][1],
                          "completed": value == 1.0, "fraction": round(value, 6)})
        completed = sum(item["fraction"] for item in items)
        proportion = completed / len(items) if items else 0.0
        if group_id == "review":
            proportion = proportion * 0.9 + float(accepted) * 0.1
            items.append({"id": "review:final_acceptance", "group": "review", "unit": "final_acceptance",
                          "label": "最终验收", "completed": bool(accepted), "fraction": float(accepted)})
            completed += float(accepted)
        overall += weight * proportion
        groups.append({"id": group_id, "label": label, "weight": weight,
                       "completed_items": round(completed, 3), "total_items": len(items),
                       "percent": round(proportion * 100, 1), "items": items})
    return {"progress": 100.0 if accepted else min(97.5, round(overall, 1)), "progress_basis": "checkpoints",
            "work_progress": {"groups": groups, "completed_items": round(sum(group["completed_items"] for group in groups), 3),
                              "total_items": sum(group["total_items"] for group in groups)},
            "runtime_activity": _runtime_activity(root, job)}
