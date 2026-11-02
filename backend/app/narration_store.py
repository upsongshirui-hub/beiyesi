"""Narration store: one JSON record per section narration plus generated audio.

Records live beside the QMD store so a single-process deployment keeps working
across restarts, matching the existing material-store conventions.
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any

from .core import AppError


def _utc_iso() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class NarrationStore:
    """Persistent narration records, scoped to owner and source document."""

    def __init__(self, storage_dir: str | Path, *, collection=None, load_jobs=True):
        self.collection = collection
        self.storage_dir = Path(storage_dir)
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self.audio_dir = self.storage_dir / "audio"
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._items: dict[str, dict[str, Any]] = {}
        self._jobs: dict[str, dict[str, Any]] = {}
        for path in self.storage_dir.glob("nar_*.json") if collection is None else ():
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
                self._items[record["id"]] = record
            except (OSError, ValueError, KeyError):
                continue
        for path in self.storage_dir.glob("narjob_*.json") if load_jobs else ():
            try:
                job = json.loads(path.read_text(encoding="utf-8"))
                if job.get("status") in {"queued", "running"}:
                    # A restarted worker cannot resume an in-flight provider call;
                    # the teacher sees an explicit failure instead of a stuck job.
                    job.update(status="failed", error="服务已重启，请重新生成这一段讲解")
                    self._write(path, job)
                self._jobs[job["job_id"]] = job
            except (OSError, ValueError, KeyError):
                continue

    def _write(self, path: Path, data: dict[str, Any]) -> None:
        temporary = path.with_suffix(f".{os.getpid()}.tmp")
        temporary.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        for attempt in range(6):
            try:
                os.replace(temporary, path)
                return
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(.02 * 2 ** attempt)

    @staticmethod
    def _authorized(record: dict[str, Any], actor: Any) -> bool:
        return bool(actor and record.get("tenant_id") == actor.tenant_id and record.get("owner_id") == actor.id)

    def key(self, source_document_id: str, section_block_id: str) -> str:
        return f"{source_document_id}:{section_block_id}"

    def get(self, narration_id: str, actor: Any) -> dict[str, Any]:
        with self._lock:
            record = self.collection.get('narration', narration_id) if self.collection else self._items.get(narration_id)
        if record is None or not self._authorized(record, actor):
            raise AppError(404, "NARRATION_NOT_FOUND", "讲解不存在")
        return record

    def find(self, actor: Any, source_document_id: str, section_block_id: str) -> dict[str, Any] | None:
        with self._lock:
            for record in self._all_items():
                if self._authorized(record, actor) and record.get("source_document_id") == source_document_id \
                        and record.get("section_block_id") == section_block_id:
                    return record
        return None

    def list_for(self, actor: Any, source_document_id: str) -> list[dict[str, Any]]:
        with self._lock:
            return [record for record in self._all_items()
                    if self._authorized(record, actor) and record.get("source_document_id") == source_document_id]

    def save(self, record: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            record["updated_at"] = _utc_iso()
            if self.collection:
                return self.collection.save('narration', record['id'], record)
            self._items[record["id"]] = record
            self._write(self.storage_dir / f"{record['id']}.json", record)
        return record

    def _all_items(self):
        return self.collection.list('narration') if self.collection else self._items.values()

    def delete(self, record):
        with self._lock:
            if self.collection:
                self.collection.delete('narration', record['id'], record)
            else:
                self._items.pop(record['id'], None)
                (self.storage_dir / f"{record['id']}.json").unlink(missing_ok=True)

    # ---- jobs -----------------------------------------------------------------
    def put_job(self, job: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self._jobs[job["job_id"]] = job
            self._write(self.storage_dir / f"narjob_{job['job_id']}.json", job)
        return job

    def job(self, job_id: str, actor: Any) -> dict[str, Any]:
        with self._lock:
            job = self._jobs.get(job_id)
        if job is None or not self._authorized(job, actor):
            raise AppError(404, "NARRATION_JOB_NOT_FOUND", "讲解任务不存在")
        return job

    def active_jobs(self, actor: Any, source_document_id: str) -> list[dict[str, Any]]:
        with self._lock:
            return [job for job in self._jobs.values()
                    if self._authorized(job, actor) and job.get("source_document_id") == source_document_id
                    and job.get("status") in {"queued", "running"}]

    # ---- audio ----------------------------------------------------------------
    def audio_path(self, digest: str) -> Path:
        if len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest):
            raise AppError(404, "AUDIO_NOT_FOUND", "讲解音频不存在")
        path = self.audio_dir / f"{digest}.mp3"
        if not path.is_file():
            raise AppError(404, "AUDIO_NOT_FOUND", "讲解音频不存在")
        return path
