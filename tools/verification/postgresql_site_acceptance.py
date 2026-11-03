"""Explicit synthetic PostgreSQL site acceptance against a real running web process.

This does not call a model, TTS or video supplier. ``seed`` must run while the
isolated site is stopped; it writes labelled fixture outputs instead of claiming
they were generated. ``http`` and ``browser`` use the deployed HTTP application.
Credentials remain in a private file, outside reports and the source tree.
"""
from __future__ import annotations

import argparse
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
from types import SimpleNamespace
from urllib.parse import urlencode, urlsplit
from uuid import uuid4
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

HTML = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<title>PostgreSQL 合成部署验收</title><link rel="stylesheet" href="assets/lesson.css">
</head><body><main><section id="section-one"><h2>1.1 平均数</h2>
<p>这是明确标注的合成验收内容，用于检查部署、读取和资源访问。</p>
<p>平均数等于观测值之和除以观测数量。</p>
<textarea id="code">print(sum([2, 4, 6]) / 3)</textarea><button id="run">运行 Python</button>
<pre id="result">尚未运行</pre></section></main><script src="assets/lesson.js"></script></body></html>"""
JS = """document.querySelector('#run').onclick=()=>{
 document.querySelector('#result').textContent='运行中';
 const worker=new Worker('assets/python-worker.js');
 worker.onmessage=e=>{document.querySelector('#result').textContent=e.data;worker.terminate();};
 worker.onerror=e=>{document.querySelector('#result').textContent='ERROR: '+e.message;worker.terminate();};
 worker.postMessage({code:document.querySelector('#code').value,
   indexURL:new URL('assets/pyodide/v0.27.7/full/',document.baseURI).href});
};"""
WORKER = """self.onmessage=async e=>{try{
 importScripts(e.data.indexURL+'pyodide.js');
 const output=[];const py=await loadPyodide({indexURL:e.data.indexURL,stdout:s=>output.push(s)});
 await py.runPythonAsync(e.data.code);postMessage(output.join('\\n'));
}catch(e){postMessage('ERROR: '+String(e));}};"""


def write_json(path, value, *, private=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    if private:
        path.chmod(0o600)


def document_bytes():
    from docx import Document
    document = Document()
    document.add_heading("第1章 合成验收教材", 1)
    document.add_heading("1.1 平均数", 2)
    document.add_paragraph("平均数等于观测值之和除以观测数量。这是合成数据。")
    stream = BytesIO()
    document.save(stream)
    return stream.getvalue()


def isolated_settings(args):
    from app.config import Settings
    from sqlalchemy.engine import make_url
    settings = Settings()
    url = make_url(settings.database_url)
    data = Path(args.data_root).resolve()
    if url.get_backend_name() != "postgresql" or "acceptance" not in (url.database or ""):
        raise ValueError("Only an explicitly named acceptance PostgreSQL database is allowed")
    if "acceptance" not in str(data) or Path(settings.qmd_storage_dir).resolve() != data / "materials":
        raise ValueError("Explicit isolated acceptance data root and settings must match")
    if settings.document_storage != "json":
        raise ValueError("This first-deployment fixture exercises the supported JSON document mode")
    return settings, data


def seed(args):
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import sessionmaker
    from app.models import TenantMember, UserAccount
    from app.security import hash_password
    from app.qmd import DirectoryConfirmation, QmdBlock, QmdStore, parse_source
    from app import word_authoring as wa
    from app.word_course_bridge import prepare_course
    from app.generation_queue import JobRepository
    from app.media_store import MediaStore
    from app.narration_store import NarrationStore
    from app.narration import _section_entries

    settings, data = isolated_settings(args)
    state_path = data / ".postgres-site-fixture.json"
    if state_path.exists() or Path(args.credentials).exists():
        raise ValueError("Fixture already exists; use http/browser verification instead of reseeding")
    engine = create_engine(settings.database_url)
    auth = {}
    actors = {}
    with sessionmaker(engine)() as db:
        for name, role in [("fixture.teacher", "teacher"), ("fixture.other", "teacher"),
                           ("fixture.student", "student"), ("fixture.outsider", "student")]:
            if db.scalar(select(UserAccount).where(UserAccount.login_name == name)):
                raise ValueError("Fixture account already exists; refusing overwrite")
            password = "Fixture-" + secrets.token_urlsafe(20) + "9aA"
            user = UserAccount(tenant_id=settings.tenant_id, login_name=name,
                               password_hash=hash_password(password), status="active", must_set_password=False)
            db.add(user)
            db.flush()
            member = TenantMember(tenant_id=settings.tenant_id, user_id=user.id, role=role,
                                  display_name="合成验收 " + name, status="active")
            db.add(member)
            db.flush()
            actors[name] = SimpleNamespace(id=member.id, tenant_id=member.tenant_id)
            auth[name] = {"login_name": name, "password": password, "role": role, "member_id": member.id}
        db.commit()
    write_json(args.credentials, auth, private=True)
    materials = data / "materials"
    store = QmdStore(materials, load_jobs=False)
    word = wa.WordAuthoringStore(materials / "word-authoring")
    media = MediaStore(data / "media")
    narration = NarrationStore(data / "narration", load_jobs=False)
    actor = actors["fixture.teacher"]
    raw = document_bytes()
    rows = []
    # Each fixture has separate Word bytes to preserve source identity.
    for with_video in (False, True):
        document = BytesIO(raw)
        with ZipFile(document, "a") as archive:
            archive.comment = b"synthetic-video" if with_video else b"synthetic-no-video"
        source_raw = document.getvalue()
        source = parse_source(source_raw, "synthetic-video.docx" if with_video else "synthetic-no-video.docx")
        store.add(source, source_raw, actor)
        source_id = source.source_document_id
        store.confirm(source_id, DirectoryConfirmation(selected_node_ids=[], include_full_text=True,
            course_title="PostgreSQL 合成部署验收", chapter_title="带讲解的合成课程" if with_video else "无视频直接发布",
            audience="合成学生", learning_objectives=["验证平均数"] ))
        item = store.get(source_id)
        job = wa._prepare(word, store, item, actor, wa.CreateWordJob(source_document_id=source_id))
        output = word.workspace(job) / "output"
        (output / "site/assets").mkdir(parents=True)
        (output / "site/index.html").write_text(HTML, encoding="utf-8")
        (output / "site/assets/lesson.css").write_text("body{font:18px sans-serif;background:#f8faf9;color:#24352d;padding:32px}main{max-width:900px;margin:auto}textarea{display:block;width:95%;height:100px}button{padding:10px 24px}", encoding="utf-8")
        (output / "site/assets/lesson.js").write_text(JS, encoding="utf-8")
        (output / "site/assets/python-worker.js").write_text(WORKER, encoding="utf-8")
        shutil.copytree(ROOT / "web/vendor/pyodide", output / "site/assets/pyodide")
        lesson = BytesIO(source_raw)
        with ZipFile(lesson,"a") as archive:
            archive.comment = b"synthetic-made-lesson-distinct-from-upload"
        (output / "lesson.docx").write_bytes(lesson.getvalue())
        (output / "labs").mkdir()
        (output / "labs/experiment.py").write_text("print(sum([2, 4, 6]) / 3)\n", encoding="utf-8")
        word.update(job, status="succeeded", stage="complete", progress=100, detail="人工构建的合成验收成果；未调用供应商",
                    review={"verdict":"pass", "issues":[], "synthetic_fixture":True},
                    declared_artifacts=[{"kind":"lesson","path":"lesson.docx"},
                        {"kind":"site","path":"site/index.html"},{"kind":"labs","path":"labs"}])
        wa._refresh_artifacts(word, job, {})
        prepare_course(store, word, job, actor)
        row = {"source_id":source_id,"job_id":job["job_id"],"with_video":with_video}
        if with_video:
            temp = data / ".synthetic-media"
            temp.mkdir()
            subprocess.run(["ffmpeg","-y","-f","lavfi","-i","color=c=teal:s=320x180:r=15",
                "-f","lavfi","-i","sine=frequency=440:sample_rate=44100","-t","2",
                "-c:v","libx264","-pix_fmt","yuv420p","-c:a","aac",str(temp / "sample.mp4")],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            subprocess.run(["ffmpeg","-y","-f","lavfi","-i","sine=frequency=440:sample_rate=44100",
                "-t","2",str(temp / "sample.mp3")],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            video = media.save((temp / "sample.mp4").read_bytes(),suffix=".mp4",meta={
                "fixture":True,"source_document_id":source_id})
            audio = (temp / "sample.mp3").read_bytes()
            audio_hash = hashlib.sha256(audio).hexdigest()
            (narration.audio_dir / (audio_hash + ".mp3")).write_bytes(audio)
            item = store.get(source_id)
            entry = _section_entries(item)[0]
            section = entry["section_block_id"]
            item["qmd"] = item["qmd"].model_copy(update={"blocks":[*item["qmd"].blocks,
                QmdBlock(block_id="synthetic-section-video",block_type="video",origin="teacher",
                    source_anchor=["teacher:synthetic"],content={"media_digest":video["digest"],
                    "caption":"合成测试视频（纯色与测试音）","section_block_id":section})]})
            store.new_revision(item,"synthetic_video_attached")
            narration.save({"id":"nar_"+uuid4().hex,"tenant_id":actor.tenant_id,"owner_id":actor.id,
                "source_document_id":source_id,"section_block_id":section,"section_title":entry["title"],
                "content_fingerprint":entry["fingerprint"],"status":"ready","scenes":[{
                "id":"synthetic-scene","title":"合成测试讲解","layout":"statement",
                "elements":[{"id":"text","kind":"text","text":"平均数是观测值之和除以数量。"}],
                "sentences":[{"id":"synthetic-sentence","caption":"合成测试音","speak":"合成测试音",
                "audio_hash":audio_hash,"duration_ms":2000,"actions":[],"timing":[]}]}]})
            row.update(video_digest=video["digest"], audio_hash=audio_hash)
        # Only terminal jobs enter the queue; fixture setup cannot trigger a paid run.
        JobRepository(engine).save("word", word.root, job, importing=True)
        rows.append(row)
    state = {"fixture":"postgresql-site-acceptance-v1","sources":rows,"synthetic_outputs":True}
    write_json(state_path,state)
    write_json(Path(args.output)/"seed.json",state)
    engine.dispose()


class Client:
    def __init__(self, base, auth):
        import httpx
        self.http = httpx.Client(base_url=base,timeout=30,trust_env=False)
        self.origin = base
        response = self.http.post("/api/v1/auth/login",json={"login_name":auth["login_name"],
            "password":auth["password"],"requested_portal":auth["role"]},headers={"Origin":base})
        assert response.status_code == 200, ("login",auth["role"],response.status_code)
        self.csrf = self.http.get("/api/v1/auth/me").json()["csrf_token"]

    def get(self,path):
        return self.http.get(path if path.startswith("/api/") else "/api/v1"+path)

    def post(self,path,body=None,*,files=None):
        return self.http.post("/api/v1"+path,headers={"Origin":self.origin,"X-CSRF-Token":self.csrf,
            "Idempotency-Key":str(uuid4())},**({"files":files} if files else {"json":body or {}}))


def ok(response):
    assert response.status_code in (200,201,202), (response.status_code,response.text[:500])
    return response.json()


def verify_http(args):
    import httpx
    settings,data = isolated_settings(args)
    state_path = data / ".postgres-site-fixture.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    auth = json.loads(Path(args.credentials).read_text(encoding="utf-8"))
    clients = {name:Client(args.base,value) for name,value in auth.items()}
    teacher,other,pupil,outsider = [clients["fixture."+name] for name in ("teacher","other","student","outsider")]
    checks = []
    try:
        for name,client in clients.items():
            expected = auth[name]["role"]
            identity = ok(client.get("/auth/me"))
            assert identity["role"] == expected
        checks.append("actual_http_teacher_student_logins")
        assert teacher.get("/admin/members").status_code == 403
        assert pupil.get("/source-documents").status_code == 403
        assert httpx.get(args.base+"/api/v1/source-documents",trust_env=False).status_code == 401
        checks.append("role_and_anonymous_isolation")
        if not args.read_only:
            uploaded = ok(teacher.post("/source-documents/uploads",files={"file":("acceptance-upload.docx",
                document_bytes(),"application/vnd.openxmlformats-officedocument.wordprocessingml.document")}))
            source_id = uploaded["source_document_id"]
            confirmed = ok(teacher.post(f"/source-document-versions/{source_id}/confirm-outline",{
                "chapter_ids":[row["id"] for row in uploaded["parse_result"]["chapters"]],
                "include_full_text":True,"course_title":"HTTP上传确认","chapter_title":"合成章节",
                "audience":"合成学生","learning_objectives":["上传确认"]}))
            assert confirmed["chapter_id"]
            checks.append("actual_http_word_upload_and_scope_confirmation")
            if not state.get("classroom_id"):
                classroom = ok(teacher.post("/classrooms",{"name":"PostgreSQL 合成验收班","term":"2026"}))
                ok(pupil.post("/classroom-join-requests",{"join_code":classroom["join_code"]}))
                state["classroom_id"] = classroom["id"]
                write_json(state_path,state)
        for row in state["sources"]:
            source_id = row["source_id"]
            source = ok(teacher.get(f"/source-documents/{source_id}"))
            assert source["qmd"]["blocks"]
            history = ok(teacher.get(f"/source-documents/{source_id}/revisions"))
            assert len(history["items"]) >= 2
            assert other.get(f"/source-documents/{source_id}").status_code == 404
            assert other.get(f"/word-authoring/jobs/{row['job_id']}/bundle").status_code == 404
            job = ok(teacher.get(f"/word-authoring/jobs/{row['job_id']}"))
            assert job["status"] == "succeeded"
            bundle = teacher.get(f"/word-authoring/jobs/{row['job_id']}/bundle")
            assert bundle.status_code == 200
            with ZipFile(BytesIO(bundle.content)) as archive:
                assert {"lesson.docx","site/index.html","labs/experiment.py"} <= set(archive.namelist())
                assert archive.testzip() is None
            for artifact in ("lesson.docx","labs/experiment.py","site/assets/lesson.css"):
                assert teacher.get(f"/word-authoring/jobs/{row['job_id']}/files/{artifact}").status_code == 200
            teacher_site = ok(teacher.get(f"/source-documents/{source_id}/word-course-preview"))["wordSite"]
            page = teacher.get(teacher_site["url"])
            assert page.status_code == 200 and "data-jinke-preview-runtime" in page.text
            assert "allow-same-origin" not in page.headers["content-security-policy"]
            if not args.read_only and not row.get("publication"):
                row["publication"] = ok(teacher.post(f"/source-documents/{source_id}/publish",{
                    "public":False,"classroom_ids":[state["classroom_id"]]}))
                write_json(state_path,state)
            published = row["publication"]
            query = urlencode({"scene":published["scenes"][0],"version":published["version"]})
            content_path = f"/courses/{published['course_id']}/content?{query}"
            content = ok(pupil.get(content_path))
            assert outsider.get(content_path).status_code == 404
            assert httpx.get(args.base+"/api/v1"+content_path,trust_env=False).status_code == 401
            interactive = content["interactive"]
            assert bool(interactive["narrations"]) == row["with_video"]
            assert pupil.get(interactive["wordSite"]["url"]).status_code == 200
            if row["with_video"]:
                video_path = f"/courses/{published['course_id']}/media/{row['video_digest']}?{query}"
                audio_path = f"/courses/{published['course_id']}/narration-audio/{row['audio_hash']}?{query}"
                for path in (video_path,audio_path):
                    assert pupil.get(path).status_code == 200
                    assert outsider.get(path).status_code == 404
                    assert httpx.get(args.base+"/api/v1"+path,trust_env=False).status_code == 401
                    partial = pupil.http.get("/api/v1"+path,headers={"Range":"bytes=0-63"})
                    assert partial.status_code == 206 and len(partial.content) == 64
                    assert partial.headers["content-range"].startswith("bytes 0-63/")
            if not args.read_only:
                section = content["sections"][0]
                ok(pupil.post(f"/courses/{published['course_id']}/progress?{query}",{
                    "version":published["version"],"completed":section["id"],"resume":section["blocks"][0]["id"]}))
            checks.append("video_publication_read_resources" if row["with_video"] else "no_video_direct_publication_read_resources")
        analytics = ok(teacher.get(f"/classrooms/{state['classroom_id']}/learning-analytics"))
        assert analytics["summary"]["active_learners"] == 1
        assert len(ok(teacher.get("/teacher/published-courses"))["items"]) == 2
        checks.extend(["draft_history_and_complete_bundle","class_membership_resource_isolation","student_reading_and_teacher_analytics"])
        if not args.read_only:
            write_json(state_path,state)
        write_json(Path(args.output)/("http-read-only.json" if args.read_only else "http.json"),{
            "passed":True,"base":args.base,"database":"postgresql","checks":checks,
            "supplier_calls":0,"synthetic_outputs":True,"real_generation_accepted":False})
    finally:
        for client in clients.values():
            client.http.close()


def browser(args):
    from playwright.sync_api import sync_playwright
    _,data = isolated_settings(args)
    state = json.loads((data/".postgres-site-fixture.json").read_text(encoding="utf-8"))
    auth = json.loads(Path(args.credentials).read_text(encoding="utf-8"))
    row = next(row for row in state["sources"] if row["with_video"])
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True,args=["--no-sandbox","--autoplay-policy=no-user-gesture-required"])
        ctx = browser.new_context(viewport={"width":1280,"height":900})
        requests = []
        ctx.on("request",lambda request:requests.append(request.url))
        auth_data = auth["fixture.student"]
        response = ctx.request.post(args.base+"/api/v1/auth/login",data={
            "login_name":auth_data["login_name"],"password":auth_data["password"],"requested_portal":"student"},
            headers={"Origin":args.base})
        assert response.status == 200
        published = row["publication"]
        query = urlencode({"scene":published["scenes"][0],"version":published["version"]})
        content = ctx.request.get(args.base+f"/api/v1/courses/{published['course_id']}/content?{query}").json()
        page = ctx.new_page()
        page.goto(args.base+"/portal-assets/published-lesson.html")
        page.wait_for_function("document.querySelector('#lesson-root')!==null")
        page.evaluate("""async payload=>{
            const m=await import('/portal-assets/word-course-preview.js');
            const r=await import('/portal-assets/word-course-reader.js');
            const root=document.querySelector('#lesson-root');window.readMessages=[];
            window.addEventListener('message',e=>{if(e.data?.source==='jinke-lesson-reader')window.readMessages.push(e.data);});
            root.innerHTML=m.renderWordCoursePreview(payload);m.mountWordCoursePreview(root,payload);r.mountWordCourseReader(root,payload);
        }""",{**content["interactive"],"published":True,"mediaBase":f"/api/v1/courses/{published['course_id']}/media/",
              "mediaQuery":"?"+query,"narrationAudioBase":f"/api/v1/courses/{published['course_id']}/narration-audio/","narrationAudioQuery":"?"+query})
        frame = page.frame_locator("[data-word-course-frame]")
        frame.locator("#run").click()
        frame.locator("#result").filter(has_text="4.0").wait_for(timeout=60000)
        page.wait_for_function("window.readMessages.some(m=>m.type==='read-blocks'&&m.blocks?.some(b=>b.text.includes('平均数')))" )
        frame.locator("[data-jinke-explain]").click()
        page.locator("[data-word-explanation]").wait_for(state="visible")
        video = page.locator("[data-word-explanation-content] video")
        video.evaluate("v=>v.play()")
        video.evaluate("v=>new Promise((resolve,reject)=>{if(v.currentTime>0)return resolve(true);const t=setTimeout(()=>reject(Error('video timeout')),15000);v.addEventListener('timeupdate',()=>{if(v.currentTime>0){clearTimeout(t);resolve(true);}})})")
        page.screenshot(path=str(Path(args.output)/"student-python-explanation.png"),full_page=True)
        foreign = [url for url in requests if urlsplit(url).scheme in {"http","https"} and not url.startswith(args.base+"/")]
        assert not foreign, foreign[:5]
        write_json(Path(args.output)/"browser.json",{"passed":True,"actual_pyodide_result":"4.0",
            "actual_synthetic_mp4_playback":True,"student_word_reader_text_bridge":True,
            "external_http_requests":0,"real_tts_or_video_supplier":False,
            "scope":"real deployed HTTP resources, real browser Python and synthetic media; does not prove generated course quality"})
        browser.close()


def student_route(args):
    """Exercise the built React route and its existing nested course iframe."""
    from playwright.sync_api import sync_playwright
    _,data = isolated_settings(args)
    state = json.loads((data/".postgres-site-fixture.json").read_text(encoding="utf-8"))
    auth = json.loads(Path(args.credentials).read_text(encoding="utf-8"))["fixture.student"]
    row = next(row for row in state["sources"] if row["with_video"])
    published = row["publication"]
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True,args=["--no-sandbox"])
        ctx = browser.new_context(viewport={"width":1440,"height":1000})
        response = ctx.request.post(args.base+"/api/v1/auth/login",data={
            "login_name":auth["login_name"],"password":auth["password"],"requested_portal":"student"},
            headers={"Origin":args.base})
        assert response.status == 200
        page = ctx.new_page()
        page.add_init_script("""window.readerEvents=[];window.addEventListener('message',e=>{
            if(e.data?.source==='jinke-lesson-reader')window.readerEvents.push(e.data);
        });""")
        page.goto(args.base+published["student_url"])
        page.locator(f'a[href*="/kecheng/{published["course_id"]}/ketang"]').first.click()
        published_frame = page.frame_locator(".published-classroom-frame")
        frame = published_frame.frame_locator("[data-word-course-frame]")
        frame.locator("#run").click()
        frame.locator("#result").filter(has_text="4.0").wait_for(timeout=60000)
        page.wait_for_function("window.readerEvents.some(m=>m.type==='read-blocks'&&m.blocks?.some(b=>b.text.includes('平均数')))" )
        reading = page.get_by_role("button",name="开始教材朗读")
        assert reading.is_enabled(), "Real student reading button did not receive readable lesson text"
        frame.locator("[data-jinke-explain]").click()
        published_frame.locator("[data-word-explanation]").wait_for(state="visible")
        published_frame.locator("[data-word-explanation-dialog]").evaluate("""element=>new Promise(resolve=>{
            const check=()=>Number(getComputedStyle(element).opacity)>.99?resolve(true):requestAnimationFrame(check);check();
        })""")
        page.screenshot(path=str(Path(args.output)/"actual-student-route.png"),full_page=True)
        write_json(Path(args.output)/"actual-student-route.json",{"passed":True,
            "overview_to_actual_classroom_route":True,"react_student_build":True,
            "nested_word_pyodide_result":"4.0","reading_button_enabled_from_real_text_bridge":True,
            "explanation_popup":True,"paid_supplier_calls":0,
            "real_audible_tts_verified":False})
        browser.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=["seed","http","browser","student-route"])
    parser.add_argument("--runtime-json","--env-file",dest="env_file",required=True)
    parser.add_argument("--data-root",required=True)
    parser.add_argument("--credentials",required=True)
    parser.add_argument("--output",required=True)
    parser.add_argument("--base",default="http://127.0.0.1:18431")
    parser.add_argument("--read-only",action="store_true")
    args = parser.parse_args()
    if Path(args.env_file).suffix == ".json":
        environment = json.loads(Path(args.env_file).read_text(encoding="utf-8"))
        os.environ.clear()
    else:
        sys.path.insert(0, str(ROOT / "deploy/linux"))
        from run_with_env import read_environment
        environment = read_environment(Path(args.env_file))
    for key,value in environment.items():
        if value is not None:
            os.environ[key] = value
    if urlsplit(args.base).hostname not in {"127.0.0.1","localhost"}:
        parser.error("Only an explicitly isolated loopback HTTP service is allowed")
    Path(args.output).mkdir(parents=True,exist_ok=True)
    {"seed":seed,"http":verify_http,"browser":browser,"student-route":student_route}[args.action](args)
    print(json.dumps({"action":args.action,"passed":True,"supplier_calls":0}))


if __name__ == "__main__":
    main()
