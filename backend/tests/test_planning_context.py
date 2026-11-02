"""规划阶段上下文必须有界（T4.x/T7.x 落地）。

真教材全流程实测：规划把整章正文一次塞进去 → 输入 **90,015 tokens** →
第一次 300s 超时、重试又被服务端直接拒（MODEL_PROVIDER_ERROR）→ 整章生成必然失败。

这里钉住三件事：
1. 每块的正文被截断（保留主题，不逐字）；
2. 总量设上限，**超预算的块仍然保留身份**（否则模型看不到全章结构）；
3. 块的身份信息（block_id / type / heading_level 等）一个不丢。

不联网、不调模型。
"""
from __future__ import annotations

from app.lesson_pipeline import _bounded_planning_context, _planning_chunks


def _blocks(count: int = 40, size: int = 600):
    return [{"block_id": f"b{index}", "type": "paragraph", "heading_level": 2,
             "text": "内" * size} for index in range(count)]


def test_each_block_is_truncated_but_keeps_its_identity():
    result = _bounded_planning_context(_blocks(), per_block=50, total=1000)
    assert len(result) == 40, "块数不能变（否则模型看不到全章结构）"
    assert all(item["text"] == "内" * 50 for item in result[:20])
    assert all(item["block_id"] and item["type"] == "paragraph" for item in result)
    assert result[0]["heading_level"] == 2


def test_the_total_budget_is_respected():
    result = _bounded_planning_context(_blocks(count=40, size=600), per_block=200, total=1000)
    total = sum(len(item["text"]) for item in result)
    assert total <= 1000 + 200, f"总量超预算：{total}"
    # 超预算之后的块**仍然在**，只是正文留空（身份不能丢）
    assert sum(1 for item in result if not item["text"]) >= 35


def test_a_small_chapter_is_not_truncated_at_all():
    blocks = [{"block_id": "b1", "type": "heading", "heading_level": 1, "text": "短标题"}]
    assert _bounded_planning_context(blocks) == blocks


def _chapter(sections: int = 6, body: int = 2400):
    blocks = []
    for index in range(sections):
        blocks.append({"block_id": f"h{index}", "type": "heading", "heading_level": 2,
                       "text": f"小节 {index}"})
        blocks.append({"block_id": f"p{index}", "type": "paragraph", "text": "正" * body})
    return blocks


def test_planning_is_split_into_bounded_chunks_without_losing_blocks():
    """整章一次规划会产出 2.5 万 tokens 的 JSON，服务端直接拒（实测）→ 必须分块。"""
    blocks = _chapter()
    chunks = _planning_chunks(blocks, limit=9000)
    assert len(chunks) >= 2, "整章应当被拆成多块"
    assert sum(len(chunk) for chunk in chunks) == len(blocks), "一块内容都不能丢"
    # 尽量在标题处断开：除最后一块，每块都应当以标题开头
    assert all(chunk[0]["type"] == "heading" for chunk in chunks), \
        [chunk[0]["block_id"] for chunk in chunks]


def test_a_small_chapter_stays_in_one_chunk():
    chunks = _planning_chunks(_chapter(sections=1, body=50), limit=9000)
    assert len(chunks) == 1, "小章节不该被拆开"


def test_the_planning_field_spec_covers_every_required_item_field():
    """提示词里的字段清单必须与契约**逐字段对齐**。

    漏一个字段，模型就会漏填一个 —— 真跑第 5 次就是这么被契约校验拒的
    （learning_question / outputs / feedback / test_cases 全缺）。这条测试防止两边悄悄走散。
    """
    from app.lesson_pipeline import PLANNING_FIELD_SPEC, DesignItem

    missing = [name for name, field in DesignItem.model_fields.items()
               if field.is_required() and name not in PLANNING_FIELD_SPEC]
    assert not missing, f"规划提示词缺少必填字段：{missing}"
