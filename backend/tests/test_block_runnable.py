"""教师插入新块与 `runnable` 契约（T3.4 / §2.6 C4）。

代码块默认允许学生运行，教师可单独锁定为"仅展示"。这里钉住后端契约：
默认值、可由教师改写、来源标记为 teacher、锚点不重复加前缀、序列化带上标记、
以及教师端块视图（_frontend_blocks）把它带给学生端渲染器。
"""

from test_m1 import ok, setup, teacher
from test_qmd_api import sample_docx


def _prepare(instructor):
    """上传 → 确认目录 → 一次本地 dry-run（不调用模型）让 QMD 就绪。"""
    uploaded = ok(instructor.write("/source-documents/uploads", files={"file": (
        "chapter6.docx", sample_docx(),
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )}))
    source_id = uploaded["source_document_id"]
    ok(instructor.write(f"/source-document-versions/{source_id}/confirm-outline", {
        "chapter_ids": [item["id"] for item in uploaded["parse_result"]["chapters"]],
        "include_full_text": True,
        "course_title": "经济数据分析", "chapter_title": "第6章 时间序列预测",
        "audience": "本科生", "learning_objectives": ["解释移动平均"],
    }))
    job = ok(instructor.write("/generation-jobs", {
        "source_document_id": source_id, "operation": "word_to_qmd", "dry_run": True,
    }), allowed=(200, 202))
    result = ok(instructor.get(f"/generation-jobs/{job['job_id']}/result"))
    return source_id, result


def _qmd(instructor, source_id):
    return ok(instructor.get(f"/source-documents/{source_id}/qmd"))


def _block(instructor, source_id, block_id):
    return next(block for block in _qmd(instructor, source_id)["qmd"]["blocks"]
                if block["block_id"] == block_id)


def _save(instructor, source_id, blocks):
    head = ok(instructor.get(f"/source-documents/{source_id}"))["head_revision_id"]
    return instructor.write(f"/resource-revisions/{source_id}",
                            {"blocks": blocks, "expected_head_revision_id": head})


def test_teacher_inserted_code_block_is_runnable_by_default(setup):
    app, settings, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    source_id, result = _prepare(instructor)

    # 学生端渲染用的块视图必须带上这个标记。
    assert all("runnable" in block for block in result["blocks"])

    existing = _qmd(instructor, source_id)["qmd"]["blocks"]
    inserted = {"block_id": "teacher:codeblock001", "block_type": "pylab",
                "content": {"code": "print(1)", "language": "python"}}
    ok(_save(instructor, source_id, existing + [inserted]))

    saved = _block(instructor, source_id, "teacher:codeblock001")
    assert saved["origin"] == "teacher"
    assert saved["runnable"] is True, "新插入的代码块默认允许运行"
    # 锚点沿用 teacher: 约定，且不重复加前缀。
    assert saved["source_anchor"] == ["teacher:codeblock001"]


def test_teacher_can_lock_a_code_block_to_display_only(setup):
    app, settings, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    source_id, _ = _prepare(instructor)

    existing = _qmd(instructor, source_id)["qmd"]["blocks"]
    inserted = {"block_id": "teacher:codeblock002", "block_type": "pylab",
                "content": {"code": "print(2)", "language": "python"}}
    ok(_save(instructor, source_id, existing + [inserted]))

    locked = [{**block, "runnable": False} for block in _qmd(instructor, source_id)["qmd"]["blocks"]]
    ok(_save(instructor, source_id, locked))

    saved = _block(instructor, source_id, "teacher:codeblock002")
    assert saved["runnable"] is False, "教师可以把代码块锁定为仅展示"
    # 序列化后的 QMD 也要带上标记，导出与回放才不丢信息。
    assert '"runnable": false' in _qmd(instructor, source_id)["qmd_text"]


def test_existing_blocks_keep_their_runnable_flag_across_edits(setup):
    app, settings, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    source_id, _ = _prepare(instructor)

    original = _qmd(instructor, source_id)["qmd"]["blocks"]
    ok(_save(instructor, source_id, [{**block, "runnable": False} for block in original]))
    # 只改标题，不改 runnable：前者应保留，后者不能被重置回默认值。
    ok(_save(instructor, source_id, [{**block, "description": "教师补的说明"}
                                     for block in _qmd(instructor, source_id)["qmd"]["blocks"]]))
    assert all(block["runnable"] is False for block in _qmd(instructor, source_id)["qmd"]["blocks"])
