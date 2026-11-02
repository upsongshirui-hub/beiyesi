"""公开发布前的内容快检（T8.2）。

平台不自带敏感词库：词表与正则由运营方按辖区与业务维护（CONTENT_REVIEW_RULES_PATH）。
因此这里钉住三件事：机械检查始终生效、运营方规则按预期阻断、规则文件坏掉时失败关闭。
"""
import json

import pytest

from app.content_review import review_lesson
from app.core import AppError

from test_m1 import ok, setup, teacher
from test_qmd_api import sample_docx


def _rules(tmp_path, payload):
    path = tmp_path / "content-rules.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return str(path)


def _publishable(app, instructor, *, course_title="经济数据分析"):
    """用确定性的已确认 QMD 造一份可发布的课程，不调用任何付费模型。"""
    uploaded = ok(instructor.write("/source-documents/uploads", files={"file": (
        "chapter6.docx", sample_docx(),
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )}))
    source_id = uploaded["source_document_id"]
    ok(instructor.write(f"/source-document-versions/{source_id}/confirm-outline", {
        "chapter_ids": [item["id"] for item in uploaded["parse_result"]["chapters"]],
        "include_full_text": True,
        "course_title": course_title,
        "chapter_title": "第6章 时间序列预测",
        "audience": "本科生",
        "learning_objectives": ["解释移动平均"],
    }))
    store = app.state.qmd_store
    item = store.get(source_id)
    store.put_qmd(source_id, item["confirmed_qmd"], item["head_revision_id"])
    return source_id


def test_control_characters_are_blocked_even_without_operator_rules():
    lesson = {"course": {"title": "正常标题"}, "sections": [{"title": "含\x07控制字符"}]}
    report = review_lesson(lesson, rules_path=None)
    assert report["configured"] is False
    assert report["passed"] is False
    finding = report["findings"][0]
    assert finding["kind"] == "control-character"
    assert finding["where"].endswith("sections[0].title")


def test_operator_rules_flag_words_and_patterns_without_echoing_content(tmp_path):
    path = _rules(tmp_path, {"blocked_words": ["内部代号甲"], "blocked_patterns": [r"1[0-9]{10}"]})
    lesson = {"course": {"title": "关于内部代号甲的课件"},
              "sections": [{"body": "联系电话 13800000000"}]}
    report = review_lesson(lesson, rules_path=path)
    assert report["configured"] is True and report["passed"] is False
    assert [finding["kind"] for finding in report["findings"]] == ["blocked-word", "blocked-pattern"]
    # 不回显命中的内容，也不回显规则本身 —— 否则规则表会变成可探测的接口。
    serialized = json.dumps(report, ensure_ascii=False)
    assert "内部代号甲" not in serialized
    assert "13800000000" not in serialized
    assert "1[0-9]{10}" not in serialized


@pytest.mark.parametrize("payload", ["{not json", '["数组不是对象"]', '{"blocked_patterns": ["("]}'])
def test_broken_operator_rules_fail_closed(tmp_path, payload):
    path = tmp_path / "broken.json"
    path.write_text(payload, encoding="utf-8")
    with pytest.raises(AppError) as excinfo:
        review_lesson({"course": {"title": "x"}}, rules_path=str(path))
    assert excinfo.value.code == "CONTENT_REVIEW_RULES_INVALID"
    assert excinfo.value.status == 500


def test_public_publish_is_blocked_by_operator_rules_while_class_publish_is_not(setup, tmp_path):
    app, settings, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    classroom = ok(instructor.write("/classrooms", {"name": "时间序列班", "term": "2026 秋季"}))
    source_id = _publishable(app, instructor, course_title="关于内部代号甲的课件")
    app.state.settings.content_review_rules_path = _rules(tmp_path, {"blocked_words": ["内部代号甲"]})

    blocked = instructor.write(f"/source-documents/{source_id}/publish",
                               {"public": True, "classroom_ids": []})
    assert blocked.status_code == 422
    assert blocked.json()["code"] == "CONTENT_REVIEW_FAILED"
    assert "内部代号甲" not in blocked.text

    # 按班级发布不属于"公开发布"，既有授权范围不受影响。
    in_class = ok(instructor.write(f"/source-documents/{source_id}/publish",
                                   {"public": False, "classroom_ids": [classroom["id"]]}))
    assert in_class["status"] == "published"
    assert in_class["scenes"] == ["banji:" + classroom["id"]]


def test_public_publish_keeps_working_without_configured_rules(setup):
    app, settings, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    source_id = _publishable(app, instructor)

    published = ok(instructor.write(f"/source-documents/{source_id}/publish",
                                    {"public": True, "classroom_ids": []}))
    assert published["status"] == "published"
    assert published["student_url"].startswith("/student/kecheng/")
