"""目录编辑 L1/L2（T2.1 / T2.2 / T2.3）。

三条不可退让的性质：
1. 编辑进入**确认快照**，并正确驱动 QMD 构建（标题/层级真的落到块上）；
2. **删除不丢内容**：只移除标题块，正文全部原样保留并归入最近的存活父级；
3. 编辑后的目录成为范围一致性校验的基准，教师改完目录再生成不会被误判
   `GENERATION_SCOPE_CHANGED`（这正是 T2.3）。

冻结快照存在 `confirmed_qmd` 里，`GET /qmd` 读的是生成后的 `qmd`，因此这里用一次
本地 dry-run 任务（`dry_run=True`，不调用模型）把冻结快照取出来。
"""
from test_m1 import ok, setup, teacher
from test_qmd_api import sample_docx


def _prepare(instructor, *, course_title="经济数据分析"):
    uploaded = ok(instructor.write("/source-documents/uploads", files={"file": (
        "chapter6.docx", sample_docx(),
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )}))
    return uploaded["source_document_id"], uploaded["parse_result"]["chapters"]


def _edit(instructor, source_id, body):
    return instructor.put(f"/source-documents/{source_id}/directory-edit", body)


def _confirm(instructor, source_id, chapter_ids, *, include_full_text=True):
    return instructor.write(f"/source-document-versions/{source_id}/confirm-outline", {
        "chapter_ids": chapter_ids, "include_full_text": include_full_text,
        "course_title": "经济数据分析", "chapter_title": "第6章 时间序列预测",
        "audience": "本科生", "learning_objectives": ["解释移动平均"],
    })


def _outline(instructor, source_id):
    """教材视图里的目录（与前端消费的形状一致：id / title / level）。"""
    return ok(instructor.get(f"/source-documents/{source_id}"))["chapters"]


def _directory_nodes(instructor, source_id):
    """原始目录节点（node_id 形状），用于确认编辑同样到达该接口。"""
    return ok(instructor.get(f"/source-documents/{source_id}/directory"))["items"]


def _dry_run(instructor, source_id, chapter_ids=None):
    body = {"source_document_id": source_id, "operation": "word_to_qmd", "dry_run": True}
    if chapter_ids is not None:
        body["chapter_ids"] = chapter_ids
    return instructor.write("/generation-jobs", body)


def _frozen_blocks(instructor, source_id, chapter_ids=None):
    job = ok(_dry_run(instructor, source_id, chapter_ids), allowed=(200, 202))
    result = instructor.get(f"/generation-jobs/{job['job_id']}/result")
    assert result.status_code == 200, result.text
    return result.json()["blocks"]


def test_rename_reaches_every_read_path_and_the_frozen_qmd(setup):
    app, settings, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    source_id, outline = _prepare(instructor)
    target = outline[0]["id"]

    edited = ok(_edit(instructor, source_id, {"renames": {target: "重命名后的小节"}}))
    assert edited["outline"][0]["title"] == "重命名后的小节"
    # 教材视图与原始目录接口读的必须是同一个编辑后视图。
    assert _outline(instructor, source_id)[0]["title"] == "重命名后的小节"
    assert next(item for item in _directory_nodes(instructor, source_id)
                if item["node_id"] == target)["title"] == "重命名后的小节"

    ok(_confirm(instructor, source_id, [target], include_full_text=False))
    block = next(item for item in _frozen_blocks(instructor, source_id) if item["block_id"] == target)
    assert block["content"] == "重命名后的小节"
    # 标题已不再等同于源文件字节，来源必须如实标记，不能继续声称来自教材。
    assert block["origin"] == "teacher"


def test_level_change_moves_the_heading_without_claiming_teacher_content(setup):
    app, settings, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    source_id, outline = _prepare(instructor)
    target = outline[-1]["id"]

    ok(_edit(instructor, source_id, {"levels": {target: 3}}))
    assert next(item for item in _outline(instructor, source_id) if item["id"] == target)["level"] == 3

    ok(_confirm(instructor, source_id, [target], include_full_text=False))
    block = next(item for item in _frozen_blocks(instructor, source_id) if item["block_id"] == target)
    assert block["heading_level"] == 4          # outline_level + 1
    # 只调整结构，正文仍逐字来自教材，因此来源保持 source。
    assert block["origin"] == "source"


def test_deleting_a_node_merges_its_body_into_the_parent_and_loses_no_content(setup):
    app, settings, admin, factory = setup
    instructor, _ = teacher(admin, factory)

    plain_id, _ = _prepare(instructor)
    ok(_confirm(instructor, plain_id, []))
    before = _frozen_blocks(instructor, plain_id)

    edited_id, outline = _prepare(instructor)
    target = outline[1]["id"] if len(outline) > 1 else outline[0]["id"]
    result = ok(_edit(instructor, edited_id, {"removed": [target]}))
    assert target in result["removed_node_ids"]
    assert target not in [item["id"] for item in result["outline"]]

    ok(_confirm(instructor, edited_id, []))
    after = _frozen_blocks(instructor, edited_id)
    assert target not in [block["block_id"] for block in after]
    # 关键：正文块一条不少，只是层级被合并掉了。
    assert ([block["block_id"] for block in after if block["block_type"] != "heading"]
            == [block["block_id"] for block in before if block["block_type"] != "heading"])


def test_added_node_gets_a_stable_teacher_id_and_sits_after_its_parent(setup):
    app, settings, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    source_id, outline = _prepare(instructor)
    parent = outline[0]["id"]

    result = ok(_edit(instructor, source_id, {"added": [{"title": "教师新增小节", "parent_id": parent}]}))
    assert len(result["added_node_ids"]) == 1
    added_id = result["added_node_ids"][0]
    assert added_id.startswith("teacher:")
    entry = next(item for item in result["outline"] if item["id"] == added_id)
    assert entry["title"] == "教师新增小节"
    assert entry["level"] == outline[0]["level"] + 1

    ok(_confirm(instructor, source_id, []))
    blocks = _frozen_blocks(instructor, source_id)
    block = next(item for item in blocks if item["block_id"] == added_id)
    assert block["origin"] == "teacher"
    assert block["content"] == "教师新增小节"
    # 插在父级子树内容的末尾，而不是整篇文档的末尾。
    roots = [item["id"] for item in outline if item["level"] == outline[0]["level"]]
    if len(roots) > 1:
        next_root = blocks.index(next(item for item in blocks if item["block_id"] == roots[1]))
        assert blocks.index(block) < next_root


def test_added_node_id_is_stable_across_reads(setup):
    """新增节点的 id 必须随编辑持久化：每次读取重新生成会让前端与快照指向不同节点。"""
    app, settings, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    source_id, _ = _prepare(instructor)

    first = ok(_edit(instructor, source_id, {"added": [{"title": "教师新增小节"}]}))
    added_id = first["added_node_ids"][0]

    assert any(item["id"] == added_id for item in _outline(instructor, source_id))
    assert any(item["node_id"] == added_id for item in _directory_nodes(instructor, source_id))
    # 整份回传（前端就是这么做的）：带上已有 id，id 不得改变。
    second = ok(_edit(instructor, source_id,
                      {"added": [{"title": "教师新增小节", "id": added_id}],
                       "renames": {added_id: "改名后"}}))
    assert added_id in second["added_node_ids"]
    assert next(item for item in second["outline"] if item["id"] == added_id)["title"] == "改名后"
    # 带上 id 重发不会重复新增。
    assert len(second["added_node_ids"]) == 1


def test_invalid_edits_are_rejected_with_specific_codes(setup):
    app, settings, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    source_id, outline = _prepare(instructor)
    target = outline[0]["id"]

    for body, code in (
        ({"renames": {"missing-node": "x"}}, "UNKNOWN_DIRECTORY_NODE"),
        ({"levels": {target: 9}}, "INVALID_DIRECTORY_LEVEL"),
        ({"renames": {target: "x"}, "removed": [target]}, "DIRECTORY_EDIT_CONFLICT"),
        ({"renames": {target: "   "}}, "EMPTY_DIRECTORY_TITLE"),
        ({"added": [{"title": "x", "parent_id": "missing-node"}]}, "UNKNOWN_DIRECTORY_NODE"),
        ({"added": [{"title": "  "}]}, "EMPTY_DIRECTORY_TITLE"),
    ):
        response = _edit(instructor, source_id, body)
        assert response.status_code == 422, (body, response.text)
        assert response.json()["code"] == code, (body, response.text)
    # 失败的编辑不得留下任何痕迹。
    assert _outline(instructor, source_id)[0]["title"] == outline[0]["title"]


def test_confirmed_directory_rejects_further_edits(setup):
    app, settings, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    source_id, outline = _prepare(instructor)
    ok(_confirm(instructor, source_id, []))

    blocked = _edit(instructor, source_id, {"renames": {outline[0]["id"]: "确认后改名"}})
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "DIRECTORY_ALREADY_CONFIRMED"


def test_empty_edit_resets_the_overlay(setup):
    app, settings, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    source_id, outline = _prepare(instructor)
    target, original = outline[0]["id"], outline[0]["title"]

    ok(_edit(instructor, source_id, {"renames": {target: "临时改名"}}))
    assert _outline(instructor, source_id)[0]["title"] == "临时改名"

    reset = ok(_edit(instructor, source_id, {}))
    assert reset["outline"][0]["title"] == original
    assert _outline(instructor, source_id)[0]["title"] == original


def test_edited_directory_is_the_baseline_for_scope_consistency(setup):
    """T2.3：编辑后的目录进入确认快照，同一范围再次提交不得被判为范围变化。"""
    app, settings, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    source_id, outline = _prepare(instructor)
    target = outline[0]
    # 需要一个位于 target 章节跨度内的小节：删掉它，才会让"按原始目录重建"与
    # "确认快照"产生块序列差异——也就是旧实现误报 GENERATION_SCOPE_CHANGED 的场景。
    inner = next((item for item in outline[1:] if item["level"] > target["level"]), None)
    assert inner is not None, "样例教材应当有子小节"

    ok(_edit(instructor, source_id, {"removed": [inner["id"]]}))
    ok(_confirm(instructor, source_id, [target["id"]], include_full_text=False))

    # 同一次调用既验证"不再误报范围变化"，又取出冻结快照用于验证前提。
    response = _dry_run(instructor, source_id, [target["id"]])
    assert response.json().get("code") != "GENERATION_SCOPE_CHANGED", response.text
    job = ok(response, allowed=(200, 202))
    blocks = ok(instructor.get(f"/generation-jobs/{job['job_id']}/result"))["blocks"]
    assert inner["id"] not in [block["block_id"] for block in blocks]
