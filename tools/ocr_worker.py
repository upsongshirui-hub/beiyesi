"""OCR 工人（T1.1 接线）——**从命令行跑**，由 DSH 调百炼。

为什么要有"工人"这一步：平台的 Web 进程树里驱动不了 DSH（`initialize` 超时，实测；命令行同一
调用成功），所以把"需要 DSH 的那个动作"移到**进程外**：

    平台（Web）                工人（命令行，本文件）              百炼
    ─────────────            ──────────────────────            ──────
    ① 把待识别 PDF + 页号      ② 按页栅格化（PyMuPDF）
       排进队列目录     ──→    ③ 逐页经 bridge → DSH → MCP 工具 ──→ VL 模型
    ④ 重新确认目录时读回结果 ←── ④ 写 <内容哈希>.result.json

这样**架构不变**（仍然是"平台用 DSH 调百炼"），而教师那边有明确的两步：排进队列 → 跑一次工人。

用法：
    # 处理队列里所有待识别件
    .venv\\Scripts\\python.exe tools\\ocr_worker.py
    # 只处理某一份（内容哈希前缀）
    .venv\\Scripts\\python.exe tools\\ocr_worker.py --only 3f2a
    # 只栅格化不调模型（零成本演练）
    .venv\\Scripts\\python.exe tools\\ocr_worker.py --dry-run

⚠️ 每识别一页都会真实调用一次模型（按页计费），所以默认**只处理队列里的页**，不猜、不扩大范围。
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import Settings  # noqa: E402
from app.ocr_queue import QUEUE_DIR_NAME, result_path, write_result  # noqa: E402

BRIDGE = ROOT / "tools" / "mcp" / "ocr_bridge.mjs"
OCR_SERVER = ROOT / "tools" / "mcp" / "ocr_server.mjs"
# 实测（真实教材 §6.0 一页，37 行）：`qwen-vl-ocr-latest` 只出 3 块、结构零散；
# `qwen3-vl-32b-instruct` 出 14 块且标题识别正确（代价是 25s vs 7.7s）。
# 两者都**没给出公式 LaTeX** → 扫描页的公式仍需教师复核，所以默认用结构更好的那个。
DEFAULT_MODEL = "qwen3-vl-32b-instruct"
DPI = 150


def rasterize(pdf_path: Path, pages: list[int], out_dir: Path) -> list[tuple[int, Path]]:
    """把指定页栅格化成 PNG。返回 [(页码, 文件)]。**页码从 1 开始**（与平台一致）。"""
    import fitz  # PyMuPDF

    out_dir.mkdir(parents=True, exist_ok=True)
    produced: list[tuple[int, Path]] = []
    with fitz.open(pdf_path) as document:
        for page_number in pages:
            index = page_number - 1
            if index < 0 or index >= document.page_count:
                continue
            pixmap = document.load_page(index).get_pixmap(dpi=DPI)
            target = out_dir / f"{pdf_path.stem}-p{page_number}.png"
            pixmap.save(target)
            produced.append((page_number, target))
    return produced


def ocr_page(image: Path, model: str, timeout: int) -> dict:
    """经 bridge → DSH → MCP 工具识别一页。**从命令行跑，所以这条链路是通的。**"""
    import tempfile
    handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
    try:
        json.dump({"path": str(image), "model": model}, handle, ensure_ascii=False)
        handle.close()
        command = ["node", str(BRIDGE), "--tool", "parse_page", "--server", str(OCR_SERVER),
                   "--name", "jinke-ocr", "--args-file", handle.name, "--timeout", str(timeout * 1000)]
        completed = subprocess.run(command, capture_output=True, text=True, encoding="utf-8",
                                   timeout=timeout + 60, cwd=str(ROOT))
    finally:
        try:
            Path(handle.name).unlink()
        except OSError:
            pass
    payload = json.loads((completed.stdout or "").strip() or "{}")
    if payload.get("error"):
        raise RuntimeError(str(payload["error"])[:300])
    result = payload.get("result")
    if not isinstance(result, dict):
        raise RuntimeError(f"桥返回结构不正确：{str(payload)[:200]}")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="处理平台排入的扫描页 OCR 队列")
    parser.add_argument("--only", help="只处理内容哈希以此开头的待识别件")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--dry-run", action="store_true", help="只栅格化，不调模型（零成本）")
    parser.add_argument("--keep-pages", action="store_true", help="保留栅格化出的页图（默认保留，便于复核）")
    args = parser.parse_args()

    settings = Settings()
    queue = result_path("queue-location", settings).parent
    if not queue.is_dir():
        print(f"队列不存在：{queue}（平台还没有排入任何待识别件）")
        return 0

    requests = sorted(queue.glob("*.request.json"))
    if args.only:
        requests = [item for item in requests if item.name.startswith(args.only)]
    if not requests:
        print("没有待识别件")
        return 0

    exit_code = 0
    for request_path in requests:
        digest = request_path.name[: -len(".request.json")]
        try:
            request = json.loads(request_path.read_text(encoding="utf-8"))
        except ValueError:
            print(f"[{digest[:8]}] 请求文件损坏，跳过")
            continue
        if (queue / f"{digest}.result.json").is_file():
            print(f"[{digest[:8]}] 已有结果，跳过（如要重做请先删除 result.json）")
            continue

        pdf_path = queue / f"{digest}.pdf"
        if not pdf_path.is_file():
            print(f"[{digest[:8]}] 找不到 PDF，跳过")
            continue
        pages = [int(item) for item in (request.get("pages") or [])]
        print(f"[{digest[:8]}] {request.get('filename')}  待识别页：{pages}")

        started = time.time()
        try:
            images = rasterize(pdf_path, pages, queue / f"{digest}.pages")
        except Exception as error:  # noqa: BLE001
            print(f"[{digest[:8]}] 栅格化失败：{type(error).__name__}: {error}")
            exit_code = 1
            continue
        print(f"[{digest[:8]}] 栅格化出 {len(images)} 页，用时 {time.time() - started:.1f}s")
        if args.dry_run:
            for page_number, image in images:
                print(f"    p{page_number} → {image.name}（{image.stat().st_size} 字节）")
            continue

        pages_result: list[dict] = []
        for page_number, image in images:
            page_started = time.time()
            try:
                result = ocr_page(image, args.model, args.timeout)
            except Exception as error:  # noqa: BLE001
                print(f"    p{page_number} 识别失败：{type(error).__name__}: {str(error)[:160]}")
                exit_code = 1
                continue
            pages_result.append({"page": page_number, "image": image.name,
                                 "model": result.get("model"), "partial": result.get("partial"),
                                 "blocks": result.get("blocks") or [],
                                 "types": result.get("types") or {},
                                 "notes": result.get("notes")})
            block_count = result.get("block_count")
            print(f"    p{page_number} 识别 {block_count} 块 / partial={result.get('partial')} "
                  f"/ {time.time() - page_started:.1f}s")

        write_result(digest, {"filename": request.get("filename"), "pages": pages_result,
                              "model": args.model, "finished_at": time.time()}, settings)
        print(f"[{digest[:8]}] 结果已写入 {result_path(digest, settings).name}")
        # 排入即消费：请求标记为已处理，避免重复计费（结果文件才是真源）
        request_path.rename(request_path.with_suffix(".done.json"))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
