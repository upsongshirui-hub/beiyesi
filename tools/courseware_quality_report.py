# -*- coding: utf-8 -*-
"""课件质量评分卡 CLI（离线、确定性）。

用法（在仓库根目录）::

    .venv\\Scripts\\python.exe tools\\courseware_quality_report.py --latest
    .venv\\Scripts\\python.exe tools\\courseware_quality_report.py --latest --json artifacts/quality/latest.json
    .venv\\Scripts\\python.exe tools\\courseware_quality_report.py --job backend/data/materials/job_xxx.json
    .venv\\Scripts\\python.exe tools\\courseware_quality_report.py --latest --strict --threshold 70

退出码：

* ``0``：评分卡成功；``--strict`` 时要求无硬阻断且总分 ≥ 阈值；
* ``1``：``--strict`` 下不达标（有阻断或低于阈值）；
* ``2``：参数/文件/数据错误。

设计口径见 ``backend/app/courseware_scorecard.py``：本工具只做参考评分，
不替代发布门禁 ``REVIEW_REQUIRED``。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def _resolve_job(args: argparse.Namespace):
    from app.courseware_scorecard import iter_jobs, latest_job, load_job

    if args.job:
        path = Path(args.job)
        if not path.is_absolute():
            path = (Path.cwd() / path).resolve()
        if not path.exists():
            print(f"job 文件不存在：{path}", file=sys.stderr)
            return None
        return path, load_job(path)

    data_dir = Path(args.data_dir)
    if not data_dir.is_absolute():
        data_dir = (ROOT / data_dir).resolve()
    if not data_dir.exists():
        print(f"数据目录不存在：{data_dir}", file=sys.stderr)
        return None
    jobs = list(iter_jobs(data_dir))
    if not jobs:
        print(f"{data_dir} 下没有 qmd_to_resources job", file=sys.stderr)
        return None
    job = latest_job(data_dir)
    # 找到对应文件路径用于展示
    path = None
    for candidate in data_dir.glob("job_*.json"):
        try:
            if json.loads(candidate.read_text(encoding="utf-8")).get("job_id") == job.get("job_id"):
                path = candidate
                break
        except (OSError, ValueError):
            continue
    return path, job


def _print_list(data_dir: Path, limit: int) -> int:
    from app.courseware_scorecard import iter_jobs, score_job

    jobs = list(iter_jobs(data_dir))[:limit]
    if not jobs:
        print("没有可评分的 job", file=sys.stderr)
        return 2
    print(f"{'job_id':38} {'status':10} {'items':>5} {'rich':>4} {'final':>7} {'score':>6} {'grade':>5}")
    for job in jobs:
        result = score_job(job)
        metrics = result["metrics"]
        print(f"{str(job.get('job_id')):38} {str(job.get('status')):10} "
              f"{metrics['item_count']:>5} {metrics['rich_count']:>4} "
              f"{str(metrics['final_verdict']):>7} {result['total']:>6} {result['grade']:>5}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="课件质量评分卡（离线，不调用模型）")
    parser.add_argument("--job", help="job JSON 路径（job_<id>.json）")
    parser.add_argument("--latest", action="store_true", help="评分 backend/data/materials 下最新的资源生成 job")
    parser.add_argument("--data-dir", default=str(ROOT / "backend" / "data" / "materials"),
                        help="数据目录（默认 backend/data/materials）")
    parser.add_argument("--list", action="store_true", help="列出最近的 job 并给出总分")
    parser.add_argument("--limit", type=int, default=20, help="--list 显示条数")
    parser.add_argument("--json", dest="json_path", help="把评分卡写入 JSON 文件")
    parser.add_argument("--md", dest="md_path", help="把评分卡写入 Markdown 文件")
    parser.add_argument("--threshold", type=float, default=70.0,
                        help="--strict 下的总分阈值（默认 70）")
    parser.add_argument("--strict", action="store_true", help="有硬阻断或低于阈值时返回非 0")
    parser.add_argument("--quiet", action="store_true", help="不向 stdout 打印 Markdown")
    args = parser.parse_args(argv)

    from app.courseware_scorecard import render_markdown, score_job

    data_dir = Path(args.data_dir)
    if not data_dir.is_absolute():
        data_dir = (ROOT / data_dir).resolve()
    if args.list:
        return _print_list(data_dir, args.limit)

    resolved = _resolve_job(args)
    if resolved is None:
        return 2
    path, job = resolved
    report = score_job(job)
    markdown = render_markdown(report)

    if not args.quiet:
        print(markdown)
    if args.json_path:
        target = Path(args.json_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                          encoding="utf-8")
    if args.md_path:
        target = Path(args.md_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(markdown + "\n", encoding="utf-8")
    if path is not None:
        print(f"\n[评分卡] job={path.name} 总分={report['total']} 等级={report['grade']} "
              f"阻断={'是' if report['blocked'] else '否'}", file=sys.stderr)

    if args.strict and (report["blocked"] or report["total"] < args.threshold):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
