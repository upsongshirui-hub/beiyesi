"""把 Pyodide 运行时拉到站内（`web/vendor/pyodide/`），让"内置代码运行"不再依赖外网。

用户要求："内置的代码运行，已有代码运行，要能够运行，无论是内置 python 还是 jupyter
要保证运行可行，输出结果或图片什么可视化。"

为什么必须本地化：
* 原先运行时只允许 `cdn.jsdelivr.net` 一个源，且允许的包里含 `matplotlib` / `scikit-learn`，
  合计数十 MB —— 网络稍慢就下载超时，**代码运行永远起不来**；
* 放到站内后：不依赖外网速度、离线可用、导出 HTML 指向平台同源。

用法（在仓库根目录）：
    .venv\\Scripts\\python.exe tools\\vendor_pyodide.py
    .venv\\Scripts\\python.exe tools\\vendor_pyodide.py --packages numpy pandas
    .venv\\Scripts\\python.exe tools\\vendor_pyodide.py --check      # 只报告已有/缺失

产物落在 `web/vendor/pyodide/v<版本>/full/`，**已被 .gitignore 忽略**（几十 MB 不进版本库）。
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_VERSION = "0.27.7"

# Pyodide 运行时的核心文件：缺一个内核就起不来。
CORE_FILES = ["pyodide.js", "pyodide.asm.js", "pyodide.asm.wasm", "python_stdlib.zip",
              "pyodide-lock.json"]

# 默认预取的计算包：与 lesson-python.js 的允许清单保持一致（教学课件最常用的四个）。
DEFAULT_PACKAGES = ["numpy", "pandas", "matplotlib", "scikit-learn", "networkx"]


def target_dir(version: str) -> Path:
    return REPO_ROOT / "web" / "vendor" / "pyodide" / f"v{version}" / "full"


def base_url(version: str, mirror: str) -> str:
    return f"{mirror.rstrip('/')}/pyodide/v{version}/full/"


def fetch(url: str, destination: Path, *, timeout: int = 120) -> tuple[bool, str]:
    """下载一个文件。已存在且非空就跳过（可反复执行）。**失败不抛，返回原因**。"""
    if destination.exists() and destination.stat().st_size > 0:
        return True, f"已存在（{destination.stat().st_size // 1024} KB）"
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".part")
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:  # noqa: S310 - 固定镜像地址
            total = int(response.headers.get("content-length") or 0)
            with temporary.open("wb") as handle:
                copied = 0
                while True:
                    chunk = response.read(1024 * 256)
                    if not chunk:
                        break
                    handle.write(chunk)
                    copied += len(chunk)
        size = temporary.stat().st_size
        if total and size != total:
            temporary.unlink(missing_ok=True)
            return False, f"大小不符（期望 {total}，实得 {size}）"
        temporary.replace(destination)
        return True, f"下载完成（{size // 1024} KB）"
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        temporary.unlink(missing_ok=True)
        return False, f"失败：{type(exc).__name__}: {str(exc)[:120]}"


def package_files(version: str, mirror: str, packages: list[str], lock: dict) -> list[str]:
    """从 pyodide-lock.json 里解析出这些包对应的 wheel 文件名（含依赖）。"""
    entries = (lock or {}).get("packages") or {}
    wanted: list[str] = []
    seen: set[str] = set()

    def visit(name: str) -> None:
        entry = entries.get(name)
        if not isinstance(entry, dict) or name in seen:
            return
        seen.add(name)
        for dependency in entry.get("depends") or []:
            visit(str(dependency))
        filename = entry.get("file_name")
        if isinstance(filename, str) and filename:
            wanted.append(filename)

    for package in packages:
        visit(package)
    return wanted


def main() -> int:
    parser = argparse.ArgumentParser(description="把 Pyodide 运行时拉到站内")
    parser.add_argument("--version", default=DEFAULT_VERSION)
    parser.add_argument("--mirror", default="https://cdn.jsdelivr.net",
                        help="镜像源（默认 jsdelivr；国内可换其它可达镜像）")
    parser.add_argument("--packages", nargs="*", default=DEFAULT_PACKAGES,
                        help="额外预取的包（默认 numpy pandas matplotlib scikit-learn）")
    parser.add_argument("--core-only", action="store_true", help="只拉内核，不拉计算包")
    parser.add_argument("--check", action="store_true", help="只报告，不下载")
    args = parser.parse_args()

    directory = target_dir(args.version)
    root = base_url(args.version, args.mirror)
    print(f"目标目录：{directory}")
    print(f"来源    ：{root}")

    # 1) 清单（pyodide-lock.json 决定要哪些 wheel）
    lock_path = directory / "pyodide-lock.json"
    lock: dict = {}
    if lock_path.exists():
        try:
            lock = json.loads(lock_path.read_text(encoding="utf-8"))
        except ValueError:
            lock = {}
    elif not args.check:
        ok, note = fetch(root + "pyodide-lock.json", lock_path)
        print(f"  pyodide-lock.json  {note}")
        if ok:
            try:
                lock = json.loads(lock_path.read_text(encoding="utf-8"))
            except ValueError:
                lock = {}

    files = list(CORE_FILES)
    if not args.core_only:
        files += package_files(args.version, args.mirror, list(args.packages or []), lock)

    missing: list[str] = []
    failed: list[str] = []
    for name in files:
        path = directory / name
        if args.check:
            if not (path.exists() and path.stat().st_size > 0):
                missing.append(name)
            continue
        ok, note = fetch(root + name, path)
        print(f"  {name:<28} {note}")
        if not ok:
            failed.append(name)

    if args.check:
        present = len(files) - len(missing)
        print(f"\n本地已有 {present}/{len(files)} 个文件。")
        for name in missing:
            print(f"  缺失：{name}")
        print("运行不带 --check 的命令即可补齐。" if missing else "运行时已完整 ✅")
        return 1 if missing else 0

    total = sum(path.stat().st_size for path in directory.glob("*") if path.is_file()) if directory.exists() else 0
    print(f"\n完成：{len(files) - len(failed)}/{len(files)} 个文件，站内合计 {total // (1024 * 1024)} MB。")
    if failed:
        print("以下文件失败（可重跑，已下载的会跳过）：")
        for name in failed:
            print(f"  {name}")
        print("提示：换镜像可加 --mirror <url>；国内网络建议先试其它可达源。")
        return 1
    print("下一步：把 lesson-python.js 的运行时指到站内（同源 /pyodide/v%s/full/）。" % args.version)
    return 0


if __name__ == "__main__":
    sys.exit(main())
