"""Exercise reusable skill examples through a temporary loopback server and real Edge."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json
import os
import threading

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / 'tools/dsh/skills/lesson-authoring/assets'


def main():
    folder = ROOT / 'artifacts/interaction-skill-verification'
    folder.mkdir(parents=True, exist_ok=True)
    temp = folder / 'browser-temp'
    temp.mkdir(exist_ok=True)
    os.environ['TEMP'] = os.environ['TMP'] = str(temp)
    from playwright.sync_api import sync_playwright, expect

    class Handler(SimpleHTTPRequestHandler):
        extensions_map = {**SimpleHTTPRequestHandler.extensions_map, '.mjs':'text/javascript'}

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(('127.0.0.1',0),partial(Handler,directory=str(ASSETS)))
    thread = threading.Thread(target=server.serve_forever,daemon=True)
    thread.start()
    report = {'checks':[], 'errors':[]}
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, executable_path='C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe')
            page = browser.new_page(viewport={'width':1440,'height':1000})
            page.on('pageerror',lambda error:report['errors'].append(str(error)))
            try:
                page.goto(f'http://127.0.0.1:{server.server_port}/interaction-examples.html',wait_until='networkidle')
                expect(page.locator('#demand-output')).to_contain_text('2485.0')
                initial_curve = page.locator('#demand-chart path').get_attribute('d')
                page.locator('#demand-slope').fill('2')
                expect(page.locator('#demand-output')).to_contain_text('1750.0')
                assert initial_curve != page.locator('#demand-chart path').get_attribute('d')
                page.locator('#demand-preset').click()
                expect(page.locator('#demand-output')).to_contain_text('需求量 0.0')
                page.locator('#demand-reset').click()
                expect(page.locator('#demand-output')).to_contain_text('2485.0')
                assert initial_curve == page.locator('#demand-chart path').get_attribute('d')
                report['checks'].append('parameter_curve_numbers_preset_reset')

                # Exercise BOTH endpoints (index zero is a valid drag target), with letterboxing.
                for width in (430,330):
                    page.locator('#vector-chart').evaluate('(e,w)=>e.style.width=w+"px"',width)
                    page.locator('#vector-chart').scroll_into_view_if_needed()
                    for index,key in enumerate(('a','b')):
                        before = page.locator('#vector-output').inner_text()
                        point = page.locator(f'[data-vector="{index}"]').bounding_box()
                        target = page.locator('#vector-chart').evaluate('''(svg, index) => {
                            const p = new DOMPoint(215+(index? -36:54),110+36).matrixTransform(svg.getScreenCTM());
                            return {x:p.x,y:p.y};
                        }''',index)
                        page.mouse.move(point['x']+point['width']/2,point['y']+point['height']/2)
                        page.mouse.down()
                        page.mouse.move(target['x'],target['y'],steps=8)
                        page.mouse.up()
                        assert abs(float(page.locator(f'#{key}-x').input_value()) - (-2 if index else 3)) < .08
                        assert abs(float(page.locator(f'#{key}-y').input_value()) + 2) < .08
                        assert page.locator('#vector-output').inner_text() != before
                    page.locator('#vector-reset').click()
                page.locator('#a-x').fill('0')
                page.locator('#a-y').fill('0')
                expect(page.locator('#vector-output')).to_contain_text('未定义')
                assert page.locator('#vector-trace li').count()==0
                page.locator('#a-x').fill('')
                expect(page.locator('#vector-output')).to_contain_text('有限')
                page.locator('#vector-reset').click()
                expect(page.locator('#a-x')).to_have_value('2')
                report['checks'].append('both_pointer_targets_scaled_coordinates_zero_empty_reset')

                original = page.locator('#tfidf-output').inner_text()
                page.locator('#tfidf-input').fill('a a b\nb c')
                expect(page.locator('#tfidf-output')).to_contain_text('a / D1: 0.937')
                page.locator('#tfidf-output button').first.focus()
                page.keyboard.press('Enter')
                expect(page.locator('#tfidf-trace')).to_contain_text('2/3')
                page.locator('#tfidf-next').click()
                expect(page.locator('#tfidf-trace')).to_contain_text('ln((2+1)/(1+1))+1')
                page.locator('#tfidf-next').click()
                expect(page.locator('#tfidf-next')).to_be_disabled()
                page.locator('#tfidf-smoothing').uncheck()
                expect(page.locator('#tfidf-output')).to_contain_text('a / D1: 0.462')
                expect(page.locator('#tfidf-trace')).to_contain_text('第 1/3 步')
                page.locator('#tfidf-input').fill('')
                expect(page.locator('#tfidf-output button')).to_have_count(0)
                expect(page.locator('#tfidf-next')).to_be_disabled()
                page.locator('#tfidf-input').fill('<img/onerror=alert(1)> safe')
                expect(page.locator('#tfidf-output')).to_contain_text('<img/onerror=alert(1)>')
                assert page.locator('#tfidf-output img').count()==0
                page.locator('#tfidf-reset').click()
                assert page.locator('#tfidf-output').inner_text()==original
                report['checks'].append('matrix_recompute_keyboard_formula_steps_empty_inert_text_reset')
                page.locator('#vector-chart').evaluate('(e)=>e.style.width=""')
                assert not report['errors'],report['errors']
                page.screenshot(path=str(folder/'examples.png'),full_page=True)
                report['status']='passed'
            except Exception as error:
                report.update(status='failed',error=str(error))
                page.screenshot(path=str(folder/'failure.png'),full_page=True)
                raise
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
        (folder/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(report,ensure_ascii=False))


if __name__=='__main__':
    main()
