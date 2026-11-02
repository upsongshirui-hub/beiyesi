"""联网检索（视频「补充制作方向」的资料搜集）——**不联网**的边界测试。

用户要求"老师补充制作方向 → 平台做资料搜集 → 再结合课件制作"。
检索通道由 `tools/mcp/search_server.mjs`（包百炼 CLI `bl search web`）提供。
这里只验证平台侧的克制：**检索挂了绝不能连累视频制作**，而且绝不编造条目。
"""
from app import web_search


def test_no_query_means_no_search():
    result = web_search.search("   ")
    assert result["results"] == [] and result["source"] == "skipped"
    assert "未执行检索" in result["notice"]


def test_the_channel_can_be_switched_off(monkeypatch):
    monkeypatch.setenv("JINKE_WEB_SEARCH", "0")
    assert web_search.search_enabled() is False
    result = web_search.search("移动平均")
    assert result["results"] == [] and result["source"] == "disabled"
    assert "关闭" in result["notice"]


def test_a_failing_tool_returns_empty_instead_of_raising(monkeypatch):
    monkeypatch.delenv("JINKE_WEB_SEARCH", raising=False)

    def boom(*args, **kwargs):
        raise RuntimeError("工具炸了")

    monkeypatch.setattr(web_search, "call_tool", boom)
    result = web_search.search("移动平均")
    assert result["results"] == [], "检索失败不能编造条目，也不能抛异常连累视频制作"
    assert result["source"] == "error" and "工具炸了" in result["notice"]


def test_results_are_trimmed_to_the_contract(monkeypatch):
    monkeypatch.delenv("JINKE_WEB_SEARCH", raising=False)
    monkeypatch.setattr(web_search, "call_tool", lambda *a, **k: {
        "source": "bailian-cli",
        "results": [{"title": "标题" * 200, "url": "https://example.com/" + "x" * 900,
                     "snippet": "摘要" * 400, "extra": "不该透传"}],
    })
    result = web_search.search("移动平均", count=3)
    assert result["source"] == "bailian-cli" and result["count"] == 1
    entry = result["results"][0]
    assert len(entry["title"]) <= 160 and len(entry["url"]) <= 500 and len(entry["snippet"]) <= 500
    assert "extra" not in entry, "只回标题/链接/摘要，不透传工具的多余字段"


def test_status_tells_operations_what_the_channel_is():
    status = web_search.search_status()
    assert status["provider"].startswith("bailian-cli")
    assert "enabled" in status and "timeout_seconds" in status
    assert "不写入课件正文" in status["claim"]
