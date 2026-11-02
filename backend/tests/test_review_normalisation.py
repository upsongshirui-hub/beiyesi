"""审核意见的幻觉归一（真跑 final_review_round2 暴露）。

审核模型偶尔引用一个**计划里不存在**的 item_id。真跑就死在这里：

    final_review_round2 → review issue has unknown planned item

两轮修订都跑完了，却因为一条"不存在的项"让整章失败。处理原则：
**丢弃这条意见并如实记录**（不挡住整章）；若丢弃后已无意见，把 `revise` 纠正为 `pass`。
正常意见（引用真实计划项）必须照旧通过校验。
"""
from app.lesson_pipeline import validate_review


class _Block:
    def __init__(self, block_id: str):
        self.block_id = block_id


class _Qmd:
    blocks = [_Block("b1"), _Block("b2")]


BLUEPRINT = {"items": [{"item_id": "i1", "source_block_ids": ["b1"]}]}


def _report(item_id: str, *, verdict: str = "revise"):
    return {"verdict": verdict, "summary": "审核结论", "resolved_issues": [],
            "issues": [{"issue_id": "x1", "item_id": item_id, "severity": "blocking",
                        "category": "pedagogy", "source_block_ids": ["b1"],
                        "problem": "问题描述", "requested_fix": "整改要求"}]}


def test_an_issue_pointing_at_a_missing_item_is_dropped_and_recorded():
    payload = _report("no-such-item")
    assert validate_review(payload, _Qmd(), BLUEPRINT) == [], "幻觉意见不该让整章失败"
    assert payload["issues"] == [], "不存在的项对应的意见必须被丢弃"
    assert payload["verdict"] == "pass", "没有可执行整改项时，revise 没有意义"
    assert "已丢弃 1 条" in payload["summary"], "丢弃这件事必须如实记录，不能悄悄吞掉"


def test_a_real_issue_still_blocks_and_stays():
    payload = _report("i1")
    assert validate_review(payload, _Qmd(), BLUEPRINT) == []
    assert len(payload["issues"]) == 1, "引用真实计划项的意见必须保留"
    assert payload["verdict"] == "revise", "有阻塞意见时不能变成 pass"


def test_a_real_issue_with_a_wrong_source_block_is_still_rejected():
    payload = _report("i1")
    payload["issues"][0]["source_block_ids"] = ["b2"]      # b2 不属于 i1
    errors = validate_review(payload, _Qmd(), BLUEPRINT)
    assert any("planned item" in error for error in errors), errors
