"""联网检索（视频「补充制作方向」的资料搜集）。

用户要求："老师可以补充相关制作方向，进行大数据分析资料搜集再结合课件进行相关制作。"
平台自身没有检索能力，`tools/mcp/search_server.mjs` 把本机的百炼 CLI（`bl search web`）
包成 MCP 工具，这里按项目的既有做法（平台直连 MCP 工具）调用它。

三条边界（与其它工具通道一致）：
* **不编造**：拿不到结果就返回空列表并给出原因，绝不造条目；
* **失败不致命**：检索挂了只影响"有没有外部资料"，视频仍然能做（调用方决定怎么提示）；
* **不泄漏**：只回标题/链接/摘要。
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from .mcp_client import call_tool, runtime_status

REPO_ROOT = Path(__file__).resolve().parents[2]
SEARCH_SERVER = REPO_ROOT / "tools" / "mcp" / "search_server.mjs"

# 与 OCR 一致：测试/离线时用环境变量把这条通道关掉，避免真去联网。
DISABLED_VALUES = {"0", "off", "false", "no"}


def search_enabled() -> bool:
    return os.getenv("JINKE_WEB_SEARCH", "1").strip().lower() not in DISABLED_VALUES


def search_status() -> dict[str, Any]:
    """给界面/运维看的通道状态：能不能用、走的什么工具、超时多少。"""
    return {"enabled": search_enabled(),
            "server": str(SEARCH_SERVER.relative_to(REPO_ROOT)) if SEARCH_SERVER.exists() else None,
            "available": SEARCH_SERVER.exists() and search_enabled(),
            "provider": "bailian-cli (bl search web)",
            "timeout_seconds": int(os.getenv("JINKE_SEARCH_TIMEOUT_MS", "20000")) // 1000,
            "runtime": runtime_status(),
            "claim": "检索结果只作为视频描述的外部参考；不写入课件正文。"}


def search(query: str, *, count: int = 5, timeout: int = 60) -> dict[str, Any]:
    """执行一次检索。**永不抛异常**：失败就返回空结果 + notice（调用方据此如实告知教师）。"""
    cleaned = str(query or "").strip()[:300]
    if not cleaned:
        return {"query": "", "count": 0, "results": [], "source": "skipped",
                "notice": "查询为空，未执行检索。"}
    if not search_enabled():
        return {"query": cleaned, "count": 0, "results": [], "source": "disabled",
                "notice": "检索通道已被配置关闭（JINKE_WEB_SEARCH=0）。"}
    if not SEARCH_SERVER.exists():
        return {"query": cleaned, "count": 0, "results": [], "source": "unavailable",
                "notice": "检索工具未安装（tools/mcp/search_server.mjs 不存在）。"}
    try:
        payload = call_tool(SEARCH_SERVER, "web_search",
                            {"query": cleaned, "count": max(1, min(10, int(count)))},
                            timeout=timeout)
    except Exception as exc:  # noqa: BLE001 - 检索失败不该影响视频制作
        return {"query": cleaned, "count": 0, "results": [], "source": "error",
                "notice": f"检索失败：{str(exc)[:160]}"}
    if not isinstance(payload, dict):
        return {"query": cleaned, "count": 0, "results": [], "source": "error",
                "notice": "检索工具返回了无法解析的结果。"}
    results = [{"title": str(item.get("title") or "")[:160],
                "url": str(item.get("url") or "")[:500],
                "snippet": str(item.get("snippet") or "")[:500]}
               for item in (payload.get("results") or []) if isinstance(item, dict)]
    return {"query": cleaned, "count": len(results), "results": results,
            "source": str(payload.get("source") or ("bailian-cli" if results else "unavailable")),
            "notice": payload.get("notice")}
