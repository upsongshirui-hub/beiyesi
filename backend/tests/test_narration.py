"""智慧讲解：小节列表、生成（假 GPT）、配音（假 TTS）、编辑、确认、发布与学生音频授权。"""
import io
import struct

import pytest

from app.narration_models import validate_narration_structure
from app.narration_store import NarrationStore
from app.narration_tts import AudioCache, VoiceSettings
from test_m1 import ok, setup, student, teacher  # noqa: F401  (pytest fixture)
from test_qmd_api import sample_docx


def _silent_mp3(milliseconds: int) -> bytes:
    """Build a valid MPEG-1 Layer III stream of silent frames (~26 ms each)."""
    header = struct.pack(">I", 0xFFFB9064)  # 128 kbps, 44.1 kHz, mono-compatible frame
    frame = header + b"\x00" * (417 - 4)
    return frame * max(2, milliseconds // 26)


class FakeTTS:
    name, model, configured = "fake", "fake-v1", True
    default_voice = "teacher"
    voices = [{"id": "teacher", "label": "测试音色"}]

    def __init__(self):
        self.calls = []

    async def synthesize(self, text, voice):
        self.calls.append(text)
        return _silent_mp3(400 + 40 * len(text))


def _scene(scene_id, layout, *, pause=False, image=None):
    elements = [{"id": "head", "kind": "heading", "text": "标题"},
                {"id": "card_a", "kind": "card", "label": "要点", "text": "说明"}]
    if image:
        elements.append({"id": "pic", "kind": "image", "asset_path": image})
    if layout == "formula":
        elements.append({"id": "rate", "kind": "value", "label": "窗口", "from_value": 3, "to_value": 8})
    sentences = [
        {"id": "s1", "speak": "先看一个问题。", "caption": "先看一个问题。", "actions": [{"type": "highlight", "element_id": "head"}]},
        {"id": "s2", "speak": "再看这张卡片。", "caption": "再看这张卡片。", "actions": [{"type": "reveal", "element_id": "card_a"}]},
    ]
    if layout == "formula":
        sentences[1]["actions"].append({"type": "set_value", "element_id": "rate", "from_value": 3, "to_value": 8})
    scene = {"id": scene_id, "title": f"场景 {scene_id}", "layout": layout, "elements": elements, "sentences": sentences}
    if pause:
        scene["pause"] = {"question": "窗口变大会怎样？", "options": ["更平滑", "更敏感"], "answer_index": 0,
                          "explanation": "均值包含更多期，所以更平滑。"}
    return scene


class FakeGPT:
    def __init__(self, scenes=None):
        self.prompts = []
        self.scenes = scenes

    async def generate_json(self, *, system, user, schema, task):
        self.prompts.append((task, user))
        if task == "narration_scene_rewrite":
            return {"scene": {**_scene("s_rewrite", "points"), "title": "重写后的场景"}}
        return {"scenes": self.scenes or [_scene("intro", "question"), _scene("formula", "formula", pause=True),
                                          _scene("points", "points"), _scene("wrap", "summary")]}


@pytest.fixture
def course(setup, tmp_path):
    app, _, admin, factory = setup
    app.state.narration_store = NarrationStore(tmp_path / "narration")
    app.state.narration_tts = FakeTTS()
    app.state.narration_gpt = FakeGPT()
    instructor, _ = teacher(admin, factory)
    uploaded = ok(instructor.write("/source-documents/uploads", files={"file": (
        "chapter6.docx", sample_docx(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}))
    source_id = uploaded["source_document_id"]
    ok(instructor.write(f"/source-document-versions/{source_id}/confirm-outline", {
        "chapter_ids": [item["id"] for item in uploaded["parse_result"]["chapters"]], "include_full_text": True,
        "course_title": "经济数据分析", "chapter_title": "第6章 时间序列预测", "audience": "本科生",
        "learning_objectives": ["解释移动平均"]}))
    item = app.state.qmd_store.get(source_id)
    app.state.qmd_store.put_qmd(source_id, item["confirmed_qmd"], item["head_revision_id"])
    return app, admin, factory, instructor, source_id


def _put(client, path, body):
    from uuid import uuid4
    from test_m1 import ORIGIN, PREFIX
    return client.http.put(PREFIX + path, json=body, headers={
        "Origin": ORIGIN, "Idempotency-Key": str(uuid4()), "X-CSRF-Token": client.csrf or ""})


def _generate(instructor, source_id, section):
    job = ok(instructor.write(f"/source-documents/{source_id}/narrations",
                              {"section_block_ids": [section], "style": "concept", "minutes": 2}), (202,))
    state = ok(instructor.get(f"/narration-jobs/{job['job_id']}"))
    assert state["status"] == "succeeded", state
    sections = ok(instructor.get(f"/source-documents/{source_id}/narration-sections"))["items"]
    return next(entry for entry in sections if entry["section_block_id"] == section)


def test_sections_listed_and_generation_dubs_every_sentence(course):
    app, _, _, instructor, source_id = course
    listing = ok(instructor.get(f"/source-documents/{source_id}/narration-sections"))
    assert listing["tts_ready"] is True and listing["items"], listing
    section = listing["items"][0]["section_block_id"]
    context = ok(instructor.get(f"/source-documents/{source_id}/narration-sections/{section}/context"))
    assert context["section_block_id"] == section and context["block_ids"][0] == section

    entry = _generate(instructor, source_id, section)
    view = entry["narration"]
    assert view["status"] == "review_required" and view["scene_count"] == 4
    assert view["dubbed"] == view["sentence_count"] == 8 and view["duration_ms"] > 0
    # The prompt only carries the chosen section, and the GPT call was the narration task.
    task, prompt = app.state.narration_gpt.prompts[0]
    assert task == "narration_script" and "小节标题" in prompt

    record = ok(instructor.get(f"/narrations/{view['narration_id']}"))["narration"]
    digest = record["scenes"][0]["sentences"][0]["audio_hash"]
    audio = instructor.get(f"/narrations/{record['id']}/audio/{digest}")
    assert audio.status_code == 200 and audio.headers["content-type"] == "audio/mpeg"
    assert instructor.get(f"/narrations/{record['id']}/audio/{'0' * 64}").status_code == 404


def test_failed_dubbing_preserves_completed_sentences_for_retry(course):
    from app.narration_tts import TTSError
    app, _, _, instructor, source_id = course
    section = ok(instructor.get(f"/source-documents/{source_id}/narration-sections"))["items"][0]["section_block_id"]
    narration_id = _generate(instructor, source_id, section)["narration"]["narration_id"]
    record = app.state.narration_store._items[narration_id]
    for scene_index, scene in enumerate(record["scenes"]):
        for sentence_index, sentence in enumerate(scene["sentences"]):
            sentence.update(speak=f"重试验收{scene_index}，{sentence_index}。", audio_hash=None, timing=None)
    failed_text = record["scenes"][0]["sentences"][0]["speak"]
    class PartialTTS(FakeTTS):
        async def synthesize(self, text, voice):
            if text == failed_text:
                raise TTSError("test endpoint unavailable")
            return await super().synthesize(text, voice)
    app.state.narration_tts = PartialTTS()
    response = instructor.write(f"/narrations/{narration_id}/dub")
    assert response.status_code == 503 and response.json()["code"] == "TTS_FAILED"
    persisted = NarrationStore(app.state.narration_store.storage_dir)._items[narration_id]
    sentences = [sentence for scene in persisted["scenes"] for sentence in scene["sentences"]]
    assert sum(bool(sentence.get("audio_hash")) for sentence in sentences) == len(sentences) - 1
    tts = FakeTTS()
    app.state.narration_tts = tts
    assert ok(instructor.write(f"/narrations/{narration_id}/dub"))["needs_dubbing"] == 0
    assert tts.calls == [failed_text]


def test_editing_one_sentence_redubs_only_that_sentence(course):
    app, _, _, instructor, source_id = course
    section = ok(instructor.get(f"/source-documents/{source_id}/narration-sections"))["items"][0]["section_block_id"]
    narration_id = _generate(instructor, source_id, section)["narration"]["narration_id"]
    record = ok(instructor.get(f"/narrations/{narration_id}"))["narration"]
    scene = record["scenes"][1]
    scene["sentences"][0]["speak"] = "窗口 w 越大，平均就越平滑。"
    scene["sentences"][0]["caption"] = "窗口 w 越大，平均越平滑。"
    saved = ok(_put(instructor, f"/narrations/{narration_id}/scenes/{scene['id']}", {"scene": scene}))
    assert saved["needs_dubbing"] == 1
    calls_before = len(app.state.narration_tts.calls)
    dubbed = ok(instructor.write(f"/narrations/{narration_id}/dub"))
    assert dubbed["needs_dubbing"] == 0
    assert app.state.narration_tts.calls[calls_before:] == ["窗口 w 越大，平均就越平滑。"]

    bad = dict(scene)
    bad["sentences"] = [{**scene["sentences"][0], "actions": [{"type": "highlight", "element_id": "missing"}]}]
    response = _put(instructor, f"/narrations/{narration_id}/scenes/{scene['id']}", {"scene": bad})
    assert response.status_code == 422


def test_rewrite_scene_keeps_other_scenes(course):
    app, _, _, instructor, source_id = course
    section = ok(instructor.get(f"/source-documents/{source_id}/narration-sections"))["items"][0]["section_block_id"]
    narration_id = _generate(instructor, source_id, section)["narration"]["narration_id"]
    before = ok(instructor.get(f"/narrations/{narration_id}"))["narration"]
    target = before["scenes"][2]["id"]
    rewritten = ok(instructor.write(f"/narrations/{narration_id}/scenes/{target}/rewrite",
                                    {"instruction": "换一个更生活化的例子"}))
    scenes = rewritten["narration"]["scenes"]
    assert scenes[2]["id"] == target and scenes[2]["title"] == "重写后的场景"
    assert scenes[0] == before["scenes"][0] and scenes[3] == before["scenes"][3]


def test_confirm_publish_and_student_audio_authorization(course):
    app, admin, factory, instructor, source_id = course
    pupil, _ = student(admin, factory, number="000051", name="听讲学生")
    outsider, _ = student(admin, factory, number="000052", name="其他学生")
    classroom = ok(instructor.write("/classrooms", {"name": "讲解班", "term": "2026 秋季"}))
    ok(pupil.write("/classroom-join-requests", {"join_code": classroom["join_code"]}))

    sections = ok(instructor.get(f"/source-documents/{source_id}/narration-sections"))["items"]
    first = _generate(instructor, source_id, sections[0]["section_block_id"])["narration"]["narration_id"]
    if len(sections) > 1:
        _generate(instructor, source_id, sections[1]["section_block_id"])  # left unconfirmed
    ok(instructor.write(f"/narrations/{first}/confirm"))

    published = ok(instructor.write(f"/source-documents/{source_id}/publish",
                                    {"public": False, "classroom_ids": [classroom["id"]]}))
    assert published["narration_sections"] == [sections[0]["title"]]
    scene = published["scenes"][0]
    content = ok(pupil.get(f"/courses/{published['course_id']}/content?scene={scene}&version={published['version']}"))
    lesson = content.get("lesson") or content
    narrations = lesson["interactive"]["narrations"]
    assert len(narrations) == 1 and narrations[0]["section_block_id"] == sections[0]["section_block_id"]
    sentence = narrations[0]["scenes"][0]["sentences"][0]
    assert "speak" not in sentence and sentence["caption"]

    url = f"/courses/{published['course_id']}/narration-audio/{sentence['audio_hash']}?scene={scene}&version={published['version']}"
    assert pupil.get(url).status_code == 200
    assert outsider.get(url).status_code in (403, 404)
    assert pupil.get(url.replace(sentence["audio_hash"], "f" * 64)).status_code == 404


def test_structure_validation_rejects_bad_references():
    scenes = [_scene("a", "question"), _scene("b", "figure", image="word/media/x.png"), _scene("c", "points"),
              _scene("d", "summary")]
    assert validate_narration_structure({"scenes": scenes}, {"h"}, {"word/media/x.png"}) == []
    errors = validate_narration_structure({"scenes": scenes}, {"h"}, set())
    assert any("不属于本节" in error for error in errors)
    assert validate_narration_structure({"scenes": scenes[:2]}, {"h"}, {"word/media/x.png"})


def test_audio_cache_does_not_pay_twice(tmp_path):
    import asyncio
    tts, cache = FakeTTS(), AudioCache(tmp_path)
    voice = VoiceSettings(voice="teacher")
    first = asyncio.run(cache.ensure(tts, voice, "同一句话。"))
    second = asyncio.run(cache.ensure(tts, voice, "同一句话。"))
    assert first[0] == second[0] and first[2] is True and second[2] is False and tts.calls == ["同一句话。"]
    assert asyncio.run(cache.ensure(tts, VoiceSettings(voice="teacher", speech_rate=1.2), "同一句话。"))[0] != first[0]


def test_teacher_preview_audio_scoped_to_own_course(course):
    app, admin, factory, instructor, source_id = course
    section = ok(instructor.get(f"/source-documents/{source_id}/narration-sections"))["items"][0]["section_block_id"]
    narration_id = _generate(instructor, source_id, section)["narration"]["narration_id"]
    digest = ok(instructor.get(f"/narrations/{narration_id}"))["narration"]["scenes"][0]["sentences"][0]["audio_hash"]
    # Unconfirmed narrations are previewable by their own teacher before publishing.
    assert instructor.get(f"/source-documents/{source_id}/narration-audio/{digest}").status_code == 200
    assert instructor.get(f"/source-documents/{source_id}/narration-audio/{'e' * 64}").status_code == 404
    other, _ = teacher(admin, factory, name="teacher2")
    assert other.get(f"/source-documents/{source_id}/narration-audio/{digest}").status_code == 404


def test_generation_schemas_satisfy_openai_strict_mode():
    """Strict structured outputs reject objects whose optional keys are not all required."""
    from app.narration_generation import REPAIR_SCHEMA, SCENE_SCHEMA, SCHEMA, strip_nulls

    def walk(node, path="schema"):
        if isinstance(node, dict):
            if node.get("type") == "object" and "properties" in node:
                assert node.get("additionalProperties") is False, path
                assert sorted(node.get("required", [])) == sorted(node["properties"]), path
            for key, child in node.items():
                walk(child, f"{path}.{key}")
        elif isinstance(node, list):
            for index, child in enumerate(node):
                walk(child, f"{path}[{index}]")

    for schema in (SCHEMA, REPAIR_SCHEMA, SCENE_SCHEMA):
        walk(schema)
    scene = strip_nulls({"id": "a", "pause": None, "elements": [{"id": "x", "latex": None, "text": "t"}]})
    assert scene == {"id": "a", "pause": None, "elements": [{"id": "x", "text": "t"}]}


def test_word_timestamps_drive_karaoke_and_marks():
    from app.narration import apply_word_timing
    from app.narration_tts import merge_words, word_timing

    # Provider output: two sentence segments whose offsets restart from zero.
    words = merge_words({
        0: [{"text": "单", "begin_index": 0, "end_index": 1, "begin_time": 0, "end_time": 200},
            {"text": "位根", "begin_index": 1, "end_index": 3, "begin_time": 200, "end_time": 600}],
        1: [{"text": "拒绝", "begin_index": 0, "end_index": 2, "begin_time": 0, "end_time": 400}],
    })
    assert [w["begin"] for w in words] == [0, 1, 3] and words[-1]["end_ms"] == 1000
    assert word_timing(words, 5)[-1] == [1000.0, 1.0]
    sentence = {"speak": "单位根拒绝", "actions": [{"type": "mark", "element_id": "a", "text": "拒绝", "at": "拒绝"}]}
    apply_word_timing(sentence, words)
    assert sentence["actions"][0]["at_ms"] == 600 and sentence["timing"][0] == [0.0, 0.0]


def test_mark_and_chart_validation():
    base = _scene("a", "points")
    base["sentences"][0]["actions"] = [{"type": "mark", "element_id": "card_a", "text": "说明", "at": "问题"}]
    chart = {"id": "c", "title": "数据", "layout": "chart",
             "elements": [{"id": "b1", "kind": "bar", "label": "水平", "value": -1.9},
                          {"id": "b2", "kind": "bar", "label": "差分", "value": -6.5}],
             "sentences": [{"id": "s1", "speak": "差分后统计量更小。", "caption": "差分后统计量更小。", "actions": []}]}
    ok_scenes = [_scene("q", "question"), base, chart, _scene("d", "summary")]
    assert validate_narration_structure({"scenes": ok_scenes}, set(), set()) == []
    bad = dict(base, sentences=[dict(base["sentences"][0], actions=[{"type": "mark", "element_id": "card_a", "text": "不存在"}])])
    bad_chart = dict(chart, elements=chart["elements"][:1])
    errors = validate_narration_structure({"scenes": [_scene("q", "question"), bad, bad_chart, _scene("d", "summary")]}, set(), set())
    assert any("mark 文字" in e for e in errors) and any("chart" in e for e in errors)


def test_a_whole_course_can_be_generated_in_one_batch(course):
    """T5.1：一次提交覆盖整门课的所有小节。"""
    app, _, _, instructor, source_id = course
    listing = ok(instructor.get(f"/source-documents/{source_id}/narration-sections"))["items"]
    ids = [entry["section_block_id"] for entry in listing]
    assert len(ids) >= 2, "样例教材应有多个可讲解小节"

    job = ok(instructor.write(f"/source-documents/{source_id}/narrations",
                              {"section_block_ids": ids, "style": "concept", "minutes": 2}), (202,))
    state = ok(instructor.get(f"/narration-jobs/{job['job_id']}"))
    assert state["status"] == "succeeded", state
    assert state["sections"] == ids, "同一个任务覆盖全部小节"
    assert state["skipped_sections"] == [], "首次生成没有任何小节该被跳过"
    assert state["progress"]["done"] == len(ids) and state["progress"]["total"] == len(ids)

    sections = ok(instructor.get(f"/source-documents/{source_id}/narration-sections"))["items"]
    assert all(entry["narration"] for entry in sections), "每个小节都应留下讲解记录"


def test_repeating_a_batch_reports_the_sections_it_kept_as_is(course):
    """批量重复提交时，已确认的小节必须被如实跳过，而不是假装重新做过。"""
    app, _, _, instructor, source_id = course
    ids = [entry["section_block_id"]
           for entry in ok(instructor.get(f"/source-documents/{source_id}/narration-sections"))["items"]]

    ok(instructor.write(f"/source-documents/{source_id}/narrations",
                        {"section_block_ids": ids, "style": "concept", "minutes": 2}), (202,))
    second = ok(instructor.write(f"/source-documents/{source_id}/narrations",
                                 {"section_block_ids": ids, "style": "concept", "minutes": 2}), (202,))
    again = ok(instructor.get(f"/narration-jobs/{second['job_id']}"))
    assert again["status"] == "succeeded", again
    assert sorted(again["skipped_sections"]) == sorted(ids), "已确认的小节按原样保留"
    assert "按原样保留" in again["progress"]["message"]
    assert again["progress"]["skipped"] == len(ids)


def test_confirmed_narration_that_became_stale_is_not_published(course):
    """确认后又改过正文的讲解不能发布（P1-12）：学生听到的音频会跟页面对不上。"""
    from test_narration_estimate import _sections, _touch_section_text

    app, admin, factory, instructor, source_id = course
    classroom = ok(instructor.write("/classrooms", {"name": "过期讲解班", "term": "2026 秋季"}))
    sections = ok(instructor.get(f"/source-documents/{source_id}/narration-sections"))["items"]
    assert len(sections) >= 2, "样例应至少有两个小节"
    # 用最后两个小节：最后一个小节没有嵌套子节，改它不会连带弄脏别的小节。
    fresh_section, touched_section = sections[-2], sections[-1]
    fresh = _generate(instructor, source_id, fresh_section["section_block_id"])["narration"]["narration_id"]
    touched = _generate(instructor, source_id, touched_section["section_block_id"])["narration"]["narration_id"]
    ok(instructor.write(f"/narrations/{fresh}/confirm"))
    ok(instructor.write(f"/narrations/{touched}/confirm"))

    _touch_section_text(app, source_id, touched_section["section_block_id"])
    flags = {entry["section_block_id"]: bool((entry.get("narration") or {}).get("stale"))
             for entry in _sections(instructor, source_id)}
    assert flags[touched_section["section_block_id"]] is True, flags
    assert flags[fresh_section["section_block_id"]] is False, flags

    published = ok(instructor.write(f"/source-documents/{source_id}/publish",
                                    {"public": False, "classroom_ids": [classroom["id"]]}))
    assert published["narration_sections"] == [fresh_section["title"]], published["narration_sections"]

def test_caption_must_not_copy_phonetic_reading_text():
    """字幕不能直接复制朗读读法（真跑样本里出现过“阿 C F”被当成字幕）。"""
    from app.narration_generation import repair_captions
    from app.narration_models import caption_needs_symbols

    assert caption_needs_symbols("阿 C F 观察相隔 k 期的两期有多相关。", "阿 C F 观察相隔 k 期的两期有多相关。") is True
    assert caption_needs_symbols("斐 k 表示偏自相关。", "斐 k 表示偏自相关。") is True
    assert caption_needs_symbols("贝塔系数衡量风险。", "贝塔系数衡量风险。") is True
    assert caption_needs_symbols("德尔塔表示变化量。", "德尔塔表示变化量。") is True
    assert caption_needs_symbols("T F I D F 权重怎么算？", "T F I D F 权重怎么算？") is True
    # 正常口语句与含“德/贝/阿/欧/兰/斐”等常用字的商科中文不能被误判为注音读法
    assert caption_needs_symbols("先想一个问题。", "先想一个问题。") is False
    for normal in (
        "道德风险会影响合同激励。",
        "去肯德基还是看电影要算机会成本。",
        "阿里巴巴与贝叶斯决策都是经典商业案例。",
        "欧元汇率波动和兰花门店租金不能算沉没成本。",
        "这个商学院案例成绩斐然。",
    ):
        assert caption_needs_symbols(normal, normal) is False, normal
    # 已经回写符号：不该报错
    assert caption_needs_symbols("阿 C F 观察相隔 k 期的两期有多相关。", "ACF 观察相隔 k 期的两期有多相关。") is False

    scenes = [{"sentences": [
        {"id": "s1", "speak": "阿 C F 观察相隔 k 期的两期有多相关。", "caption": "阿 C F 观察相隔 k 期的两期有多相关。"},
        {"id": "s2", "speak": "T F I D F 权重怎么算？", "caption": "T F I D F 权重怎么算？"},
        {"id": "s3", "speak": "先想一个问题。", "caption": "先想一个问题。"},
    ]}]
    repair_captions(scenes)
    captions = [row["caption"] for row in scenes[0]["sentences"]]
    assert captions[0].startswith("ACF") and caption_needs_symbols(scenes[0]["sentences"][0]["speak"], captions[0]) is False
    assert "TF-IDF" in captions[1]
    assert captions[2] == "先想一个问题。", "无读法的字幕保持原样"
