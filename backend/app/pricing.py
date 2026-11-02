"""模型单价表与费用换算（T2.4 预估与 T4.3 实时成本共用一套口径）。

单价由运营方维护（`MODEL_PRICE_TABLE_PATH`）；教师端只看到金额，看不到单价本身。
未配置时返回 None，调用方必须如实显示"未配置"而不是 0 元；
配置了却读不出来时**失败关闭**，不能静默按免费处理。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .core import AppError

CURRENCY_DEFAULT = "CNY"


def price_table(settings: Any) -> dict[str, Any] | None:
    """运营方维护的混合单价（每百万 token）。未配置时返回 None。"""
    path = getattr(settings, "model_price_table_path", None)
    if not path:
        return None
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeError) as exc:
        raise AppError(500, "PRICE_TABLE_INVALID", "单价表文件无法读取或不是合法 JSON") from exc
    if not isinstance(raw, dict):
        raise AppError(500, "PRICE_TABLE_INVALID", "单价表必须是 JSON 对象")

    def rate(key: str) -> float:
        value = raw.get(key)
        if not isinstance(value, (int, float)) or isinstance(value, bool) or value < 0:
            raise AppError(500, "PRICE_TABLE_INVALID", "单价表缺少合法的 %s" % key)
        return float(value)

    def optional_rate(key: str) -> float | None:
        # 配音按"每百万字符"计价，与 token 计价单位不同；未配置就是 None，
        # 不能因为没写这一项就判定整张表非法。
        return None if raw.get(key) is None else rate(key)

    return {"currency": str(raw.get("currency") or CURRENCY_DEFAULT),
            "input_per_million": rate("input_per_million"),
            "output_per_million": rate("output_per_million"),
            "tts_per_million_chars": optional_rate("tts_per_million_chars")}


def tts_cost_amount(characters: int, price: dict[str, Any] | None) -> float | None:
    """配音费用（按字符计）。未配置配音单价时返回 None，调用方必须如实显示"未配置"。"""
    rate = (price or {}).get("tts_per_million_chars")
    if rate is None:
        return None
    return characters / 1_000_000 * rate


def cost_amount(input_tokens: int, output_tokens: int, price: dict[str, Any]) -> float:
    """按单价表换算金额。所有费用口径都必须走这里，避免两处公式各自漂移。"""
    return (input_tokens / 1_000_000 * price["input_per_million"]
            + output_tokens / 1_000_000 * price["output_per_million"])


def cost_summary(input_tokens: int, output_tokens: int,
                 price: dict[str, Any] | None) -> dict[str, Any]:
    if not price:
        return {"configured": False}
    return {"configured": True, "currency": price["currency"],
            "amount": round(cost_amount(input_tokens, output_tokens, price), 4)}
