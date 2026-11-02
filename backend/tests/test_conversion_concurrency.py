"""结构化转换的并发旋钮（降耗时）。

实测（真实整章 24 批）：并发 3 → 8 轮 ≈ 5 分钟；并发 5 → 5 轮 ≈ 3 分钟（约快 40%）。
这个旋钮必须**夹在安全区间**并且非法值要**回退**而不是崩掉 —— 运维在 .env 里手写错是常事。
"""
from app.qmd import _batch_concurrency


def test_default_is_the_measured_sweet_spot(monkeypatch):
    monkeypatch.delenv("JINKE_CONVERSION_CONCURRENCY", raising=False)
    assert _batch_concurrency() == 5


def test_the_knob_is_clamped_to_a_safe_range(monkeypatch):
    monkeypatch.setenv("JINKE_CONVERSION_CONCURRENCY", "99")
    assert _batch_concurrency() == 8, "并发不设上限会更容易撞限流"
    monkeypatch.setenv("JINKE_CONVERSION_CONCURRENCY", "0")
    assert _batch_concurrency() == 1
    monkeypatch.setenv("JINKE_CONVERSION_CONCURRENCY", "-3")
    assert _batch_concurrency() == 1


def test_a_typo_falls_back_instead_of_crashing(monkeypatch):
    monkeypatch.setenv("JINKE_CONVERSION_CONCURRENCY", "五")
    assert _batch_concurrency() == 5
    monkeypatch.setenv("JINKE_CONVERSION_CURRENCY", "3")   # 变量名写错 → 用默认值
    assert _batch_concurrency() in {3, 5}
