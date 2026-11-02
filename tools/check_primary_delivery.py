"""Verify saved course exports and browser Python cells, without purchasing generation."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import os

ROOT=Path(__file__).resolve().parents[1]

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report',type=Path,required=True)
    args=parser.parse_args()
    folder=args.report.resolve().parent
    if not folder.is_relative_to(ROOT/'artifacts'):parser.error('Report must be in artifacts')
    report=json.loads(args.report.read_text(encoding='utf-8-sig'))
    if report.get('status')!='passed':parser.error('Finish primary fullflow first')
    identity=json.loads((folder/'test-identities.json').read_text(encoding='utf-8'))
    os.environ['TEMP']=os.environ['TMP']=str(folder/'browser-temp')
    import httpx
    from playwright.sync_api import sync_playwright
    result={'no_new_generation':True,'python_cells':[],'page_errors':[],'failed_responses':[]}
    target=folder/'delivery-check.json'
    try:
        with httpx.Client(base_url=report['primary_service'],trust_env=False,timeout=60) as client:
            response=client.post('/api/v1/auth/login',json={'login_name':identity['teacher'],'password':identity['password'],'requested_portal':'teacher'},headers={'Origin':report['primary_service']})
            assert response.status_code==200,response.text
            response=client.get('/api/v1/source-documents/'+report['source_id']+'/qmd')
            assert response.status_code==200,response.text
            qmd=response.json();assert qmd.get('qmd_text')
            (folder/'课件.qmd').write_text(qmd['qmd_text'],encoding='utf-8')
            result['qmd_export']=True
            for profile in ('student','archive'):
                response=client.get('/api/v1/source-documents/'+report['source_id']+'/export-html',params={'profile':profile})
                assert response.status_code==200,response.text[:500]
                assert 'mountLessonPreview' in response.text and 'lesson-preview' in response.text
                (folder/('课件-'+profile+'.html')).write_text(response.text,encoding='utf-8')
                result[profile+'_html_export']={'bytes':len(response.content),'status':response.status_code}
        ffmpeg=ROOT/'.tools/ffmpeg/bin/ffmpeg.exe'
        audio=subprocess.run([str(ffmpeg),'-nostdin','-hide_banner','-i',str(folder/'教学视频.mp4'),'-vn','-af','volumedetect','-f','null','-'],capture_output=True,text=True,timeout=30,check=True)
        peak=re.search(r'max_volume: (-?[\d.]+) dB',audio.stderr)
        mean=re.search(r'mean_volume: (-?[\d.]+) dB',audio.stderr)
        assert peak and float(peak[1])>-60,'Audio is silent or too quiet'
        result['audio']={'peak_db':float(peak[1]),'mean_db':float(mean[1]),'non_silent':True}
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True,executable_path='C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe')
            try:
                page=browser.new_page(viewport={'width':1440,'height':1000})
                page.on('pageerror',lambda error:result['page_errors'].append(str(error)))
                page.on('response',lambda response:result['failed_responses'].append({'url':response.url,'status':response.status}) if response.status>=500 else None)
                page.goto(report['primary_service']+'/login?portal=student');page.wait_for_load_state('networkidle')
                page.locator('[name=login_name]').fill(identity['student']);page.locator('[name=password]').fill(identity['password']);page.locator('#submit').click()
                page.wait_for_url('**/student/**');page.wait_for_load_state('networkidle')
                page.goto(report['primary_service']+report['publication']['student_url']);page.wait_for_load_state('networkidle')
                page.locator('a[href*="/ketang?"]').first.click();page.wait_for_load_state('networkidle')
                frame=page.frame_locator('.published-classroom-frame');frame.locator('.lesson-preview').wait_for(timeout=30000)
                notebooks=frame.locator('[data-python-notebook][data-notebook-runnable=true]')
                for index in range(notebooks.count()):
                    cell=notebooks.nth(index);cell.locator('[data-notebook-run]').click()
                    cell.locator('[data-notebook-run]').wait_for(state='attached')
                    from playwright.sync_api import expect
                    expect(cell.locator('[data-notebook-run]')).to_be_enabled(timeout=200000)
                    assert '运行完成' in cell.locator('[data-notebook-kernel]').inner_text(),cell.locator('[data-notebook-output]').inner_text()
                    assert not cell.locator('[data-notebook-output]').evaluate("e=>e.classList.contains('error')")
                    result['python_cells'].append({'index':index,'passed':True,'plots':cell.locator('[data-notebook-plots] img').count()})
                    print('PASS Python '+str(index),flush=True)
                page.screenshot(path=str(folder/'student-python.png'))
                assert not result['page_errors'],result['page_errors']
                assert not result['failed_responses'],result['failed_responses']
                result['status']='passed'
            finally:browser.close()
    except Exception as exc:
        result.update(status='failed',error=str(exc));raise
    finally:target.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False),flush=True)

if __name__=='__main__':main()
