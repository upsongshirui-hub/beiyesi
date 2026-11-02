"""Opt-in live acceptance through the teacher API, isolated from production data."""
import json
import os
from pathlib import Path

import pytest
from test_qmd_api import workflow, uploaded, ok, job_done  # noqa: F401

pytestmark = pytest.mark.skipif(os.getenv("JINKE_DSH_E2E") != "1", reason="Live DSH calls require explicit opt-in")


def test_teacher_pipeline_with_real_dsh(workflow, monkeypatch):
    monkeypatch.setenv("JINKE_MODEL_TRANSPORT", "dsh")
    monkeypatch.setenv("JINKE_TOOL_TRANSPORT", "dsh")
    monkeypatch.setenv("JINKE_MEDIA_TRANSPORT", "bl")
    client = workflow[2]()
    source_id, source = uploaded(client)
    ok(client.post(f"/source-document-versions/{source_id}/confirm-outline", {
        "chapter_ids": [], "include_full_text": True, "course_title": "DSH 验收样章",
        "chapter_title": "移动平均", "learning_objectives": ["使用过去观测计算移动平均"]}))
    report = {}
    for operation in ("word_to_qmd", "qmd_to_resources"):
        job = job_done(client, client.post("/generation-jobs", {"source_version_id": source_id,
            "operation": operation, "preset_id": "undergrad-intro"}))
        report[operation] = job
        path = Path(__file__).resolve().parents[2] / "artifacts/dsh-e2e-report.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        assert job["status"] == "succeeded", json.dumps(job, ensure_ascii=False)
    detail = ok(client.get(f"/source-documents/{source_id}"))
    assert detail["blocks"]
    assert detail["resources"]
    evidence = workflow[0].state.qmd_store.get(source_id)["resources"]["generation_evidence"]
    assert evidence["final_review_report"]["verdict"] == "pass"
    assert evidence["execution_report"]["passed"] is True
    publication = ok(client.get(f"/source-documents/{source_id}/publication"))
    assert not publication["review_blockers"]
    report["publication_check"] = publication
    exported = client.get(f"/source-documents/{source_id}/export-html")
    assert exported.status_code == 200
    (path.parent / 'dsh-sample-courseware.html').write_text(exported.text, encoding='utf-8')
    report['acceptance'] = {'status': 'passed', 'resource_count': len(detail['resources']),
                            'review': 'pass', 'execution': 'passed', 'export_html': True,
                            'browser_ui_tested': False}
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
