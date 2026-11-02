"""Main-platform recovery, draft rollback and deletion acceptance, using test identities only."""
import argparse
from copy import deepcopy
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import sys
import time
from uuid import uuid4

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report',type=Path,required=True)
    parser.add_argument('--prepare-restart',action='store_true')
    args=parser.parse_args()
    report_path=args.report.resolve()
    if not report_path.is_relative_to(ROOT/'artifacts'):parser.error('Use an artifacts report')
    report=json.loads(report_path.read_text(encoding='utf-8'))
    if report.get('status')!='passed':parser.error('Complete primary fullflow first')
    folder=report_path.parent
    temporary=folder/'browser-temp';temporary.mkdir(exist_ok=True)
    os.environ['TEMP']=os.environ['TMP']=str(temporary)
    identity=json.loads((folder/'test-identities.json').read_text(encoding='utf-8'))
    import httpx
    base=report['primary_service']
    assert base=='http://127.0.0.1:8000'
    state_path=folder/'recovery-state.json'
    with httpx.Client(base_url=base,trust_env=False,timeout=90) as client:
        response=client.post('/api/v1/auth/login',json={'login_name':identity['teacher'],'password':identity['password'],'requested_portal':'teacher'},headers={'Origin':base})
        response.raise_for_status()
        me=client.get('/api/v1/auth/me').json()
        headers={'Origin':base,'X-CSRF-Token':me['csrf_token'],'Idempotency-Key':str(uuid4())}
        def api(path,body=None,method=None):
            method=method or ('POST' if body is not None else 'GET')
            response=client.request(method,'/api/v1'+path,json=body,headers={**headers,'Idempotency-Key':str(uuid4())})
            assert response.status_code in (200,201,202),response.text[:600]
            return response.json()
        if args.prepare_restart:
            assert not state_path.exists(),'This restart fixture has already been prepared'
            from tools.run_primary_fullflow import sample_docx
            uploaded=client.post('/api/v1/source-documents/imports',files={'file':('断点恢复验收.docx',sample_docx(),'application/vnd.openxmlformats-officedocument.wordprocessingml.document')},headers=headers)
            uploaded.raise_for_status();source=uploaded.json()['source_document_id']
            api('/source-document-versions/'+source+'/confirm-outline',{'include_full_text':True,'chapter_ids':[],
                'course_title':'断点恢复验收','chapter_title':'断点恢复验收','audience':'本科生','learning_objectives':[]})
            materials=ROOT/'backend/data/materials'
            item=json.loads((materials/(source+'.json')).read_text(encoding='utf-8'))
            job_id='job_'+uuid4().hex
            job={'job_id':job_id,'source_document_id':source,'operation':'word_to_qmd','status':'running','progress':10,
                'created_at':datetime.now(timezone.utc).isoformat(),'owner_id':item['owner_id'],'tenant_id':item['tenant_id'],
                'input_revision_id':item['head_revision_id'],'source_sha256':item['source']['source_sha256'],
                'prompt_version':'word_to_qmd_v1','pipeline_version':'legacy-v1','usage':[],
                'recovery_request':{'source_document_id':source,'operation':'word_to_qmd','dry_run':True}}
            (materials/(job_id+'.json')).write_text(json.dumps(job,ensure_ascii=False),encoding='utf-8')
            videos=ROOT/'backend/data/video-jobs'
            old_folder=videos/report['video_job_id']
            original=json.loads((old_folder/'job.json').read_text(encoding='utf-8'))
            video_id='vjob_'+uuid4().hex[:24]
            new_folder=videos/video_id;new_folder.mkdir()
            shutil.copy2(old_folder/'manifest.json',new_folder/'manifest.json')
            for segment in old_folder.glob('segment-*.mp4'):shutil.copy2(segment,new_folder/segment.name)
            video={**original,'job_id':video_id,'status':'running','topic':'自动续跑验收样片','result':None,
                   'error':None,'automatic_resumes':0,'created_at':datetime.now(timezone.utc).isoformat()}
            (new_folder/'job.json').write_text(json.dumps(video,ensure_ascii=False),encoding='utf-8')
            state={'source_id':source,'course_job_id':job_id,'video_job_id':video_id,'simulated_interruption':True,
                   'course_recovery_local_validation_only':True,'video_reuses_paid_audio_and_completed_segments':True,
                   'remote_media_journals_before':sorted(p.name for p in (ROOT/'backend/data/media-tasks').glob('*.json'))}
            state_path.write_text(json.dumps(state,ensure_ascii=False,indent=2),encoding='utf-8')
            print('Prepared a controlled restart fixture; no new paid media submission.',flush=True)
            return
        state=json.loads(state_path.read_text(encoding='utf-8'))
        result={'checks':{},'page_errors':[],'no_new_paid_media_submission':True,'simulated_interruption':True}
        target=folder/'recovery-check.json'
        def save():target.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        try:
            for field,path in [('course_job_id','/generation-jobs/'),('video_job_id','/teaching-video-jobs/')]:
                deadline=time.monotonic()+1000
                while True:
                    job=api(path+state[field])
                    if job['status']=='succeeded':break
                    assert job['status'] not in {'failed','cancelled'},job.get('error') or job.get('error_message')
                    assert time.monotonic()<deadline,'Automatic restart recovery timed out'
                    time.sleep(2)
                persisted=ROOT/'backend/data'/('materials' if field=='course_job_id' else 'video-jobs')
                persisted=persisted/(state[field]+'.json') if field=='course_job_id' else persisted/state[field]/'job.json'
                record=json.loads(persisted.read_text(encoding='utf-8'))
                assert record['automatic_resumes']==1
                result['checks'][field]={'passed':True,'automatic_resumes':1,'job_id':state[field]};save()
                print('PASS automatic '+field,flush=True)
            assert sorted(p.name for p in (ROOT/'backend/data/media-tasks').glob('*.json'))==state['remote_media_journals_before']
            source=report['source_id']
            before=api('/source-documents/'+source)
            expected=deepcopy(before['qmd']);expected_resources=deepcopy(before['resources'])
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                browser=p.chromium.launch(headless=True,executable_path='C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe')
                try:
                    page=browser.new_page(viewport={'width':1440,'height':1000})
                    page.on('pageerror',lambda error:result['page_errors'].append(str(error)))
                    page.goto(base+'/login?portal=teacher');page.wait_for_load_state('networkidle')
                    page.locator('[name=login_name]').fill(identity['teacher']);page.locator('[name=password]').fill(identity['password']);page.locator('#submit').click()
                    page.wait_for_url('**/teacher/**');page.wait_for_load_state('networkidle')
                    page.evaluate('([key,source])=>sessionStorage.setItem(key,JSON.stringify({sourceId:source}))',['jinke-source-'+me['member_id'],source])
                    page.goto(base+'/teacher/#editor');page.reload();page.locator('#editor-chapter-title').wait_for()
                    page.locator('#editor-chapter-title').fill('错误标题 · 回滚验收')
                    with page.expect_response(lambda r:r.request.method=='POST' and '/resource-revisions/' in r.url):
                        page.locator('[data-course-action=save]').first.click()
                    page.wait_for_function("()=>document.querySelector('#qmd-save-state')?.textContent==='已保存'")
                    assert api('/source-documents/'+source)['qmd']['chapter_title']=='错误标题 · 回滚验收'
                    page.locator('.course-more').evaluate('e=>e.open=true')
                    page.locator('[data-course-action=draft-previous]').click();page.locator('#draft-rollback-confirm').click()
                    from playwright.sync_api import expect
                    expect(page.locator('#editor-chapter-title')).to_have_value(expected['chapter_title'],timeout=30000)
                    restored=api('/source-documents/'+source)
                    assert restored['qmd']==expected and restored['resources']==expected_resources
                    result['checks']['draft_rollback']={'passed':True,'preserved_resources':len(expected_resources),'preserved_video_order':True}
                    page.locator('.course-more').evaluate('e=>e.open=true');page.locator('[data-course-action=draft-history]').click()
                    page.locator('[data-draft-restore]').first.wait_for();page.screenshot(path=str(folder/'draft-history.png'))
                    page.locator('#dialog-close').click()
                    page.locator('.course-more').evaluate('e=>e.open=true')
                    page.locator('[data-course-action="delete-source~'+source+'"]').click();page.locator('#source-delete-confirm').click()
                    page.wait_for_url('**/#materials');page.locator('[data-course-action=deleted-sources]').wait_for()
                    assert client.get('/api/v1/source-documents/'+source).status_code==404
                    assert not any(item['course_id']==report['publication']['course_id'] for item in api('/teacher/published-courses')['items'])
                    page.locator('[data-course-action=deleted-sources]').click();page.locator('[data-source-restore="'+source+'"]').wait_for()
                    page.screenshot(path=str(folder/'deleted-courses.png'))
                    with httpx.Client(base_url=base,trust_env=False) as pupil:
                        pupil.post('/api/v1/auth/login',json={'login_name':identity['student'],'password':identity['password'],'requested_portal':'student'},headers={'Origin':base}).raise_for_status()
                        release=report['publication']
                        content_url='/api/v1/courses/'+release['course_id']+'/content?scene='+release['scenes'][0]+'&version='+release['version']
                        assert pupil.get(content_url).status_code==404
                        page.locator('[data-source-restore="'+source+'"]').click()
                        deadline=time.monotonic()+30
                        while client.get('/api/v1/source-documents/'+source).status_code!=200:
                            assert time.monotonic()<deadline;page.wait_for_timeout(100)
                        assert pupil.get(content_url).status_code==404
                        assert api('/source-documents/'+source)['qmd']==expected
                        release=api('/source-documents/'+source+'/publish',{'public':False,'classroom_ids':[report['classroom']['id']],
                            'acknowledged_review_items':['teacher_changes']})
                        assert pupil.get('/api/v1/courses/'+release['course_id']+'/content?scene='+release['scenes'][0]+'&version='+release['version']).status_code==200
                        report['publication']=release
                        report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
                        result['checks']['delete_restore_republish']={'passed':True,'student_withdrawn':True,'restored_draft_requires_republish':True,'deleted_course_hidden_from_teacher_list':True}
                    assert not result['page_errors'];result['status']='passed'
                finally:browser.close()
        except Exception as exc:
            result.update(status='failed',error=str(exc));raise
        finally:save()
        print(json.dumps(result,ensure_ascii=False),flush=True)


if __name__=='__main__':main()
