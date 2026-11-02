"""Live browser acceptance using a private class on the main or isolated platform."""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import secrets
import sys
import threading
import time
from uuid import uuid4
from io import BytesIO
from zipfile import ZipFile
from urllib.parse import urlparse

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'backend'),str(ROOT/'backend/tests')]

def sample_docx():
    paragraphs=[('1','第6章 时间序列预测'),('2','6.1 移动平均'),
      (None,'某商店连续八个月的销量为10、12、11、15、14、18、17、20件。移动平均预测使用最近k期历史值的平均数，k可取2至5。改变窗口比较预测曲线和误差，注意只能使用预测时点之前的数据。'),
      ('2','6.2 指数平滑'),(None,'指数平滑预测公式为下一期预测=α×本期观测+(1−α)×本期预测。α在0与1之间，初值取第一期观测值。观察α对预测敏感程度的影响，使用平均绝对误差比较方法。请思考：增大窗口一定降低预测误差吗？解释适用边界。')]
    body=''.join('<w:p>'+('<w:pPr><w:pStyle w:val="'+style+'"/></w:pPr>' if style else '')+'<w:r><w:t>'+content+'</w:t></w:r></w:p>' for style,content in paragraphs)
    out=BytesIO()
    with ZipFile(out,'w') as archive:
        archive.writestr('word/document.xml','<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'+body+'<w:sectPr/></w:body></w:document>')
        archive.writestr('word/styles.xml','<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:style w:type="paragraph" w:styleId="1"><w:name w:val="标题 1"/><w:pPr><w:outlineLvl w:val="0"/></w:pPr></w:style><w:style w:type="paragraph" w:styleId="2"><w:name w:val="标题 2"/><w:pPr><w:outlineLvl w:val="1"/></w:pPr></w:style></w:styles>')
    return out.getvalue()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live',action='store_true',required=True)
    parser.add_argument('--resume',type=Path)
    parser.add_argument('--refine-course',action='store_true',help='Apply remaining review findings to the saved course, reusing the completed video')
    parser.add_argument('--url',default='http://127.0.0.1:8000')
    parser.add_argument('--isolated-data-dir',type=Path,help='Match the data directory of smoke_launcher.py')
    args=parser.parse_args()
    if args.refine_course and not args.resume:parser.error('--refine-course requires --resume')
    parsed=urlparse(args.url)
    if args.isolated_data_dir:
        if parsed.scheme!='http' or parsed.hostname!='127.0.0.1' or not parsed.port or parsed.port==8000 or parsed.path:
            parser.error('Isolated acceptance requires a separate loopback port')
    elif args.url!='http://127.0.0.1:8000':
        parser.error('Use --isolated-data-dir for a separate local acceptance service')
    folder=args.resume.resolve() if args.resume else ROOT/'artifacts'/datetime.now().strftime('primary-fullflow-%Y%m%d-%H%M%S')
    if not folder.is_relative_to(ROOT/'artifacts') or not folder.name.startswith('primary-fullflow-'):parser.error('Invalid resume path')
    folder.mkdir(parents=True,exist_ok=True)
    from tools.start_platform import configure_runtime_defaults
    configure_runtime_defaults(8000)
    if args.isolated_data_dir:
        from tools.smoke_launcher import configure_smoke_environment
        configure_smoke_environment(args.isolated_data_dir,parsed.port)
    from app.config import Settings
    from app.models import TenantMember,UserAccount
    from app.security import hash_password
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    import httpx
    settings=Settings()
    identity_path=folder/'test-identities.json'
    if identity_path.exists():identity=json.loads(identity_path.read_text(encoding='utf-8'))
    else:
        suffix=uuid4().hex[:10]
        identity={'teacher':'flow_teacher_'+suffix,'student':'flow_student_'+suffix,'password':'FlowA'+secrets.token_hex(16)}
        engine=create_engine(settings.database_url)
        with Session(engine) as db:
            for role in ('teacher','student'):
                user=UserAccount(tenant_id=settings.tenant_id,login_name=identity[role],password_hash=hash_password(identity['password']),status='active',must_set_password=False)
                db.add(user);db.flush()
                db.add(TenantMember(tenant_id=settings.tenant_id,user_id=user.id,role=role,display_name='全流程测试'+('教师' if role=='teacher' else '学生'),status='active'))
            db.commit()
        engine.dispose()
        identity_path.write_text(json.dumps(identity),encoding='utf-8')
    report_path=folder/'report.json'
    report=json.loads(report_path.read_text(encoding='utf-8')) if report_path.exists() else {'primary_service':args.url,'private_test_class':True,'existing_accounts_unchanged':True,'stages':{},'page_errors':[],'failed_responses':[]}
    if args.resume:
        (folder/datetime.now().strftime('previous-attempt-%H%M%S.json')).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        for key in ('status','error','traceback'):report.pop(key,None)
        report['page_errors']=[];report['failed_responses']=[]
    lock=threading.Lock()
    def save():
        with lock:report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    def checked(response):
        assert response.status_code in (200,201,202),(response.status_code,response.text[:1000])
        return response.json()
    client=httpx.Client(base_url=args.url,timeout=35,trust_env=False)
    checked(client.post('/api/v1/auth/login',json={'login_name':identity['teacher'],'password':identity['password'],'requested_portal':'teacher'},headers={'Origin':args.url}))
    csrf=checked(client.get('/api/v1/auth/me'))['csrf_token']
    def api(path,body=None,method=None):
        method=method or ('POST' if body is not None else 'GET')
        return checked(client.request(method,'/api/v1'+path,json=body,headers={'Origin':args.url,'X-CSRF-Token':csrf,'Idempotency-Key':str(uuid4())}))
    stop=threading.Event();samples=[]
    def monitor():
        with httpx.Client(base_url=args.url,timeout=8,trust_env=False,cookies=client.cookies) as probe:
            while not stop.is_set():
                for path in ('/api/v1/health','/api/v1/source-documents','/student/'):
                    start=time.monotonic();sample={'path':path,'at':datetime.now().isoformat()}
                    try:
                        response=probe.get(path);sample.update(status=response.status_code,seconds=round(time.monotonic()-start,3))
                    except Exception as exc:sample.update(status='unreachable',error=type(exc).__name__,seconds=round(time.monotonic()-start,3))
                    samples.append(sample)
                stop.wait(3)
    worker=threading.Thread(target=monitor,daemon=True);worker.start()
    temporary=folder/'browser-temp';temporary.mkdir(exist_ok=True)
    os.environ['TEMP']=os.environ['TMP']=str(temporary)
    from playwright.sync_api import sync_playwright
    print('REPORT '+str(report_path),flush=True)
    save()
    def stage(name,result):
        report['stages'][name]={'status':'passed','result':result};save();print('PASS '+name,flush=True)
    def wait_generation(page):
        deadline=time.monotonic()+1500;last=None
        while time.monotonic()<deadline:
            if report['failed_responses']:
                raise AssertionError('Service error during generation: '+json.dumps(report['failed_responses'],ensure_ascii=False))
            detail=api('/source-documents/'+report['source_id'])
            current=detail.get('latest_generation_job')
            jobs=[api('/generation-jobs/'+current['job_id'])] if current else []
            report['generation_jobs']=[{k:row.get(k) for k in ('job_id','operation','status','stage_label','error_message')} for row in jobs]
            signature=[(row.get('operation'),row.get('status'),row.get('stage_label')) for row in jobs]
            if signature!=last:print('GENERATION '+json.dumps(signature,ensure_ascii=False),flush=True);last=signature;save()
            for row in jobs:
                if row['status'] in ('failed','cancelled'):raise AssertionError('Course generation failed: '+json.dumps(row,ensure_ascii=False)[:1500])
            resource_job=next((row for row in reversed(jobs) if row['operation']=='qmd_to_resources'),None)
            if resource_job and resource_job['status']=='succeeded':
                page.locator('[data-completion-action=editor]').wait_for(timeout=30000)
                page.locator('[data-completion-action=editor]').click()
                return resource_job
            page.wait_for_timeout(2000)
        raise AssertionError('Course generation timed out')
    try:
        with sync_playwright() as p:
            edge=Path(os.environ.get('ProgramFiles(x86)','C:/Program Files (x86)'))/'Microsoft/Edge/Application/msedge.exe'
            browser=p.chromium.launch(headless=True,**({'executable_path':str(edge)} if edge.is_file() else {}))
            teacher=browser.new_context(viewport={'width':1440,'height':1000})
            student=browser.new_context(viewport={'width':1440,'height':1000})
            pages=[]
            def watch(page):
                pages.append(page)
                page.on('pageerror',lambda error:report['page_errors'].append(str(error)))
                def response(response):
                    if response.status>=500:
                        report['failed_responses'].append({'url':response.url,'status':response.status});save()
                page.on('response',response)
            def login(context,role):
                page=context.new_page();watch(page)
                page.goto(args.url+'/login?portal='+role);page.wait_for_load_state('networkidle')
                page.locator('[name=login_name]').fill(identity[role]);page.locator('[name=password]').fill(identity['password'])
                page.locator('#submit').click();page.wait_for_url('**/'+role+'/**',timeout=30000)
                page.wait_for_load_state('networkidle')
                assert '暂时无法连接平台' not in page.inner_text('body')
                return page
            try:
                page=login(teacher,'teacher');stage('teacher_browser_login',True)
                capabilities=api('/generation-capabilities');video_capability=api('/teaching-video-capability')
                assert capabilities['qmd_generation_ready'] and capabilities['resource_generation_ready'],capabilities['execution']
                assert video_capability['ready'],video_capability
                stage('production_capabilities',{'course':capabilities['execution'],'video':video_capability})
                if not report.get('classroom'):
                    classroom=api('/classrooms',{'name':'全流程测试专用班级 '+folder.name[-6:],'term':'制作与播放验收'})
                    report['classroom']=classroom;save()
                student_page=login(student,'student');stage('student_browser_login',True)
                me=student_page.evaluate("async()=>await(await fetch('/api/v1/auth/me')).json()")
                join=student.request.post(args.url+'/api/v1/classroom-join-requests',data={'join_code':report['classroom']['join_code']},headers={'Origin':args.url,'X-CSRF-Token':me['csrf_token'],'Idempotency-Key':str(uuid4())})
                assert join.status==200,join.text();stage('private_class_enrolment',join.json())
                if not report.get('source_id'):
                    material=folder/'测试教材.docx';material.write_bytes(sample_docx())
                    page.goto(args.url+'/teacher/#upload');page.locator('#source-file-input').wait_for(state='attached')
                    page.locator('#flow-course-title').fill('全流程测试课程 '+folder.name[-6:])
                    page.locator('#flow-chapter-title').fill('时间序列预测')
                    page.locator('#flow-objectives').fill('通过改变窗口和数据观察移动平均预测误差；解释指数平滑的参数与边界。')
                    page.locator('#source-file-input').set_input_files(str(material))
                    with page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/source-documents/uploads')) as upload:
                        page.locator('[data-course-action=upload]').click()
                    response=upload.value;assert response.status==201,response.text()
                    report['source_id']=response.json()['source_document_id'];save()
                    page.locator('[data-course-action=confirm]').wait_for()
                    page.locator('#generation-preset').select_option('undergrad-intro')
                    page.locator('[data-course-action=confirm]').click()
                else:
                    page.goto(args.url+'/teacher/#materials');page.locator('[data-source-id="'+report['source_id']+'"]').click();page.wait_for_url('**/#editor')
                    page.wait_for_load_state('networkidle')
                    if page.locator('[data-completion-action=editor]').is_visible():page.locator('[data-completion-action=editor]').click()
                    latest=api('/source-documents/'+report['source_id']).get('latest_generation_job') or {}
                    if latest.get('status') in ('failed','cancelled') and not args.refine_course:
                        page.locator('[data-course-action=retry]').click()
                    if args.refine_course:
                        detail=api('/source-documents/'+report['source_id'])
                        api('/generation-jobs',{'source_document_id':report['source_id'],'operation':'qmd_to_resources',
                            'pipeline_version':'design-review-v1','dry_run':False,'refine_existing':True,
                            'expected_head_revision_id':detail['head_revision_id'],
                            'preset_id':'undergrad-intro','refinement_request':'处理最新复核所有意见，并同步任务书、改进方案和正文说明。残差统一为实际减预测，上升序列中预测偏低时残差为正；一步预测相对预测时点的平均滞后为(k+1)/2，区别窗口相对最近观测的平均年龄(k-1)/2；教材原始序列为总体上升、间有回落，不能称平稳基准。保留已通过计算的资源与真实能力限制。'})
                        report['stages'].pop('course_generation',None);save()
                        page.reload();page.wait_for_load_state('networkidle')
                video_page=teacher.new_page();watch(video_page)
                video_page.goto(args.url+'/teacher/#videos');video_page.locator('#video-brief').wait_for()
                if not report.get('video_job_id'):
                    video_page.locator('[name=topic]').fill('地理因素与价格歧视')
                    video_page.locator('[name=requirements]').fill('面向本科生，用假设教学例子解释不同地区支付意愿如何影响分市场定价。明确标出实施条件：市场势力、可分割市场、避免转售。区别价格歧视与运输成本导致的价差，视频必须有中文声音讲解与字幕。')
                    video_page.locator('[name=minutes]').select_option('2')
                    with video_page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/api/v1/teaching-video-jobs')) as submission:
                        video_page.locator('#video-create-demand').click()
                    response=submission.value;assert response.status==202,response.text()
                    report['video_job_id']=response.json()['job_id'];save()
                    print('VIDEO '+report['video_job_id'],flush=True)
                elif api('/teaching-video-jobs/'+report['video_job_id'])['status']=='failed':
                    job=api('/teaching-video-jobs/'+report['video_job_id']);new_job=api('/teaching-video-jobs',job['request'])
                    report['video_job_id']=new_job['job_id'];save()
                    video_page.reload();video_page.locator('#video-brief').wait_for()
                if report['stages'].get('course_generation',{}).get('status')!='passed':
                    job=wait_generation(page)
                    detail=api('/source-documents/'+report['source_id']);evidence=detail['generation_evidence']
                    assert evidence['execution_report']['passed']
                    stage('course_generation',{'job_id':job['job_id'],'review':evidence['final_review_report'],'delivery':evidence['delivery'],'resource_count':len(detail['resources'])})
                page.screenshot(path=str(folder/'teacher-course.png'))
                deadline=time.monotonic()+1500;last=None
                while time.monotonic()<deadline:
                    job=api('/teaching-video-jobs/'+report['video_job_id']);label=(job.get('progress') or {}).get('stage')
                    if label!=last:print('VIDEO '+str(label),flush=True);last=label
                    if job['status']=='failed':raise AssertionError('Video generation failed: '+str(job.get('error')))
                    if job['status']=='succeeded':break
                    video_page.wait_for_timeout(2000)
                assert job['status']=='succeeded',job
                result=job['result'];assert result['has_audio'] and result['has_subtitles']
                video_page.locator('[data-video-job="'+report['video_job_id']+'"]').click()
                video_page.wait_for_function('(id)=>document.querySelector("#video-output video")?.dataset.job===id',arg=report['video_job_id'])
                video=video_page.locator('#video-output video');video.wait_for(timeout=30000)
                video.evaluate('e=>e.play()');video_page.wait_for_function("()=>{const v=document.querySelector('#video-output video');return v&&v.currentTime>0&&v.readyState>=2}")
                assert video.evaluate('e=>!e.muted&&e.volume>0')
                duration=video.evaluate('e=>e.duration');assert 60<=duration<=150,duration
                video.evaluate('e=>e.pause()')
                with video_page.expect_download() as download:
                    video_page.get_by_role('link',name='下载 MP4',exact=True).click()
                assert download.value.failure() is None
                download.value.save_as(str(folder/'教学视频.mp4'))
                from app.teaching_video_render import probe
                info=probe(folder/'教学视频.mp4');assert any(s['codec_type']=='audio' for s in info['streams'])
                stage('independent_narrated_video',{'job_id':job['job_id'],'duration':duration,'result':result,'audio_probe':info,'teacher_unmuted_playback':True,'download':True})
                video_page.screenshot(path=str(folder/'teacher-video.png'))
                # The video is optional; attachment only grants access until the teacher selects a position.
                video_page.locator('#video-attach-source').select_option(report['source_id']);video_page.locator('#video-attach').click()
                video_page.wait_for_url('**/#editor')
                if page.locator('[data-completion-action=editor]').is_visible():page.locator('[data-completion-action=editor]').click()
                if video_page.locator('[data-completion-action=editor]').is_visible():video_page.locator('[data-completion-action=editor]').click()
                if not any(b['block_type']=='video' for b in api('/source-documents/'+report['source_id'])['qmd']['blocks']):
                    video_page.locator('#video-insert-position').wait_for()
                    video_page.locator('#video-insert-position').select_option('start');video_page.locator('#video-insert').click()
                existing_publication=api('/source-documents/'+report['source_id']+'/publication').get('publication')
                if existing_publication and existing_publication.get('status')=='published':
                    # Published versions are content hashes; unchanged content correctly
                    # retains its version. Make a real edit to verify version switching.
                    title=video_page.locator('#editor-chapter-title')
                    original=title.input_value().split(' · 更新验收 ')[0]
                    title.fill(original+' · 更新验收 '+datetime.now().strftime('%H%M%S'))
                with video_page.expect_response(lambda r:r.request.method=='POST' and '/resource-revisions/' in r.url):
                    video_page.locator('[data-course-action=save]').first.click()
                detail=api('/source-documents/'+report['source_id'])
                assert detail['qmd']['blocks'][0]['block_type']=='video'
                assert sum(b['block_type']=='video' for b in detail['qmd']['blocks'])==1
                stage('video_position_and_save',{'index':0,'unique':True})
                video_page.goto(args.url+'/teacher/#review');video_page.locator('[data-publish-classroom]').wait_for()
                if video_page.locator('#publish-public').is_checked():video_page.locator('#publish-public').uncheck()
                video_page.locator('[data-publish-classroom][value="'+report['classroom']['id']+'"]').check()
                if video_page.locator('[data-review-acknowledge]').count():video_page.locator('[data-review-acknowledge]').check()
                with video_page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/publish')) as publication:
                    video_page.locator('[data-course-action=publish]').click()
                    if existing_publication and existing_publication.get('status')=='published':
                        video_page.locator('#publish-update-confirm').click()
                response=publication.value;assert response.status in (200,201),response.text()
                release=response.json();report['publication']=release;save();stage('teacher_private_publication',release)
                if existing_publication and existing_publication.get('status')=='published':
                    assert release['version']!=existing_publication['version']
                    stage('teacher_publication_update',{'previous_version':existing_publication['version'],'version':release['version'],'confirmed_in_browser':True})
                student_page.goto(args.url+'/student/');student_page.wait_for_load_state('networkidle')
                assert '暂时无法连接平台' not in student_page.inner_text('body')
                student_page.goto(args.url+release['student_url']);student_page.wait_for_load_state('networkidle')
                student_page.locator('a[href*="/ketang?"]').first.click();student_page.wait_for_load_state('networkidle')
                frame=student_page.frame_locator('.published-classroom-frame');frame.locator('.lesson-preview').wait_for(timeout=30000)
                experiments=frame.locator('[data-computed-lab]');assert experiments.count()>0
                interactions=[]
                for index in range(experiments.count()):
                    lab=experiments.nth(index);control=lab.locator('input[type=range]:enabled').first
                    if not control.count():continue
                    output=lab.locator('[data-lab-chart]');before=output.inner_html()
                    control.evaluate("e=>{e.value=e.value===e.max?e.min:e.max;e.dispatchEvent(new Event('input',{bubbles:true}))}")
                    assert output.inner_html()!=before
                    lab.locator('[data-lab-reset]').click();assert output.inner_html()==before
                    interactions.append(index)
                assert interactions
                questions=frame.locator('.lesson-quiz fieldset');feedback=0
                assert questions.count()>0,'No generated quiz questions'
                for index in range(questions.count()):
                    question=questions.nth(index);question.locator('input[type=radio]').first.check();question.locator('[data-lesson-answer]').click()
                    assert question.locator('.lesson-feedback').inner_text().strip();feedback+=1
                student_video=frame.locator('video');assert student_video.count()==1
                student_video.evaluate('e=>e.play()');deadline=time.monotonic()+30
                while not student_video.evaluate('e=>e.currentTime>0&&e.readyState>=2'):
                    assert time.monotonic()<deadline;student_page.wait_for_timeout(200)
                assert student_video.evaluate('e=>!e.muted&&e.volume>0');student_video.evaluate('e=>e.pause()')
                student_page.screenshot(path=str(folder/'student-classroom.png'))
                stage('student_classroom',{'interactive_parameter_and_reset':interactions,'quiz_feedback':feedback,'video_unmuted_playback':True,'video_duration':student_video.evaluate('e=>e.duration')})
                mark_read=student_page.get_by_role('button',name='标记本节已读',exact=True)
                if mark_read.count():
                    with student_page.expect_response(lambda r:r.request.method=='POST' and '/progress?' in r.url and 'completed' in (r.request.post_data or '')) as reading:
                        mark_read.click()
                    assert reading.value.status==200,reading.value.text()
                student_page.get_by_role('button',name='本节已读',exact=True).wait_for()
                scene=release['scenes'][0]
                progress_response=student.request.get(args.url+'/api/v1/courses/'+release['course_id']+'/progress?scene='+scene+'&version='+release['version'])
                assert progress_response.status==200,progress_response.text()
                progress=progress_response.json();assert progress['completed']
                analytics=api('/classrooms/'+report['classroom']['id']+'/learning-analytics?course_id='+release['course_id'])
                assert analytics['summary']['active_learners']==1,analytics['summary']
                assert analytics['items'][0]['completed']==len(progress['completed'])
                page.goto(args.url+'/teacher/#analytics');page.wait_for_load_state('networkidle')
                page.locator('#student-rows').get_by_text('全流程测试学生',exact=True).wait_for()
                page.screenshot(path=str(folder/'teacher-analytics.png'))
                stage('reading_progress_and_teacher_analytics',{'completed_sections':len(progress['completed']),'summary':analytics['summary'],'teacher_browser_visible':True})
                generated=report['stages']['course_generation']['result']
                report['content_review_status']='passed' if generated['delivery']['content_review_passed'] else 'needs_review'
                report['content_review_issues']=generated['review'].get('issues',[])
                assert not report['page_errors'],report['page_errors']
                assert not report['failed_responses'],report['failed_responses']
                report['status']='passed'
            finally:
                for index,page in enumerate(pages):
                    try:page.screenshot(path=str(folder/('last-page-'+str(index)+'.png')))
                    except Exception:pass
                browser.close()
    except Exception as exc:
        import traceback
        report.update(status='failed',error=str(exc)[:2000],traceback=traceback.format_exc()[-4500:]);raise
    finally:
        stop.set();worker.join(timeout=10);client.close()
        failures=[row for row in samples if row.get('status')!=200]
        report['availability']={'samples':len(samples),'failures':failures,'max_response_seconds':max((row['seconds'] for row in samples),default=0)}
        (folder/'availability.json').write_text(json.dumps(samples,ensure_ascii=False,indent=2),encoding='utf-8')
        if failures and report.get('status')=='passed':report['status']='failed'
        save();print(json.dumps({'status':report.get('status'),'report':str(report_path),'availability':report['availability']},ensure_ascii=False),flush=True)

if __name__=='__main__':main()
