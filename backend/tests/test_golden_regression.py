# -*- coding: utf-8 -*-
"""Golden set 回归测试：覆盖/模式数下降能被发现。"""
import json

from app import golden_regression


def _chapter(blocks):
    return {"chapter_title": "回归样例", "blocks": blocks}


def _block(kind, text):
    return {"block_id": f"{kind}_{abs(hash(text)) % 10000}", "block_type": kind, "content": {"text": text}}


def test_run_writes_baseline_and_detects_no_regression(tmp_path):
    directory = tmp_path / "golden"
    directory.mkdir()
    (directory / "ch1.json").write_text(json.dumps(_chapter([
        _block("heading", "时间序列预测"),
        _block("paragraph", "2020 年 100，2021 年 120，2022 年 135，预测下一年。"),
        _block("paragraph", "趋势明显，需要比较窗口。"),
        _block("figure", "图注"),
    ]), ensure_ascii=False), encoding="utf-8")
    first = golden_regression.run(directory, write_baseline=True)
    assert first["baseline_written"] is True and first["current"]["covered"] >= 1
    second = golden_regression.run(directory)
    assert second["regressions"] == []


def test_fewer_sections_is_reported_as_regression(tmp_path):
    directory = tmp_path / "golden"
    directory.mkdir()
    rich = _chapter([_block("heading", "时间序列预测"),
                     _block("paragraph", "2020 年 100，2021 年 120，2022 年 135，预测下一年。"),
                     _block("paragraph", "趋势明显。"), _block("figure", "图")])
    (directory / "ch1.json").write_text(json.dumps(rich, ensure_ascii=False), encoding="utf-8")
    golden_regression.run(directory, write_baseline=True)
    (directory / "ch1.json").write_text(json.dumps(_chapter([_block("paragraph", "无结构。")]), ensure_ascii=False),
                                        encoding="utf-8")
    result = golden_regression.run(directory)
    assert result["regressions"], "覆盖节数下降必须被发现"
    assert any("覆盖" in message or "章节" in message for message in result["regressions"])
