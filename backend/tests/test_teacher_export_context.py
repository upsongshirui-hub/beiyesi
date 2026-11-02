import json

from app.lesson_export import export_html
from app.qmd import _item_view
from test_lesson_context import scoped_item


def test_api_and_export_share_source_prerequisites(scoped_item):
    scoped_item.update(course_id="course_context", chapter_id="chapter_context", path=__file__)
    api_view = _item_view(scoped_item)
    exported = export_html(scoped_item)
    serialized = exported.rsplit("\nconst state=", 1)[1].split(";\nconst embeddedAssets=", 1)[0]
    state = json.loads(serialized)
    assert state["prerequisiteBlocks"] == api_view["prerequisite_blocks"]
    assert [block["block_id"] for block in state["prerequisiteBlocks"]] == ["imports", "setup_values"]
    assert [block["block_id"] for block in state["blocks"]] == ["section_one", "section_body", "selected_code"]


def test_export_retains_failed_review_and_teacher_change_notices(scoped_item):
    scoped_item["path"] = __file__
    evidence = scoped_item["resources"]["generation_evidence"]
    evidence["review_draft"] = {"status": "needs_review"}
    assert "待审核草稿：自动审核尚未通过" in export_html(scoped_item)
    del evidence["review_draft"]
    evidence["teacher_changes"] = {"requires_review": True}
    assert "历史审核不代表当前版本" in export_html(scoped_item)
