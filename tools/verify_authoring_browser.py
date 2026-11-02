"""Real browser checks for production exports created by reference acceptance."""
from __future__ import annotations
import json
import hashlib
import re
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import unquote, urlparse
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / 'artifacts/authoring-upgrade-20261018'


def refresh_exports():
    """Re-export saved successes using current UI without calling any model."""
    sys.path.insert(0, str(ROOT / 'backend'))
    from app.qmd import QmdDocument, SourceDocument
    from app.lesson_export import export_html
    for slug in ('reference-sir', 'transfer-sir', 'reference-text', 'reuse-sir'):
        source = FOLDER / 'live/materials' / ('src_' + slug.replace('-', '_') + '.json')
        item = json.loads(source.read_text(encoding='utf-8'))
        item['qmd'] = QmdDocument.model_validate(item['qmd'])
        item['source'] = SourceDocument.model_validate(item['source'])
        item['preview_prerequisite_blocks'] = []
        (FOLDER / 'live' / (slug + '.html')).write_text(export_html(item), encoding='utf-8')


class Handler(SimpleHTTPRequestHandler):
    def translate_path(self, path):
        route = unquote(urlparse(path).path)
        if route.startswith('/portal-assets/'):
            base, tail = ROOT / 'web', route[len('/portal-assets/'):]
        elif route == '/reference.html':
            return str(FOLDER / 'references/chapter7.html')
        else:
            base, tail = FOLDER / 'live', route.lstrip('/')
        candidate = (base / tail).resolve()
        return str(candidate if candidate.is_relative_to(base.resolve()) else base / '__denied__')

    def log_message(self, *_):
        pass


def main():
    refresh_exports()
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    base = 'http://127.0.0.1:' + str(server.server_port)
    report = {'checks': [], 'page_errors': [], 'failed_http': [], 'external_requests': []}
    def check(name, ok, **details):
        report['checks'].append({'name': name, 'passed': bool(ok), **details})
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, executable_path='C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe')
            context = browser.new_context(viewport={'width': 1440, 'height': 1000}, device_scale_factor=1)
            def route_request(route):
                if route.request.url.startswith(('http://127.0.0.1:', 'blob:', 'data:')):
                    route.continue_()
                else:
                    report['external_requests'].append(route.request.url.split('?')[0])
                    route.abort()
            context.route('**/*', route_request)
            page = context.new_page()
            page.on('pageerror', lambda error: report['page_errors'].append(str(error)))
            page.on('response', lambda response: report['failed_http'].append({'url': response.url, 'status': response.status}) if response.status >= 400 else None)
            page.goto(base + '/reference.html', wait_until='networkidle')
            page.locator('#s713').scroll_into_view_if_needed()
            page.screenshot(path=str(FOLDER / 'reference-desktop.png'))
            for slug in ('reference-sir', 'transfer-sir', 'reference-text', 'reuse-sir'):
                if not (FOLDER / 'live' / (slug + '.html')).exists():
                    check(slug + ':export_exists', False)
                    continue
                page.goto(base + '/' + slug + '.html', wait_until='networkidle')
                lab = page.locator('[data-computed-lab]').first
                lab.wait_for(state='visible')
                check(slug + ':one_meaningful_lab', page.locator('[data-computed-lab]').count() == 1)
                check(slug + ':no_initial_lab_error', not lab.locator('.lab-error').inner_text().strip())
                check(slug + ':code_collapsed', page.locator('.lesson-code-details[open]').count() == 0)
                lab.scroll_into_view_if_needed()
                page.screenshot(path=str(FOLDER / (slug + '-desktop.png')))
                before = lab.locator('[data-lab-chart]').inner_html()
                if slug.endswith('sir'):
                    slider = lab.locator('[data-lab-control=beta]')
                    default = slider.input_value()
                    slider.evaluate('(el)=>{el.value=Number(el.value)>.2?.05:1.1;el.dispatchEvent(new Event("input",{bubbles:true}));}')
                    check(slug + ':parameter_changes_chart', lab.locator('[data-lab-chart]').inner_html() != before)
                    lab.locator('[data-lab-reset]').click()
                    check(slug + ':reset_restores_chart', lab.locator('[data-lab-chart]').inner_html() == before and slider.input_value() == default)
                else:
                    lab.locator('[data-lab-text]').fill('南京市长江大桥')
                    lab.locator('[data-lab-text]').dispatch_event('input')
                    changed = lab.locator('[data-lab-chart]').inner_html()
                    check(slug + ':text_recalculates_tokens', changed != before)
                    lab.locator('[data-lab-custom]').check()
                    lab.locator('.lab-process').first.locator('summary').click()
                    lab.locator('[data-lab-dictionary]').fill('南京市长江大桥 1000000000')
                    lab.locator('[data-lab-dictionary]').dispatch_event('input')
                    check(slug + ':dictionary_changes_path', lab.locator('[data-lab-chart]').inner_html() != changed)
                    lab.locator('[data-lab-reset]').click()
                    check(slug + ':reset_restores_text_result', lab.locator('[data-lab-chart]').inner_html() == before)
                dimensions = page.evaluate('({viewport:innerWidth,width:document.documentElement.scrollWidth})')
                check(slug + ':desktop_no_page_overflow', dimensions['width'] <= dimensions['viewport'] + 1, **dimensions)
                if slug == 'reference-sir':
                    page.locator('.lesson-code-details > summary').first.click()
                    notebook = page.locator('[data-python-notebook]').first
                    run = notebook.locator('[data-notebook-run]')
                    run.click()
                    page.wait_for_function('()=>!document.querySelector("[data-notebook-run]").disabled', timeout=90000)
                    output = notebook.locator('[data-notebook-output]').inner_text()
                    check('python:generated_code_runs', 'Traceback' not in output and notebook.locator('[data-notebook-plots] img').count() > 0, output=output[-1800:])
                    check('python:math_and_chinese_glyphs', 'missing from' not in output)
                    notebook.locator('[data-notebook-code]').fill('import matplotlib.pyplot as plt\nfig, ax = plt.subplots()\nax.plot([1,2,3],[1,4,2])\nax.set_title("中文代码生图")\nfig.savefig("saved.png")\nplt.close(fig)\nprint("saved and closed")')
                    run.click()
                    page.wait_for_function('()=>!document.querySelector("[data-notebook-run]").disabled', timeout=60000)
                    output = notebook.locator('[data-notebook-output]').inner_text()
                    check('python:saved_closed_chart_retained', notebook.locator('[data-notebook-plots] img').count() == 1 and 'saved and closed' in output, output=output[-500:])
                    notebook.locator('[data-notebook-plots]').scroll_into_view_if_needed()
                    page.screenshot(path=str(FOLDER / 'python-chart-desktop.png'))
                    notebook.locator('[data-notebook-code]').fill('print("no stale plots")')
                    run.click()
                    page.wait_for_function('()=>!document.querySelector("[data-notebook-run]").disabled', timeout=30000)
                    check('python:no_stale_chart', notebook.locator('[data-notebook-plots] img').count() == 0)
                    source = FOLDER / 'references/chapter4/代码4_1_多项式过拟合.py'
                    original = source.read_text(encoding='utf-8')
                    style = 'plt.style.use("代码/共享/plot_style.mplstyle")'
                    directory = 'FIG_DIR = Path("正文/第四章/图")'
                    assert style in original and directory in original
                    adapted = original.replace(style, '# 教学运行适配：使用平台内置中文绘图样式')
                    adapted = adapted.replace(directory, 'FIG_DIR = Path("/tmp/chapter4-figures")')
                    notebook.locator('[data-notebook-code]').fill(adapted)
                    run.click()
                    page.wait_for_function('()=>!document.querySelector("[data-notebook-run]").disabled', timeout=180000)
                    output = notebook.locator('[data-notebook-output]').inner_text()
                    check('chapter4:reference_code_runs', 'Traceback' not in output and '最小测试 RMSE' in output,
                          source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                          adaptations=['移除缺失外部样式，采用平台中文字体', '输出目录改为浏览器虚拟临时目录'], output=output[-2600:])
                    rows = re.findall(r'^\s*(\d+)\s+([\d.]+)\s+([\d.]+)\s*$', output, re.M)
                    check('chapter4:all_twelve_degrees_computed', [int(row[0]) for row in rows] == list(range(1, 13)))
                    check('chapter4:overfitting_visible', len(rows) == 12 and float(rows[-1][1]) < float(rows[0][1])
                          and float(rows[-1][2]) > min(float(row[2]) for row in rows))
                    check('chapter4:two_saved_closed_figures', notebook.locator('[data-notebook-plots] img').count() == 2)
                    check('chapter4:chinese_glyphs', 'missing from' not in output)
                    notebook.locator('[data-notebook-plots]').scroll_into_view_if_needed()
                    page.screenshot(path=str(FOLDER / 'chapter4-code-desktop.png'))
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        report['passed'] = bool(report['checks']) and all(row['passed'] for row in report['checks']) and not report['page_errors'] and not report['failed_http']
        (FOLDER / 'browser-report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps(report, ensure_ascii=False), flush=True)
    if not report['passed']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
