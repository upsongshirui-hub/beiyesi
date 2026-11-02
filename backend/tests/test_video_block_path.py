"""视频块的数据通路（T6.5 / §11.1 A7）。

两半都要成立：
1. **有来源**：video 块必须带着地址进入已发布课件，两个渲染面（教师预览 / 发布课件
   iframe 共用 `lesson-preview.js`）都渲染它。此前没有 `video` 分支，它会掉进默认分支
   被降级成纯文本、地址丢失。
2. **无来源**：不能静默消失。已发布课件的 schema 要求 video 必须带 url，因此无来源时
   映射成一条**可见**的说明，内容不丢、schema 仍合法。

另外钉住一个**刻意的取舍**：`video` 不在模型可见的块类型枚举里——否则模型会自己编出
视频（和视频地址），那正是 A7 担心的"没有生产者却到处是播放器"。
"""
import json
from types import SimpleNamespace

from app.course_publication import _block_view
from app.qmd import _qmd_schema_for_provider


def _video(content):
    return SimpleNamespace(block_type="video", content=content)


def test_a_video_block_with_a_source_reaches_the_published_lesson():
    view = _block_view(_video({"url": "https://cdn.example.com/a.mp4", "caption": "案例视频"}), "b1")
    assert view["type"] == "video", "视频块不能被降级成纯文本"
    assert view["url"] == "https://cdn.example.com/a.mp4", "地址必须带着走"
    assert view["text"] == "案例视频"


def test_a_video_block_without_a_source_stays_visible():
    view = _block_view(_video({}), "b2")
    assert view["type"] != "video", "没有地址的 video 不符合已发布课件的 schema"
    assert view["type"] == "callout" and view["title"] == "视频缺少来源"
    assert "没有提供地址" in view["text"] and "不生产视频" in view["text"]


def test_the_model_facing_schema_does_not_offer_video():
    """模型不能造视频块：它编得出地址，但编不出真实的视频。"""
    schema = json.dumps(_qmd_schema_for_provider(), ensure_ascii=False)
    assert '"video"' not in schema, "video 不能出现在模型可见的块类型枚举里"


def test_ordinary_blocks_are_unaffected():
    assert _block_view(SimpleNamespace(block_type="paragraph", content="一段话"), "b3")["type"] == "text"
    assert _block_view(SimpleNamespace(block_type="heading", content="标题"), "b4") is None
