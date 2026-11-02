"""Run the real textbook workflow against an isolated acceptance database.

Live mode makes paid API requests using process environment credentials.
No credential, full prompt, or provider response is written to the report.
Use --serve-port to inspect the resulting teacher workspace on localhost.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from fastapi.testclient import TestClient
from app.config import Settings
from app.main import create_app
from app.models import Base, Tenant, TenantMember, UserAccount
from app.qmd import DirectoryConfirmation, SourceDocument, build_qmd
from app.security import hash_password


def validate_sections(chapters: list[int], sections: list[str] | None) -> None:
    if sections is None:
        return
    if len(chapters) != 1:
        raise ValueError("--sections requires exactly one --chapter")
    if not sections or any(not re.fullmatch(r"[0-9]+(?:\.[0-9]+)+", section) for section in sections):
        raise ValueError("Sections must be numbered identifiers such as 6.1 6.2")
    if len(set(sections)) != len(sections):
        raise ValueError("Duplicate sections are not allowed")
    if any(section.split(".")[0] != str(chapters[0]) for section in sections):
        raise ValueError("Every section must belong to the selected --chapter")
    if any(a != b and b.startswith(a + ".") for a in sections for b in sections):
        raise ValueError("Overlapping sections are not allowed; selecting a parent already includes its subsections")


def generation_scope(uploaded: dict, sections: list[str] | None) -> dict:
    """Resolve numbered section roots before either generation operation runs."""
    outline = uploaded.get("chapters") or uploaded.get("parse_result", {}).get("chapters", [])
    selected = []
    found = []
    for node in outline:
        match = re.match(r"^\s*([0-9]+(?:\.[0-9]+)+)(?=\s|[^0-9.]|$)", node["title"])
        number = match.group(1) if match else None
        if sections is None or number in sections:
            selected.append(node["id"])
            if sections is not None:
                found.append(number)
    if sections is not None:
        missing = set(sections) - set(found)
        if missing:
            raise ValueError("Requested sections not found: " + ", ".join(sorted(missing)))
        if len(found) != len(set(found)):
            raise ValueError("Requested section numbers are ambiguous in the source outline")
    return {"sections": found, "chapter_ids": selected, "include_full_text": sections is None}


def verify_confirmation_scope(uploaded: dict, scope: dict, *, resume: bool = False) -> None:
    confirmation = uploaded.get("confirmation") or {}
    matches = (confirmation.get("include_full_text") is scope["include_full_text"] and
               set(confirmation.get("selected_node_ids", [])) == set(scope["chapter_ids"]))
    if not matches:
        if resume:
            raise RuntimeError("Resume refused: the saved confirmation uses a different section scope. "
                               "Use a new --output directory; existing teacher edits were not overwritten.")
        raise RuntimeError("The confirmed outline does not match the requested generation scope")


def verified_live_qmd_resume(materials: Path, uploaded: dict, model: str) -> dict:
    """Prove the current QMD descends from a successful live GPT generation.

    Provider labels on the source can be stale after local regeneration. Follow
    immutable revisions to the nearest QMD generation instead, and compare it
    with the completed job's actual output. This helper never writes records.
    """
    message = ("Live resume refused: the existing QMD has no verified live GPT provenance for the current revision chain. "
               "Use a new --output directory for real generation; existing teacher edits were not overwritten.")

    def reject():
        raise RuntimeError(message)

    source_id = uploaded.get("source_document_id")
    source_hash = uploaded.get("source_document", {}).get("source_sha256")
    current = uploaded.get("head_revision_id")
    if not source_id or not source_hash or not current or not uploaded.get("qmd"):
        reject()
    visited = []
    generated = None
    while current:
        if not isinstance(current, str) or not re.fullmatch(r"rev_[A-Za-z0-9]+", current) or current in visited:
            reject()
        visited.append(current)
        try:
            snapshot = json.loads((materials / f"{current}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            reject()
        if not isinstance(snapshot, dict) or snapshot.get("revision_id") != current or snapshot.get("source_document_id") != source_id:
            reject()
        if len(visited) == 1 and snapshot.get("qmd") != uploaded["qmd"]:
            reject()
        if snapshot.get("kind") == "qmd_generated":
            generated = snapshot
            break
        if snapshot.get("kind") not in {"resources_generated", "resources_review_draft", "teacher_edit", "teacher_resource_edit"}:
            reject()
        current = snapshot.get("parent_revision_id")
    if not generated or (generated.get("qmd") or {}).get("source_document_version") != source_hash:
        reject()
    # Local data only: no app/store construction and no provider/API requests.
    for path in materials.glob("job_*.json"):
        try:
            job = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if (not isinstance(job, dict) or job.get("source_document_id") != source_id or job.get("source_sha256") != source_hash or
                job.get("operation") != "word_to_qmd" or job.get("status") != "succeeded" or
                job.get("dry_run") is not False or job.get("provider") != model or
                job.get("provider") == "local-deterministic"):
            continue
        result = job.get("result") or {}
        if (not isinstance(result, dict) or result.get("head_revision_id") != generated["revision_id"] or
                result.get("revision_id") != generated["revision_id"] or
                job.get("input_revision_id") != generated.get("parent_revision_id") or
                result.get("qmd") != generated["qmd"]):
            continue
        return {"job_id": job["job_id"], "provider": job["provider"], "dry_run": False,
                "generated_revision_id": generated["revision_id"], "current_revision_id": visited[0],
                "descendant_revision_count": len(visited) - 1, "source_sha256": source_hash}
    reject()


def acceptance_settings(output: Path, mode: str, serve_port: int | None = None) -> Settings:
    output = output.resolve()
    # Cookies are scoped by host rather than port. A directory-specific name
    # keeps independent acceptance databases from invalidating normal login.
    cookie_suffix = hashlib.sha256(str(output).casefold().encode('utf-8')).hexdigest()[:12]
    return Settings(database_url="sqlite:///" + (output / "acceptance.db").as_posix(),
                    qmd_storage_dir=str(output / "materials"),
                    session_cookie=f"jinke_acceptance_{cookie_suffix}",
                    portal_environment_label="真实模型验收环境" if mode == "live" else "本地结构验收环境",
                    primary_portal_url=os.getenv("PRIMARY_PORTAL_URL", "http://127.0.0.1:8000/login?portal=teacher"),
                    allowed_origins=["http://testserver", f"http://127.0.0.1:{serve_port or 8015}"])


def run(args):
    sections = getattr(args, "sections", None)
    validate_sections(args.chapter, sections)
    output = Path(args.output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    settings = acceptance_settings(output, args.mode, args.serve_port)
    if args.mode == "live" and not (settings.openai_api_key and settings.deepseek_api_key):
        raise SystemExit("Live acceptance requires OPENAI_API_KEY and DEEPSEEK_API_KEY in the process environment")
    app = create_app(settings)
    Base.metadata.create_all(app.state.engine)
    # This account exists only in the isolated local acceptance database.
    with app.state.session_factory() as db:
        from sqlalchemy import select
        if not db.get(Tenant, settings.tenant_id):
            db.add(Tenant(id=settings.tenant_id, name="本地教材验收", status="active"))
            db.flush()
        if not db.scalar(select(UserAccount).where(UserAccount.login_name == "qmd_acceptance")):
            user = UserAccount(tenant_id=settings.tenant_id, login_name="qmd_acceptance",
                               password_hash=hash_password("QmdLocalCheck2026!"), status="active", must_set_password=False)
            db.add(user)
            db.flush()
            db.add(TenantMember(tenant_id=settings.tenant_id, user_id=user.id, role="teacher",
                               display_name="教材验收教师", status="active"))
            db.commit()
    original_update = app.state.qmd_store.update_job
    def progress(job_id, **values):
        result = original_update(job_id, **values)
        if "completed_items" in values or values.get("status") in {"succeeded", "failed"}:
            print(json.dumps({"job_id": job_id, "operation": result.get("operation"),
                              "stage": result.get("stage"), "stage_label": result.get("stage_label"),
                              **{k: v for k, v in values.items() if k in {"status", "completed_items", "total_items", "progress", "error_code"}}}), flush=True)
        return result
    app.state.qmd_store.update_job = progress
    client = TestClient(app)
    csrf = ""
    def post(path, body=None, files=None):
        response = client.post("/api/v1" + path, headers={"Origin": "http://testserver", "X-CSRF-Token": csrf,
                               "Idempotency-Key": str(uuid4())}, **({"files": files} if files else {"json": body or {}}))
        if response.status_code not in {200, 201, 202}:
            detail = response.json()
            raise RuntimeError(f"{path}: {response.status_code} {detail.get('code')}")
        return response.json()
    post("/auth/login", {"login_name": "qmd_acceptance", "password": "QmdLocalCheck2026!", "requested_portal": "teacher"})
    csrf = client.get("/api/v1/auth/me").json()["csrf_token"]
    report = {"mode": args.mode, "requested_sections": sections,
              "models": {"gpt": settings.gpt_model, "deepseek": settings.deepseek_model}, "samples": []}
    for chapter in args.chapter:
        paths = list(Path(args.materials).glob(f"第{chapter}章*.docx"))
        if len(paths) != 1:
            raise RuntimeError(f"Expected one chapter {chapter} DOCX")
        path = paths[0]
        existing = client.get("/api/v1/source-documents").json().get("items", []) if args.resume else []
        saved = next((x for x in existing if x["filename"] == path.name), None)
        uploaded = (client.get("/api/v1/source-documents/" + saved["source_document_id"]).json() if saved else
                    post("/source-documents/uploads", files={"file": (path.name, path.read_bytes(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}))
        source_id = uploaded["source_document_id"]
        source = uploaded["source_document"]
        scope = generation_scope(uploaded, sections)
        if saved and uploaded.get("confirmation"):
            # Reject before creating any revision or generation job. A resumed
            # full chapter must never be mistaken for a new section generation.
            verify_confirmation_scope(uploaded, scope, resume=True)
        resume_provenance = None
        if saved and args.mode == "live" and uploaded.get("qmd"):
            # Never silently relabel a local QMD as a successful GPT run, and
            # never overwrite teacher edits merely to repair acceptance state.
            resume_provenance = verified_live_qmd_resume(output / "materials", uploaded, settings.gpt_model)
        confirmed = uploaded if uploaded.get("confirmation") else post(f"/source-document-versions/{source_id}/confirm-outline", {
            "chapter_ids": scope["chapter_ids"], "include_full_text": scope["include_full_text"],
            "course_title": "经济数据分析", "chapter_title": path.stem.replace("_", " · "),
            "audience": "本科生", "learning_objectives": ["理解教材知识并通过实验与测验巩固"]})
        verify_confirmation_scope(confirmed, scope)
        baseline = build_qmd(SourceDocument.model_validate(source),
                             DirectoryConfirmation.model_validate(confirmed["confirmation"]))
        expected_anchors = [block.source_anchor for block in baseline.blocks]
        expected_ids = [block.block_id for block in baseline.blocks]
        entry = {"chapter": chapter, "filename": path.name, "source_document_id": source_id,
                 "source_sha256": source["source_sha256"],
                 "generation_scope": {**scope, "source_total_blocks": len(source["blocks"]),
                                      "selected_source_blocks": len(baseline.blocks)},
                 "summary": {k: v for k, v in source["summary"].items() if k != "table_of_contents"},
                 "warnings": source["warnings"], "jobs": []}
        report["samples"].append(entry)
        if chapter == 6:
            reference = json.loads((ROOT / "artifacts/chapter6-inspection/summary.json").read_text(encoding="utf-8"))
            entry["matches_existing_inspection"] = all([
                source["source_sha256"] == reference["source_sha256"],
                source["summary"]["main_document_paragraphs"] == reference["main_document_paragraphs"],
                source["summary"]["tables"] == reference["top_level_tables"],
                source["summary"]["media_files"] == reference["media_files"],
                source["summary"]["preserved_math_objects"] == reference["native_math_objects"],
                source["summary"]["non_whitespace_extracted_characters"] == reference["non_whitespace_extracted_characters"]])
            assert entry["matches_existing_inspection"]
        result = None
        for operation in ("word_to_qmd", "qmd_to_resources"):
            if saved and operation == "word_to_qmd" and uploaded.get("qmd"):
                result = uploaded
                entry["resumed_qmd"] = True
                if resume_provenance:
                    entry["resumed_qmd_provenance"] = resume_provenance
                continue
            submitted = post("/generation-jobs", {"source_version_id": source_id, "operation": operation,
                             "dry_run": args.mode != "live", "requested_outputs": ["interactive_content", "experiment", "quiz"]})
            # TestClient waits for application BackgroundTasks; the HTTP app
            # itself returns 202 immediately and the UI polls this same route.
            job = client.get(f"/api/v1/generation-jobs/{submitted['job_id']}").json()
            entry["jobs"].append(job)
            (output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            if job["status"] != "succeeded":
                raise RuntimeError(f"Chapter {chapter} {operation}: {job.get('error_code')} (see report.json)")
            result = client.get(f"/api/v1/generation-jobs/{submitted['job_id']}/result").json()
        assert result is not None
        assert [b["block_id"] for b in result["qmd"]["blocks"]] == expected_ids
        assert [b["source_anchor"] for b in result["qmd"]["blocks"]] == expected_anchors
        edited = post(f"/chapters/{confirmed['chapter_id']}/revisions", {
            "blocks": result["blocks"], "chapter_title": path.stem.replace("_", " · "),
            "learning_objectives": ["理解教材知识", "教师验收：核对来源与交互资源"],
            "expected_head_revision_id": result["head_revision_id"]})
        entry["teacher_revision_id"] = edited["revision_id"]
        entry["qmd_blocks"] = len(result["qmd"]["blocks"])
        entry["resources"] = len(result["resources"])
        (output / f"chapter-{chapter}.qmd").write_text(edited["qmd_text"], encoding="utf-8")
        # Recreate the store from disk, validating restart recovery of the edit.
        from app.qmd import QmdStore
        restored = QmdStore(settings.qmd_storage_dir).get(source_id)
        entry["restart_recovered"] = restored["head_revision_id"] == edited["revision_id"]
        assert entry["restart_recovered"]
        (output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"chapter": chapter, "source_id": source_id, "qmd_blocks": entry["qmd_blocks"],
                          "resources": entry["resources"], "restart_recovered": True}), flush=True)
    client.close()
    if args.serve_port:
        import uvicorn
        print(f"Acceptance UI: http://127.0.0.1:{args.serve_port}/teacher/#upload", flush=True)
        uvicorn.run(app, host="127.0.0.1", port=args.serve_port, log_level="warning")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--materials", default=str(Path.home() / "Desktop/教材文件夹"))
    parser.add_argument("--output", default=str(ROOT / "artifacts/qmd-acceptance"))
    parser.add_argument("--chapter", type=int, nargs="+", default=[6, 8])
    parser.add_argument("--sections", nargs="+", help="Generate only these numbered section subtrees, in source order (requires one --chapter)")
    parser.add_argument("--mode", choices=["local", "live"], default="local")
    parser.add_argument("--serve-port", type=int)
    parser.add_argument("--resume", action="store_true", help="Resume latest matching source and cached failed chunks")
    run(parser.parse_args())
