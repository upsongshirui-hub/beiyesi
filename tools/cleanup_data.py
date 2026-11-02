# -*- coding: utf-8 -*-
"""运行数据清理（问题清单 P0-14 / P1-20）。

默认 **dry-run**，只统计不删除；确认后加 --apply 才真正执行。

清理对象（全部按“最后修改时间”判断，且只动运行产物，不动教材/媒体成品）：
  · backend/data/narration/        卡在 generating 的孤儿记录回写为 failed
  · backend/data/narration/audio   没有被任何讲解记录引用的音频
  · backend/data/video-jobs/       终态且超期的任务目录（分镜/帧/成片）
  · backend/data/dsh-jobs/         超期的 DSH 会话与证据目录
  · backend/data/media-tasks/      超期的媒体任务 journal
  · backend/data/ocr-queue/        超期的结果文件（保留未完成队列）
  · backend/data/materials/        超期的 pipeline_cache_* 检查点缓存
  · backend/data/speech-tmp/       全部临时音频（MCP 工具本就应在 finally 清理）
  · SQLite                         过期会话、超期幂等记录（--db 开关，默认关）

用法:
    python tools/cleanup_data.py                     # dry-run，看能清多少
    python tools/cleanup_data.py --apply             # 真删（不含数据库）
    python tools/cleanup_data.py --apply --db        # 同时清过期会话/幂等记录
    python tools/cleanup_data.py --video-days 3 --dsh-days 7
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "backend" / "data"


def _now() -> float:
    return time.time()


def _age_days(path: Path) -> float:
    try:
        return (_now() - path.stat().st_mtime) / 86400
    except OSError:
        return 0.0


def _size(path: Path) -> int:
    if path.is_file():
        try:
            return path.stat().st_size
        except OSError:
            return 0
    total = 0
    for child in path.rglob("*"):
        if child.is_file():
            try:
                total += child.stat().st_size
            except OSError:
                pass
    return total


class Report:
    def __init__(self, apply: bool):
        self.apply = apply
        self.rows: list[tuple[str, int, str]] = []

    def record(self, label: str, freed: int, detail: str = "") -> None:
        self.rows.append((label, freed, detail))

    def show(self) -> None:
        width = max([len(r[0]) for r in self.rows] + [14])
        print("=" * (width + 42))
        print(f"{'清理项'.ljust(width)}  {'释放空间':>10}  说明")
        print("-" * (width + 42))
        total = 0
        for label, freed, detail in self.rows:
            total += freed
            print(f"{label.ljust(width)}  {freed/1048576:>8.1f}MB  {detail}")
        print("-" * (width + 42))
        print(f"{'合计'.ljust(width)}  {total/1048576:>8.1f}MB")
        print("=" * (width + 42))
        print("模式：" + ("已执行（--apply）" if self.apply else "演练（dry-run，加 --apply 才会真的删除）"))


def _remove(path: Path, report: Report, label: str) -> None:
    size = _size(path)
    if report.apply:
        try:
            if path.is_dir():
                shutil.rmtree(path, ignore_errors=True)
            else:
                path.unlink(missing_ok=True)
        except OSError:
            return
    report.record(label, size, str(path.relative_to(ROOT)))


# ---------------------------------------------------------------------------
# 讲解：孤儿记录回写 + 无引用音频
# ---------------------------------------------------------------------------
def clean_narration(report: Report, stale_hours: float) -> None:
    directory = DATA / "narration"
    if not directory.is_dir():
        return
    records: list[dict] = []
    referenced: set[str] = set()
    now = datetime.now(timezone.utc)
    rewritten = 0
    for path in directory.glob("nar_*.json"):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        records.append(record)
        for scene in record.get("scenes") or []:
            for sentence in scene.get("sentences") or []:
                digest = sentence.get("audio_hash")
                if digest:
                    referenced.add(digest)
        if record.get("status") == "generating":
            stamp = record.get("updated_at") or record.get("created_at")
            try:
                then = datetime.fromisoformat(str(stamp))
                if then.tzinfo is None:
                    then = then.replace(tzinfo=timezone.utc)
            except ValueError:
                then = now - timedelta(days=365)
            if (now - then).total_seconds() > stale_hours * 3600:
                if report.apply:
                    record["status"] = "failed"
                    record["error"] = "上次生成未正常结束（清理工具回写），可重新生成。"
                    record["updated_at"] = now.isoformat(timespec="seconds")
                    path.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
                rewritten += 1
    if rewritten:
        report.record(f"讲解孤儿记录({rewritten}条)", 0, "generating 超过阈值 → 回写 failed")

    audio_dir = directory / "audio"
    if audio_dir.is_dir():
        freed = 0
        count = 0
        for audio in audio_dir.glob("*.mp3"):
            if audio.stem in referenced or _age_days(audio) < 1:
                continue
            freed += _size(audio)
            count += 1
            if report.apply:
                try:
                    audio.unlink()
                except OSError:
                    pass
        if count:
            report.record(f"无人引用的讲解音频({count}个)", freed, "没有记录引用的 mp3")


# ---------------------------------------------------------------------------
# 视频任务中间产物（帧/分段/浏览器临时目录）
# ---------------------------------------------------------------------------
def clean_video_intermediates(report: Report, days: float) -> None:
    """终态视频任务：保留 job/manifest/字幕/成片，删掉可重放的中间帧与分段。

    分段只在“任务失败后续跑”时有用；成功任务的成片已落 media 层，中间产物纯占空间
    （本机 9 个任务约占 100MB）。因此只对**终态且超期**的任务清理，未完成任务不动。
    """
    directory = DATA / "video-jobs"
    if not directory.is_dir():
        return
    terminal = {"succeeded", "failed", "cancelled"}
    keep = {"job.json", "manifest.json", "render-progress.json", "render-result.json",
            "subtitles.srt", "teaching-video.mp4"}
    for folder in directory.iterdir():
        if not folder.is_dir() or _age_days(folder) < days:
            continue
        job_file = folder / "job.json"
        try:
            status = json.loads(job_file.read_text(encoding="utf-8")).get("status") if job_file.is_file() else None
        except (OSError, ValueError):
            continue
        if status not in terminal:
            continue
        for child in folder.iterdir():
            if child.name in keep:
                continue
            if child.is_dir() or child.suffix in {".mp4", ".png", ".txt"}:
                _remove(child, report, "视频中间产物")


# ---------------------------------------------------------------------------
# 目录级清理
# ---------------------------------------------------------------------------
def clean_video_jobs(report: Report, days: float) -> None:
    directory = DATA / "video-jobs"
    if not directory.is_dir():
        return
    terminal = {"succeeded", "failed", "cancelled"}
    for folder in directory.iterdir():
        if not folder.is_dir() or _age_days(folder) < days:
            continue
        job_file = folder / "job.json"
        try:
            status = json.loads(job_file.read_text(encoding="utf-8")).get("status") if job_file.is_file() else None
        except (OSError, ValueError):
            status = None
        if status in terminal:
            _remove(folder, report, "视频任务目录")


def clean_dsh_jobs(report: Report, days: float) -> None:
    directory = DATA / "dsh-jobs"
    if not directory.is_dir():
        return
    for folder in directory.iterdir():
        if folder.is_dir() and _age_days(folder) >= days:
            _remove(folder, report, "DSH 会话目录")


def clean_media_tasks(report: Report, days: float) -> None:
    directory = DATA / "media-tasks"
    if directory.is_dir():
        for path in directory.glob("*.json"):
            if _age_days(path) >= days:
                _remove(path, report, "媒体任务 journal")


def clean_ocr_queue(report: Report, days: float) -> None:
    directory = DATA / "ocr-queue"
    if not directory.is_dir():
        return
    pending = {path.name.split(".")[0] for path in directory.glob("*.request.json")}
    for path in directory.iterdir():
        if not path.is_file() or _age_days(path) < days:
            continue
        stem = path.name.split(".")[0]
        if stem in pending and path.name.endswith(".request.json"):
            continue
        _remove(path, report, "OCR 队列结果")


def clean_materials_cache(report: Report, days: float) -> None:
    directory = DATA / "materials"
    if directory.is_dir():
        for path in directory.glob("pipeline_cache_*.json"):
            if _age_days(path) >= days:
                _remove(path, report, "pipeline 缓存")


def clean_speech_tmp(report: Report) -> None:
    directory = DATA / "speech-tmp"
    if directory.is_dir():
        for path in directory.rglob("*"):
            if path.is_file():
                _remove(path, report, "临时音频")


# ---------------------------------------------------------------------------
# 数据库：过期会话与幂等记录（P1-20）
# ---------------------------------------------------------------------------
def clean_database(report: Report) -> None:
    database = DATA / "jinke.db"
    if not database.is_file():
        return
    now = datetime.now(timezone.utc).isoformat()
    try:
        connection = sqlite3.connect(database)
        cursor = connection.cursor()
        sessions = cursor.execute(
            "select count(*) from auth_session where expires_at < ? or revoked_at is not null", (now,)).fetchone()[0]
        idempotency = cursor.execute(
            "select count(*) from idempotency_record where created_at < ?",
            ((datetime.now(timezone.utc) - timedelta(hours=72)).isoformat(),)).fetchone()[0]
        if report.apply and sessions:
            cursor.execute("delete from auth_session where expires_at < ? or revoked_at is not null", (now,))
        if report.apply and idempotency:
            cursor.execute("delete from idempotency_record where created_at < ?",
                           ((datetime.now(timezone.utc) - timedelta(hours=72)).isoformat(),))
        connection.commit()
        connection.close()
    except sqlite3.Error as exc:
        print(f"[警告] 数据库清理跳过：{exc}", file=sys.stderr)
        return
    if sessions:
        report.record(f"过期会话({sessions}条)", 0, "auth_session")
    if idempotency:
        report.record(f"超期幂等记录({idempotency}条)", 0, "idempotency_record > 72h")


def main() -> int:
    parser = argparse.ArgumentParser(description="清理运行数据（默认 dry-run）")
    parser.add_argument("--apply", action="store_true", help="真正删除；不加时只统计")
    parser.add_argument("--db", action="store_true", help="同时清理过期会话/幂等记录")
    parser.add_argument("--stale-narration-hours", type=float, default=6, help="讲解 generating 视为孤儿的阈值（小时）")
    parser.add_argument("--video-days", type=float, default=7)
    parser.add_argument("--video-cleanup-days", type=float, default=1,
                        help="终态视频任务超过多少天后只保留元数据与成片（默认 1）")
    parser.add_argument("--dsh-days", type=float, default=14)
    parser.add_argument("--media-task-days", type=float, default=30)
    parser.add_argument("--ocr-days", type=float, default=30)
    parser.add_argument("--cache-days", type=float, default=30)
    args = parser.parse_args()

    if not DATA.is_dir():
        print(f"没有找到数据目录：{DATA}", file=sys.stderr)
        return 1
    report = Report(args.apply)
    clean_narration(report, args.stale_narration_hours)
    clean_video_intermediates(report, args.video_cleanup_days)
    clean_video_jobs(report, args.video_days)
    clean_dsh_jobs(report, args.dsh_days)
    clean_media_tasks(report, args.media_task_days)
    clean_ocr_queue(report, args.ocr_days)
    clean_materials_cache(report, args.cache_days)
    clean_speech_tmp(report)
    if args.db:
        clean_database(report)
    if not report.rows:
        print("没有可清理的内容。")
        return 0
    report.show()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
