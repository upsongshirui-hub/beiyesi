"""Authorized, read-only student view. Never persist into the course publication."""

import asyncio
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import logging
import os
from threading import BoundedSemaphore, Lock

from app.core import AppError
from .zhishi import ENGINE, SKILL_REVISION, SELECTION_PROMPT, source_key, build_index
from . import dsh

_cache = OrderedDict()
_guard = Lock()
_stripes = [Lock() for _ in range(16)]
_workers = ThreadPoolExecutor(max_workers=2, thread_name_prefix="student-knowledge")
_slots = BoundedSemaphore(4)


def _verify(key, base, doc, storage, candidates):
    try:
        with _guard:
            if _cache.get(key) is not base:
                return
        selected = asyncio.run(dsh.select_evidence(candidates, SELECTION_PROMPT))
        if not selected:
            return
        updated, report = build_index(doc, storage, previous=base, selected=selected)
        if not report["blocked"]:
            with _guard:
                if _cache.get(key) is base:
                    _cache[key] = updated
    except Exception as exc:
        logging.getLogger(__name__).warning("保留已核验的本地图谱 (%s)", type(exc).__name__)
    finally:
        _slots.release()


def for_course(db, course, storage, *, enrich=False):
    """Call only after the scene and version have been authorized. Personal overlays stay outside."""
    doc = course.lesson_json
    key = (str(storage), course.tenant_id, course.id, course.version, source_key(doc), ENGINE, SKILL_REVISION)
    with _stripes[hash(key) % len(_stripes)]:
        with _guard:
            entry = _cache.get(key)
            if entry is not None:
                _cache.move_to_end(key)
        if entry is None:
            entry, report = build_index(doc, storage)
            if report["blocked"]:
                raise AppError(409, "GRAPH_CHECK_FAILED", "课件出处或练习未通过核验，仍可继续阅读。")
            entry["_pending"] = report["uncertain"]
            with _guard:
                _cache[key] = entry
                while len(_cache) > 48:
                    _cache.popitem(last=False)
        # Paid verification is opt-in, only when opening the actual course. No model fan-out from review/list pages.
        if (
            enrich
            and entry.get("_pending")
            and dsh.enabled()
            and os.getenv("JINKE_STUDENT_KNOWLEDGE_DSH") == "1"
            and os.getenv("JINKE_STUDENT_OFFLINE") != "1"
            and _slots.acquire(blocking=False)
        ):
            candidates = entry.pop("_pending")
            _workers.submit(_verify, key, entry, deepcopy(doc), storage, candidates)
        return entry
