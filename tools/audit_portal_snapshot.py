"""Audit portal reads against a local database/material snapshot without model calls."""
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]


def main():
    from tools.start_platform import configure_runtime_defaults, load_env_file
    load_env_file(ROOT / "backend/.env")
    configure_runtime_defaults(8000)
    from app.config import Settings
    from sqlalchemy.engine import make_url
    original = Settings()
    url = make_url(original.database_url)
    if url.drivername != "sqlite" or not url.database or url.database == ":memory:":
        raise RuntimeError("This local audit requires a file-backed SQLite database")
    folder = ROOT / "artifacts" / datetime.now().strftime("portal-audit-%Y%m%d-%H%M%S")
    materials = folder / "materials"
    materials.mkdir(parents=True)
    source = Path(url.database).resolve()
    with sqlite3.connect(source.as_uri() + "?mode=ro", uri=True) as origin:
        with sqlite3.connect(folder / "snapshot.db") as target:
            origin.backup(target)
    for path in Path(original.qmd_storage_dir).glob("*.json"):
        shutil.copy2(path, materials / path.name)
    os.environ.update(DATABASE_URL="sqlite:///" + (folder / "snapshot.db").as_posix(),
                      QMD_STORAGE_DIR=str(materials), MEDIA_STORAGE_DIR=str(folder / "media"),
                      OCR_QUEUE_DIR=str(folder / "ocr"))
    from fastapi.testclient import TestClient
    from sqlalchemy import select
    from app.core import current_member
    from app.main import create_app
    from app.models import TenantMember
    app = create_app(Settings())
    report = {"snapshot_only": True, "checks": [], "errors": []}
    with app.state.session_factory() as db, TestClient(app) as client:
        members = db.scalars(select(TenantMember).where(TenantMember.tenant_id == original.tenant_id,
                                                      TenantMember.status == "active")).all()
        for member in members:
            if member.role not in {"teacher", "student"} or member.user.status != "active":
                continue
            app.dependency_overrides[current_member] = lambda member=member: member
            client.cookies.set(original.session_cookie, "snapshot-audit-only")
            paths = ["/auth/me"] + (["/classrooms", "/source-documents", "/teacher/published-courses",
                                    "/generation-capabilities", "/teaching-video-capability"]
                                    if member.role == "teacher" else ["/student/dashboard"])
            for path in paths:
                check = {"member_id": member.id, "role": member.role, "path": path}
                try:
                    response = client.get("/api/v1" + path)
                    check.update(status=response.status_code, json=isinstance(response.json(), dict))
                    if path == "/generation-capabilities" and response.status_code == 200:
                        data = response.json()
                        check.update(qmd_ready=data["qmd_generation_ready"],
                                     resources_ready=data["resource_generation_ready"],
                                     execution=data["execution"])
                    if path == "/teaching-video-capability" and response.status_code == 200:
                        check["capability"] = response.json()
                    if response.status_code != 200:
                        report["errors"].append(check)
                except Exception as exc:
                    check.update(status="exception", error_type=type(exc).__name__)
                    report["errors"].append(check)
                    with (folder / "errors.log").open("a", encoding="utf-8") as log:
                        log.write(f"\n{member.role} {path}\n{traceback.format_exc()}\n")
                report["checks"].append(check)
    report["status"] = "failed" if report["errors"] else "passed"
    (folder / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"status": report["status"], "checks": len(report["checks"]),
                      "errors": report["errors"], "folder": str(folder)}, ensure_ascii=False))
    return bool(report["errors"])


if __name__ == "__main__":
    raise SystemExit(main())
