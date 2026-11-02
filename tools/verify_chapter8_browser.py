"""Desktop interaction/typography/original-code acceptance; never invokes a model."""
import argparse
import json
import sys
import time
from pathlib import Path
from threading import Thread
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
FOLDER=ROOT/'artifacts/chapter8-acceptance-20261018'
SOURCE='src_67299ad206294249868e88f437d9f0eb'

def prepare(probe=False):
    from app.qmd import SourceDocument,QmdDocument
    from app.lesson_export import export_html
    item=json.loads((ROOT/'artifacts/authoring-upgrade-20261018/live/materials'/f'{SOURCE}.json').read_text(encoding='utf-8'))
    item['source']=SourceDocument.model_validate(item['source'])
    item['qmd']=QmdDocument.model_validate(item['qmd'])
    item['preview_prerequisite_blocks']=[]
    if probe:
        item['resources']={'resources':[
            {'id':'matrix-fixture','title':'验收夹具：网络连接与矩阵','type':'experiment','template_id':'network-structure-lab-v1',
             'source_block_id':'src_p_116','params':{'n':6,'edges':[[0,1],[1,2],[0,2],[2,3],[3,4],[3,5]]}},
            {'id':'models-fixture','title':'验收夹具：网络模型','type':'experiment','template_id':'network-models-lab-v1',
             'source_block_id':'src_p_146','params':{'n':16,'model':'er','probability':.2,'neighbors':4,'attachment':2,'seed':42}}]}
    name='probe.html' if probe else 'chapter8-sections-8.1-8.2.html'
    (FOLDER/name).write_text(export_html(item),encoding='utf-8')
    return name,item

class Handler(SimpleHTTPRequestHandler):
    def translate_path(self,path):
        route=unquote(urlparse(path).path)
        base,tail=(ROOT/'web',route[len('/portal-assets/'):]) if route.startswith('/portal-assets/') else (FOLDER,route.lstrip('/'))
        target=(base/tail).resolve()
        return str(target if target.is_relative_to(base.resolve()) else base/'__denied__')
    def log_message(self,*args): pass

def main(args):
    name,item=prepare(args.probe)
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    Thread(target=server.serve_forever,daemon=True).start()
    base=f'http://127.0.0.1:{server.server_port}'
    report={'probe':args.probe,'checks':[],'page_errors':[],'failed_http':[],'external_requests':[]}
    def check(name,passed,**details): report['checks'].append({'name':name,'passed':bool(passed),**details})
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True,executable_path='C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe')
            context=browser.new_context(viewport={'width':1440,'height':1000},device_scale_factor=1)
            def route_request(route):
                if route.request.url.startswith(('http://127.0.0.1:','blob:','data:')): route.continue_()
                else:
                    report['external_requests'].append(route.request.url.split('?')[0]);route.abort()
            context.route('**/*',route_request)
            page=context.new_page()
            page.on('pageerror',lambda error:report['page_errors'].append(str(error)))
            page.on('response',lambda response:report['failed_http'].append({'url':response.url,'status':response.status}) if response.status>=400 else None)
            page.goto(base+'/'+name,wait_until='networkidle')
            page.screenshot(path=str(FOLDER/('probe-top.png' if args.probe else 'chapter8-top.png')))
            check('scope_has_both_sections',page.locator('.lesson-nav').inner_text().count('8.1 ')>=1 and '8.2 ' in page.locator('.lesson-nav').inner_text())
            check('no_section_8_3_body',not page.locator('.lesson-nav').get_by_text('8.3',exact=False).count())
            check('latex_is_rendered',page.locator('[data-latex]').count()>20 and page.locator('[data-latex] .katex').count()==page.locator('[data-latex]').count(),formulas=page.locator('[data-latex]').count())
            check('formula_parse_errors_absent',page.locator('.katex-error').count()==0)
            images=page.locator('.lesson-figure img')
            for i in range(images.count()): images.nth(i).scroll_into_view_if_needed()
            page.wait_for_timeout(500)
            check('source_images_loaded',images.evaluate_all('(els)=>els.length>0&&els.every(el=>el.complete&&el.naturalWidth>0)'),count=images.count())
            labs=page.locator('[data-network-lab]')
            check('network_labs_present',labs.count()>=2,count=labs.count())
            for i in range(labs.count()):
                lab=labs.nth(i);lab.scroll_into_view_if_needed()
                title=lab.locator('h3').inner_text();prefix=f'lab{i+1}:{title}'
                check(prefix+':initial_valid',not lab.locator('.lab-error').inner_text().strip())
                before=lab.locator('[data-net-graph]').inner_html()
                lab.locator('[data-net-node="0"]').click()
                check(prefix+':node_feedback','节点 0' in lab.locator('[data-net-selected]').inner_text())
                models=lab.locator('[data-net-field="model"]')
                if models.count():
                    for model in ['er','ws','ba']:
                        models.select_option(model)
                        check(prefix+':'+model+'_valid',not lab.locator('.lab-error').inner_text().strip())
                    models.select_option('er')
                    slider=lab.locator('[data-net-field="probability"]')
                    slider.fill('0');slider.dispatch_event('input')
                    check(prefix+':ER_empty',lab.locator('[data-net-graph] line').count()==0)
                    slider.fill('1');slider.dispatch_event('input')
                    n=int(lab.locator('[data-net-field="n"]').input_value())
                    check(prefix+':ER_complete',lab.locator('[data-net-graph] line').count()==n*(n-1)//2)
                    slider.fill('0.25');slider.dispatch_event('input')
                    sample=lab.locator('[data-net-graph]').inner_html()
                    lab.locator('[data-net-resample]').click()
                    check(prefix+':resample_changes_network',sample!=lab.locator('[data-net-graph]').inner_html())
                    lab.locator('[data-net-field="n"]').fill('41');lab.locator('[data-net-field="n"]').dispatch_event('input')
                    check(prefix+':invalid_n_shows_error',bool(lab.locator('.lab-error').inner_text().strip()))
                    lab.locator('[data-net-reset]').click()
                else:
                    cell=lab.locator('[data-net-edge="0,1"]');old=cell.get_attribute('aria-pressed')
                    cell.click()
                    check(prefix+':matrix_symmetric',lab.locator('[data-net-edge="0,1"]').get_attribute('aria-pressed')!=old and lab.locator('[data-net-edge="1,0"]').get_attribute('aria-pressed')!=old)
                    check(prefix+':matrix_updates_graph',before!=lab.locator('[data-net-graph]').inner_html())
                    lab.locator('[data-net-reset]').click()
                lab.locator('[data-net-field="removed_node"]').select_option('0')
                check(prefix+':removal_visible','已移除' in lab.locator('[data-net-degrees]').inner_text())
                lab.locator('[data-net-reset]').click()
                check(prefix+':reset_exact',before==lab.locator('[data-net-graph]').inner_html())
                check(prefix+':matrix_scroll_contained',lab.locator('.network-matrix-wrap').evaluate('(el)=>el.getBoundingClientRect().right<=document.documentElement.clientWidth+1'))
                page.screenshot(path=str(FOLDER/(('probe-' if args.probe else '')+f'network-{i+1}.png')))
            questions=page.locator('fieldset').filter(has=page.locator('[data-lesson-answer]'))
            regressions=page.locator('[data-lab-template="regression-lab-v1"]')
            for i in range(regressions.count()):
                lab=regressions.nth(i);lab.scroll_into_view_if_needed()
                baseline=lab.locator('[data-lab-metrics]').inner_text()
                point=lab.locator('[data-lab-point="2"]');point.focus();point.press('ArrowUp')
                check(f'regression{i}:keyboard_refits',baseline!=lab.locator('[data-lab-metrics]').inner_text())
                lab.locator('[data-lab-reset]').click()
                point=lab.locator('[data-lab-point="2"]');point.scroll_into_view_if_needed();rect=point.bounding_box()
                page.mouse.move(rect['x']+rect['width']/2,rect['y']+rect['height']/2);page.mouse.down()
                page.mouse.move(rect['x']+rect['width']/2,rect['y']-30,steps=5);page.mouse.up()
                check(f'regression{i}:drag_refits',baseline!=lab.locator('[data-lab-metrics]').inner_text())
                lab.locator('[data-lab-reset]').click()
                for j in range(lab.locator('[data-lab-preset]').count()):
                    lab.locator('[data-lab-preset]').nth(j).click()
                    check(f'regression{i}:preset{j}',not lab.locator('.lab-error').inner_text().strip())
                lab.locator('[data-lab-reset]').click()
                check(f'regression{i}:reset',baseline==lab.locator('[data-lab-metrics]').inner_text())
                page.screenshot(path=str(FOLDER/f'regression-{i+1}.png'))
            charts=page.locator('[data-interactive-template="chart"]')
            for i in range(charts.count()):
                chart=charts.nth(i);chart.scroll_into_view_if_needed()
                before=chart.locator('[data-chart-output]').inner_html()
                chart.locator('[data-chart-series="1"]').click()
                check(f'chart{i}:series_switch',before!=chart.locator('[data-chart-output]').inner_html())
                chart.locator('[data-chart-series="all"]').click()
                check(f'chart{i}:both_series',chart.locator('.lesson-chart-legend span').count()==2)
            resource_rows=item['resources']['resources']
            for i in range(questions.count()):
                field=questions.nth(i)
                ri,qi=map(int,field.locator('[data-lesson-answer]').get_attribute('data-lesson-answer').split(':'))
                question=resource_rows[ri]['questions'][qi]
                answer=question['answer'];correct=ord(answer)-65 if len(answer)==1 and answer.isupper() else question['options'].index(answer)
                for option in range(len(question['options'])):
                    field.locator('input[type=radio]').nth(option).check();field.locator('[data-lesson-answer]').click()
                    feedback=field.locator('.lesson-feedback').inner_text()
                    check(f'quiz_{i+1}:option{option}',len(feedback)>10 and (feedback.startswith('回答正确。')==(option==correct)),feedback=feedback[:30])
            if not args.probe: check('meaningful_quiz_present',questions.count()>0,count=questions.count())
            notebooks=page.locator('[data-python-notebook]')
            check('original_code_preserved',notebooks.count()>0)
            for i in range(notebooks.count()):
                box=notebooks.nth(i);code=box.locator('[data-notebook-code]').input_value()
                box.evaluate('(el)=>{for(let p=el;p;p=p.parentElement)if(p.tagName==="DETAILS")p.open=true;}')
                if 'N = 1000' not in code:
                    box.scroll_into_view_if_needed();box.locator('[data-notebook-run]').click()
                    page.wait_for_function('(el)=>el.disabled',arg=box.locator('[data-notebook-stop]').element_handle(),timeout=180000)
                    output=box.locator('[data-notebook-output]').inner_text()
                    check(f'code{i}:executes',not any(t in output for t in ['Traceback','Error:','超时']),output=output[-500:])
                    continue
                box.scroll_into_view_if_needed();start=time.monotonic();box.locator('[data-notebook-run]').click()
                box.locator('[data-notebook-stop]').wait_for(state='visible')
                page.wait_for_function('(el)=>el.disabled',arg=box.locator('[data-notebook-stop]').element_handle(),timeout=180000)
                output=box.locator('[data-notebook-output]').inner_text()
                (FOLDER/'original-networkx-output.txt').write_text(output,encoding='utf-8')
                check('original_N1000_code_runs',all(t in output for t in ['ER随机网络','WS小世界','BA无标度']) and not any(t in output for t in ['Traceback','Error:','超时']),seconds=round(time.monotonic()-start,2),output=output)
                if 'plt.show()' in code:
                    check('visible_teaching_adaptation_renders',box.locator('[data-notebook-plots] img').count()==1)
                    continue
                # Explicitly labelled visualization adaptation, original source code restored afterwards.
                plot=code+'\nimport matplotlib.pyplot as plt\nfig, ax = plt.subplots(figsize=(7,4))\nfor name,G in nets.items():\n    degrees=np.array([d for _,d in G.degree()])\n    x,y=np.unique(degrees,return_counts=True)\n    ax.plot(x,y/N,marker="o",label=name)\nax.set_xlabel("度 k"); ax.set_ylabel("频率 P(k)"); ax.legend(); fig.tight_layout(); plt.show()\n'
                box.locator('[data-notebook-code]').fill(plot);box.locator('[data-notebook-run]').click()
                page.wait_for_function('(el)=>el.disabled',arg=box.locator('[data-notebook-stop]').element_handle(),timeout=180000)
                check('networkx_visualization_adaptation_renders',box.locator('[data-notebook-plots] img').count()==1)
                (FOLDER/'networkx-plot-adaptation.py').write_text(plot,encoding='utf-8')
                page.screenshot(path=str(FOLDER/'networkx-code-output.png'))
                box.locator('[data-notebook-code]').fill(code)
            check('desktop_no_horizontal_overflow',page.evaluate('document.documentElement.scrollWidth<=innerWidth+1') and page.locator('.lesson-main-scroll').evaluate('(el)=>el.scrollWidth<=el.clientWidth+1'))
            long=page.locator('.lesson-paragraph p').evaluate_all('(els)=>els.filter(el=>el.textContent.length>300).map(el=>({length:el.textContent.length,text:el.textContent.slice(0,60)}))')
            check('plain_paragraphs_not_wall_of_text',not long,oversized=long)
            browser.close()
    except Exception as exc:
        report['exception']=str(exc);check('browser_workflow_completed',False)
    finally:
        server.shutdown()
        for key in ['page_errors','failed_http','external_requests']: check(key+'_absent',not report[key])
        (FOLDER/('probe-browser-report.json' if args.probe else 'browser-report.json')).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(report,ensure_ascii=False),flush=True)
    if any(not c['passed'] for c in report['checks']): raise SystemExit(1)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--probe',action='store_true')
    main(parser.parse_args())
