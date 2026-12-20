"""Read-only timing breakdown of one Word-authoring job (no model calls, no writes).

Usage:
  python tools/word_timing_report.py <job workspace> [--job-json <exported job.json>] [--json]

The workspace is backend/data/materials/word-authoring/<job_id> (or the same
folders exported from a server): job.json (or --job-json for database mode),
evidence/<run>/tools.jsonl, evidence/<run>/session.json and visual-inspection-*.json.
Gaps between tool calls are counted as model time; tool time is the union of
[start, at] intervals per run so parallel calls are not double counted.
"""
from __future__ import annotations

import argparse
import collections
import json
from datetime import datetime
from pathlib import Path

CATEGORIES = {"inspect_image": "视觉逐页检查", "inspect_images": "视觉逐页检查", "check_site": "网页实测",
              "install_python_packages": "依赖安装", "render_docx": "Word渲染", "run_python": "Python运行",
              "write_files_and_run": "Python运行", "fetch_asset": "资源下载", "read_docx": "读取Word"}


def stamp(value: str) -> float:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()


def union(intervals):
    total, end = 0.0, None
    for start, stop in sorted(intervals):
        if end is None or start > end:
            total, end = total + stop - start, stop
        elif stop > end:
            total, end = total + stop - end, stop
    return total


def read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def run_summary(run: Path, seen_images: set):
    rows = []
    for line in (run / "tools.jsonl").read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    timed = [row for row in rows if row.get("start") and row.get("at")]
    if not timed:
        return None
    session = read_json(run / "session.json") or {}
    first, last = min(stamp(r["start"]) for r in timed), max(stamp(r["at"]) for r in rows if r.get("at"))
    per_category, counts = collections.defaultdict(list), collections.Counter()
    reused, failed = collections.Counter(), collections.Counter()
    for row in timed:
        name = row["tool"]
        if name == "inspect_images":
            continue  # its per-page inspect_image rows carry the time
        per_category[CATEGORIES.get(name, "其他工具")].append((stamp(row["start"]), stamp(row["at"])))
        counts[name] += 1
        reused[name] += row.get("reused") is True
        failed[name] += row.get("ok") is not True
    repeated_visual = 0
    for record_path in sorted(run.glob("visual-inspection-*.json")):
        record = read_json(record_path) or {}
        if record.get("reused_from"):
            continue
        key = (record.get("image_sha256"), record.get("model"))
        repeated_visual += key in seen_images
        seen_images.add(key)
    tool_time = union([iv for values in per_category.values() for iv in values])
    return {"run": run.name, "stage": session.get("stage"), "model": session.get("model"),
            "profile": session.get("execution_profile"), "first": first, "last": last,
            "window_s": last - first, "tool_s": tool_time, "model_gap_s": last - first - tool_time,
            "categories_s": {name: union(values) for name, values in per_category.items()},
            "calls": dict(counts), "reused": {k: v for k, v in reused.items() if v}, "failed": {k: v for k, v in failed.items() if v},
            "repeated_visual_same_image": repeated_visual, "usage": session.get("usage")}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("workspace", type=Path)
    parser.add_argument("--job-json", type=Path)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    job = read_json(args.job_json or args.workspace / "job.json") or {}
    created = stamp(job["created_at"]) if job.get("created_at") else None
    updated = stamp(job["updated_at"]) if job.get("updated_at") else None
    seen, runs = set(), []
    candidates = [p for p in (args.workspace / "evidence").glob("*") if (p / "tools.jsonl").is_file()]
    # First pass only orders runs by their first tool call; the second pass counts
    # repeated observations of the same page image in chronological order.
    summaries = [s for s in (run_summary(p, set()) for p in candidates) if s]
    for summary in sorted(summaries, key=lambda s: s["first"]):
        if created and summary["last"] < created - 1:
            continue  # evidence copied from an earlier job (retry/revision)
        runs.append(run_summary(args.workspace / "evidence" / summary["run"], seen))
    totals = collections.Counter()
    for run in runs:
        for name, seconds in run["categories_s"].items():
            totals[name] += seconds
        totals["模型响应间隔"] += run["model_gap_s"]
    handoff = 0.0
    previous = created
    for run in runs:
        if previous is not None:
            handoff += max(0.0, run["first"] - previous)
        previous = run["last"]
    if updated and previous:
        handoff += max(0.0, updated - previous)
    report = {"job_id": job.get("job_id", args.workspace.name), "status": job.get("status"),
              "total_s": (updated - created) if created and updated else None,
              "startup_and_handoff_s": handoff, "stages": runs,
              "totals_s": dict(totals.most_common()),
              "startup_failure": bool(job) and not runs,
              "note": "模型响应间隔=同一阶段内相邻工具之间的时间；进度百分比不参与计算。"}
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return
    minutes = lambda s: f"{s / 60:5.1f} 分" if s is not None else "  未知"
    print(f"任务 {report['job_id']}  状态 {report['status']}  总耗时 {minutes(report['total_s'])}")
    if report["startup_failure"]:
        print("  没有任何工具记录：属于启动失败，不能作为生成耗时样本。")
    print(f"  启动/排队/阶段交接 {minutes(handoff)}")
    for run in runs:
        print(f"  [{run['stage'] or '?':<10}] 窗口 {minutes(run['window_s'])}  工具 {minutes(run['tool_s'])}  模型 {minutes(run['model_gap_s'])}"
              f"  重复看同一页图 {run['repeated_visual_same_image']}  复用 {run['reused'] or '-'}  失败 {run['failed'] or '-'}")
    print("  合计（按耗时排序）：")
    for name, seconds in report["totals_s"].items():
        print(f"    {name:<8} {minutes(seconds)}")


if __name__ == "__main__":
    main()
