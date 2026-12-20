"""R5: candidates are never the student graph, even on a text-only publication."""

from copy import deepcopy

import asyncio
from types import SimpleNamespace
from sqlalchemy import select

from app.models import AcademyCourseGraph, PublishedCourse, TenantMember
from app.course_publication import _import_lesson
from lesson_fixtures import lesson_document
from test_m1 import setup, ok, student, teacher
from test_student_course_access import published
from test_embedded_atlas import make_lesson
from xueyuan.zhishi import build_index, check_index, SELECTION_PROMPT
from xueyuan import dsh, shenhe


def plain(scene="gongkai"):
    lesson = lesson_document(scene)
    lesson["course"]["id"] = "plant"
    lesson["sections"][0].update(
        title="植物生理",
        blocks=[
            dict(id="b1", type="text", text="蒸腾作用是指植物体内的水分以水蒸气的形式散失的过程。"),
            dict(id="b2", type="text", text="光合作用是绿色植物借助光能合成有机物的过程。"),
            dict(id="b3", type="text", text="叶绿素：植物叶片中吸收光能的绿色色素。"),
            dict(id="b4", type="text", text="比较光合作用与蒸腾作用的区别。"),
            dict(id="b5", type="text", text="点击下一页查看答案。"),
        ],
    )
    return lesson


def test_review_regression_and_weak_candidates():
    doc = plain()
    idx, result = build_index(doc, None)
    assert {"蒸腾作用", "光合作用", "叶绿素"} <= {n["name"] for n in idx["nodes"]}
    assert all(n["anchor"] and n["evidence"] for n in idx["nodes"])
    assert any(edge["type"] == "contrast" for edge in idx["edges"])
    assert idx["bank"] and result["checks"] and not result["blocked"]
    assert idx == build_index(doc, None)[0]
    broken = deepcopy(idx)
    broken["nodes"][0]["anchor"] = "missing"
    assert check_index(doc, broken)
    broken = deepcopy(idx)
    broken["edges"].extend(
        [dict(start="a", end="b", type="prerequisite"), dict(start="b", end="a", type="prerequisite")]
    )
    assert "先修关系形成循环" in check_index(doc, broken)
    broken = deepcopy(idx)
    broken["nodes"].append(dict(id="missing"))
    assert build_index(doc, None, previous=broken)[1]["blocked"]
    doc["sections"][0]["blocks"] = doc["sections"][0]["blocks"][-1:]
    clean, result = build_index(doc, None, previous=idx)
    assert result["status"] == "no_evidence" and not clean["nodes"]


def test_partial_atlas_and_gates(tmp_path):
    lesson = make_lesson(
        tmp_path, 'window.CONCEPTS=[{id:"z",label:"残缺",sec:"missing",def:"目录中已经删除的定义"}];'
    )
    idx, result = build_index(lesson, tmp_path)
    assert [n["name"] for n in idx["nodes"]] == ["协整"]
    assert result["rejected"] and "残缺" not in str(idx["nodes"])
    assert check_index(lesson, idx) == []


def test_prompt_and_candidate_ids_are_rechecked(monkeypatch):
    doc = plain()
    doc["sections"][0]["blocks"].append(dict(id="x", type="text", text="音韵是汉语语音中声调与韵律的组合。"))
    base, r = build_index(doc, None)
    items = r["uncertain"]
    assert items
    cfg = dict(
        installed=True,
        configured=True,
        provider="deepseek-official",
        model="deepseek",
        config_fingerprint="fake",
    )
    monkeypatch.setattr(dsh, "current", lambda: cfg)

    async def generate(self, **kw):
        assert kw["task"] == "student-knowledge" and "学生阅读助手" in kw["system"]
        assert "音韵" in kw["user"]
        return dict(selected=[9999, "伪造的概念", -1, True])

    monkeypatch.setattr(dsh.dsh_runtime.DshProvider, "generate_json", generate)
    assert not asyncio.run(dsh.select_evidence(items, SELECTION_PROMPT))
    chosen = next(k for k, name, q in items if name == "音韵")
    checked, report = build_index(doc, None, selected={chosen}, previous=base)
    assert not report["blocked"] and base["bank"] == checked["bank"]
    assert any(n["name"] == "音韵" and n["review"] == "verified" for n in checked["nodes"])
    doc["sections"][0]["blocks"][-1]["text"] = "音韵是另一份原文中的概念。"
    assert not any(n["name"] == "音韵" for n in build_index(doc, None, selected={chosen})[0]["nodes"])


def test_cache_is_content_scoped(tmp_path):
    course = SimpleNamespace(id="book", version="1", tenant_id="one", lesson_json=plain())

    def read():
        return shenhe.for_course(None, course, tmp_path)

    base = read()
    assert base is read()
    course.version = "2"
    assert read() is not base
    course.version = "1"
    course.tenant_id = "two"
    assert read() is not base
    course.tenant_id = "one"
    course.lesson_json["sections"][0]["blocks"][0]["text"] = "新章节内容。"
    assert read() is not base and read()["source"] != base["source"]


def test_existing_platform_quiz():
    doc = plain()
    doc["interactive"] = {
        "resources": [
            {
                "type": "quiz",
                "source_block_id": "b1",
                "config": {
                    "questions": [
                        {
                            "prompt": "蒸腾作用散失了什么？",
                            "options": [dict(label="水分"), "能量"],
                            "correct_index": 0,
                            "analysis": "水蒸气来自水分。",
                        },
                        {"stem": "第二道题", "choices": ["好", "差"], "answer": "B"},
                        {"stem": "不能评分", "choices": ["是", "否"], "answer_index": 8},
                    ]
                },
            }
        ]
    }
    index, _ = build_index(doc, None)
    q = index["bank"]["class:0:0"]
    assert q["answers"] == [0] and q["concepts"] and q["explanation"] == "水蒸气来自水分。"
    assert index["bank"]["class:0:1"]["answers"] == [1] and "class:0:2" not in index["bank"]


def test_text_exercise_review_and_return_to_graph(published):
    app, pupil, scene, info = published
    with app.state.session_factory() as db:
        _import_lesson(db, db.get(TenantMember, info["member_id"]), plain(scene))
        db.commit()
    path = "/courses/plant/graph?scene=" + scene
    data = ok(pupil.get(path))
    assert "bank" not in data and "uncertain" not in data and data["coverage"]["approved"] >= 3
    with app.state.session_factory() as db:
        c = db.scalar(select(PublishedCourse).where(PublishedCourse.course_id == "plant"))
        assert db.get(AcademyCourseGraph, (c.id, c.version)) is None
    node = next(n for n in data["nodes"] if n["name"] == "蒸腾作用")
    (q,) = node["practices"]
    assert "answers" not in q and "explanation" not in q
    right = q["choices"].index("蒸腾作用")
    wrong = (right + 1) % len(q["choices"])
    body = dict(
        scope="course:plant:v1", scene=scene, qid=q["qid"], memberId=ok(pupil.get("/auth/me"))["member_id"]
    )
    endpoint = "/xueyuan/review/answer"
    ok(pupil.write(endpoint, dict(body, selected=[wrong])))
    ok(pupil.write(endpoint, dict(body, selected=[right])))
    review = ok(pupil.get("/xueyuan/review"))
    (row,) = review["mistakes"]
    assert row["concepts"][0]["name"] == "蒸腾作用" and not row["corrected"]
    assert next(n for n in review["items"] if n["id"] == node["id"])["wrongCount"] == 1
    assert next(n for n in ok(pupil.get(path))["nodes"] if n["id"] == node["id"])["wrongCount"] == 1
    ok(pupil.write(endpoint, dict(body, selected=[right], token=row["token"])))
    review = ok(pupil.get("/xueyuan/review"))
    assert review["mistakes"][0]["corrected"] and not any(n["state"] == "mastered" for n in review["items"])
    assert not any(n.get("wrongCount") for n in review["items"])
