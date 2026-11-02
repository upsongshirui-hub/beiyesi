"""Finish acceptance from saved live-test data without any model calls.

Usage: python tools/verify_dsh_courseware.py artifacts/pytest-dsh-live-v2/test_teacher_pipeline_with_rea0
Only isolated pytest data under artifacts is accepted. --publish checks an isolated release.
"""
import argparse
import json
from pathlib import Path
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from fastapi.testclient import TestClient
from sqlalchemy import select
from app.config import Settings
from app.main import create_app
from app.models import PublishedCourse


def checked(response):
    if response.status_code not in (200, 201):
        raise RuntimeError(f"Acceptance API returned {response.status_code}: {response.text}")
    return response.json()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("saved_test_directory", type=Path)
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    saved = args.saved_test_directory.resolve()
    artifacts = ROOT / "artifacts"
    if not saved.is_relative_to(artifacts.resolve()) or not saved.name.startswith("test_teacher_pipeline_"):
        parser.error("Expected isolated teacher pipeline pytest data under artifacts")
    if not (saved / "qmd.db").is_file() or not (saved / "materials").is_dir():
        parser.error("Saved database/materials are missing")
    report_path = artifacts / "dsh-e2e-report.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    for operation in ("word_to_qmd", "qmd_to_resources"):
        assert report[operation]["status"] == "succeeded", operation
    source_id = report["qmd_to_resources"]["source_document_id"]
    settings = Settings(database_url="sqlite:///" + (saved / "qmd.db").as_posix(),
                        qmd_storage_dir=str(saved / "materials"),
                        media_storage_dir=str(saved / "media"),
                        ocr_queue_dir=str(saved / "ocr-queue"),
                        allowed_origins=["http://testserver"])
    app = create_app(settings)
    try:
        with TestClient(app) as client:
            checked(client.post("/api/v1/auth/login", json={"login_name": "teacher_a",
                "password": "Teacher123Safe", "requested_portal": "teacher"},
                headers={"Origin": "http://testserver", "Idempotency-Key": str(uuid4())}))
            csrf = checked(client.get("/api/v1/auth/me"))["csrf_token"]
            endpoint = f"/api/v1/source-documents/{source_id}"
            detail = checked(client.get(endpoint))
            assert detail["blocks"] and isinstance(detail["resources"], list) and detail["resources"]
            record = app.state.qmd_store.get(source_id)
            evidence = record["resources"]["generation_evidence"]
            assert evidence["final_review_report"]["verdict"] == "pass"
            assert evidence["execution_report"]["passed"] is True
            publication = checked(client.get(endpoint + "/publication"))
            assert not publication["review_blockers"], publication["review_blockers"]
            report["publication_check"] = publication
            exported = client.get(endpoint + "/export-html")
            assert exported.status_code == 200 and "<!doctype html>" in exported.text.lower()
            (artifacts / "dsh-sample-courseware.html").write_text(exported.text, encoding="utf-8")
            acceptance = {"status": "passed", "resource_count": len(detail["resources"]),
                          "experiment_count": sum(r.get("type") == "experiment" for r in detail["resources"]),
                          "review": "pass", "execution": "passed", "export_html": True,
                          "publication_blockers": [], "browser_ui_tested": False}
            if args.publish:
                release = checked(client.post(endpoint + "/publish", json={"public": True},
                    headers={"Origin": "http://testserver", "X-CSRF-Token": csrf,
                             "Idempotency-Key": str(uuid4())}))
                assert release["status"] == "published" and release["interactive_ready"] is True
                with app.state.session_factory() as db:
                    course = db.scalar(select(PublishedCourse).where(PublishedCourse.course_id == release["course_id"]))
                    assert course is not None
                    assert len(course.lesson_json["interactive"]["resources"]) == len(detail["resources"])
                acceptance["isolated_publication"] = release
            report["acceptance"] = acceptance
            report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            print(json.dumps(acceptance, ensure_ascii=False, indent=2))
    finally:
        app.state.engine.dispose()


if __name__ == "__main__":
    main()
