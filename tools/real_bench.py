# -*- coding: utf-8 -*-
"""真实模型基准：用参考课件（golden set）跑完整生成链路，量成功率与耗时。

用法：python tools/real_bench.py [章节文件名...] [--repeat N]
说明：读取 backend/.env 的真实密钥（不打印），结果写 artifacts/bench/result-*.json。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import pathlib
import sys
import time
import traceback

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def log(msg):
    path = ROOT / "artifacts" / "bench" / "progress.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(msg + "\n")


def load_env(path: pathlib.Path) -> None:
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def build_qmd(chapter: dict):
    from app.qmd import QmdBlock, QmdDocument

    blocks = []
    headings = 0
    for raw in chapter.get("blocks") or []:
        kind = raw.get("block_type") or "paragraph"
        if kind not in {"heading", "paragraph", "table", "figure", "formula"}:
            kind = "paragraph"  # 平台 QMD 不支持 code 块：并入段落文本，避免基准输入被拒
        content = raw.get("content") or {}
        text = content.get("text") if isinstance(content, dict) else str(content)
        if not text:
            continue
        block_id = str(raw.get("block_id") or f"bench_{len(blocks)}")
        anchor = raw.get("source_anchor") or [block_id]
        if kind == "heading":
            headings += 1
            blocks.append(QmdBlock(block_id=block_id, block_type="heading", content=text,
                                   heading_level=min(2, headings), source_anchor=list(anchor)))
        else:
            blocks.append(QmdBlock(block_id=block_id, block_type=kind, content=text,
                                   source_anchor=list(anchor)))
    return QmdDocument(source_document_version=f"bench-{chapter.get('chapter_title')}"[:80],
                       chapter_title=chapter.get("chapter_title") or "基准章节", blocks=blocks)


async def one_run(chapter_path: pathlib.Path, store_dir: pathlib.Path):
    log("one_run start")
    from app.lesson_pipeline import run_lesson_pipeline
    from app.qmd import GenerationJobRequest, QmdStore

    log("load chapter")
    chapter = json.loads(chapter_path.read_text(encoding="utf-8"))
    log("build qmd")
    qmd = build_qmd(chapter)
    log("qmd built")
    log("open store")
    store = QmdStore(store_dir)
    log("store ready")
    job = {"job_id": "bench_" + str(int(time.time() * 1000)), "input_revision_id": "bench-rev",
           "owner_id": "bench-owner"}
    store._jobs[job["job_id"]] = job
    body = GenerationJobRequest(operation="qmd_to_resources", pipeline_version="design-review-v1", dry_run=False)
    log("enter one_run")
    log(f"qmd blocks={len(qmd.blocks)}")
    started = time.monotonic()
    record = {"chapter": chapter_path.name, "blocks": len(qmd.blocks), "status": "succeeded"}
    log("calling pipeline")
    try:
        result = await run_lesson_pipeline(qmd=qmd, body=body, settings=Settings(), store=store, job=job)
        log("pipeline returned")
        record["resources"] = len(result.get("resources") or [])
        evidence = result.get("generation_evidence") or {}
        metrics = evidence.get("structure_metrics") or {}
        plan = evidence.get("interaction_plan") or {}
        record["figures"] = metrics.get("figures")
        record["paragraphs"] = metrics.get("paragraphs")
        record["interaction_patterns"] = plan.get("distinct_patterns")
        record["delivery"] = (evidence.get("delivery") or {}).get("status")
    except Exception as exc:  # noqa: BLE001 - 记录失败原因即是基准数据
        record["status"] = "failed"
        record["error_code"] = getattr(exc, "code", type(exc).__name__)
        record["error"] = str(exc)[:300]
        record["trace"] = traceback.format_exc()[-800:]
    record["seconds"] = round(time.monotonic() - started, 1)
    return record


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("chapters", nargs="*", default=["4.1_预测的基本功.json"])
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--golden", default=str(ROOT / "artifacts" / "golden" / "ch4"))
    parser.add_argument("--out", default=str(ROOT / "artifacts" / "bench"))
    args = parser.parse_args()

    log("start")
    load_env(ROOT / "backend" / ".env")
    log("env loaded")
    sys.path.insert(0, str(ROOT / "backend"))
    global Settings
    from app.config import Settings  # noqa: PLC0415
    log(f"settings imported, keys={bool(Settings().openai_api_key)},{bool(Settings().deepseek_api_key)}")

    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    golden = pathlib.Path(args.golden)
    rows = []
    for name in args.chapters:
        path = golden / name
        if not path.is_file():
            print("skip missing", name)
            continue
        for attempt in range(1, args.repeat + 1):
            store_dir = out / "store" / f"{path.stem}-{attempt}"
            log(f"run {path.name} #{attempt}")
            try:
                record = asyncio.run(one_run(path, store_dir))
            except BaseException as exc:
                log("FATAL " + repr(exc))
                raise
            log("run finished")
            record["attempt"] = attempt
            rows.append(record)
            print(json.dumps(record, ensure_ascii=False)[:400])
    stamp = time.strftime("%Y%m%d-%H%M%S")
    target = out / f"result-{stamp}.json"
    target.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    ok = sum(1 for row in rows if row["status"] == "succeeded")
    durations = sorted(row["seconds"] for row in rows)
    p90 = durations[min(len(durations) - 1, int(len(durations) * 0.9))] if durations else 0
    print(f"\n结果：{ok}/{len(rows)} 成功 | p90 {p90}s | 写入 {target}")


if __name__ == "__main__":
    main()
