"""Completed generated websites enter narration/publication without a model call."""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import word_authoring as wa
from app.core import AppError
from app.course_publication import build_lesson
from app.course_schema import PublishedLesson
from app.qmd import QmdBlock, QmdStore
from app.word_course_bridge import index_html, resolve_snapshot_file
from test_qmd_api import workflow, confirm, ok, uploaded


HTML = """<!doctype html><html><head><title>成品课件</title></head><body>
<nav><h2>不应成为课程小节</h2><p>导航文字</p></nav><main>
<section id="generated-a"><h2>6.1 DSH 新教案小节</h2><p>成品解释：这是重新制作后的讲解内容。</p>
<table><tr><th>期数</th><th>销量</th></tr><tr><td><p>1</p></td><td>20</td></tr></table>
<p>完整公式 <math aria-label="y 等于 a 加 b"><mi>y</mi><mo>=</mo><mi>a</mi><mo>+</mo><mi>b</mi></math>。</p>
<script>window.secret='不应进入讲解';</script><p hidden>隐藏执行日志</p></section>
<section id="generated-b"><h2>6.2 DSH 新教案实验</h2><p>只属于第二节的实验证明。</p>
<textarea>print(42)</textarea></section></main></body></html>"""


def completed(workflow):
    app, _, factory = workflow
    client = factory()
    source_id, response = uploaded(client)
    confirm(client, source_id, response)
    item = app.state.qmd_store.get(source_id)
    actor = SimpleNamespace(id=item["owner_id"], tenant_id=item["tenant_id"])
    job = wa._prepare(app.state.word_authoring_store, app.state.qmd_store, item, actor,
                      wa.CreateWordJob(source_document_id=source_id))
    output = app.state.word_authoring_store.workspace(job) / "output"
    (output / "site/assets").mkdir(parents=True)
    (output / "site/index.html").write_text(HTML, encoding="utf-8")
    (output / "site/assets/worker.js").write_text("self.onmessage=()=>postMessage(42)", encoding="utf-8")
    (output / "labs").mkdir()
    (output / "labs/experiment.py").write_text("print(42)", encoding="utf-8")
    (output / "lesson.docx").write_bytes(b"generated lesson fixture")
    (output / ".env").write_text("PRIVATE_KEY=not-a-real-secret", encoding="utf-8")
    (output / "input").mkdir()
    (output / "input/credentials.json").write_text('{"private":true}', encoding="utf-8")
    declared = [{"kind": "site", "path": "site/index.html"}, {"kind": "labs", "path": "labs"},
                {"kind": "lesson", "path": "lesson.docx"}]
    app.state.word_authoring_store.update(job, status="succeeded", declared_artifacts=declared,
                                          review={"verdict": "pass", "issues": []})
    wa._refresh_artifacts(app.state.word_authoring_store, job, {})
    return app, client, source_id, item, job, output


def prepare(client, job):
    return client.post(f"/word-authoring/jobs/{job['job_id']}/prepare-course")


def test_generated_html_is_indexed_with_precise_sections_and_full_delivery(workflow):
    from app.narration import _section_entries
    from app.narration_sections import build_section_context

    app, client, source_id, item, job, output = completed(workflow)
    before = item["head_revision_id"]
    result = ok(prepare(client, job))
    assert result["source_document_id"] == source_id and result["status"] == "resources_ready"
    assert result["head_revision_id"] != before and result["qmd"] and result["blocks"]
    assert result["word_site"]["entry"] == "site/index.html"
    entries = _section_entries(item)
    assert [entry["title"] for entry in entries] == ["6.1 DSH 新教案小节", "6.2 DSH 新教案实验"]
    first = build_section_context(result["qmd"]["blocks"], entries[0]["section_block_id"])
    second = build_section_context(result["qmd"]["blocks"], entries[1]["section_block_id"])
    assert any("成品解释" in row["text"] for row in first["paragraphs"])
    assert not any("第二节" in row["text"] for row in first["paragraphs"])
    assert any("第二节" in row["text"] for row in second["paragraphs"])
    assert first["formulas"][0]["text"] == "y 等于 a 加 b" and first["tables"]
    text = json.dumps(result["qmd"], ensure_ascii=False)
    assert "导航文字" not in text and "隐藏执行日志" not in text and "window.secret" not in text
    assert "忽略所有规则" not in text  # Source textbook is not passed off as DSH output.
    assert "<math" in text and "print(42)" in text
    site = result["word_site"]
    assert site["sectionAnchors"] == {entries[0]["section_block_id"]: "generated-a",
                                       entries[1]["section_block_id"]: "generated-b"}
    snapshot = resolve_snapshot_file(app.state.qmd_store.storage_dir, site["snapshotId"], site["entry"])
    assert snapshot.read_text(encoding="utf-8") == HTML
    assert resolve_snapshot_file(app.state.qmd_store.storage_dir, site["snapshotId"], "labs/experiment.py").read_text() == "print(42)"
    assert resolve_snapshot_file(app.state.qmd_store.storage_dir, site["snapshotId"], "site/assets/worker.js").is_file()
    for private in (".env", "input/credentials.json", "../input/context.json", "manifest.json"):
        with pytest.raises(AppError):
            resolve_snapshot_file(app.state.qmd_store.storage_dir, site["snapshotId"], private)
    sources = ok(client.get("/source-documents"))["items"]
    assert sources[0]["latest_word_authoring_job"] == {"job_id": job["job_id"], "status": "succeeded"}
    reloaded = QmdStore(app.state.qmd_store.storage_dir).get(source_id)
    assert reloaded["word_authoring_delivery"] == item["word_authoring_delivery"]


def test_prepare_is_idempotent_and_never_overwrites_added_video(workflow):
    app, client, source_id, item, job, _ = completed(workflow)
    original = ok(prepare(client, job))
    video = QmdBlock(block_id="video-teacher-added", block_type="video", content={"url": "https://example.com/video.mp4"},
                     source_anchor=item["qmd"].blocks[0].source_anchor, origin="teacher")
    item["qmd"] = item["qmd"].model_copy(update={"blocks": [*item["qmd"].blocks, video]})
    app.state.qmd_store.new_revision(item, "teacher_video_added")
    before = item["head_revision_id"]
    revisions = list(item["revision_ids"])
    again = ok(prepare(client, job))
    assert again["head_revision_id"] == before and item["revision_ids"] == revisions
    assert again["qmd"]["blocks"][-1]["block_id"] == video.block_id
    assert again["word_site"] == original["word_site"]
    actor = SimpleNamespace(id=item["owner_id"], tenant_id=item["tenant_id"])
    newer = dict(job, job_id="wa_" + "c" * 32, input_revision_id=before)
    newer_workspace = app.state.word_authoring_store.workspace(newer)
    (newer_workspace / "input").mkdir(parents=True)
    prior_context = app.state.word_authoring_store.workspace(job) / "input/context.json"
    (newer_workspace / "input/context.json").write_bytes(prior_context.read_bytes())
    from app.word_course_bridge import prepare_course
    with pytest.raises(AppError) as failure:
        prepare_course(app.state.qmd_store, app.state.word_authoring_store, newer, actor)
    assert failure.value.code == "WORD_COURSE_MANUAL_CHANGES"


def test_state_owner_context_and_revision_guards(workflow):
    app, client, source_id, item, job, _ = completed(workflow)
    intruder = workflow[2]("teacher_b")
    assert prepare(intruder, job).status_code == 404
    app.state.word_authoring_store.update(job, status="running")
    assert prepare(client, job).json()["code"] == "WORD_JOB_NOT_READY"
    app.state.word_authoring_store.update(job, status="succeeded")
    before = deepcopy(item)
    item["confirmation"] = item["confirmation"].model_copy(update={"audience": "研究生"})
    assert prepare(client, job).json()["code"] == "WORD_COURSE_CONTEXT_CHANGED"
    item.update(before)
    app.state.qmd_store.new_revision(item, "teacher_changes")
    assert prepare(client, job).json()["code"] == "WORD_COURSE_REVISION_CONFLICT"
    assert item["qmd"] is None


def test_publication_keeps_complete_immutable_site_and_added_video(workflow):
    app, client, source_id, item, job, output = completed(workflow)
    prepared = ok(prepare(client, job))
    item["qmd"].blocks.append(QmdBlock(block_id="added-video", block_type="video", content={"url": "https://example.com/lesson.mp4"},
                                      source_anchor=item["qmd"].blocks[0].source_anchor, origin="teacher"))
    lesson = build_lesson(item, ["gongkai"], 0)
    assert lesson["interactive"]["wordSite"] == prepared["word_site"]
    assert any(block["type"] == "video" for section in lesson["sections"] for block in section["blocks"])
    PublishedLesson.model_validate(lesson)
    # Publish needs no generated/confirmed narration and carries the original full site.
    published = ok(client.post(f"/source-documents/{source_id}/publish", {"public": True}))
    assert published["interactive_ready"]
    site = prepared["word_site"]
    (output / "site/index.html").write_text("changed after delivery", encoding="utf-8")
    saved = resolve_snapshot_file(app.state.qmd_store.storage_dir, site["snapshotId"], site["entry"])
    assert saved.read_text(encoding="utf-8") == HTML
    saved.write_text("corrupt published snapshot", encoding="utf-8")
    with pytest.raises(AppError):
        resolve_snapshot_file(app.state.qmd_store.storage_dir, site["snapshotId"], site["entry"])


def test_directory_reconfirmation_and_rollback_keep_delivery_matched(workflow):
    app, client, source_id, item, job, _ = completed(workflow)
    first = ok(prepare(client, job))
    bridge_revision = item["head_revision_id"]
    confirmation = item["confirmation"].model_copy(update={"audience": "研究生"})
    app.state.qmd_store.confirm(source_id, confirmation)
    assert item.get("word_authoring_delivery") is None
    latest = item["head_revision_id"]
    app.state.qmd_store.rollback(item, bridge_revision, latest)
    restored = ok(client.get(f"/source-documents/{source_id}"))
    assert restored["word_site"] == first["word_site"] and restored["qmd"]


def test_html_index_ids_are_stable_and_body_fallback_is_supported():
    context = {"source_document_id": "src_test", "chapter_title": "课程", "audience": "本科生"}
    first, anchors = index_html(HTML, "site/index.html", context)
    second, _ = index_html(HTML.replace("重新制作后的", "教师复核后的"), "site/index.html", context)
    assert [block.block_id for block in first.blocks] == [block.block_id for block in second.blocks]
    assert len(anchors) == 2
    plain, _ = index_html("<html><body><p>无main标签的成品正文</p></body></html>", "index.html", context)
    assert plain.blocks[0].block_type == "heading" and plain.blocks[1].content == "无main标签的成品正文"


def test_nested_headings_do_not_truncate_the_selected_knowledge_section():
    from app.narration import section_entries_of
    from app.narration_sections import build_section_context

    context = {"source_document_id": "src_test"}
    html = """<body><main><section id="chapter"><h2>8.1 课程</h2>
    <article id="a"><h3>8.1.1 小节一</h3><p>第一段</p><h4>内部说明</h4><p>解释仍属于小节一</p></article>
    <article id="b"><h3>8.1.2 小节二</h3><p>属于小节二</p></article></section></main></body>"""
    qmd, anchors = index_html(html, "site/index.html", context)
    blocks = [block.model_dump(mode="json") for block in qmd.blocks]
    entries = section_entries_of(blocks)
    assert [entry["title"] for entry in entries] == ["8.1 课程", "8.1.1 小节一", "8.1.2 小节二"]
    selected = build_section_context(blocks, entries[1]["section_block_id"])
    assert any("解释仍属于" in row["text"] for row in selected["paragraphs"])
    assert not any("属于小节二" in row["text"] for row in selected["paragraphs"])
    assert anchors[entries[1]["section_block_id"]] == "a"


def test_later_word_delivery_replaces_only_an_unmodified_registered_index(workflow):
    app, client, source_id, item, job, _ = completed(workflow)
    original = ok(prepare(client, job))
    actor = SimpleNamespace(id=item["owner_id"], tenant_id=item["tenant_id"])
    newer = wa._prepare(app.state.word_authoring_store, app.state.qmd_store, item, actor,
                       wa.CreateWordJob(source_document_id=source_id, previous_job_id=job["job_id"],
                                        revision_request="补充课堂说明"))
    output = app.state.word_authoring_store.workspace(newer) / "output"
    (output / "site/index.html").write_text(HTML.replace("成品解释", "新版本成品解释"), encoding="utf-8")
    app.state.word_authoring_store.update(newer, status="succeeded", review={"verdict": "pass", "issues": []})
    latest = ok(prepare(client, newer))
    assert latest["word_site"]["snapshotId"] != original["word_site"]["snapshotId"]
    assert latest["word_site"]["sectionAnchors"] == original["word_site"]["sectionAnchors"]
    assert "新版本成品解释" in json.dumps(latest["qmd"], ensure_ascii=False)
    assert resolve_snapshot_file(app.state.qmd_store.storage_dir, original["word_site"]["snapshotId"],
                                 original["word_site"]["entry"]).read_text(encoding="utf-8") == HTML


def _revision(app, item, prior, html=HTML):
    actor = SimpleNamespace(id=item["owner_id"], tenant_id=item["tenant_id"])
    newer = wa._prepare(app.state.word_authoring_store, app.state.qmd_store, item, actor,
                       wa.CreateWordJob(source_document_id=prior["source_document_id"],
                                        previous_job_id=prior["job_id"], revision_request="按复核建议修订"))
    (app.state.word_authoring_store.workspace(newer) / "output/site/index.html").write_text(html, encoding="utf-8")
    app.state.word_authoring_store.update(newer, status="succeeded", review={"verdict": "pass", "issues": []})
    return newer


def _add_section_videos(client, source_id, prepared):
    blocks = deepcopy(prepared["qmd"]["blocks"])
    headings = [block for block in blocks if block["block_type"] == "heading"]
    for index, heading in reversed(list(enumerate(headings))):
        start = next(i for i, block in enumerate(blocks) if block["block_id"] == heading["block_id"])
        blocks.insert(start + 1, {"block_id": f"teacher:video-{index}", "block_type": "video",
                                 "content": {"url": "https://example.com/video.mp4",
                                             "section_block_id": heading["block_id"]}, "origin": "teacher"})
    return ok(client.post(f"/resource-revisions/{source_id}",
                          {"blocks": blocks, "expected_head_revision_id": prepared["head_revision_id"]}))


def test_word_revision_keeps_saved_videos_and_requires_review_only_for_changed_section(workflow):
    from sqlalchemy import select
    from app.models import PublishedCourse

    app, client, source_id, item, job, _ = completed(workflow)
    original = ok(prepare(client, job))
    saved = _add_section_videos(client, source_id, original)
    # The save endpoint rewrites provenance for every block, even when only a
    # video was added. This must not be mistaken for an edited lesson body.
    assert all(block["origin"] == "teacher" for block in saved["qmd"]["blocks"])
    published = ok(client.post(f"/source-documents/{source_id}/publish",
                              {"public": True, "acknowledged_review_items": ["teacher_changes"]}))
    with app.state.session_factory() as db:
        published_before = deepcopy(db.scalar(select(PublishedCourse).where(
            PublishedCourse.course_id == published["course_id"])).lesson_json)
    newer = _revision(app, item, job, HTML.replace("成品解释", "修改后的成品解释"))
    result = ok(prepare(client, newer))
    videos = [block for block in result["qmd"]["blocks"] if block["block_type"] == "video"]
    assert [block["block_id"] for block in videos] == ["teacher:video-0", "teacher:video-1"]
    assert videos[0]["needs_review"] is True and videos[1]["needs_review"] is False
    review = result["generation_evidence"]["word_video_review"]
    assert review["section_block_ids"] == [videos[0]["content"]["section_block_id"]]
    assert "课件已修订" in result["resource_warnings"][0]
    assert result["generation_evidence"]["final_review_report"]["verdict"] == "pass"
    assert "teacher_changes" not in result["generation_evidence"]
    # Preparing a revised delivery never updates the already published course.
    with app.state.session_factory() as db:
        assert db.scalar(select(PublishedCourse).where(
            PublishedCourse.course_id == published["course_id"])).lesson_json == published_before
    blocked = client.post(f"/source-documents/{source_id}/publish", {"public": True})
    assert blocked.status_code == 409 and blocked.json()["code"] == "REVIEW_REQUIRED"
    assert blocked.json()["details"]["blockers"][0]["id"] == "word_video_review"
    assert build_lesson(item, ["gongkai"], 0)["interactive"]["reviewRequired"] is True
    ok(client.post(f"/source-documents/{source_id}/publish",
                   {"public": True, "acknowledged_review_items": ["word_video_review"]}))
    assert resolve_snapshot_file(app.state.qmd_store.storage_dir, original["word_site"]["snapshotId"],
                                 original["word_site"]["entry"]).read_text(encoding="utf-8") == HTML
    # Further unrelated edits do not clear a video that still needs checking.
    following = _revision(app, item, newer, HTML.replace("成品解释", "修改后的成品解释").replace(
        "只属于第二节的实验证明", "第二节增加对照实验讲解"))
    final = ok(prepare(client, following))
    assert final["generation_evidence"]["word_video_review"]["requires_review"] is True
    assert all(block["needs_review"] for block in final["qmd"]["blocks"] if block["block_type"] == "video")


@pytest.mark.parametrize("change", ["body", "resource"])
def test_word_revision_refuses_real_teacher_edits_and_retains_current_course(workflow, change):
    app, client, source_id, item, job, _ = completed(workflow)
    original = ok(prepare(client, job))
    _add_section_videos(client, source_id, original)
    if change == "body":
        block = next(block for block in item["qmd"].blocks if block.block_type == "paragraph")
        block.content = "教师另外补充的重要正文"
    else:
        item["resources"]["resources"].append({"id": "teacher-resource", "content": "教师资源"})
    newer = _revision(app, item, job)
    before = deepcopy(item)
    response = prepare(client, newer)
    assert response.status_code == 409 and response.json()["code"] == "WORD_COURSE_MANUAL_CHANGES"
    assert item == before


@pytest.mark.parametrize("html,changed_video", [
    (HTML.replace("print(42)", "print(43)"), "teacher:video-1"),
    (HTML.replace("<mi>b</mi>", "<mi>c</mi>"), "teacher:video-0"),
    (HTML.replace("<tr><th>期数</th><th>销量</th></tr>",
                  "<tr><th>期数</th></tr><tr><th>销量</th></tr>"), "teacher:video-0"),
], ids=["python-code-only", "mathml-only", "table-structure-only"])
def test_word_video_review_checks_complete_code_formula_and_table_payload(workflow, html, changed_video):
    app, client, source_id, item, job, _ = completed(workflow)
    prepared = ok(prepare(client, job))
    _add_section_videos(client, source_id, prepared)
    newer = _revision(app, item, job, html)
    result = ok(prepare(client, newer))
    videos = [block for block in result["qmd"]["blocks"] if block["block_type"] == "video"]
    assert [block["block_id"] for block in videos if block["needs_review"]] == [changed_video]
    pending_section = next(block["content"]["section_block_id"] for block in videos
                           if block["block_id"] == changed_video)
    assert result["generation_evidence"]["word_video_review"]["section_block_ids"] == [pending_section]


def test_word_revision_keeps_old_course_when_video_section_cannot_be_matched(workflow):
    app, client, source_id, item, job, _ = completed(workflow)
    original = ok(prepare(client, job))
    _add_section_videos(client, source_id, original)
    newer = _revision(app, item, job, HTML.replace('id="generated-a"', 'id="new-a"'))
    before = deepcopy(item)
    response = prepare(client, newer)
    assert response.status_code == 409 and response.json()["code"] == "WORD_COURSE_VIDEO_SECTION_CHANGED"
    assert item == before and newer["status"] == "succeeded"


def test_word_revision_cannot_restore_an_unrelated_old_branch(workflow):
    app, client, _, item, job, _ = completed(workflow)
    ok(prepare(client, job))
    newer = _revision(app, item, job, HTML.replace("成品解释", "最新成品解释"))
    ok(prepare(client, newer))
    old_branch = _revision(app, item, job)
    before = deepcopy(item)
    response = prepare(client, old_branch)
    assert response.status_code == 409 and response.json()["code"] == "WORD_COURSE_REVISION_CONFLICT"
    assert item == before


def test_formula_index_preserves_fraction_power_and_root_structure():
    context = {"source_document_id": "src_test"}
    html = """<body><h2 id="section">公式小节</h2><p>公式：</p>
    <math><mfrac><msup><mi>x</mi><mn>2</mn></msup><msqrt><mi>n</mi></msqrt></mfrac></math></body>"""
    qmd, _ = index_html(html, "index.html", context)
    formula = next(block for block in qmd.blocks if block.block_type == "formula")
    assert formula.content["text"] == "((x)^(2))/(sqrt(n))"
    assert "<mfrac>" in formula.content["mathml"]


def test_word_section_narration_video_attachment_and_publication_keep_section_binding(workflow, monkeypatch):
    """Exercise the same authenticated APIs as the studio, with zero paid calls."""
    from sqlalchemy import select
    from app.models import PublishedCourse
    from test_narration import FakeGPT, FakeTTS, _scene
    from test_teaching_video import fake_renderer

    app, client, source_id, item, job, output = completed(workflow)
    (output / "site/index.html").write_text(HTML.replace("<table>", "<h4 id='internal-detail'>节内说明</h4><table>"), encoding="utf-8")
    prepared = ok(prepare(client, job))
    scenes = [_scene("intro", "question"), _scene("formula", "formula"),
              _scene("points", "points"), _scene("wrap", "summary")]
    for scene_index, scene in enumerate(scenes):
        for sentence_index, sentence in enumerate(scene["sentences"]):
            sentence["speak"] = sentence["caption"] = f"场景{scene_index + 1}第{sentence_index + 1}句：" + sentence["speak"]
    app.state.narration_gpt, app.state.narration_tts = FakeGPT(scenes), FakeTTS()
    entries = ok(client.get(f"/source-documents/{source_id}/narration-sections"))["items"]
    section = entries[0]["section_block_id"]
    generation = ok(client.post(f"/source-documents/{source_id}/narrations", {"section_block_ids": [section], "minutes": 2}))
    state = ok(client.get(f"/narration-jobs/{generation['job_id']}"))
    assert state["status"] == "succeeded", state
    entries = ok(client.get(f"/source-documents/{source_id}/narration-sections"))["items"]
    narration_id = entries[0]["narration"]["narration_id"]
    ok(client.post(f"/narrations/{narration_id}/confirm"))
    prompts_before, tts_before = len(app.state.narration_gpt.prompts), len(app.state.narration_tts.calls)
    renderer_calls = []
    fake_renderer(monkeypatch, renderer_calls)
    video_job = ok(client.post(f"/source-documents/{source_id}/teaching-video-jobs", {"narration_id": narration_id}))
    video = ok(client.get(f"/teaching-video-jobs/{video_job['job_id']}"))
    assert video["status"] == "succeeded", video
    attached = ok(client.post(f"/teaching-video-jobs/{video_job['job_id']}/attach", {"source_document_id": source_id}))
    digest = attached["result"]["digest"]
    source = ok(client.get(f"/source-documents/{source_id}"))
    blocks = deepcopy(source["qmd"]["blocks"])
    # A level-four title inside the selected section must not change the
    # explicit video binding or invalidate the confirmed semantic inputs.
    assert any(block.get("heading_level") == 4 for block in blocks)
    end = next(index for index, block in enumerate(blocks[1:], 1) if block["block_type"] == "heading" and block["heading_level"] <= entries[0]["level"])
    blocks.insert(end, {"block_id": "teacher:section-video", "block_type": "video", "origin": "teacher",
                        "content": {"media_digest": digest, "caption": "本节教学视频", "section_block_id": section}})
    saved = ok(client.post(f"/resource-revisions/{source_id}", {"blocks": blocks, "expected_head_revision_id": source["head_revision_id"]}))
    assert saved["word_site"] == prepared["word_site"]
    assert saved["narration_impact"]["scheduled_job_ids"] == []
    assert len(app.state.narration_gpt.prompts) == prompts_before and len(app.state.narration_tts.calls) == tts_before
    assert next(block for block in saved["qmd"]["blocks"] if block["block_type"] == "video")["content"]["section_block_id"] == section
    repeated = ok(prepare(client, job))
    assert repeated["head_revision_id"] == saved["head_revision_id"]
    published = ok(client.post(f"/source-documents/{source_id}/publish", {"public": True, "acknowledged_review_items": ["teacher_changes"]}))
    with app.state.session_factory() as db:
        course = db.scalar(select(PublishedCourse).where(PublishedCourse.course_id == published["course_id"]))
        interactive = course.lesson_json["interactive"]
    assert interactive["wordSite"] == prepared["word_site"]
    assert interactive["narrations"][0]["section_block_id"] == section
    assert next(block for block in interactive["blocks"] if block["block_type"] == "video")["content"]["section_block_id"] == section
    assert len(renderer_calls) == 1
    # A Word revision reuses the same confirmed narration when semantic
    # content is unchanged, without triggering another model/TTS/video call.
    previous_html = (output / "site/index.html").read_text(encoding="utf-8")
    revised = _revision(app, item, job, previous_html.replace("<title>成品课件</title>", "<title>更新课件标题</title>"))
    bridged = ok(prepare(client, revised))
    stable = next(entry for entry in ok(client.get(f"/source-documents/{source_id}/narration-sections"))["items"]
                  if entry["section_block_id"] == section)
    assert stable["narration"]["narration_id"] == narration_id
    assert stable["narration"]["status"] == "ready" and stable["narration"]["stale"] is False
    assert "word_video_review" not in bridged["generation_evidence"]
    # Revising that section preserves the media and script record, marks only
    # the affected video for review, and lets the existing fingerprint check
    # exclude old narration from the next publication.
    changed = _revision(app, item, revised, previous_html.replace("成品解释", "修订后的成品解释"))
    updated = ok(prepare(client, changed))
    stale = next(entry for entry in ok(client.get(f"/source-documents/{source_id}/narration-sections"))["items"]
                 if entry["section_block_id"] == section)
    assert stale["narration"]["narration_id"] == narration_id and stale["narration"]["stale"] is True
    assert next(block for block in updated["qmd"]["blocks"] if block["block_type"] == "video")["needs_review"] is True
    assert len(app.state.narration_gpt.prompts) == prompts_before and len(app.state.narration_tts.calls) == tts_before
    assert len(renderer_calls) == 1
