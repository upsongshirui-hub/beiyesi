# -*- coding: utf-8 -*-
"""生成体检报告：从已落盘任务与学习事件统计成功率/耗时/失败码（只读）。

用法：python tools/generation_report.py [--days 30]
"""
from __future__ import annotations

import argparse
import json
import pathlib
from collections import Counter
from datetime import datetime, timedelta, timezone
from statistics import median

ROOT = pathlib.Path(__file__).resolve().parents[1]
DATA = ROOT / "backend" / "data" / "materials"
EVENTS = ROOT / "backend" / "data" / "materials" / "_learning" / "events.jsonl"


def parse(value):
    if not value:
        return None
    try:
        stamp = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=30)
    args = parser.parse_args()
    since = datetime.now(timezone.utc) - timedelta(days=max(1, args.days))
    jobs = []
    for path in DATA.glob("job_*.json"):
        try:
            job = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(job, dict) or job.get("dry_run"):
            continue
        created = parse(job.get("created_at"))
        if created and created < since:
            continue
        jobs.append(job)
    print(f"近 {args.days} 天真实任务：{len(jobs)}")
    for operation in ("word_to_qmd", "qmd_to_resources"):
        rows = [job for job in jobs if job.get("operation") == operation]
        if not rows:
            continue
        attempted = [job for job in rows if job.get("status") != "cancelled"]
        ok = [job for job in attempted if job.get("status") == "succeeded"]
        times = sorted(round((parse(job["completed_at"]) - parse(job["created_at"])).total_seconds() / 60, 1)
                       for job in ok if parse(job.get("completed_at")) and parse(job.get("created_at")))
        print(f"\n== {operation} ==")
        print(f"  状态: {dict(Counter(job.get('status') for job in rows))}")
        print(f"  成功率（排除取消）: {len(ok)}/{len(attempted)} = {len(ok)/max(1,len(attempted)):.0%}")
        if times:
            p90 = times[min(len(times) - 1, int(len(times) * 0.9))]
            print(f"  耗时: 中位 {median(times)} 分钟 / p90 {p90} / 最长 {max(times)}")
        codes = Counter(job.get("error_code") for job in attempted
                        if job.get("status") == "failed" and job.get("error_code"))
        if codes:
            print(f"  失败码: {dict(codes)}")
    if EVENTS.is_file():
        events = [json.loads(line) for line in EVENTS.read_text(encoding="utf-8").splitlines() if line.strip()]
        print(f"\n学习事件：{len(events)} 条（{EVENTS}）")


if __name__ == "__main__":
    main()
