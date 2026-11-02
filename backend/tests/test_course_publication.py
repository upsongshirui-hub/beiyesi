from uuid import uuid4

from app.models import PublishedCourse, ReadingProgress
from app.qmd import QmdBlock
from sqlalchemy import select

from test_m1 import ok, setup, student, teacher
from test_qmd_api import sample_docx


def test_teacher_publishes_saved_qmd_and_student_reads_with_progress(setup):
    app, _, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    pupil, member_id = student(admin, factory, number="000031", name="已入班学生")
    outsider, _ = student(admin, factory, number="000032", name="未入班学生")

    classroom = ok(instructor.write("/classrooms", {"name": "时间序列班", "term": "2026 秋季"}))
    ok(pupil.write("/classroom-join-requests", {"join_code": classroom["join_code"]}))

    uploaded = ok(instructor.write("/source-documents/uploads", files={"file": (
        "chapter6.docx", sample_docx(),
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )}))
    source_id = uploaded["source_document_id"]
    outline = uploaded["parse_result"]["chapters"]
    ok(instructor.write(f"/source-document-versions/{source_id}/confirm-outline", {
        "chapter_ids": [item["id"] for item in outline],
        "include_full_text": True,
        "course_title": "经济数据分析",
        "chapter_title": "第6章 时间序列预测",
        "audience": "本科生",
        "learning_objectives": ["解释移动平均", "比较平滑方法"],
    }))
    # The deterministic confirmed QMD is a valid saved teacher snapshot and
    # keeps this publication test independent of paid model providers.
    item = app.state.qmd_store.get(source_id)
    app.state.qmd_store.put_qmd(source_id, item["confirmed_qmd"], item["head_revision_id"])
    item = app.state.qmd_store.get(source_id)
    source_anchor = item["qmd"].blocks[0].source_anchor
    rich_blocks = [
        QmdBlock(block_id="formula-published", block_type="formula", source_anchor=source_anchor,
                 content={"native_math": [{"mathml": "<math><mi>x</mi></math>",
                                            "linear_text_not_rendering": "x"}]}),
        QmdBlock(block_id="python-published", block_type="pylab", source_anchor=source_anchor,
                 content={"code": "print(42)", "language": "python"}),
    ]
    app.state.qmd_store.put_qmd(source_id, item["qmd"].model_copy(update={
        "blocks": item["qmd"].blocks + rich_blocks,
    }), item["head_revision_id"])
    item = app.state.qmd_store.get(source_id)
    item["resources"] = {"resources": [{
        "id": "quiz_61", "type": "quiz", "title": "6.1 练习",
        "source_block_id": "src_p_2", "questions": [{
            "question": "移动平均应使用哪些观测？",
            "options": ["过去观测", "未来观测"], "answer": "A",
        }],
    }, {
        "id": "sma_61", "type": "experiment", "title": "移动平均实验",
        "source_block_id": "src_p_2", "template_id": "sma-v1",
        "params": {"values": [1, 2, 3, 4], "window": 2},
    }]}
    app.state.qmd_store.new_revision(item, "resources_generated")

    published = ok(instructor.write(f"/source-documents/{source_id}/publish", {
        "public": False, "classroom_ids": [classroom["id"]],
    }))
    assert published["status"] == "published"
    assert published["interactive_ready"] is True
    assert published["scenes"] == ["banji:" + classroom["id"]]
    assert published["student_url"].startswith("/student/kecheng/")

    dashboard = ok(pupil.get("/student/dashboard"))
    assert [course["id"] for course in dashboard["courses"]] == [published["course_id"]]
    assert dashboard["classes"][0]["courses"] == [published["course_id"]]
    assert ok(outsider.get("/student/dashboard"))["courses"] == []

    scene = published["scenes"][0]
    content = ok(pupil.get(
        f"/courses/{published['course_id']}/content?scene={scene}&version={published['version']}"
    ))
    assert content["course"]["title"] == "第6章 时间序列预测"
    assert content["sections"][-1]["title"] == "章末练习"
    assert "移动平均应使用哪些观测" in content["sections"][-1]["blocks"][0]["text"]
    interactive = content["interactive"]
    assert interactive["sourceDocumentId"] == source_id
    assert interactive["sectionAnchors"][content["sections"][-1]["id"]] == "chapter_exercises"
    assert next(block for block in interactive["blocks"] if block["block_id"] == "formula-published")["content"]["native_math"][0]["mathml"] == "<math><mi>x</mi></math>"
    assert next(block for block in interactive["blocks"] if block["block_id"] == "python-published")["content"]["code"] == "print(42)"
    assert next(resource for resource in interactive["resources"] if resource["id"] == "sma_61")["params"]["window"] == 2
    assert next(resource for resource in interactive["resources"] if resource["id"] == "quiz_61")["questions"][0]["options"] == ["过去观测", "未来观测"]
    assert pupil.get(f"/courses/{published['course_id']}/media/word/media/missing.png?scene={scene}&version={published['version']}").status_code == 404
    assert outsider.get(f"/courses/{published['course_id']}/media/word/media/missing.png?scene={scene}&version={published['version']}").status_code == 404

    first_section = content["sections"][0]
    first_block = first_section["blocks"][0]
    progress = ok(pupil.write(
        f"/courses/{published['course_id']}/progress?scene={scene}",
        {"version": published["version"], "completed": first_section["id"], "resume": first_block["id"]},
        key=str(uuid4()),
    ))
    assert progress["completed"] == [first_section["id"]]
    assert progress["resume"] == first_block["id"]
    refreshed = ok(pupil.get("/student/dashboard"))
    assert refreshed["recent"][0]["courseId"] == published["course_id"]

    analytics = ok(instructor.get(f"/classrooms/{classroom['id']}/learning-analytics"))
    assert analytics["summary"]["members"] == 1
    assert analytics["summary"]["active_learners"] == 1
    assert analytics["summary"]["content_completion_rate"] == 33
    assert analytics["courses"][0]["id"] == published["course_id"]
    row = analytics["items"][0]
    assert row["member_id"] == member_id
    assert row["completed"] == 1
    assert row["total"] == 3
    assert row["percent"] == 33
    assert row["courses"][0]["resume"] == first_block["id"]
    filtered = ok(instructor.get(
        f"/classrooms/{classroom['id']}/learning-analytics?course_id={published['course_id']}"
    ))
    assert filtered["items"][0]["percent"] == 33

    with app.state.session_factory() as db:
        assert db.scalar(select(PublishedCourse)).version == published["version"]
        assert db.scalar(select(ReadingProgress)).resume == first_block["id"]

    # 撤回后不再提供学生端地址，且学生不能再读到该版本（T6.1）。
    withdrawn = ok(instructor.write(f"/teacher/published-courses/{published['course_id']}/withdraw", {}))
    assert withdrawn["status"] == "withdrawn"
    assert withdrawn["student_url"] is None
    assert ok(instructor.get("/teacher/published-courses"))["items"][0]["student_url"] is None
    assert ok(instructor.get(f"/source-documents/{source_id}/publication"))["publication"]["student_url"] is None
    assert pupil.get(
        f"/courses/{published['course_id']}/content?scene={scene}&version={published['version']}"
    ).status_code == 404
