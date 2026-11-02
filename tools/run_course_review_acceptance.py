"""Isolated desktop acceptance of a real seven-gap draft; optional paid DSH regeneration."""
import argparse
from copy import deepcopy
from datetime import datetime
import json
import os
from pathlib import Path
import sys
import threading
import time
from types import SimpleNamespace
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--draft", type=Path, required=True)
    parser.add_argument("--port", type=int, default=8139)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    folder = ROOT / "artifacts" / datetime.now().strftime("course-review-%Y%m%d-%H%M%S")
    folder.mkdir(parents=True)
    for line in (ROOT / "backend/.env").read_text(encoding="utf-8-sig").splitlines():
        if line.strip() and not line.lstrip().startswith("#") and "=" in line:
            name, value = line.split("=", 1)
            os.environ.setdefault(name.strip(), value.strip().strip("\"'"))
    os.environ.update(DATABASE_URL="sqlite:///" + (folder / "acceptance.db").as_posix(),
        QMD_STORAGE_DIR=str(folder / "materials"), MEDIA_STORAGE_DIR=str(folder / "media"),
        OCR_QUEUE_DIR=str(folder / "ocr"), JINKE_MODEL_TRANSPORT="dsh", JINKE_TOOL_TRANSPORT="dsh")
    temporary = folder / "browser-temp"
    temporary.mkdir()
    os.environ["TEMP"] = os.environ["TMP"] = str(temporary)
    import httpx
    import uvicorn
    from app.config import Settings
    from app.main import create_app
    from app.models import Base, Tenant, UserAccount, TenantMember
    from app.security import hash_password
    from app.qmd import SourceDocument, QmdDocument, DirectoryConfirmation
    from app.lesson_pipeline import execute_resources
    from playwright.sync_api import sync_playwright

    url = f"http://127.0.0.1:{args.port}"
    settings = Settings(database_url=os.environ["DATABASE_URL"], qmd_storage_dir=os.environ["QMD_STORAGE_DIR"],
        media_storage_dir=os.environ["MEDIA_STORAGE_DIR"], ocr_queue_dir=os.environ["OCR_QUEUE_DIR"],
        allowed_origins=[url], credentials_path=None, content_review_rules_path=None,
        portal_environment_label="课件复核隔离验收")
    app = create_app(settings)
    Base.metadata.create_all(app.state.engine)
    with app.state.session_factory() as db:
        db.add(Tenant(id=settings.tenant_id, name="课件复核验收", status="active"))
        db.flush()
        user = UserAccount(tenant_id=settings.tenant_id, login_name="review_teacher",
            password_hash=hash_password("ReviewTeacher123Safe"), status="active", must_set_password=False)
        db.add(user)
        db.flush()
        member = TenantMember(tenant_id=settings.tenant_id, user_id=user.id, role="teacher", display_name="课件验收教师", status="active")
        db.add(member)
        db.flush()
        actor = SimpleNamespace(id=member.id, tenant_id=settings.tenant_id)
        db.commit()
    payload = json.loads(args.draft.read_text(encoding="utf-8"))
    original_id = payload["source_document_id"]
    original = json.loads((ROOT / "backend/data/materials" / (original_id + ".json")).read_text(encoding="utf-8"))
    source_id = "src_" + uuid4().hex
    source = SourceDocument.model_validate(original["source"]).model_copy(update={"source_document_id": source_id})
    store = app.state.qmd_store
    store.add(source, (ROOT / "backend/data/materials" / (original_id + ".source")).read_bytes(), actor)
    item = store.get(source_id)
    item["confirmation"] = DirectoryConfirmation.model_validate(original["confirmation"])
    qmd = QmdDocument.model_validate(payload["qmd"])
    item["confirmed_qmd"] = qmd
    store.put_qmd(source_id, qmd)
    item["resources"] = deepcopy(payload["bundle"])
    item["state"] = "resources_review_draft"
    store.new_revision(item, "resources_review_draft")
    evidence = item["resources"]["generation_evidence"]
    planned = [resource for resource in item["resources"]["resources"] if resource.get("blueprint_item_id")]
    report = {"isolated": True, "source_id": source_id, "original_unchanged": True,
              "gap_topics": [gap["topic"] for gap in evidence["design_blueprint"]["capability_gaps"]],
              "supporting_checks": execute_resources(planned, evidence["design_blueprint"], qmd)}
    assert len(report["gap_topics"]) == 7
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=args.port, log_level="error"))
    worker = threading.Thread(target=server.run, daemon=True)
    worker.start()
    client = httpx.Client(base_url=url, timeout=120)
    def checked(response):
        assert response.status_code in {200,201,202}, (response.status_code,response.text[:500])
        return response.json()
    try:
        deadline = time.monotonic() + 30
        while not server.started:
            assert worker.is_alive() and time.monotonic() < deadline
            time.sleep(.1)
        checked(client.post('/api/v1/auth/login',json={"login_name":"review_teacher","password":"ReviewTeacher123Safe","requested_portal":"teacher"},headers={"Origin":url}))
        csrf = checked(client.get('/api/v1/auth/me'))['csrf_token']
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")
            try:
                context = browser.new_context(viewport={"width":1440,"height":1000})
                context.add_cookies([{"name":c.name,"value":c.value,"url":url} for c in client.cookies.jar])
                page = context.new_page()
                errors = []
                page.on('pageerror',lambda error:errors.append(str(error)))
                page.goto(url+'/teacher/#materials');page.wait_for_load_state('networkidle')
                page.locator(f'[data-source-id="{source_id}"]').click()
                page.wait_for_url('**/#editor')
                findings = page.locator('#review-findings');findings.wait_for()
                assert page.locator('#review-gaps .review-finding').count()==7
                for topic in report['gap_topics']:
                    assert page.locator('#review-gaps summary').filter(has_text=topic).is_visible()
                assert not page.locator('.interaction-acceptance').evaluate('e=>e.open')
                assert not page.locator('.course-warnings').evaluate('e=>e.open')
                assert not page.locator('.generation-settings').evaluate('e=>e.open')
                assert page.locator('#review-gaps details[open]').count()==0
                assert not page.locator('#review-issues').evaluate('e=>e.open')
                assert findings.bounding_box()['height']<550, 'Collapsed checklist must stay compact'
                page.screenshot(path=str(folder/'desktop-review.png'))
                findings.screenshot(path=str(folder/'review-findings.png'))
                page.locator('.course-warnings > summary').click()
                page.locator('[data-course-action=review-gaps]').click()
                page.locator('#review-gaps .review-finding').first.locator(':scope > summary').click()
                page.locator('#review-gaps .review-finding').nth(1).locator(':scope > summary').click()
                assert page.locator('#review-gaps .review-finding').nth(1).locator('.review-finding-body > p').first.is_visible()
                assert page.locator('#review-gaps details[open]').count()==1
                findings.screenshot(path=str(folder/'review-detail.png'))
                page.locator('[data-review-resource]:visible').first.click()
                page.locator('#resource-edit-form').wait_for()
                page.locator('#dialog-close').click()
                page.locator('#review-gaps .review-finding').first.locator(':scope > summary').click()
                page.locator('#review-gaps [data-course-action^="review-source~"]:visible').first.click()
                first_ref = evidence['design_blueprint']['capability_gaps'][0]['source_block_ids'][0]
                index = next(i for i,b in enumerate(qmd.blocks) if b.block_id==first_ref)
                target = page.locator(f'#edit-block-{index}')
                assert target.is_visible(), 'Source target must open any collapsed section'
                if not args.live:
                    page.route('**/api/v1/generation-jobs',lambda route:route.fulfill(status=503,json={"error":{"code":"ACCEPTANCE_NO_MODEL","message":"隔离验收不提交模型任务"}}))
                    first_gap=page.locator('#review-gaps .review-finding').first
                    if not first_gap.evaluate('e=>e.open'):
                        first_gap.locator(':scope > summary').click()
                    page.locator('[data-course-action="discuss-gap~0"]').click()
                    page.locator('#course-improvement-form').wait_for()
                    instruction='先解释独立资产和资产重叠，再补一道条件违约概率辨析题；不要伪造模拟结果。'
                    page.locator('#improvement-message').fill(instruction)
                    page.screenshot(path=str(folder/'improvement-dialog.png'))
                    with page.expect_request(lambda request:request.method=='POST' and request.url.endswith('/api/v1/generation-jobs')) as targeted:
                        page.locator('#course-improvement-form [type=submit]').click()
                    targeted_body=targeted.value.post_data_json
                    assert targeted_body['refine_existing'] is True
                    assert targeted_body['dry_run'] is False
                    assert targeted_body['focus_gap_index']==0
                    assert targeted_body['refinement_request']==instruction
                    assert targeted_body['expected_head_revision_id']==item['head_revision_id']
                    page.reload();page.locator('#review-findings [data-course-action=improve-course]').wait_for()
                    with page.expect_request(lambda request:request.method=='POST' and request.url.endswith('/api/v1/generation-jobs')) as oneclick:
                        page.locator('#review-findings [data-course-action=improve-course]').click()
                    assert oneclick.value.post_data_json['refine_existing'] is True
                    page.reload();page.locator('#review-findings').wait_for()
                    report.update(targeted_improvement_request=targeted_body,one_click_improvement=True)
                brief = '参照第七章的教学组织：用银行共同持有案例，保留原文；展示操作、计算步骤、对照和易错点。'
                page.locator('.generation-settings > summary').click()
                page.locator('#authoring-requirements').fill(brief)
                page.reload();page.locator('#authoring-requirements').wait_for(state='attached')
                assert page.locator('#authoring-requirements').input_value()==brief
                page.locator('.course-more summary').click()
                if not args.live:
                    page.route('**/api/v1/generation-jobs',lambda route:route.fulfill(status=503,json={"error":{"code":"ACCEPTANCE_NO_MODEL","message":"隔离验收不提交模型任务"}}))
                with page.expect_request(lambda request:request.method=='POST' and request.url.endswith('/api/v1/generation-jobs')) as submission:
                    page.locator('[data-course-action=regenerate]').click()
                submitted=submission.value.post_data_json
                assert submitted['authoring_requirements']==brief
                report.update(seven_visible_gaps=True,source_navigation=True,resource_editor=True,brief_restored=True,submitted_requirements=submitted['authoring_requirements'])
                if args.live:
                    deadline=time.monotonic()+1200;last_stage=None
                    while time.monotonic()<deadline:
                        jobs=list(store._jobs.values())
                        if jobs:
                            job=jobs[-1]
                            if job.get('stage')!=last_stage:
                                last_stage=job.get('stage');print('STAGE',last_stage,flush=True)
                            if job['status'] in {'succeeded','failed','cancelled'}:break
                        page.wait_for_timeout(1500)
                    assert jobs and job['status'] in {'succeeded','failed'}, 'Generation did not finish'
                    report['live_job']=checked(client.get('/api/v1/generation-jobs/'+job['job_id']))
                    if job['status']=='succeeded':
                        saved=store.get(source_id)['resources']
                        assert saved['generation_evidence']['authoring_requirements']==brief
                        report['live_content_review']=saved['generation_evidence']['final_review_report']
                        report['live_execution']=saved['generation_evidence']['execution_report']
                    else:
                        report['live_content_review']=job.get('error_message')
                        raise AssertionError('Real generation failed: '+str(job.get('error_message')))
                assert not errors,errors
                report.update(page_errors=errors,status='passed')
            finally:
                browser.close()
    except Exception as exc:
        report.update(status='failed',error=str(exc))
        raise
    finally:
        (folder/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        client.close();server.should_exit=True;worker.join(timeout=25)
    print(json.dumps({"status":report['status'],"live_status":report.get('live_job',{}).get('status'),"report":str(folder/'report.json')},ensure_ascii=False),flush=True)


if __name__=='__main__':main()
