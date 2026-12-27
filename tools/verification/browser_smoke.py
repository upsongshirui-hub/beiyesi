"""Isolated browser checks for real frontend modules, with synthetic boundaries.

No authentication, real lesson data, paid models or production service is used.
This is component integration evidence, not authenticated end-to-end acceptance.
"""
from __future__ import annotations

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import traceback
from urllib.parse import urlsplit
from zipfile import ZipFile

PROJECT = Path(__file__).resolve().parents[2]
SUPPORTED = {"word-authoring", "course-preview", "student-analytics"}
FEATURES = sorted(SUPPORTED | {"textbook-confirmation", "narration-publication"})


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass


def write(root: Path, name: str, content: str) -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def page_html(script: str) -> str:
    return """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>津课隔离组件验收</title>
<link rel="icon" href="data:,">
<link rel="stylesheet" href="/portal-assets/teacher.css">
<link rel="stylesheet" href="/portal-assets/theme-jinke.css">
<link rel="stylesheet" href="/portal-assets/word-authoring.css">
<link rel="stylesheet" href="/portal-assets/word-course-preview.css">
<link rel="stylesheet" href="/portal-assets/narration.css">
<style>body{padding:24px}#page-content{max-width:1300px;margin:auto}
#preview-root{height:80vh;min-height:400px}dialog{max-width:90vw}</style>
</head><body><main id="page-content"></main><dialog id="fixture-dialog"></dialog>
<script type="module">""" + script + "</script></body></html>"


ANALYTICS_SCRIPT = r"""
import {createLearningAnalytics} from '/portal-assets/learning-analytics.js';
const courses=['first','second'].map((id,ci)=>({id,title:'示例课程',version:'v1',
  sections:Array.from({length:ci?13:51},(_,i)=>({id:'s'+i,title:'主题 '+String(i+1).padStart(2,'0')+' · 风险分析与比较实验'}))}));
const sections=courses.flatMap(course=>course.sections.map((section,i)=>({course_id:course.id,course_title:course.title,
  section_id:section.id,title:section.title,completed:i%5===0?10:2,total:10,percent:i%5===0?100:20})));
window.fixtureData={courses:[courses[0]],sections:sections.filter(s=>s.course_id==='first'),checked_at:new Date().toISOString(),
 summary:{members:10,active_learners:10,finished_learners:0,content_completion_rate:37,completed_sections:188,total_sections:510},
 items:[{member_id:'synthetic-student',display_name:'示例同学',student_number:'示例账号',completed:4,total:51,percent:8,
 updated_at:'2026-01-01T08:00:00Z',first_record_at:new Date().toISOString(),current_section:'先修知识',current_course:'示例课程',courses:[{course_id:'first',completed:4}]}]};
window.apiCalls=[];window.scheduled=[];
const view=createLearningAnalytics({content:document.querySelector('#page-content'),
 api:async path=>{window.apiCalls.push(path);return structuredClone(window.fixtureData);},
 pageHead:()=>'',button:(label,action,kind)=>`<button type="button" class="btn ${kind}" data-action="${action}">${label}</button>`,
 icon:()=>'',empty:()=>'',openDialog(){},schedule:(callback,delay)=>{window.scheduled.push({callback,delay});return window.scheduled.length;},cancel(){}});
window.poll=()=>window.scheduled.at(-1).callback();
window.multiple=async()=>{window.fixtureData.courses=courses;window.fixtureData.sections=sections;await view.mount({id:'multi',name:'示例班级'},'');};
window.refresh=()=>view.refresh({manual:true});
await view.mount({id:'single',name:'示例班级'},'');window.fixtureReady=true;
"""


AUTHORING_SCRIPT = r"""
import {createWordAuthoring} from '/portal-assets/word-authoring.js';
const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const job={job_id:'wa_fixture',status:'running',stage:'making',progress:28.4,completed_stages:0,
 artifacts:[{kind:'lesson',path:'lesson.docx'},{kind:'site',path:'site/index.html'}],
 preview_url:'/api/v1/word-authoring/preview/fixture/site/index.html',
 bundle_url:'/api/v1/word-authoring/jobs/wa_fixture/bundle'};
const context={sourceDocumentId:'source_fixture',chapterTitle:'示例教案',wordAuthoringJob:job};
const content=document.querySelector('#page-content'),dialog=document.querySelector('#fixture-dialog');
window.apiCalls=[];window.previewCalls=0;window.notifications=[];
let controller;
const draw=()=>{content.innerHTML=controller.render();controller.bind();};
controller=createWordAuthoring({content,dialog,esc,getContext:()=>context,
 notify:(message,error)=>window.notifications.push({message,error}),
 openDialog:(title,body)=>{dialog.innerHTML=body;dialog.showModal();},
 onPreview:()=>window.previewCalls++,onScope:()=>{},
 update:(patch,redraw=true)=>{Object.assign(context,patch);if(redraw)draw();},
 api:async(path,options)=>{
  window.apiCalls.push({path,method:options?.method||'GET',body:options?.body});
  if(path.endsWith('/capabilities'))return {ready:true};
  if(path.endsWith('/pause'))return {...context.wordAuthoringJob,status:'paused'};
  if(path==='/word-authoring/jobs')return {...context.wordAuthoringJob,status:'running',stage:'making'};
  if(path==='/word-authoring/jobs/wa_fixture')return context.wordAuthoringJob;
  throw Error('Unexpected synthetic API path: '+path);
 }});
window.complete=()=>{controller.stop();context.wordAuthoringJob={...context.wordAuthoringJob,status:'succeeded',stage:'complete',progress:100,completed_stages:3};draw();};
draw();window.fixtureReady=true;
"""


PREVIEW_SCRIPT = r"""
import {renderWordCoursePreview,mountWordCoursePreview} from '/portal-assets/word-course-preview.js';
import {mountWordCourseReader} from '/portal-assets/word-course-reader.js';
window.readerMessages=[];window.positionMessages=[];
window.addEventListener('message',event=>{if(event.data?.source==='jinke-lesson-reader')window.readerMessages.push(event.data);});
const preview={sourceDocumentId:'synthetic-source',chapterTitle:'示例完整网页',
 wordSite:{url:'/api/v1/word-course-assets/AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA/site/index.html',sectionAnchors:{heading:'sec-1',second:'sec-2',map:'sec-map'}},
 blocks:[{block_id:'heading',block_type:'heading',content:'8.1 示例小节'},{block_id:'second',block_type:'heading',content:'8.2 第二个索引章节'}],
 onPosition:id=>window.positionMessages.push(id),
 narrations:[{section_block_id:'heading',section_title:'8.1 示例小节',status:'ready',scenes:[{
 id:'scene-1',title:'示例讲解',layout:'statement',elements:[{id:'statement',kind:'text',text:'这是隔离验收中的示例讲解。'}],sentences:[]}]}]};
const root=document.querySelector('#page-content');root.innerHTML='<div id="preview-root">'+renderWordCoursePreview(preview)+'</div>';
window.cleanupPreview=mountWordCoursePreview(root,preview);
window.cleanupReader=mountWordCourseReader(root,preview);
window.fixtureReady=true;
"""


def prepare(root: Path, feature: str, base: str) -> None:
    # Copy only developer-owned web assets. No backend/data or .env is read.
    shutil.copytree(PROJECT / "web", root / "portal-assets")
    script = {"student-analytics": ANALYTICS_SCRIPT, "word-authoring": AUTHORING_SCRIPT,
              "course-preview": PREVIEW_SCRIPT}[feature]
    write(root, "index.html", page_html(script))
    if feature == "word-authoring":
        bundle = root / "api/v1/word-authoring/jobs/wa_fixture/bundle"
        bundle.parent.mkdir(parents=True, exist_ok=True)
        with ZipFile(bundle, "w") as archive:
            archive.writestr("site/index.html", '<link rel="stylesheet" href="assets/site.css"><h1>示例课程</h1>')
            archive.writestr("site/assets/site.css", "h1{color:#37715d}")
            archive.writestr("README.md", "Synthetic bundle for isolated download verification.")
    if feature == "course-preview":
        prefix = "/api/v1/word-course-assets/" + "A" * 43 + "/"
        runtime = (PROJECT / "web/word-preview-runtime.js").read_text(encoding="utf-8")
        write(root, "preview-runtime.js", runtime.replace("__JINKE_PREVIEW_ASSET_PREFIX__", json.dumps(base + prefix)))
        write(root, prefix.lstrip("/") + "site/index.html", """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<link rel="stylesheet" href="assets/site.css"><script src="/preview-runtime.js"></script></head>
<body><nav><a href="#sec-1">8.1 示例小节</a></nav><main><section id="sec-1"><h2>8.1 示例小节</h2>
<p>这是一段可朗读的示例正文，用于验证原网页中的自然语言提取。</p>
<p>此段说明个体风险与系统性风险的区别。</p><div><h3 id="nested-detail">未编入章节索引的内部标题</h3></div></section>
<section id="sec-map" style="margin-top:900px;padding-top:260px"><h2>目录定位与标题有偏移</h2></section>
<section id="sec-2" style="margin-top:900px"><h2>8.2 第二个索引章节</h2></section><div class="lab"><button id="run-worker">运行本地实验</button><output id="worker-result"></output></div></main>
<script>document.querySelector('#run-worker').onclick=()=>{const worker=new Worker('assets/worker.js');worker.onmessage=event=>{document.querySelector('#worker-result').textContent='Worker 结果：'+event.data;worker.terminate();};worker.postMessage(36);};</script></body></html>""")
        write(root, prefix.lstrip("/") + "site/assets/site.css", "body{font:16px/1.8 sans-serif;padding:24px;color:#243c34}h2{color:#37715d}")
        write(root, prefix.lstrip("/") + "site/assets/worker.js", "onmessage=event=>postMessage(event.data*2);")


def check(report: dict, name: str) -> None:
    report["checks"].append(name)
    print(name, flush=True)


def analytics_checks(page, destination: Path, report: dict) -> None:
    panel = page.locator(".analytics-distribution-panel")
    assert panel.locator(".analytics-dist-row").count() == 12
    assert "第 1 / 5 页" in panel.inner_text()
    baseline = page.locator("#analytics-completion").inner_text()
    calls = page.evaluate("apiCalls.length")
    page.locator('[data-dist-action="next"]').click()
    assert panel.locator(".analytics-dist-row strong").first.inner_text().startswith("主题 13")
    assert page.evaluate("apiCalls.length") == calls
    assert page.locator("#analytics-completion").inner_text() == baseline
    trend=page.locator("#analytics-chart-first-record [role=img]")
    assert "不是每日活跃人数" in trend.get_attribute("aria-label")
    assert trend.locator("circle").count() == 7
    page.locator("#analytics-trend-card").screenshot(path=str(destination / "analytics-first-record-trend.png"))
    page.locator('[data-reading-state="idle"]').click()
    assert page.locator('#student-rows [data-analytics-student]').count() == 0
    page.locator('[data-reading-state="idle"]').click()
    assert page.locator('#student-rows [data-analytics-student]').count() == 1
    page.locator('.analytics-charts').screenshot(path=str(destination / 'analytics-charts.png'))
    check(report, "The 7-day trend charts first saved course records, explicitly not daily activity")
    check(report, "Pagination displays 12 items and does not change API scope or aggregate completion")
    page.locator("#analytics-dist-search").fill("主题")
    page.locator("#analytics-dist-filter").select_option("low")
    page.locator('[data-dist-action="next"]').click()
    search = page.locator("#analytics-dist-search")
    search.focus()
    search.evaluate("e=>e.setSelectionRange(1,1)")
    page.evaluate("poll()")
    assert search.input_value() == "主题"
    assert page.locator("#analytics-dist-filter").input_value() == "low"
    assert "第 2 / 4 页" in panel.inner_text()
    assert search.evaluate("e=>e===document.activeElement&&e.selectionStart===1")
    page.locator(".analytics-dist-toggle").click()
    page.evaluate("poll()")
    assert page.locator(".analytics-dist-toggle").get_attribute("aria-expanded") == "false"
    page.locator(".analytics-dist-toggle").press("Enter")
    assert "第 2 / 4 页" in panel.inner_text()
    check(report, "Polling retains search, filter, caret, page and course fold state")
    page.locator("#analytics-dist-search").fill("没有这个标题")
    assert "没有符合条件的小节" in panel.inner_text()
    page.get_by_role("button", name="清除筛选", exact=True).click()
    assert page.locator(".analytics-dist-row").count() == 12
    panel.screenshot(path=str(destination / "analytics-desktop.png"))
    page.evaluate("multiple()")
    groups = page.locator(".analytics-dist-course")
    assert groups.count() == 2
    groups.nth(0).locator(".analytics-dist-toggle").click()
    groups.nth(1).locator(".analytics-dist-toggle").click()
    groups.nth(1).locator('[data-dist-action="next"]').click()
    assert groups.nth(1).locator(".analytics-dist-row").count() == 1
    assert "第 1 / 5 页" in groups.nth(0).inner_text()
    check(report, "Same-named courses with repeated section IDs have independent pages")
    page.set_viewport_size({"width": 390, "height": 844})
    assert panel.evaluate("""e=>{const r=e.getBoundingClientRect();return [...e.querySelectorAll('input,select,button,.analytics-dist-row')].every(n=>{const b=n.getBoundingClientRect();return b.width===0||(b.left>=r.left-.1&&b.right<=r.right+.1);});}""")
    panel.screenshot(path=str(destination / "analytics-mobile.png"))
    charts = page.locator('.analytics-charts')
    assert charts.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
    charts.screenshot(path=str(destination / 'analytics-charts-mobile.png'))
    check(report, "Narrow-screen controls and distribution rows stay within the panel")


def authoring_checks(page, destination: Path, report: dict) -> None:
    assert page.get_by_role("progressbar").get_attribute("aria-valuenow") == "28.4"
    assert page.get_by_role("button", name="返回目录调整范围", exact=True).is_disabled()
    page.get_by_role("button", name="暂停生成", exact=True).click()
    page.get_by_role("button", name="继续生成", exact=True).wait_for()
    assert page.get_by_role("progressbar").get_attribute("aria-valuenow") == "28.4"
    page.get_by_role("button", name="继续生成", exact=True).click()
    page.get_by_role("button", name="暂停生成", exact=True).wait_for()
    writes = page.evaluate("apiCalls.filter(c=>c.method==='POST')")
    assert writes[0]["path"].endswith("/pause")
    assert writes[1]["body"]["retry_job_id"] == "wa_fixture"
    check(report, "Pause/continue preserve displayed checkpoint progress and use retry lineage at the mocked API boundary")
    page.evaluate("complete()")
    assert page.get_by_role("progressbar").get_attribute("aria-valuenow") == "100.0"
    assert page.locator(".word-authoring-results,.word-authoring-files").count() == 0
    assert page.locator(".word-authoring-actions button,a[download]").all_text_contents() == ["预览配套网页", "下载完整资源包"]
    page.get_by_role("button", name="预览配套网页", exact=True).click()
    assert page.evaluate("previewCalls") == 1
    with page.expect_download() as info:
        page.get_by_role("link", name="下载完整资源包", exact=True).click()
    download = destination / "synthetic-teaching-resources.zip"
    info.value.save_as(download)
    with ZipFile(download) as archive:
        assert {"site/index.html", "site/assets/site.css", "README.md"} <= set(archive.namelist())
    assert page.get_by_role("button", name="直接预览与发布", exact=True).count() == 1
    assert page.get_by_role("button", name="进入智慧讲解agent", exact=True).count() == 1
    page.locator(".word-authoring").screenshot(path=str(destination / "authoring-completed.png"))
    check(report, "Completed UI offers scoped preview and full bundle download, retains narration entry, and hides individual downloads")
    report["limitations"].append("Bundle bytes and server responses are synthetic; real authorization, generation and production bundle contents are covered separately by API tests.")


def preview_checks(page, destination: Path, report: dict) -> None:
    frame_locator = page.frame_locator("[data-word-course-frame]")
    frame_locator.locator("#sec-1 h2").wait_for()
    assert page.locator("[data-word-course-frame]").get_attribute("sandbox") == "allow-scripts allow-downloads"
    assert frame_locator.locator("#sec-1 h2").evaluate("e=>getComputedStyle(e).color") == "rgb(55, 113, 93)"
    page.wait_for_function("positionMessages.at(-1)==='heading'")
    frame_locator.locator("#sec-map").evaluate("e=>e.scrollIntoView({block:'start'})")
    page.wait_for_function("positionMessages.at(-1)==='map'")
    frame_locator.locator("#sec-2").evaluate("e=>e.scrollIntoView({block:'start'})")
    page.wait_for_function("positionMessages.at(-1)==='second'")
    frame_locator.locator("#nested-detail").evaluate("e=>e.scrollIntoView({block:'start'})")
    page.wait_for_function("positionMessages.at(-1)==='heading'")
    assert page.evaluate("positionMessages.slice(-3)") == ['map', 'second', 'heading']
    check(report, "Unindexed nested headings retain their nearest valid section anchor")
    frame_locator.get_by_role("button", name="运行本地实验", exact=True).click()
    frame_locator.locator("#worker-result").filter(has_text="Worker 结果：72").wait_for()
    check(report, "Scoped opaque iframe loads relative CSS and its local classic Worker executes through the trusted adapter")
    frame_locator.locator("[data-jinke-explain]").wait_for()
    assert frame_locator.locator("[data-jinke-explain-badge]").inner_text() == "讲解"
    frame_locator.locator("[data-jinke-explain]").click()
    page.locator("[data-word-explanation]").wait_for(state="visible")
    assert page.locator("[data-word-explanation-title]").inner_text() == "8.1 示例小节"
    page.wait_for_function("getComputedStyle(document.querySelector('[data-word-course-frame]')).filter==='blur(6px)'")
    assert page.locator("[data-word-explanation-content]").inner_text().find("示例讲解") >= 0
    page.locator("#preview-root").screenshot(path=str(destination / "preview-explanation.png"))
    page.keyboard.press("Escape")
    page.locator("[data-word-explanation]").wait_for(state="hidden")
    check(report, "Section badge and lightbulb open the shared explanation modal, blur the lesson and dismiss with Escape")
    page.evaluate("window.postMessage({type:'read-request',requestId:'isolated-smoke'},location.origin)")
    page.wait_for_function("readerMessages.some(m=>m.type==='read-blocks'&&m.blocks?.some(b=>b.paragraphs.some(p=>p.text.includes('可朗读的示例正文'))))")
    check(report, "Existing reader relay extracts readable prose from the opaque generated page")
    page.wait_for_function("getComputedStyle(document.querySelector('[data-word-course-frame]')).filter==='none'")
    page.locator("#preview-root").screenshot(path=str(destination / "preview-ready.png"))
    report["limitations"].append("The generated lesson and explanation are synthetic. This verifies shared preview/reader adapters, not real Pyodide, TTS, media playback or authenticated student UI.")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--feature", required=True, choices=FEATURES)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    if not args.output.is_absolute():
        parser.error("--output must be an absolute evidence directory")
    destination = args.output.resolve()
    evidence_root = (PROJECT / "artifacts/verification").resolve()
    protected = [(PROJECT / name).resolve() for name in ("backend", "web", "student", "tools", "docs", "deploy", ".git", ".venv", "node_modules")]
    if destination == PROJECT or any(destination == root or destination.is_relative_to(root) for root in protected) or (destination.is_relative_to(PROJECT) and not destination.is_relative_to(evidence_root)):
        parser.error("--output inside the project is restricted to artifacts/verification; source/data/runtime directories are protected")
    if destination.exists() and (not destination.is_dir() or any(destination.iterdir())):
        parser.error("--output already contains files; choose a fresh evidence directory")
    destination.mkdir(parents=True, exist_ok=True)
    report = {"passed": False, "feature": args.feature,
              "scope": "isolated browser component integration with real frontend modules and synthetic data",
              "checks": [], "limitations": ["No real accounts, student records, paid providers or production service are exercised."], "errors": []}
    server = thread = browser = None
    try:
        if args.feature not in SUPPORTED:
            raise RuntimeError("Browser journey not implemented for this feature; run its mapped unit/API checks. This is not a passing browser result.")
        from playwright.sync_api import sync_playwright
        with TemporaryDirectory(prefix="jinke-browser-verify-") as temporary:
            root = Path(temporary)
            server = ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietHandler, directory=str(root)))
            base = f"http://127.0.0.1:{server.server_port}"
            prepare(root, args.feature, base)
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel="msedge", headless=True)
                context = browser.new_context(viewport={"width": 1500, "height": 1000}, device_scale_factor=1)
                unexpected = []

                def local_only(route):
                    parts = urlsplit(route.request.url)
                    if parts.scheme in {"http", "https"} and (parts.scheme != "http" or parts.netloc != urlsplit(base).netloc):
                        unexpected.append(route.request.url)
                        route.abort()
                    else:
                        route.continue_()

                context.route("**/*", local_only)
                page = context.new_page()
                page.set_default_timeout(12000)
                page.on("pageerror", lambda error: report["errors"].append(str(error)))
                page.goto(base, wait_until="networkidle")
                page.wait_for_function("window.fixtureReady===true")
                {"student-analytics": analytics_checks, "word-authoring": authoring_checks,
                 "course-preview": preview_checks}[args.feature](page, destination, report)
                assert not unexpected, "Unexpected network requests: " + json.dumps(unexpected)
                assert not report["errors"], report["errors"]
                browser.close()
                browser = None
            report["passed"] = True
    except Exception as error:
        report["errors"].append(f"{type(error).__name__}: {error}")
        print(traceback.format_exc(), file=sys.stderr)
    finally:
        if browser is not None:
            try:
                browser.close()
            except Exception:
                pass
        if server is not None:
            if thread is not None:
                server.shutdown()
                thread.join(timeout=5)
            server.server_close()
        (destination / "browser-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
