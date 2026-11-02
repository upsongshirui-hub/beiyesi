"""从运行态应用 dump OpenAPI 契约快照（T9.1 / §11.2 B1）。

快照必须**真实生成**，不能手改数字：

    .venv\\Scripts\\python.exe tools\\dump_openapi.py

- 用真实的 `create_app(Settings())` 取 `app.openapi()`，因此与运行态 `/openapi.json` 同源。
- 默认把 `DATABASE_URL` 指向临时文件，**不连接也不改动真实数据库**；
  显式传了 `DATABASE_URL` 则以传入为准（便于在指定环境里生成）。
- 标了 `include_in_schema=False` 的路由（网页壳层与上传接口）**按设计不在**
  `app.openapi()` 里，脚本会把它们列出来，避免被误读成"漏了"。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "docs" / "contracts" / "openapi-current.json"

METHODS = {"get", "post", "put", "patch", "delete", "head", "options", "trace"}


def counts(schema: dict) -> tuple[int, int]:
    paths = schema.get("paths", {})
    return len(paths), sum(1 for item in paths.values() for method in item if method in METHODS)


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="openapi-dump-") as folder:
        return dump_schema(Path(folder))


def dump_schema(temporary: Path) -> int:
    sys.path.insert(0, str(ROOT / "backend"))
    if not os.environ.get("DATABASE_URL"):
        os.environ["DATABASE_URL"] = f"sqlite:///{(temporary / 'openapi-dump.db').as_posix()}"
    # Importing the application recovers interrupted jobs; keep real authoring storage untouched.
    os.environ.update(QMD_STORAGE_DIR=str(temporary / "materials"),
                      MEDIA_STORAGE_DIR=str(temporary / "media"),
                      OCR_QUEUE_DIR=str(temporary / "ocr"))

    from app.config import Settings
    from app.main import app as default_app, create_app

    application = create_app(Settings())
    try:
        schema = application.openapi()
    finally:
        application.state.engine.dispose()
        default_app.state.engine.dispose()
    before_paths: set[str] = set()
    if TARGET.is_file():
        before_paths = set(json.loads(TARGET.read_text(encoding="utf-8")).get("paths", {}))
    TARGET.write_text(json.dumps(schema, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    after_paths = set(schema.get("paths", {}))
    paths, operations = counts(schema)
    report = {
        "target": str(TARGET.relative_to(ROOT)).replace("\\", "/"),
        "openapi": schema.get("openapi"),
        "info": schema.get("info"),
        "paths": paths,
        "operations": operations,
        "narration_paths": len([p for p in after_paths if "narration" in p]),
        "added_paths": sorted(after_paths - before_paths),
        "removed_paths": sorted(before_paths - after_paths),
        "database_url": os.environ["DATABASE_URL"],
    }
    excluded = []
    for line in (ROOT / "backend" / "app" / "qmd.py").read_text(encoding="utf-8").splitlines():
        if "include_in_schema=False" in line:
            excluded.append("qmd.py: " + line.strip())
    for line in (ROOT / "backend" / "app" / "web.py").read_text(encoding="utf-8").splitlines():
        if "include_in_schema=False" in line:
            excluded.append("web.py: " + line.strip())
    report["routes_excluded_by_design"] = excluded
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
