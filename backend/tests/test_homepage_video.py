"""Homepage experience video studio, logged-in session menu, and daily 2-minute quota tests."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from threading import Event
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from app import homepage_video
from app.media_store import MediaStore
from test_m1 import ORIGIN, PASSWORD, PREFIX, ok, setup, student, teacher  # noqa: F401
from test_narration import FakeGPT, FakeTTS
from test_teaching_video import fake_renderer


class HomepageVideoGPT(FakeGPT):
    async def generate_json(self, **kwargs):
        if kwargs["task"] == "teaching_video_content_review":
            return {"issues": []}
        return await super().generate_json(**kwargs)


def install(app, monkeypatch, tmp_path):
    app.state.narration_gpt = HomepageVideoGPT()
    app.state.narration_gpt.api_key = "fake"
    app.state.narration_tts = FakeTTS()
    app.state.media_store = MediaStore(tmp_path / "homepage-video-media")
    monkeypatch.setattr(homepage_video, "capability", lambda: {"ready": True})
    calls = []
    fake_renderer(monkeypatch, calls)
    return calls


def test_unauthenticated_homepage_session_and_auth_gate(setup, monkeypatch, tmp_path):
    app, _, _, factory = setup
    install(app, monkeypatch, tmp_path)
    guest = factory()

    res = guest.get("/homepage/session")
    assert res.status_code == 200
    body = res.json()
    assert body["authenticated"] is False
    assert body["user"] is None
    assert body["quota"]["daily_limit_seconds"] == 120
    assert body["quota"]["remaining_seconds"] == 120

    # Video generation and material upload strictly require login.
    blocked = guest.write(
        "/homepage/video-studio/jobs",
        {"prompt": "讲解需求价格弹性", "duration_seconds": 60},
    )
    assert blocked.status_code == 401
    assert blocked.json()["code"] == "AUTH_REQUIRED"

    blocked_mat = guest.write(
        "/homepage/video-studio/materials",
        files={"file": ("notes.txt", "机会成本与沉没成本对比资料".encode("utf-8"), "text/plain")},
    )
    assert blocked_mat.status_code == 401


def test_student_and_teacher_daily_two_minute_quota_and_material_upload(setup, monkeypatch, tmp_path):
    app, _, admin, factory = setup
    install(app, monkeypatch, tmp_path)
    pupil, _ = student(admin, factory, number="20260001", name="张同学")
    instructor, _ = teacher(admin, factory, name="li_teacher")

    # Student sees authenticated homepage session with full 120s quota.
    sess = ok(pupil.get("/homepage/session"))
    assert sess["authenticated"] is True
    assert sess["active_portal"] == "student"
    assert sess["user"]["display_name"] == "张同学"
    assert sess["quota"]["remaining_seconds"] == 120

    # Student uploads a text reference material.
    mat_resp = pupil.write(
        "/homepage/video-studio/materials",
        files={"file": ("弹性笔记.txt", "咖啡店提价10%后销量下降5%，说明需求缺乏弹性，总收益上升。".encode("utf-8"), "text/plain")},
    )
    assert mat_resp.status_code == 201, mat_resp.text
    material = mat_resp.json()
    assert material["material_id"].startswith("hmat_")
    assert material["char_count"] >= 20

    # Student generates a custom 75-second video using the uploaded material.
    created = ok(
        pupil.write(
            "/homepage/video-studio/jobs",
            {"prompt": "用咖啡店涨价讲解需求价格弹性", "duration_seconds": 75, "material_id": material["material_id"]},
        ),
        (202,),
    )
    job = ok(pupil.get("/homepage/video-studio/jobs/" + created["job"]["job_id"]))
    assert job["job"]["status"] == "succeeded", job
    assert job["job"]["duration_seconds"] == 75
    assert job["job"]["material_name"] == "弹性笔记.txt"
    assert job["quota"]["used_seconds"] == 75
    assert job["quota"]["remaining_seconds"] == 45

    # Student can stream their own generated video; teacher cannot read student's job/media/material.
    media_resp = pupil.http.get(job["job"]["result"]["url"])
    assert media_resp.status_code == 200
    assert instructor.http.get(job["job"]["result"]["url"]).status_code == 401
    assert instructor.http.get(f"{PREFIX}/homepage/video-studio/jobs/{job['job']['job_id']}/media").status_code == 404
    assert instructor.get("/homepage/video-studio/jobs/" + job["job"]["job_id"]).status_code == 404
    assert instructor.write(
        "/homepage/video-studio/jobs",
        {"prompt": "借用他人材料", "duration_seconds": 30, "material_id": material["material_id"]},
    ).status_code == 404

    # Requesting 60s when only 45s remain must fail with 429 DAILY_VIDEO_QUOTA_EXCEEDED.
    over = pupil.write("/homepage/video-studio/jobs", {"prompt": "讲解沉没成本", "duration_seconds": 60})
    assert over.status_code == 429
    assert over.json()["code"] == "DAILY_VIDEO_QUOTA_EXCEEDED"
    assert over.json()["details"]["quota"]["remaining_seconds"] == 45

    # Requesting exact remaining 45s succeeds and brings remaining quota to 0.
    second = ok(
        pupil.write("/homepage/video-studio/jobs", {"prompt": "讲解沉没成本与机会成本", "duration_seconds": 45}),
        (202,),
    )
    second_done = ok(pupil.get("/homepage/video-studio/jobs/" + second["job"]["job_id"]))
    assert second_done["job"]["status"] == "succeeded"
    assert second_done["quota"]["remaining_seconds"] == 0

    # Any further generation today is blocked.
    exhausted = pupil.write("/homepage/video-studio/jobs", {"prompt": "边际成本", "duration_seconds": 15})
    assert exhausted.status_code == 429
    assert exhausted.json()["code"] == "DAILY_VIDEO_QUOTA_EXCEEDED"

    # Teacher's own quota is completely independent (still 120s).
    teacher_sess = ok(instructor.get("/homepage/session"))
    assert teacher_sess["quota"]["remaining_seconds"] == 120


def test_failed_and_cancelled_jobs_refund_quota_and_enforce_validation(setup, monkeypatch, tmp_path):
    app, _, admin, factory = setup
    install(app, monkeypatch, tmp_path)
    client, _ = teacher(admin, factory, name="refund_teacher")

    # Invalid durations rejected (min 15s, max 120s).
    assert client.write("/homepage/video-studio/jobs", {"prompt": "太短", "duration_seconds": 10}).status_code == 422
    assert client.write("/homepage/video-studio/jobs", {"prompt": "太长", "duration_seconds": 121}).status_code == 422

    # Missing CSRF rejected.
    no_csrf = client.write(
        "/homepage/video-studio/jobs",
        {"prompt": "机会成本", "duration_seconds": 30},
        csrf=False,
    )
    assert no_csrf.status_code == 403
    assert no_csrf.json()["code"] == "CSRF_REJECTED"

    # Failed job does not consume daily quota.
    original_gen = app.state.narration_gpt.generate_json

    async def fail_review(**kwargs):
        if kwargs["task"] == "teaching_video_content_review":
            return {"issues": ["formula: 公式错误"]}
        return await original_gen(**kwargs)

    app.state.narration_gpt.generate_json = fail_review
    failed = ok(client.write("/homepage/video-studio/jobs", {"prompt": "测试失败退款", "duration_seconds": 60}), (202,))
    checked = ok(client.get("/homepage/video-studio/jobs/" + failed["job"]["job_id"]))
    assert checked["job"]["status"] == "failed"
    assert checked["quota"]["remaining_seconds"] == 120

    # Cancelled in-flight job refunds reserved quota.
    app.state.narration_gpt.generate_json = original_gen
    started, release = Event(), Event()

    async def slow_produce(app_obj, store, job):
        started.set()
        await asyncio.to_thread(release.wait, 5)

    monkeypatch.setattr(homepage_video, "produce_homepage_video", slow_produce)
    with ThreadPoolExecutor(max_workers=2) as pool:
        creating = pool.submit(client.write, "/homepage/video-studio/jobs", {"prompt": "测试取消退款", "duration_seconds": 90})
        try:
            assert started.wait(5)
            # While running, quota is reserved (30s left) and a second concurrent job is blocked with 409.
            mid_sess = ok(client.get("/homepage/session"))
            assert mid_sess["quota"]["reserved_seconds"] == 90
            assert mid_sess["quota"]["remaining_seconds"] == 30
            busy = client.write("/homepage/video-studio/jobs", {"prompt": "并发任务", "duration_seconds": 30})
            assert busy.status_code == 409
            assert busy.json()["code"] == "HOMEPAGE_VIDEO_BUSY"

            active_id = busy.json()["details"]["active_job_id"]
            cancelled = ok(client.write(f"/homepage/video-studio/jobs/{active_id}/cancel", {}))
            assert cancelled["job"]["status"] == "cancelled"
            assert cancelled["quota"]["remaining_seconds"] == 120
        finally:
            release.set()
        assert creating.result(timeout=5).status_code == 202


def test_multi_portal_homepage_session_preserves_auth_me_isolation(setup, monkeypatch, tmp_path):
    app, _, admin, factory = setup
    install(app, monkeypatch, tmp_path)
    _, t_info = teacher(admin, factory, name="dual_teacher")
    student(admin, factory, number="20269999", name="双端同学")

    shared = TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN})
    assert shared.post(PREFIX + "/auth/login", json={
        "login_name": t_info["login_name"], "password": PASSWORD, "requested_portal": "teacher"
    }).status_code == 200
    assert shared.post(PREFIX + "/auth/login", json={
        "login_name": "20269999", "password": PASSWORD, "requested_portal": "student"
    }).status_code == 200

    # Existing /auth/me without X-Jinke-Portal still enforces AUTH_PORTAL_REQUIRED!
    me_res = shared.get(PREFIX + "/auth/me")
    assert me_res.status_code == 401
    assert me_res.json()["code"] == "AUTH_PORTAL_REQUIRED"

    # Homepage session gracefully reports both active sessions and switches cleanly by header.
    home_sess = shared.get(PREFIX + "/homepage/session")
    assert home_sess.status_code == 200
    payload = home_sess.json()
    assert payload["authenticated"] is True
    assert {item["role"] for item in payload["sessions"]} == {"teacher", "student"}

    as_teacher = shared.get(PREFIX + "/homepage/session", headers={"X-Jinke-Portal": "teacher"}).json()
    assert as_teacher["active_portal"] == "teacher"
    as_student = shared.get(PREFIX + "/homepage/session", headers={"X-Jinke-Portal": "student"}).json()
    assert as_student["active_portal"] == "student"


def test_homepage_and_shared_routes_markup_boundaries(setup):
    app, _, _, factory = setup
    client = factory()

    home_html = client.http.get("/home").text
    assert 'id="video-studio"' in home_html
    assert 'id="nav-account-trigger"' in home_html
    assert 'id="nav-account-menu"' in home_html
    assert 'id="vs-duration-btn"' in home_html
    assert 'id="vs-speaker-btn"' in home_html
    assert 'id="vs-speaker-popover"' in home_html
    assert '龙小淳 · 知性女声' in home_html
    assert '龙书 · 沉稳男声' in home_html
    assert 'id="vs-attach-btn"' in home_html
    assert 'id="vs-voice-btn"' in home_html
    assert 'id="vs-send-btn"' in home_html

    # My Courses button lives beside the video-studio quota strip (not inside account popover),
    # and duplicate recent-video history strip & "新建文件夹" are absent.
    assert 'id="vs-my-courses-btn"' in home_html
    assert 'id="account-my-courses-btn"' not in home_html
    assert 'id="vs-history-wrap"' not in home_html
    assert '我的近期体验视频' not in home_html
    assert 'id="my-courses-dialog"' in home_html
    assert '新建文件夹' not in home_html
    for path in ("/classrooms", "/assignments", "/team"):
        html = client.http.get(path).text
        assert 'id="nav-account-trigger"' in html, path
        assert 'id="nav-account-menu"' in html, path
        assert 'id="account-my-courses-btn"' not in html, path
        assert 'id="my-courses-dialog"' in html, path
        assert '新建文件夹' not in html, path
        assert 'id="video-studio"' not in html, path


def test_my_courses_import_pin_delete_and_quota_preservation(setup, monkeypatch, tmp_path):
    app, _, admin, factory = setup
    install(app, monkeypatch, tmp_path)
    instructor, _ = teacher(admin, factory, name="mc_teacher")
    other, _ = teacher(admin, factory, name="mc_other")

    # 1. Generate a 30s video with an explicit voice choice.
    created = ok(
        instructor.write("/homepage/video-studio/jobs", {
            "prompt": "讲解边际效用递减规律",
            "duration_seconds": 30,
            "voice": "longshu_v2",
        }),
        (202,),
    )
    gen_id = created["job"]["job_id"]
    assert created["job"]["voice"] == "longshu_v2"
    assert created["job"]["voice_label"] == "龙书 · 沉稳男声"
    sess = ok(instructor.get("/homepage/session"))
    assert len(sess["capability"]["voices"]) >= 1
    assert sess["course_count"] == 1
    assert sess["quota"]["used_seconds"] == 30

    # 2. Reject invalid non-MP4 import; accept valid MP4 without consuming daily quota.
    bad_ext = instructor.write(
        "/homepage/video-studio/import",
        files={"file": ("slides.txt", b"not a video", "text/plain")},
    )
    assert bad_ext.status_code == 422
    bad_magic = instructor.write(
        "/homepage/video-studio/import",
        files={"file": ("fake.mp4", b"plain text pretending to be mp4", "video/mp4")},
    )
    assert bad_magic.status_code == 422

    fake_mp4 = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom\x00\x00\x00\x08free"
    imp_resp = instructor.write(
        "/homepage/video-studio/import",
        files={"file": ("时间序列微课.mp4", fake_mp4, "video/mp4")},
    )
    assert imp_resp.status_code == 201, imp_resp.text
    imp_body = imp_resp.json()
    imp_id = imp_body["job"]["job_id"]
    assert imp_body["job"]["origin"] == "imported"
    assert imp_body["job"]["topic"] == "时间序列微课"
    assert imp_body["course_count"] == 2
    assert imp_body["quota"]["used_seconds"] == 30
    assert imp_body["quota"]["remaining_seconds"] == 90
    assert instructor.http.get(imp_body["job"]["result"]["url"]).status_code == 200

    # 3. Pin the older generated video so it sorts first; enforce owner isolation.
    assert other.write(f"/homepage/video-studio/jobs/{gen_id}/pin", {}).status_code == 404
    pinned = ok(instructor.write(f"/homepage/video-studio/jobs/{gen_id}/pin", {}))
    assert pinned["job"]["pinned"] is True
    listed = ok(instructor.get("/homepage/video-studio/jobs"))
    assert listed["course_count"] == 2
    assert listed["items"][0]["job_id"] == gen_id
    assert listed["items"][0]["scene_count"] >= 1
    assert listed["items"][0]["origin"] == "generated"

    # 4. Delete the generated video: hidden from list & media, yet today's 30s quota stays consumed.
    assert other.http.delete(
        f"{PREFIX}/homepage/video-studio/jobs/{gen_id}",
        headers={"Origin": ORIGIN, "X-CSRF-Token": other.csrf, "X-Jinke-Portal": "teacher"},
    ).status_code == 404
    del_resp = instructor.http.delete(
        f"{PREFIX}/homepage/video-studio/jobs/{gen_id}",
        headers={"Origin": ORIGIN, "X-CSRF-Token": instructor.csrf, "X-Jinke-Portal": "teacher"},
    )
    assert del_resp.status_code == 200, del_resp.text
    del_body = del_resp.json()
    assert del_body["deleted"] is True
    assert del_body["course_count"] == 1
    assert del_body["quota"]["used_seconds"] == 30
    assert del_body["quota"]["remaining_seconds"] == 90
    assert instructor.get(f"/homepage/video-studio/jobs/{gen_id}").status_code == 404
    assert instructor.http.get(f"{PREFIX}/homepage/video-studio/jobs/{gen_id}/media").status_code == 404
    after_list = ok(instructor.get("/homepage/video-studio/jobs"))
    assert [item["job_id"] for item in after_list["items"]] == [imp_id]


def test_homepage_video_script_pacing_hygiene_and_figure_rejection():
    pacing15 = homepage_video._script_pacing(15)
    assert pacing15["short_mode"] is True
    assert pacing15["min_scenes"] == 2
    assert pacing15["max_chars"] >= 115

    pacing30 = homepage_video._script_pacing(30)
    assert pacing30["short_mode"] is False
    assert "恰好4个场景" in pacing30["scene_range"]
    assert 110 <= pacing30["min_chars"] < pacing30["target_chars"] < pacing30["max_chars"] <= 185

    pacing60 = homepage_video._script_pacing(60)
    assert pacing60["target_chars"] > pacing30["target_chars"]

    raw_scenes = [
        {
            "id": "s1",
            "title": "☕ 咖啡店涨价，收益一定增加吗",
            "layout": "compare",
            "pause": {"question": "停一下", "options": ["A", "B"], "answer_index": 0, "explanation": "无"},
            "elements": [
                {"id": "h1", "kind": "heading", "text": "❓ 核心问题", "icon": "❓"},
                {"id": "c1", "kind": "card", "label": "富有弹性", "text": "📉 销量大降", "icon": "📉"},
                {"id": "c2", "kind": "card", "label": "重复图标", "text": "价格不变", "icon": "📉"},
                {"id": "n1", "kind": "note", "text": "💡 先估算弹性", "icon": "💡"},
            ],
            "sentences": [
                {
                    "id": "u1",
                    "speak": "阿 C F 观察相隔 k 期的两期有多相关。",
                    "caption": "阿 C F 观察相隔 k 期的两期有多相关。",
                    "actions": [{"type": "mark", "element_id": "n1", "text": "💡 先估算弹性", "at": "观察"}],
                }
            ],
        }
    ]
    polished = homepage_video._polish_homepage_scenes(raw_scenes)
    scene = polished[0]
    assert scene["pause"] is None
    assert "☕" not in scene["title"]
    assert "icon" not in scene["elements"][0]
    assert scene["elements"][1]["icon"] == "📉"
    assert "📉" not in scene["elements"][1]["text"]
    assert "icon" not in scene["elements"][2]
    assert "icon" not in scene["elements"][3]
    assert "💡" not in scene["elements"][3]["text"]
    assert scene["sentences"][0]["caption"].startswith("ACF")
    assert scene["sentences"][0]["actions"][0]["text"] == "先估算弹性"

    # generate_script enforces layout/icon/case prompt instructions and rejects figure layout.
    captured_prompts = []

    class FigureOnceGPT(HomepageVideoGPT):
        def __init__(self):
            super().__init__()
            self.calls = 0

        async def generate_json(self, **kwargs):
            captured_prompts.append((kwargs["task"], kwargs["system"], kwargs["user"]))
            if kwargs["task"] == "teaching_video_content_review":
                return {"issues": []}
            self.calls += 1
            base = await super().generate_json(**kwargs)
            if self.calls == 1:
                bad = [dict(s) for s in base["scenes"]]
                bad[1] = {**bad[1], "layout": "figure"}
                return {"scenes": bad}
            return base

    provider = FigureOnceGPT()
    scenes = asyncio.run(
        homepage_video.generate_script(
            provider,
            {"topic": "咖啡店涨价", "prompt": "用咖啡店涨价举例并用数值案例演示", "duration_seconds": 30, "audience": "商科本科生"},
            None,
        )
    )
    assert len(scenes) == 4
    assert all(s.get("pause") is None for s in scenes)
    first_prompt = captured_prompts[0][2]
    assert "恰好4个场景" in first_prompt
    assert "icon 仅用于 card" in first_prompt
    assert "table" in first_prompt and "chart" in first_prompt
    assert any(task == "teaching_video_script_repair" and "figure" in user for task, _, user in captured_prompts)


def test_short_15s_homepage_video_and_auto_healing_of_fragile_fields():
    # 1. Verify HOMEPAGE_SHORT_SCHEMA and REVIEW_SCHEMA obey strict JSON schema mode.
    def check_strict(node, path="schema"):
        if isinstance(node, dict):
            if node.get("type") == "object" and "properties" in node:
                assert node.get("additionalProperties") is False, path
                assert sorted(node.get("required", [])) == sorted(node["properties"]), path
            for key, child in node.items():
                check_strict(child, f"{path}.{key}")
        elif isinstance(node, list):
            for idx, child in enumerate(node):
                check_strict(child, f"{path}[{idx}]")

    check_strict(homepage_video.HOMEPAGE_SHORT_SCHEMA)
    check_strict(homepage_video.REVIEW_SCHEMA)

    # 2. Verify _polish_homepage_scenes auto-heals symbols, mismatched marks, dangling actions,
    #    bad chart layouts, long element text, stub captions, and spaced acronyms.
    messy_scenes = [
        {
            "id": "s1",
            "title": "机会成本与沉没成本",
            "layout": "chart",
            "elements": [
                {"id": "b1", "kind": "bar", "label": "仅一条柱子", "value": 50},
                {"id": "c1", "kind": "card", "label": "机会成本", "text": "放弃的次优收益。" * 10, "icon": "🎯"},
                {"id": "c1", "kind": "card", "label": "重复ID应忽略", "text": "重复"},
                {"id": "v1", "kind": "value", "label": "差额", "from_value": 100, "to_value": 200},
            ],
            "sentences": [
                {
                    "id": "u1",
                    "speak": "当 Δ > 0 且收益 = 2 × 成本时，G D P 视角下别被道德风险和已付门票绑架。",
                    "caption": "OC > 0",
                    "actions": [
                        {"type": "highlight", "element_id": "missing_id"},
                        {"type": "mark", "element_id": "c1", "text": "不存在的词", "at": "机会"},
                        {"type": "mark", "element_id": "c1", "text": "次优收益", "at": "不存在的时机"},
                        {"type": "compare", "element_id": "c1", "second_element_id": "missing_2"},
                        {"type": "set_value", "element_id": "v1", "to_value": 200},
                        {"type": "callout", "element_id": "c1", "text": "   "},
                    ],
                },
                {
                    "id": "u2",
                    "speak": "R O I 要看未来增量。",
                    "caption": "R O I 要看未来增量。",
                    "actions": [],
                },
            ],
        },
        {
            "id": "s2",
            "title": "决策原则",
            "layout": "summary",
            "elements": [
                {"id": "n1", "kind": "note", "text": "向前看机会成本，不回头看沉没成本。"},
            ],
            "sentences": [
                {
                    "id": "u3",
                    "speak": "理性商科决策只看未来机会成本，不为沉没成本买单。",
                    "caption": "理性商科决策只看未来机会成本，不为沉没成本买单。",
                    "actions": [{"type": "reveal", "element_id": "n1"}],
                }
            ],
        },
    ]
    polished = homepage_video._polish_homepage_scenes(messy_scenes)
    pacing15 = homepage_video._script_pacing(15)
    assert homepage_video._validate_homepage_scenes(polished, pacing15) == []

    s1 = polished[0]
    assert s1["layout"] == "points"
    assert len(s1["elements"]) == 3  # duplicate c1 removed
    assert len(s1["elements"][1]["text"]) <= 90
    u1 = s1["sentences"][0]
    assert ">" not in u1["speak"] and "=" not in u1["speak"] and "×" not in u1["speak"] and "Δ" not in u1["speak"]
    assert "变化量" in u1["speak"] and "大于" in u1["speak"] and "等于" in u1["speak"] and "乘以" in u1["speak"]
    assert "GDP" in u1["caption"]  # stub caption mirrored from speak and acronym collapsed
    assert [a["type"] for a in u1["actions"]] == ["mark", "highlight", "set_value"]
    assert "at" not in u1["actions"][0]
    assert u1["actions"][2]["from_value"] == 100
    assert s1["sentences"][1]["caption"] == "ROI 要看未来增量。"

    # 3. Verify 15s generate_script uses HOMEPAGE_SHORT_SCHEMA and succeeds with 2 scenes.
    seen_schemas = []

    class Short15sGPT:
        async def generate_json(self, **kwargs):
            seen_schemas.append((kwargs["task"], kwargs["schema"]))
            if kwargs["task"] == "teaching_video_content_review":
                return {"issues": []}
            return {
                "scenes": [
                    {
                        "id": "s1",
                        "title": "机会成本 vs 沉没成本",
                        "layout": "compare",
                        "elements": [
                            {"id": "c1", "kind": "card", "label": "机会成本", "text": "选A时放弃B的最大收益", "icon": "🎯"},
                            {"id": "c2", "kind": "card", "label": "沉没成本", "text": "已花且不可追回的支出", "icon": "⚠️"},
                        ],
                        "sentences": [
                            {
                                "id": "u1",
                                "speak": "看电影发现不好看，已买票款是沉没成本，继续看放弃的时间才是机会成本。",
                                "caption": "看电影发现不好看，已买票款是沉没成本，继续看放弃的时间才是机会成本。",
                                "actions": [{"type": "reveal", "element_id": "c1"}, {"type": "reveal", "element_id": "c2"}],
                            }
                        ],
                    },
                    {
                        "id": "s2",
                        "title": "商科决策避坑",
                        "layout": "summary",
                        "elements": [
                            {"id": "n1", "kind": "note", "text": "只比较未来增量，不为过去亏损硬撑。"},
                        ],
                        "sentences": [
                            {
                                "id": "u2",
                                "speak": "商业决策要向前看机会成本，别因心疼沉没成本继续加码亏损。",
                                "caption": "商业决策要向前看机会成本，别因心疼沉没成本继续加码亏损。",
                                "actions": [{"type": "reveal", "element_id": "n1"}],
                            }
                        ],
                    },
                ]
            }

    scenes = asyncio.run(
        homepage_video.generate_script(
            Short15sGPT(),
            {
                "topic": "机会成本与沉没成本",
                "prompt": "用生活中的商业决策对比机会成本与沉没成本，帮助商科同学避免常见决策误区",
                "duration_seconds": 15,
                "audience": "商科本科生",
            },
            None,
        )
    )
    assert len(scenes) == 2
    assert seen_schemas[0][0] == "teaching_video_script"
    assert seen_schemas[0][1] is homepage_video.HOMEPAGE_SHORT_SCHEMA
    assert seen_schemas[1][0] == "teaching_video_content_review"

    # 4. Verify VIDEO_SCRIPT_INVALID surfaces concise failure reason.
    class AlwaysBadReviewGPT(Short15sGPT):
        async def generate_json(self, **kwargs):
            if kwargs["task"] == "teaching_video_content_review":
                return {"issues": ["s1: 示例数值计算有误"]}
            return await super().generate_json(**kwargs)

    try:
        asyncio.run(
            homepage_video.generate_script(
                AlwaysBadReviewGPT(),
                {"topic": "测试", "prompt": "测试错误原因展示", "duration_seconds": 15, "audience": "商科本科生"},
                None,
            )
        )
        assert False, "expected VIDEO_SCRIPT_INVALID"
    except homepage_video.AppError as exc:
        assert exc.code == "VIDEO_SCRIPT_INVALID"
        assert "示例数值计算有误" in exc.message


def test_quality_polish_batch_tts_and_render_speed_options(monkeypatch, tmp_path):
    from pathlib import Path
    import json
    from app import dsh_runtime, teaching_video_render as tvr
    from app.narration_tts import AudioCache, DshSpeechProvider, TTSError, VoiceSettings
    from test_narration import _silent_mp3

    # 1. Redundant heading removal, LaTeX delimiter stripping, and table row splitting.
    raw = [
        {
            "id": "s1",
            "title": "咖啡店涨价，收益一定增加吗",
            "layout": "table",
            "elements": [
                {"id": "h1", "kind": "heading", "text": "咖啡店涨价，收益一定增加吗？"},
                {"id": "f1", "kind": "formula", "label": "弹性", "latex": "$$|E_d| = 2$$"},
                {"id": "r1", "kind": "row", "text": "涨价前：20元 × 100杯 = 2000元"},
                {"id": "r2", "kind": "row", "label": "涨价后", "text": "22元 × 80杯 = 1760元"},
            ],
            "sentences": [
                {
                    "id": "u1",
                    "speak": "涨价前总收益两千元，涨价后降到一千七百六十元。",
                    "caption": "涨价前总收益 2000 元，涨价后降到 1760 元。",
                    "actions": [{"type": "highlight", "element_id": "h1"}, {"type": "reveal", "element_id": "r1"}],
                }
            ],
        }
    ]
    polished = homepage_video._polish_homepage_scenes(raw)
    elems = polished[0]["elements"]
    assert all(e["id"] != "h1" for e in elems), "heading duplicating scene.title should be stripped"
    assert elems[0]["latex"] == "|E_d| = 2"
    assert elems[1]["label"] == "涨价前" and elems[1]["text"] == "20元 × 100杯 = 2000元"
    assert [a["element_id"] for a in polished[0]["sentences"][0]["actions"]] == ["r1"]

    # 2. DshSpeechProvider.synthesize_batch uses ONE DSH tool call for N sentences + caches hits.
    dsh_calls = []

    async def fake_dsh_run(request, **kwargs):
        dsh_calls.append(request)
        assert request["tool"] == "synthesize_audio_batch"
        spec = json.loads(Path(request["arguments"]["batch_path"]).read_text(encoding="utf-8"))
        out_dir = Path(spec["output_dir"])
        completed = []
        for item in spec["items"]:
            mp3 = _silent_mp3(1200)
            (out_dir / item["filename"]).write_bytes(mp3)
            completed.append({"id": item["id"], "filename": item["filename"], "bytes": len(mp3)})
        return {"result": {"transport": "bl", "model": spec["model"], "completed": completed, "failed": []}}

    monkeypatch.setattr(dsh_runtime, "run", fake_dsh_run)
    provider = DshSpeechProvider("cosyvoice-v2", "longxiaochun_v2")
    cache = AudioCache(tmp_path / "_audio_cache")
    voice = VoiceSettings("longxiaochun_v2", 1.0)
    texts = ["第一句商业案例。", "第二句公式拆解。", "第三句结论总结。"]
    first = asyncio.run(cache.ensure_batch(provider, voice, texts, tmp_path / "job1", concurrency=5))
    assert len(dsh_calls) == 1
    assert set(first.keys()) == set(texts)
    assert all(item[1] > 0 and item[2] is True for item in first.values())

    # Second call with identical sentences hits cross-job cache with 0 DSH calls.
    second = asyncio.run(cache.ensure_batch(provider, voice, texts, tmp_path / "job2", concurrency=5))
    assert len(dsh_calls) == 1
    assert all(item[2] is False for item in second.values())

    # Total batch failure fails fast without N individual retries.
    async def fail_all(request, **kwargs):
        spec = json.loads(Path(request["arguments"]["batch_path"]).read_text(encoding="utf-8"))
        return {"result": {"completed": [], "failed": [{"id": it["id"], "error": "配额不足", "code": "insufficient_quota"} for it in spec["items"]]}}

    monkeypatch.setattr(dsh_runtime, "run", fail_all)
    try:
        asyncio.run(cache.ensure_batch(provider, voice, ["新句子一。", "新句子二。"], tmp_path / "job3"))
        assert False, "expected TTSError on total batch failure"
    except TTSError as exc:
        assert exc.code == "insufficient_quota"

    # 3. RenderOptions parses skip_clips/encode_workers and write_json leaves no tmp files.
    opts = tvr.RenderOptions.from_manifest({"options": {"skip_clips": True, "encode_workers": 3}})
    assert opts.skip_clips is True and opts.encode_workers == 3
    target_json = tmp_path / "atomic.json"
    tvr.write_json(target_json, {"ok": True})
    assert json.loads(target_json.read_text(encoding="utf-8")) == {"ok": True}
    assert not list(tmp_path.glob("atomic.json.*.tmp"))

