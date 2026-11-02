"""Start an isolated acceptance server without copying business data."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]


def configure_smoke_environment(directory: Path, port: int) -> Path:
    directory = directory.resolve()
    if not directory.is_relative_to((ROOT / "artifacts").resolve()):
        raise ValueError("Smoke data must stay inside the project artifacts directory")
    directory.mkdir(parents=True, exist_ok=True)
    for name in ("materials", "media", "ocr-queue"):
        (directory / name).mkdir(exist_ok=True)
    os.environ.update({
        "DATABASE_URL": f"sqlite:///{(directory / 'jinke.db').as_posix()}",
        "QMD_STORAGE_DIR": str(directory / "materials"),
        "MEDIA_STORAGE_DIR": str(directory / "media"),
        "OCR_QUEUE_DIR": str(directory / "ocr-queue"),
        "ALLOWED_ORIGINS": f"http://127.0.0.1:{port},http://localhost:{port}",
        "SMS_MODE": os.getenv("SMOKE_SMS_MODE", "disabled"),
        "COOKIE_SECURE": "false",
        "PORTAL_ENVIRONMENT_LABEL": "隔离验收环境",
        "PRIMARY_PORTAL_URL": "http://127.0.0.1:8000",
        "JINKE_VIDEO_PYTHON": sys.executable,
    })
    return directory


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8010)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "artifacts" / "smoke-run")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Port must be between 1 and 65535")
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT / "backend"))
    os.environ["PYTHONPATH"] = str(ROOT / "backend")
    os.environ["PYTHONUTF8"] = "1"
    from start_platform import prepare_database

    directory = configure_smoke_environment(args.data_dir, args.port)
    prepare_database()
    print(f"Isolated acceptance server: http://127.0.0.1:{args.port}; data={directory}", flush=True)
    import uvicorn

    uvicorn.run("app.main:app", host="127.0.0.1", port=args.port, workers=1,
                proxy_headers=False, timeout_graceful_shutdown=10, log_level="warning")


if __name__ == "__main__":
    main()
