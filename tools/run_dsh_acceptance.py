"""Opt-in live teacher-to-student acceptance, with resumable local evidence.

python tools/run_dsh_acceptance.py --live
python tools/run_dsh_acceptance.py --live --resume artifacts/dsh-fullflow-...
Calls real DSH, speech and video models. Publishes only to its isolated database.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "backend/tests")]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True)
    parser.add_argument("--resume", type=Path)
    parser.add_argument("--refresh-browser", action="store_true", help="Recheck browser UI while reusing generated artifacts")
    parser.add_argument("--port", type=int, default=8137)
    args = parser.parse_args()
    folder = args.resume.resolve() if args.resume else ROOT / "artifacts" / datetime.now().strftime("dsh-fullflow-%Y%m%d-%H%M%S")
    if not folder.is_relative_to(ROOT / "artifacts") or not folder.name.startswith("dsh-fullflow-"):
        parser.error("Acceptance data must stay under artifacts/dsh-fullflow-*")
    folder.mkdir(parents=True, exist_ok=True)
    # Load settings without importing the launcher or changing its running service.
    for line in (ROOT / "backend/.env").read_text(encoding="utf-8-sig").splitlines():
        if line.strip() and not line.lstrip().startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))
    os.environ.update(JINKE_MODEL_TRANSPORT="dsh", JINKE_TOOL_TRANSPORT="dsh", JINKE_MEDIA_TRANSPORT="bl")
    report_path = folder / "report.json"
    report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.exists() else {
        "started_at": datetime.now().isoformat(), "isolated": True, "stages": {}}
    lock = threading.Lock()
    if args.refresh_browser:
        report["stages"].pop("browser", None)

    def save():
        with lock:
            report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    def stage(name, function):
        previous = report["stages"].get(name) or {}
        if previous.get("status") == "passed":
            print(f"REUSE {name}", flush=True)
            return previous["result"]
        print(f"START {name}", flush=True)
        report["stages"][name] = {"status": "running", "started_at": datetime.now().isoformat()}
        save()
        started = time.monotonic()
        try:
            result = function()
            report["stages"][name].update(status="passed", result=result)
            return result
        except Exception as exc:
            import traceback
            report["stages"][name].update(status="failed", error=str(exc)[:1600], traceback=traceback.format_exc()[-5000:])
            print(f"FAIL {name}: {exc}", flush=True)
            return None
        finally:
            report["stages"][name]["seconds"] = round(time.monotonic() - started, 2)
            save()
            print(f"END {name}: {report['stages'][name]['status']}", flush=True)

    import httpx
    import uvicorn
    from fastapi.responses import FileResponse
    from sqlalchemy import select
    from app.config import Settings
    from app.main import create_app
    from app.models import Base, Tenant, UserAccount, TenantMember
    from app.security import hash_password
    from test_qmd_api import sample_docx

    url = f"http://127.0.0.1:{args.port}"
    settings = Settings(database_url="sqlite:///" + (folder / "acceptance.db").as_posix(),
        qmd_storage_dir=str(folder / "materials"), media_storage_dir=str(folder / "media"),
        ocr_queue_dir=str(folder / "ocr"), allowed_origins=[url], credentials_path=None,
        video_model="wan2.6-t2v", video_size="1280*720", content_review_rules_path=None,
        portal_environment_label="DSH 全流程隔离验收", openai_api_key=None, deepseek_api_key=None)
    app = create_app(settings)
    Base.metadata.create_all(app.state.engine)
    with app.state.session_factory() as db:
        if not db.scalar(select(Tenant).where(Tenant.id == settings.tenant_id)):
            db.add(Tenant(id=settings.tenant_id, name="DSH 隔离验收", status="active"))
            db.flush()
        for role in ("teacher", "student"):
            name = "acceptance_" + role
            if db.scalar(select(UserAccount).where(UserAccount.login_name == name)):
                continue
            user = UserAccount(tenant_id=settings.tenant_id, login_name=name,
                password_hash=hash_password("Teacher123Safe"), status="active", must_set_password=False)
            db.add(user)
            db.flush()
            db.add(TenantMember(tenant_id=settings.tenant_id, user_id=user.id, role=role,
                display_name=name, status="active"))
        db.commit()

    @app.get("/__acceptance__/preview")
    def preview():
        return FileResponse(folder / "courseware.html", media_type="text/html")

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=args.port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        if not thread.is_alive():
            raise RuntimeError("Isolated acceptance server failed to start")
        time.sleep(.1)
    assert server.started
    client = httpx.Client(base_url=url, timeout=1600)
    print(f"REPORT {report_path}", flush=True)

    def checked(response):
        assert response.status_code in (200, 201, 202), f"HTTP {response.status_code}: {response.text[:1200]}"
        return response.json()

    def post(path, body=None, *, files=None):
        response = client.post("/api/v1" + path, **({"files": files} if files else {"json": body or {}}),
            headers={"Origin": url, "X-CSRF-Token": client.headers.get("X-CSRF-Token", ""),
                     "Idempotency-Key": str(uuid4())})
        return checked(response)

    def get(path):
        return checked(client.get("/api/v1" + path))

    try:
        post("/auth/login", {"login_name": "acceptance_teacher", "password": "Teacher123Safe", "requested_portal": "teacher"})
        client.headers["X-CSRF-Token"] = get("/auth/me")["csrf_token"]

        def upload():
            uploaded = post("/source-documents/uploads", files={"file": ("时间序列样章.docx", sample_docx(),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document")})
            source_id = uploaded["source_document_id"]
            post(f"/source-document-versions/{source_id}/confirm-outline", {"chapter_ids": [], "include_full_text": True,
                "course_title": "DSH 全流程验收课程", "chapter_title": "时间序列预测",
                "learning_objectives": ["使用过去观测计算移动平均", "解释平滑参数与预测误差"]})
            return {"source_id": source_id, "parse_summary": uploaded.get("parse_result", {}).get("summary")}
        source = stage("upload_and_confirm", upload)
        assert source, "Cannot continue without source"
        source_id = source["source_id"]

        def generation(operation):
            job = post("/generation-jobs", {"source_version_id": source_id, "operation": operation, "preset_id": "undergrad-intro"})
            deadline = time.monotonic() + 1800
            while time.monotonic() < deadline:
                current = get(f"/generation-jobs/{job['job_id']}")
                report["current_job"] = current
                save()
                if current["status"] in {"succeeded", "failed", "cancelled"}:
                    assert current["status"] == "succeeded", json.dumps(current, ensure_ascii=False)
                    return current
                time.sleep(2)
            raise RuntimeError("Generation exceeded 30 minute acceptance limit")
        text_result = stage("word_to_qmd", lambda: generation("word_to_qmd"))

        def video():
            checkpoint = folder / "video-api-result.json"
            body = {"mode": "direction", "direction": "制作五秒简洁教学动画：一条波动数据曲线逐点出现，随后出现更平滑的移动平均曲线；保持两条曲线清楚可辨，不显示公式和文字。", "size": "1280*720"}
            headings = [b for b in get(f"/source-documents/{source_id}")["blocks"] if b["block_type"] == "heading"]
            if headings:
                body["section_block_id"] = next((b["block_id"] for b in headings if "移动平均" in str(b["content"])), headings[0]["block_id"])
            if checkpoint.exists():
                result = json.loads(checkpoint.read_text(encoding="utf-8"))
            else:
                existing = [json.loads(p.read_text(encoding="utf-8")) for p in (folder / "media").glob("*.json")]
                existing = [m for m in existing if m.get("source_document_id") == source_id and m.get("task_id")]
                if existing:
                    assert len(existing) == 1, "Multiple existing tasks: select the saved result before proceeding"
                    meta = existing[0]
                    result = {**meta, "url": app.state.media_store.url(meta["digest"], source_id),
                              "plan": {"recovered_existing_media": True}, "reused": True}
                else:
                    result = post(f"/source-documents/{source_id}/videos", body)
                    assert result["plan"]["planned"] is True, result["plan"]
                checkpoint.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            assert result["task_id"] and result["bytes"] > 10000
            media = client.get(result["url"])
            assert media.status_code == 200 and media.headers["content-type"].startswith("video/mp4"), f"Teacher video stream returned {media.status_code}: {media.text[:200] if media.status_code != 200 else ''}"
            target = folder / "teaching-video.mp4"
            target.write_bytes(media.content)
            probe = subprocess.run([str(ROOT / ".tools/ffmpeg/bin/ffprobe.exe"), "-v", "error", "-select_streams", "v:0",
                "-show_entries", "stream=width,height,codec_name:format=duration", "-of", "json", str(target)],
                capture_output=True, text=True, check=True)
            actual = json.loads(probe.stdout)
            assert actual["streams"][0]["width"] == 1280 and actual["streams"][0]["height"] == 720
            partial = client.get(result["url"], headers={"Range": "bytes=0-1023"})
            assert partial.status_code == 206 and len(partial.content) == 1024
            return {**result, "probe": actual, "teacher_stream": True, "range_requests": True}

        with ThreadPoolExecutor(max_workers=1) as executor:
            video_future = executor.submit(stage, "video", video)
            resources = stage("qmd_to_resources", lambda: generation("qmd_to_resources")) if text_result else None
            video_result = video_future.result()

        def narration():
            listing = get(f"/source-documents/{source_id}/narration-sections")
            section = next((entry for entry in listing["items"] if "移动平均" in entry["title"]), listing["items"][0])
            assert listing["tts_ready"]
            existing = section.get("narration") or {}
            if existing.get("narration_id"):
                record = get(f"/narrations/{existing['narration_id']}")["narration"]
            else:
                record = {}
            if record.get("scenes"):
                print("REUSE saved narration scenes; dubbing missing sentences only", flush=True)
                post(f"/narrations/{record['id']}/dub")
                job = None
            else:
                job = post(f"/source-documents/{source_id}/narrations", {
                    "section_block_ids": [section["section_block_id"]], "style": "concept", "minutes": 2})
            deadline = time.monotonic() + 1800
            while job and time.monotonic() < deadline:
                current = get(f"/narration-jobs/{job['job_id']}")
                report["narration_job"] = current
                save()
                if current["status"] in {"succeeded", "failed"}:
                    assert current["status"] == "succeeded", current
                    break
                time.sleep(2)
            if job and time.monotonic() >= deadline:
                raise RuntimeError("Narration exceeded acceptance limit")
            section = next(entry for entry in get(f"/source-documents/{source_id}/narration-sections")["items"]
                           if entry["section_block_id"] == section["section_block_id"])
            record = get(f"/narrations/{section['narration']['narration_id']}")["narration"]
            sentences = [sentence for scene in record["scenes"] for sentence in scene["sentences"]]
            assert sentences and all(s.get("audio_hash") and s.get("duration_ms", 0) > 0 for s in sentences)
            first = client.get(f"/api/v1/narrations/{record['id']}/audio/{sentences[0]['audio_hash']}")
            assert first.status_code == 200 and len(first.content) > 1000
            (folder / "narration-first-sentence.mp3").write_bytes(first.content)
            post(f"/narrations/{record['id']}/confirm")
            return {"narration_id": record["id"], "section": section["title"], "scene_count": len(record["scenes"]),
                    "sentence_count": len(sentences), "duration_ms": sum(s["duration_ms"] for s in sentences),
                    "all_sentences_dubbed": True, "teacher_audio": True, "confirmed": True}
        narration_result = stage("narration", narration) if text_result else None
        def teaching_video():
            job=post(f"/source-documents/{source_id}/teaching-video-jobs",{"narration_id":narration_result["narration_id"]})
            deadline=time.monotonic()+1000
            while time.monotonic()<deadline:
                job=get(f"/teaching-video-jobs/{job['job_id']}")
                if job["status"] in {"succeeded","failed"}:
                    assert job["status"]=="succeeded",job
                    result=job["result"]
                    data=client.get(result["url"])
                    assert data.status_code==200
                    target=folder/"narrated-teaching-video.mp4";target.write_bytes(data.content)
                    from app.teaching_video_render import probe
                    info=probe(target)
                    assert any(s["codec_type"]=="audio" for s in info["streams"])
                    assert 60<=float(info["format"]["duration"])<=120
                    return {**result,"job_id":job["job_id"],"probe":info}
                time.sleep(2)
            raise RuntimeError("教学视频合成超过验收等待时间")
        teaching_result=stage("teaching_video",teaching_video) if narration_result else None
        if teaching_result:
            video_result=teaching_result
        prior_release = (report["stages"].get("publication_and_streams") or {}).get("result") or {}
        if (video_result and prior_release.get("video_digest")!=video_result["digest"]) or (narration_result and not prior_release.get("student_audio")):
            report["stages"].pop("publication_and_streams", None)
            report["stages"].pop("browser", None)

        def publication():
            from app.qmd import QmdBlock
            item = app.state.qmd_store.get(source_id)
            evidence = (item.get("resources") or {}).get("generation_evidence") or {}
            assert evidence["final_review_report"]["verdict"] == "pass"
            assert evidence["execution_report"]["passed"]
            # Attach the generated video through the same revision API used by the teacher UI.
            video_id="acceptance-teaching-video" if teaching_result else "acceptance-video"
            if video_result and not any(b.block_id == video_id for b in item["qmd"].blocks):
                body = {"expected_head_revision_id": item["head_revision_id"],
                    "blocks": [b.model_dump(mode="json") for b in item["qmd"].blocks] + [{
                        "block_id": video_id, "block_type": "video", "content": {
                            "media_digest": video_result["digest"], "caption": "移动平均教学讲解（含语音）"}}]}
                post(f"/chapters/{item['chapter_id']}/revisions", body)
            blockers = get(f"/source-documents/{source_id}/publication")["review_blockers"]
            assert all(b["id"] == "teacher_changes" for b in blockers), blockers
            release = post(f"/source-documents/{source_id}/publish", {"public": True,
                "acknowledged_review_items": [b["id"] for b in blockers]})
            assert release["status"] == "published" and release["interactive_ready"]
            export = client.get(f"/api/v1/source-documents/{source_id}/export-html?profile=student")
            assert export.status_code == 200
            (folder / "courseware.html").write_text(export.text, encoding="utf-8")
            with httpx.Client(base_url=url, timeout=30) as student:
                checked(student.post("/api/v1/auth/login", json={"login_name": "acceptance_student", "password": "Teacher123Safe", "requested_portal": "student"}, headers={"Origin": url}))
                content = checked(student.get(f"/api/v1/courses/{release['course_id']}/content", params={"scene": "gongkai", "version": release["version"]}))
                interactive = content["interactive"]
                assert interactive["resources"]
                if narration_result:
                    assert interactive["narrations"]
                    sentence = interactive["narrations"][0]["scenes"][0]["sentences"][0]
                    audio = student.get(f"/api/v1/courses/{release['course_id']}/narration-audio/{sentence['audio_hash']}", params={"scene": "gongkai", "version": release["version"]})
                    assert audio.status_code == 200 and len(audio.content) > 1000
                if video_result:
                    video_block = next(b for section in content["sections"] for b in section["blocks"] if b["type"] == "video" and video_result["digest"] in b["url"])
                    media = student.get(video_block["url"], params={"scene": "gongkai", "version": release["version"]}, headers={"Range": "bytes=0-1023"})
                    assert media.status_code == 206
            (folder / "published-content.json").write_text(json.dumps(content, ensure_ascii=False, indent=2), encoding="utf-8")
            return {**release, "student_content": True, "student_audio": bool(narration_result),
                    "student_video": bool(video_result), "video_digest":video_result["digest"] if video_result else None,
                    "resource_count": len(interactive["resources"])}
        published = stage("publication_and_streams", publication) if resources else None
        if (folder / "courseware.html").exists():
            from verify_dsh_browser import verify
            stage("browser", lambda: verify(url, folder, client.cookies, published, source_id))
        report["finished_at"] = datetime.now().isoformat()
        report["scope"] = "Word 样章：课件、互动、讲解配音、Wan 素材、带声音字幕的完整教学 MP4、隔离发布与教师学生浏览器使用"
        if (folder / "ocr-check.json").exists():
            report["additional_checks"] = {"scan_ocr": json.loads((folder / "ocr-check.json").read_text(encoding="utf-8"))}
        report["status"] = "passed" if all(s["status"] == "passed" for s in report["stages"].values()) else "failed"
        save()
        print(json.dumps({"status": report["status"], "report": str(report_path),
                          "stages": {name: s["status"] for name, s in report["stages"].items()}}, ensure_ascii=False), flush=True)
        return 0 if report["status"] == "passed" else 1
    finally:
        client.close()
        server.should_exit = True
        thread.join(timeout=25)
        app.state.engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
