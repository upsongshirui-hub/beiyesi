"""Live desktop acceptance of independent video requests. Uses an isolated teacher/database."""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import sys
import threading
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend"), str(ROOT / "backend/tests")]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True)
    parser.add_argument("--resume", type=Path)
    parser.add_argument("--port", type=int, default=8138)
    args = parser.parse_args()
    folder = args.resume.resolve() if args.resume else ROOT / "artifacts" / datetime.now().strftime("video-brief-%Y%m%d-%H%M%S")
    if not folder.is_relative_to(ROOT / "artifacts") or not folder.name.startswith("video-brief-"):
        parser.error("Acceptance data must stay under artifacts/video-brief-*")
    folder.mkdir(parents=True, exist_ok=True)
    from tools.start_platform import load_env_file
    load_env_file(ROOT / "backend/.env")
    os.environ.update(JINKE_MODEL_TRANSPORT="dsh", JINKE_TOOL_TRANSPORT="dsh", JINKE_MEDIA_TRANSPORT="bl")
    # app.main also constructs a module-level app; isolate it before importing.
    os.environ.update(DATABASE_URL="sqlite:///" + (folder / "acceptance.db").as_posix(),
        QMD_STORAGE_DIR=str(folder / "materials"), MEDIA_STORAGE_DIR=str(folder / "media"),
        OCR_QUEUE_DIR=str(folder / "ocr"))
    import httpx
    import uvicorn
    from sqlalchemy import select
    from app.config import Settings
    from app.main import create_app
    from app.models import Base, Tenant, UserAccount, TenantMember
    from app.security import hash_password
    from app.teaching_video_render import probe, write_json
    from test_qmd_api import sample_docx
    url = f"http://127.0.0.1:{args.port}"
    settings = Settings(database_url="sqlite:///" + (folder / "acceptance.db").as_posix(),
        qmd_storage_dir=str(folder / "materials"), media_storage_dir=str(folder / "media"),
        ocr_queue_dir=str(folder / "ocr"), allowed_origins=[url], credentials_path=None,
        content_review_rules_path=None, portal_environment_label="独立教学视频隔离验收")
    app = create_app(settings)
    Base.metadata.create_all(app.state.engine)
    with app.state.session_factory() as db:
        if not db.scalar(select(Tenant).where(Tenant.id == settings.tenant_id)):
            db.add(Tenant(id=settings.tenant_id, name="独立视频验收", status="active"))
            db.flush()
        if not db.scalar(select(UserAccount).where(UserAccount.login_name == "video_teacher")):
            user = UserAccount(tenant_id=settings.tenant_id, login_name="video_teacher",
                password_hash=hash_password("VideoTeacher123Safe"), status="active", must_set_password=False)
            db.add(user); db.flush()
            db.add(TenantMember(tenant_id=settings.tenant_id, user_id=user.id, role="teacher",
                               display_name="视频验收教师", status="active"))
        db.commit()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=args.port, log_level="error"))
    worker = threading.Thread(target=server.run, daemon=True); worker.start()
    deadline = time.monotonic() + 30
    while not server.started:
        assert worker.is_alive() and time.monotonic() < deadline
        time.sleep(.1)
    client = httpx.Client(base_url=url, timeout=120)
    report_path = folder / "report.json"
    report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.exists() else {"isolated": True}
    def checked(response):
        assert response.status_code in (200,201,202), (response.status_code,response.text[:1000])
        return response.json()
    def post(path, body=None, files=None):
        return checked(client.post("/api/v1"+path, headers={"Origin":url,"X-CSRF-Token":client.headers.get("X-CSRF-Token",""),"Idempotency-Key":str(uuid4())},
                                   **({"files":files} if files else {"json":body or {}})))
    try:
        post("/auth/login", {"login_name":"video_teacher","password":"VideoTeacher123Safe","requested_portal":"teacher"})
        client.headers["X-CSRF-Token"] = checked(client.get("/api/v1/auth/me"))["csrf_token"]
        temporary=folder/"browser-temp";temporary.mkdir(exist_ok=True)
        os.environ["TEMP"]=os.environ["TMP"]=str(temporary)
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            edge=Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")
            browser=p.chromium.launch(headless=True,executable_path=str(edge))
            try:
                context=browser.new_context(viewport={"width":1440,"height":1000})
                context.add_cookies([{"name":c.name,"value":c.value,"url":url} for c in client.cookies.jar])
                page=context.new_page();errors=[]
                page.on("pageerror",lambda e:errors.append(str(e)))
                page.goto(url+"/teacher/#videos");page.wait_for_load_state("networkidle")
                page.locator('#video-brief').wait_for()
                page.screenshot(path=str(folder/"desktop-before.png"),full_page=True)
                assert page.locator('[name=reference_source_id]').input_value()==""
                if not report.get("job_id"):
                    assert not checked(client.get('/api/v1/source-documents'))['items']
                    page.locator('[name=topic]').fill('需求价格弹性与总收入')
                    page.locator('[name=requirements]').fill('用咖啡店涨价的假设教学案例，讲清富有弹性与缺乏弹性的区别，以及价格变化为何影响总收入。数值明确标为教学假设，不引用现实统计数据。')
                    page.locator('[name=minutes]').select_option('2')
                    with page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/api/v1/teaching-video-jobs')) as submission:
                        page.locator('#video-create-demand').click()
                    response=submission.value;assert response.status==202,response.text()
                    report['job_id']=response.json()['job_id'];report['submitted_without_course']=True
                    write_json(report_path,report)
                else:
                    job=checked(client.get('/api/v1/teaching-video-jobs/'+report['job_id']))
                    if job['status']=='failed':
                        post('/teaching-video-jobs',job['request'])
                        page.reload();page.locator('#video-brief').wait_for()
                deadline=time.monotonic()+1500;last_stage=None
                while time.monotonic()<deadline:
                    job=checked(client.get('/api/v1/teaching-video-jobs/'+report['job_id']))
                    stage=(job.get('progress') or {}).get('stage')
                    if stage!=last_stage:
                        print('STAGE',stage,flush=True);last_stage=stage
                    if job['status'] in {'failed','succeeded'}:break
                    page.wait_for_timeout(2000)
                assert job['status']=='succeeded',job
                report['job']=job;write_json(report_path,report)
                report['content_review_evidence']=app.state.teaching_video_jobs.items[job['job_id']].get('script_evidence',{})
                assert job['source_document_id'] is None
                if not report.get('attachment_source'):
                    assert not checked(client.get('/api/v1/source-documents'))['items']
                assert not hasattr(app.state,'narration_store'), 'Standalone production must not create narration-studio records'
                video=page.locator('#video-output video');video.wait_for(timeout=30000)
                video.evaluate('e=>e.play()')
                page.wait_for_function("()=>{const v=document.querySelector('#video-output video');return v&&v.readyState>=2&&v.currentTime>0}",timeout=30000)
                assert video.evaluate('e=>!e.muted&&e.volume>0')
                duration=video.evaluate('e=>e.duration');assert 60<=duration<=150,duration
                video.evaluate('e=>e.pause()')
                result=job['result'];data=client.get(result['url']);assert data.status_code==200
                target=folder/'independent-economics-video.mp4';target.write_bytes(data.content)
                report.update(probe=probe(target),duration_seconds=duration,unmuted_playback=True)
                assert any(s['codec_type']=='audio' for s in report['probe']['streams'])
                with page.expect_download() as download:
                    page.locator('#video-output a[download]').click()
                assert download.value.failure() is None
                page.screenshot(path=str(folder/'desktop-video.png'),full_page=True)
                report.update(mp4_download=True,no_narration_studio_dependency=True)
                write_json(report_path,report)
                # A fresh isolated course keeps resumed acceptance runs independent.
                uploaded=post('/source-documents/uploads',files={'file':('unrelated-timeseries.docx',sample_docx(),'application/vnd.openxmlformats-officedocument.wordprocessingml.document')})
                source=uploaded['source_document_id']
                post(f'/source-document-versions/{source}/confirm-outline',{'chapter_ids':[],'include_full_text':True,'course_title':'独立视频可选插入验收','chapter_title':'时间序列预测'})
                item=app.state.qmd_store.get(source)
                app.state.qmd_store.put_qmd(source,item['confirmed_qmd'],item['head_revision_id'])
                report['attachment_source']=source;write_json(report_path,report)
                source=report['attachment_source']
                before=checked(client.get('/api/v1/source-documents/'+source))['qmd']['blocks']
                block_id=lambda block:block.get('block_id') or block.get('id')
                original_ids=[block_id(block) for block in before]
                assert len(original_ids)>1
                page.reload();page.locator('#video-output video').wait_for()
                page.locator('#video-attach-source').select_option(source)
                page.locator('#video-attach').click()
                page.wait_for_url('**/#editor')
                picker=page.locator('#video-insert-position');picker.wait_for()
                assert picker.input_value()==''
                assert page.locator('#video-insert').is_disabled()
                assert page.locator('[id^="edit-block-"]').count()==len(before), 'Choosing a course must not insert automatically'
                assert [block_id(b) for b in checked(client.get('/api/v1/source-documents/'+source))['qmd']['blocks']]==original_ids
                def saved_blocks():
                    return checked(client.get('/api/v1/source-documents/'+source))['qmd']['blocks']
                def save_order(expected):
                    page.locator('[data-course-action=save]').first.click()
                    deadline=time.monotonic()+30
                    while time.monotonic()<deadline:
                        blocks=saved_blocks()
                        if [block_id(b) for b in blocks]==expected:return blocks
                        page.wait_for_timeout(300)
                    raise AssertionError('Video order was not saved: '+str(expected))
                picker.select_option('after:'+original_ids[0]);page.locator('#video-insert').click()
                assert page.locator('#video-insert').count()==0, 'An inserted video must not offer duplicate insertion'
                page.locator('[data-course-action=save]').first.click()
                deadline=time.monotonic()+30
                while time.monotonic()<deadline:
                    blocks=saved_blocks()
                    if len(blocks)==len(before)+1:break
                    page.wait_for_timeout(300)
                else:raise AssertionError('Video insertion was not saved')
                inserted=blocks[1];video_id=block_id(inserted)
                assert inserted['block_type']=='video' and inserted['content']['media_digest']==result['digest']
                middle=[original_ids[0],video_id,*original_ids[1:]]
                assert [block_id(b) for b in blocks]==middle
                # Re-selecting the same finished video must reuse its course block.
                page.goto(url+'/teacher/#videos');page.locator('#video-attach-source').wait_for()
                page.locator('#video-attach-source').select_option(source);page.locator('#video-attach').click()
                page.wait_for_url('**/#editor');page.locator('[data-course-action=video-locate]').wait_for()
                assert page.locator('#video-insert').count()==0
                assert page.locator('[id^="edit-block-"]').count()==len(middle)
                move=page.locator(f'[data-video-move="{video_id}"]')
                move.select_option('end');save_order([*original_ids,video_id])
                page.locator('[data-course-action=video-undo]').click();save_order(middle)
                caption=page.locator(f'[data-video-caption="{video_id}"]')
                caption.fill('调整位置后的教学视频')
                move.select_option('start');blocks=save_order([video_id,*original_ids])
                assert blocks[0]['content']['caption']=='调整位置后的教学视频'
                page.locator(f'[data-course-action="video-delete~{video_id}"]').click();save_order(original_ids)
                page.locator('[data-course-action=video-undo]').click();save_order([video_id,*original_ids])
                page.locator(f'[data-course-action="video-delete~{video_id}"]').click();save_order(original_ids)
                picker.select_option('end');page.locator('#video-insert').click()
                page.locator('[data-course-action=video-undo]').click()
                assert page.locator('[id^="edit-block-"]').count()==len(original_ids)
                picker.select_option('end');page.locator('#video-insert').click()
                page.locator('[data-course-action=save]').first.click()
                deadline=time.monotonic()+30
                while time.monotonic()<deadline:
                    blocks=saved_blocks()
                    if len(blocks)==len(original_ids)+1:break
                    page.wait_for_timeout(300)
                assert [block_id(b) for b in blocks[:-1]]==original_ids
                assert blocks[-1]['content']['media_digest']==result['digest']
                assert sum(b['block_type']=='video' for b in blocks)==1
                placements=[{'position':'after-first','saved_index':1},{'position':'start','saved_index':0},{'position':'end','saved_index':len(original_ids)}]
                editor=page.locator('.video-block-editor');editor.scroll_into_view_if_needed()
                assert editor.evaluate('e=>{const r=e.getBoundingClientRect();return [...e.querySelectorAll("input,select,button")].every(c=>{const b=c.getBoundingClientRect();return b.left>=r.left&&b.right<=r.right+1})}'), 'Video controls overflow their content block'
                editor.screenshot(path=str(folder/'desktop-video-controls.png'))
                page.screenshot(path=str(folder/'desktop-inserted.png'),full_page=True)
                page.goto(url+'/teacher/#review');page.wait_for_load_state('networkidle')
                preview=page.locator('[data-course-action=preview]');preview.wait_for();preview.click()
                page.locator(f'dialog .lesson-video#lesson-block-{len(blocks)-1} video').wait_for(state='attached')
                assert page.locator('dialog .lesson-video').count()==1
                page.screenshot(path=str(folder/'desktop-placement-preview.png'),full_page=True)
                page.locator('dialog').evaluate('e=>e.close()')
                for route in ['review','dashboard','lessons']:
                    page.goto(url+'/teacher/#'+route);page.wait_for_load_state('networkidle')
                    assert page.locator('a[href*="/student"]').count()==0,route
                report.update(insertion_positions=placements,student_preview_order=True,teacher_student_portal_links=0,
                    duplicate_video_prevented=True,video_move_delete_undo=True,video_reinsert=True)
                assert client.get(f'/api/v1/source-documents/{source}/media/{result["digest"]}').status_code==200
                report.update(optional_course_insertion=True,page_errors=errors,status='passed')
                report.pop('error',None)
                assert not errors,errors
                write_json(report_path,report)
            except Exception as exc:
                report.update(status='failed',error=str(exc));write_json(report_path,report)
                if 'page' in locals():
                    page.screenshot(path=str(folder/'desktop-failure.png'),full_page=True)
                    (folder/'desktop-failure.html').write_text(page.content(),encoding='utf-8')
                raise
            finally:browser.close()
        print(json.dumps({'status':report['status'],'report':str(report_path),'duration_seconds':report['duration_seconds']},ensure_ascii=False),flush=True)
    finally:
        client.close();server.should_exit=True;worker.join(timeout=25)


if __name__=='__main__':main()
