"""Regression checks for the graph used in the published student classroom."""

import pytest

from app.word_course_bridge import index_html, _snapshot
from app.course_publication import _sections
from xueyuan.kecheng import published_graph
from test_qmd_api import workflow, ok
from test_word_course_access import ready_teacher, published_word


HTML = """<main><section id="sec"><h2>2.1 数据分析</h2><p>协整是指多个非平稳序列具有平稳的线性组合。</p></section></main>"""
DATA = """window.CONCEPTS = [/* unrelated */
 {id:"a",label:"A/工具",size:.9,section:"2.1",def:"保留 ]、//、{ } 与 \\"引号\\"。",why:"补充",rel:["a","b","missing"]},
 {id:"b",label:"B",sec:"sec",one:"下一步",rel:["a"],},
];"""


def make_lesson(tmp_path, code, *, external=False):
    output = tmp_path / "output"
    output.mkdir()
    if external:
        (output / "data.js").write_text(code, encoding="utf8")
        script = '<script src="data.js"></script>'
    else:
        script = f"<script>{code}</script>"
    html = HTML + script
    (output / "index.html").write_text(html, encoding="utf8")
    site = _snapshot(tmp_path, output, "index.html", "fake")
    qmd, anchors = index_html(html, "index.html", {"source_document_id": "test"})
    site["sectionAnchors"] = anchors
    sections, _, index = _sections(qmd, [])
    return dict(sections=sections, interactive=dict(wordSite=site, sectionAnchors=index))


@pytest.mark.parametrize("external", [False, True])
def test_static_data_and_snapshot_integrity(tmp_path, external):
    lesson = make_lesson(tmp_path, DATA, external=external)
    graph = published_graph(lesson, tmp_path)
    assert [n["name"] for n in graph["nodes"]] == ["A/工具", "B"]
    assert graph["nodes"][0]["explanation"] == '保留 ]、//、{ } 与 "引号"。'
    assert all(n["anchor"] == lesson["sections"][0]["blocks"][0]["id"] for n in graph["nodes"])
    assert len(graph["edges"]) == 1 and graph["edges"][0]["type"] == "related"
    assert published_graph(lesson, tmp_path) == graph
    site = lesson["interactive"]["wordSite"]
    (
        tmp_path
        / "word-course-snapshots"
        / site["snapshotId"]
        / "files"
        / ("data.js" if external else "index.html")
    ).write_text("changed")
    assert published_graph(lesson, tmp_path) == published_graph(lesson)


def test_direction_and_kg(tmp_path):
    lesson = make_lesson(
        tmp_path,
        """window.KG={nodes:[{id:"x",label:"X",desc:"一",section:"#sec",related:["z"]},
    {id:"y",label:"Y",desc:"二",prereq:["x"]},{id:"z",label:"Z",desc:"三"}],edges:[["y","z","contrast"]]};""",
    )
    graph = published_graph(lesson, tmp_path)
    a, b, c = [node["id"] for node in graph["nodes"]]
    assert {(e["start"], e["end"], e["type"]) for e in graph["edges"]} == {
        (a, b, "prerequisite"),
        (b, c, "contrast"),
    }
    assert graph["nodes"][0]["anchor"] and not graph["nodes"][2]["anchor"]


@pytest.mark.parametrize(
    "code",
    [
        'window.CONCEPTS=[{id:"x",label:compute()}]',
        "window.CONCEPTS=[",
        'window.CONCEPTS=[null,{}, {id:"x",label:"X"}]',
        '// window.CONCEPTS=[{id:"a",label:"fake",def:"bad"}]',
    ],
)
def test_unusable_data_falls_back(tmp_path, code):
    lesson = make_lesson(tmp_path, code)
    assert published_graph(lesson, tmp_path) == published_graph(lesson)
    assert published_graph(lesson)["nodes"][0]["name"] == "协整"


def test_section_index_with_many_cards(tmp_path):
    from xueyuan.zhishi import build_index

    lesson = make_lesson(tmp_path, "")
    html = HTML.replace("</section>", "<h3>卡片</h3><p>说明</p>" * 110 + "</section>")
    out = tmp_path / "dense"
    out.mkdir()
    (out / "index.html").write_text(html, encoding="utf8")
    site = _snapshot(tmp_path, out, "index.html", "dense")
    site["sectionAnchors"] = lesson["interactive"]["wordSite"]["sectionAnchors"]
    lesson["interactive"]["wordSite"] = site
    section = lesson["sections"][0]
    section["blocks"] = [dict(id=section["blocks"][0]["id"], type="text", text="导读")]
    idx, report = build_index(lesson, tmp_path)
    assert [n["name"] for n in idx["nodes"]] == ["协整"] and not report["blocked"]
    assert idx["nodes"][0]["anchor"] == section["blocks"][0]["id"]
    assert section["blocks"][0]["text"] == "导读"


def test_authenticated_published_graph(published_word, tmp_path):
    from app.models import PublishedCourse
    from sqlalchemy import select

    s = published_word
    store = s.app.state.qmd_store.storage_dir
    out = tmp_path / "graph"
    out.mkdir()
    (out / "index.html").write_text(HTML + "<script>" + DATA + "</script>", encoding="utf8")
    site = _snapshot(store, out, "index.html", "fake")
    with s.app.state.session_factory() as db:
        c = db.scalar(select(PublishedCourse).where(PublishedCourse.course_id == s.published["course_id"]))
        c.lesson_json = {**c.lesson_json, "interactive": {**c.lesson_json["interactive"], "wordSite": site}}
        db.commit()
    path = s.content_path.replace("/content?", "/graph?")
    assert [n["name"] for n in ok(s.pupil.get(path))["nodes"]] == ["A/工具", "B"]
    assert s.outsider.get(path).status_code in (403, 404)
    assert s.pupil.get(path + "old").status_code in (404, 409)
