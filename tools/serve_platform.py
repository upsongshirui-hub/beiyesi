"""Foreground server entry for Linux, containers and Windows servers."""
from __future__ import annotations
import argparse
import os
from pathlib import Path
import sys

# 兼容旧品牌环境变量：JINKE_* 优先，旧 JINKE_* 自动镜像
import os as _os
for _key in list(_os.environ):
    if _key.startswith('ZHI' + 'XU_'):
        _os.environ.setdefault('JINKE_' + _key[6:], _os.environ[_key])


ROOT = Path(__file__).resolve().parents[1]

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--prepare-only", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("端口必须在 1–65535 之间")
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT / "backend"))
    os.environ["PYTHONPATH"] = str(ROOT / "backend")
    from start_platform import load_env_file, validate_student_build, prepare_database, frontend_plan
    load_env_file(ROOT / "backend/.env")
    for name, value in {
        "DATABASE_URL": "sqlite:///./backend/data/jinke.db",
        "JINKE_MODEL_TRANSPORT": "dsh", "JINKE_TOOL_TRANSPORT": "dsh",
        "JINKE_MEDIA_TRANSPORT": "bl", "SMS_MODE": "disabled",
        "JINKE_VIDEO_PYTHON": sys.executable,
    }.items():
        os.environ.setdefault(name, value)
    (ROOT / "backend/data").mkdir(parents=True, exist_ok=True)
    validate_student_build(ROOT / "student/qianduan/dist")
    if frontend_plan()[3]:
        raise RuntimeError("学生端成品与源码不一致，请重新构建并打包，未启动不完整页面。")
    # 工具运行时（Node/DSH/MCP）预检失败不能拦住整站启动（问题清单 P0-09）：
    # 学生阅读、已发布课程、教师登录都不依赖这些子进程，只有生成/视频/OCR 需要。
    try:
        from provision_tools_runtime import main as prepare_tools
        prepare_tools()
    except Exception as exc:  # noqa: BLE001 - 这里只允许“降级告警”
        print(f"[警告] 工具运行时未就绪，生成/视频/OCR 能力暂不可用：{type(exc).__name__}: {exc}", flush=True)
    prepare_database()
    from app.dsh_runtime import inspect_runtime
    try:
        status = inspect_runtime()
    except Exception as exc:  # noqa: BLE001
        status = {"configured": False, "installed": False,
                  "missing_configuration": [f"DSH 运行时探测失败：{type(exc).__name__}"]}
    if not status.get("configured") or not status.get("installed"):
        print("模型配置待完成：" + "；".join(status.get("missing_configuration", [])), flush=True)
    print(f"教师登录：/login?portal=teacher；学生登录：/login?portal=student；端口 {args.port}", flush=True)
    if not args.prepare_only:
        import uvicorn
        uvicorn.run("app.main:app", host=args.host, port=args.port, workers=1,
                    proxy_headers=False, timeout_graceful_shutdown=20)

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"启动失败：{exc}", file=sys.stderr, flush=True)
        raise SystemExit(1)
