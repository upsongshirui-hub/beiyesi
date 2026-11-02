"""Real opaque-frame DOM regression for the generated lesson reading bridge.

No production documents, accounts, model calls, or speech requests are used.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[2]
ORIGIN = "http://word-reader.test"
SECTIONS = [
    {"anchor": "one", "id": "lesson-block-0", "index": 0},
    {"anchor": "two", "id": "lesson-block-4", "index": 4},
]
BODY = """
<style>main{height:270px;overflow:auto}.spacer{height:340px}.not-shown{display:none}</style>
<nav><p>SIDEBAR MUST NOT READ</p><a href="#two">第二节</a></nav>
<main>
 <section id="one"><h2>第一节风险分析</h2>
  <p id="first">风险需要结合<strong>机构之间的连接</strong>分析，<code>CODE_SECRET</code>不能只看平均值。<math><mi>MATH_SECRET</mi></math><span class="not-shown">INLINE_HIDDEN_SECRET</span></p>
  <ul><li id="list">列表自身的说明。<p id="nested">列表内的独立段落。</p><ul><li>下一层列表的正文。</li></ul></li></ul>
  <h4>小标题仍属于第一节</h4><p>小标题下面的讲解内容。</p>
  <p hidden>HIDDEN_SECRET</p><p class="not-shown">CSS_HIDDEN_SECRET</p><div aria-hidden="true"><p>ARIA_SECRET</p></div>
  <details><summary>折叠详情</summary><p>DETAILS_SECRET</p></details>
  <table><tr><td><p>TABLE_SECRET</p></td></tr></table>
  <section class="teaching-demo"><p>WIDGET_SECRET</p><label>参数<input id="slider" type="range"></label><button id="widget">计算实验</button></section>
  <article class="lab"><p>LAB_SECRET</p><textarea id="editor">print(1)</textarea><button id="run" data-run="lab1">运行代码</button><pre id="stdout">ready</pre></article>
  <p>自然正文继续讲解风险。</p><button id="control">CONTROL_SECRET</button>
 </section>
 <div class="spacer"></div>
 <section><h3 id="two">第二节系统性风险</h3><p id="second">系统性风险考虑整个金融体系是否能正常运转。</p><video id="video"></video></section>
 <div class="spacer"></div>
</main>
"""


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright:
        instance = playwright.chromium.launch(channel="msedge", headless=True)
        yield instance
        instance.close()


@pytest.fixture
def reader(browser):
    runtime = (ROOT / "web" / "word-preview-runtime.js").read_text(encoding="utf-8")
    runtime = runtime.replace("__JINKE_PREVIEW_ASSET_PREFIX__", json.dumps(ORIGIN + "/api/scoped-assets/"))
    child = '<!doctype html><html><head><meta charset="utf-8"><script>' + runtime + '</script></head><body>' + BODY + '</body></html>'
    parent = '''<!doctype html><script>
      window.messages=[];
      addEventListener('message', event => messages.push({origin:event.origin,...event.data}));
      window.command=data=>document.querySelector('iframe').contentWindow.postMessage({type:'jinke-word-reader-command',...data},'*');
    </script><iframe sandbox="allow-scripts allow-downloads" src="/child" style="width:900px;height:500px"></iframe>'''
    context = browser.new_context(viewport={"width": 1100, "height": 750})
    page = context.new_page()
    page.route(ORIGIN + "/**", lambda route: route.fulfill(content_type="text/html; charset=utf-8", body=child if route.request.url.endswith("/child") else parent))
    page.goto(ORIGIN + "/parent")
    page.wait_for_function("messages.some(message=>message.source==='jinke-word-course-reader'&&message.type==='ready')")
    frame = page.frames[1]
    yield page, frame
    context.close()


def command(page, **data):
    page.evaluate("data=>command(data)", data)


def configured(reader):
    page, frame = reader
    command(page, command="configure", sections=SECTIONS)
    page.wait_for_function("messages.some(message=>message.source==='jinke-word-course-reader'&&message.type==='read-blocks')")
    return page, frame


def blocks(page):
    return page.evaluate("messages.filter(message=>message.source==='jinke-word-course-reader'&&message.type==='read-blocks').at(-1).blocks")


def test_waits_for_trusted_configuration_and_preserves_opaque_frame(reader):
    page, frame = reader
    assert page.evaluate("messages.filter(message=>message.source==='jinke-word-course-reader').map(message=>message.type)") == ["ready"]
    assert page.evaluate("messages.find(message=>message.source==='jinke-word-course-reader').origin") == "null"
    for origin, source in [("http://untrusted.test", "parent"), (ORIGIN, "window")]:
        frame.evaluate("""({origin,source,sections})=>dispatchEvent(new MessageEvent('message',{
          origin, source:source==='parent'?parent:window,
          data:{type:'jinke-word-reader-command',command:'configure',sections}
        }))""", {"origin": origin, "source": source, "sections": SECTIONS})
    assert not page.evaluate("messages.some(message=>message.type==='read-blocks')")
    page, frame = configured(reader)
    assert len(blocks(page)) == 2
    assert "allow-same-origin" not in page.locator("iframe").get_attribute("sandbox")


def test_collects_actual_visible_prose_without_duplicate_lists_or_controls(reader):
    page, frame = configured(reader)
    result = blocks(page)
    assert [block["id"] for block in result] == ["lesson-block-0", "lesson-block-4"]
    text = " ".join(block["text"] for block in result)
    assert "风险需要结合机构之间的连接分析" in text
    assert "小标题仍属于第一节" in result[0]["text"]
    for word in ["SIDEBAR", "CODE_SECRET", "MATH_SECRET", "HIDDEN_SECRET", "CSS_HIDDEN", "INLINE_HIDDEN", "ARIA_SECRET", "DETAILS_SECRET", "TABLE_SECRET", "WIDGET_SECRET", "LAB_SECRET", "CONTROL_SECRET"]:
        assert word not in text
    for phrase in ["列表自身的说明。", "列表内的独立段落。", "下一层列表的正文。"]:
        assert text.count(phrase) == 1
    for block in result:
        assert all(paragraph["id"].startswith(block["id"] + "#word-") for paragraph in block["paragraphs"])
    assert frame.locator("#first").get_attribute("style") is None
    assert frame.locator("[data-jinke-word-reader-current]").count() == 0
    assert frame.locator("[data-jinke-word-reader-styles]").count() == 0
    # The source headings, links and content are retained; IDs are never rewritten.
    assert frame.locator("#one h2").inner_text() == "第一节风险分析"
    assert frame.locator('nav a').get_attribute("href") == "#two"


def test_clicks_choose_the_exact_paragraph_and_operating_code_pauses_reading(reader):
    page, frame = configured(reader)
    first_id = next(paragraph["id"] for paragraph in blocks(page)[0]["paragraphs"] if "风险需要" in paragraph["text"])
    frame.locator("#first strong").click()
    page.wait_for_function("messages.some(message=>message.type==='read-pick')")
    assert page.evaluate("messages.filter(message=>message.type==='read-pick').at(-1).readerId") == first_id
    frame.locator("#run").click()
    page.wait_for_function("messages.some(message=>message.type==='read-activity'&&message.reason==='正在运行代码')")
    frame.locator("#slider").dispatch_event("input")
    page.wait_for_function("messages.some(message=>message.type==='read-activity'&&message.reason==='正在操作互动实验')")
    frame.locator("#video").dispatch_event("play")
    page.wait_for_function("messages.some(message=>message.type==='read-activity'&&message.reason==='正在播放视频')")
    assert page.evaluate("messages.some(message=>message.type==='lesson-click')")


def test_marks_scroll_within_real_container_and_clear_does_not_change_layout(reader):
    page, frame = configured(reader)
    second_id = blocks(page)[1]["paragraphs"][-1]["id"]
    before = frame.locator("#second").evaluate("node=>({height:node.offsetHeight,width:node.offsetWidth})")
    command(page, command="read-state", playing=True)
    command(page, command="read-mark", readerId=second_id)
    frame.wait_for_selector("[data-jinke-word-reader-current]")
    frame.wait_for_function("document.querySelector('main').scrollTop>0")
    assert frame.locator("[data-jinke-word-reader-current]").get_attribute("id") == "second"
    assert frame.locator("#second").evaluate("node=>({height:node.offsetHeight,width:node.offsetWidth})") == before
    command(page, command="read-state", playing=False)
    frame.wait_for_function("!document.querySelector('[data-jinke-word-reader-current]')")
    assert frame.locator("html").get_attribute("data-jinke-word-reading") is None
    frame.locator("#second").scroll_into_view_if_needed()
    frame.locator("main").dispatch_event("scroll")
    page.wait_for_function("messages.some(message=>message.type==='read-position'&&message.readerId.startsWith('lesson-block-4#'))")


def test_remeasure_tracks_changed_visible_prose_and_keeps_request_id(reader):
    page, frame = configured(reader)
    frame.locator("#second").evaluate("node=>node.textContent='当前展示内容已更新，朗读直接使用这个新段落。'")
    page.wait_for_function("messages.filter(message=>message.type==='read-blocks').at(-1)?.blocks.some(block=>block.text.includes('当前展示内容已更新'))")
    command(page, command="read-request", requestId="manual-recheck")
    page.wait_for_function("messages.some(message=>message.type==='read-blocks'&&message.requestId==='manual-recheck')")
    # Config order is not DOM order, and duplicate anchors cannot create duplicates.
    command(page, command="configure", sections=[SECTIONS[1], SECTIONS[0], SECTIONS[0]])
    page.wait_for_timeout(150)
    assert [block["id"] for block in blocks(page)] == ["lesson-block-0", "lesson-block-4"]


def test_live_python_output_never_triggers_a_full_prose_rescan(reader):
    page, frame = configured(reader)
    # Count style reads, rather than only read-blocks responses: equal prose is
    # intentionally deduplicated, so messages alone cannot detect wasted work.
    frame.evaluate("""() => {
      const original=getComputedStyle;
      window.readerStyleReads=0;
      window.getComputedStyle=(...args)=>{readerStyleReads++;return original(...args);};
      document.querySelector('#stdout').firstChild.textContent='Python output changed';
      document.querySelector('#editor').value='print(42)';
      document.querySelector('.teaching-demo p').firstChild.textContent='Interactive result changed';
    }""")
    page.wait_for_timeout(220)
    assert frame.evaluate("readerStyleReads") == 0
