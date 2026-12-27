"""NPC 经济状态更新 —— 终稿 §9.2 / §9.3。

纯规则，约 200 行，每轮封轮后调用，不进 250ms 心跳。
更新以下 NPC 的 econ 字段：
  老顾（laogu）   — 豆价做市商
  和明（heming）  — 利率智能体
  周伯（zhoubo）  — 鱼价
"""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
import random
from typing import Any

# ---------------------------------------------------------------- 老顾报价公式（终稿 §5.3）
BEAN_MIN, BEAN_MAX = 30, 80
BEAN_MAX_DELTA = 15          # 单轮最大变动
BEAN_UNIT = Decimal("0.01")  # 第三轮 51.48，不能按整元取整
TARGET_MARKUP = 0.25         # 目标加价率
ADJUST_COEF = 1.0            # 每缺少 1 公斤多调 1 小镇币/公斤（终稿算例参数）
TARGET_STOCK = 10.0          # 目标期末库存（公斤）


def laogu_next_price(
    prev_price: float,
    restock_cost: float,
    end_stock: float,
    unsatisfied_orders: float,
    rng: random.Random | None = None,
) -> float:
    """
    下轮挂牌价计算（终稿 §5.3）：
      原值 = 下轮已知补货成本 × (1 + 目标加价率)
             + 调价系数 × (目标库存 - 期末库存 + 有效未满足订单)
      挂牌价 = clamp(原值, [30, 80], 单轮变动 ≤ ±15)，按最小单位取整
    """
    raw = restock_cost * (1 + TARGET_MARKUP) + ADJUST_COEF * (TARGET_STOCK - end_stock + unsatisfied_orders)
    # 单轮最大变动约束
    raw = max(prev_price - BEAN_MAX_DELTA, min(prev_price + BEAN_MAX_DELTA, raw))
    # 区间约束
    raw = max(BEAN_MIN, min(BEAN_MAX, raw))
    return float(Decimal(str(round(raw, 6))).quantize(BEAN_UNIT, rounding=ROUND_HALF_UP))


def update_laogu(npc_data: dict, prev_state: dict, round_no: int, rng: random.Random) -> dict:
    """
    更新老顾的 econ 字段。
    prev_state 来自上一轮封存的 state["laogu"]，首轮用默认值。
    返回新的 econ dict（同时写回 npc_data["econ"]）。
    """
    ps = prev_state or {}
    prev_price = float(ps.get("price", 50))
    restock_cost = float(ps.get("restock_cost", 40))
    end_stock = float(ps.get("end_stock", 10))
    unsatisfied = float(ps.get("unsatisfied_orders", 0))

    new_price = laogu_next_price(prev_price, restock_cost, end_stock, unsatisfied, rng)

    # 开轮补货后可售量；不覆盖上轮剩余库存和未满足订单。
    avail = int(ps.get("avail", 60))

    econ = {
        "price": new_price,
        "avail": avail,
        "prev_price": prev_price,
        "restock_cost": round(restock_cost, 2),
        "end_stock": round(end_stock, 3),
        "unsatisfied_orders": round(unsatisfied, 3),
        "round_no": round_no,
        "announcement": (
            f"本轮咖啡豆挂牌 {new_price} 小镇币/公斤，"
            f"可售 {avail} 公斤，"
            f"库存{'充足' if end_stock >= TARGET_STOCK else '偏紧'}。"
        ),
    }
    npc_data["econ"] = econ
    npc_data["econ_version"] = round_no
    ph = list(npc_data.get("price_history", []))
    ph.append({"round": round_no, "price": new_price})
    npc_data["price_history"] = ph[-8:]
    return econ


# ---------------------------------------------------------------- 和明利率规则（终稿 §9.2）
def update_heming(npc_data: dict, prev_state: dict, round_no: int) -> dict:
    """
    更新和明的 econ 字段。
    不良率 > 15% → 利差 +0.5pp、审批阈值 −2pp。
    不良率 < 5% 且连续 2 轮盈利 → 放松。
    """
    ps = prev_state or {}
    npl_rate = float(ps.get("npl_rate", 0.0))
    consecutive_profit = int(ps.get("consecutive_profit", 0))
    base_rate = float(ps.get("base_rate", 0.08))
    threshold_pp = float(ps.get("threshold_pp", 12.0))   # 覆盖倍数审批阈值百分点

    if npl_rate > 0.15:
        spread = 0.005
        threshold_pp = max(8.0, threshold_pp - 2.0)
        policy = "偏紧"
    elif npl_rate < 0.05 and consecutive_profit >= 2:
        spread = -0.0025
        threshold_pp = min(20.0, threshold_pp + 1.0)
        policy = "偏松"
    else:
        spread = 0.0
        policy = "中性"

    new_rate = round(max(0.04, min(0.16, base_rate + spread)), 4)

    econ = {
        "base_rate": new_rate,
        "threshold_pp": round(threshold_pp, 1),
        "npl_rate": round(npl_rate, 4),
        "policy": policy,
        "round_no": round_no,
        "announcement": (
            f"本行本轮基准利率 {new_rate*100:.2f}%，"
            f"当前审批倾向：{policy}。"
        ),
    }
    npc_data["econ"] = econ
    npc_data["econ_version"] = round_no
    return econ


# ---------------------------------------------------------------- 周伯鱼价（终稿 §3.4）
FISH_MIN, FISH_MAX = 1, 8

WEATHER_FISH_BONUS: dict[str, float] = {
    "晴": 1.0, "多云": 0.9, "小雨": 0.8, "大雨": 0.5,
    "台风": 0.3, "雪": 0.6, "花瓣风": 1.1, "落叶风": 1.0, "沙尘": 0.4, "雷阵雨": 0.5,
}

SEASON_FISH_BASE: dict[str, float] = {
    "spring": 4.0, "summer": 5.5, "autumn": 4.5, "winter": 3.0,
}


def update_zhoubo(npc_data: dict, round_no: int, weather: str, season: str, rng: random.Random) -> dict:
    base = SEASON_FISH_BASE.get(season, 4.0)
    factor = WEATHER_FISH_BONUS.get(weather, 1.0)
    raw = base * factor + rng.uniform(-0.5, 0.5)
    price = max(FISH_MIN, min(FISH_MAX, round(raw)))

    econ = {
        "fish_price": price,
        "weather": weather,
        "season": season,
        "round_no": round_no,
        "announcement": (
            f"本轮渔获基准价 {price} 小镇币/条，"
            f"{weather}天气{'适合' if factor >= 0.8 else '不宜'}出海。"
        ),
    }
    npc_data["econ"] = econ
    npc_data["econ_version"] = round_no
    return econ


# ---------------------------------------------------------------- 统一入口
def update_all_npcs(
    npcs: dict,          # {npc_id: NPC}
    round_no: int,
    prev_state: dict,    # 上一轮封存的 state
    clock_snapshot: dict,
) -> dict:
    """
    封轮结算后调用，更新所有 P0/P1 经济 NPC 的 econ 字段。
    返回本轮各 NPC 的 econ 摘要（供写入 state）。
    """
    rng = random.Random(round_no * 7919)
    summary: dict[str, Any] = {}

    if "laogu" in npcs:
        summary["laogu"] = update_laogu(
            npcs["laogu"].d, prev_state.get("laogu"), round_no, rng
        )

    if "heming" in npcs:
        summary["heming"] = update_heming(
            npcs["heming"].d, prev_state.get("heming"), round_no
        )

    if "zhoubo" in npcs:
        summary["zhoubo"] = update_zhoubo(
            npcs["zhoubo"].d, round_no,
            weather=clock_snapshot.get("weather", "晴"),
            season=clock_snapshot.get("season", "spring"),
            rng=rng,
        )

    return summary


def fish_board(quote: dict, species: list[dict]) -> dict:
    """基准价在正式轮开始时锁定，图鉴、问价和实际出售共享同一套品种加价。"""
    base = quote['fish_price']
    prices = {
        f['id']: min(FISH_MAX, max(FISH_MIN, base + f['difficulty'] - 1 + int('sea' in f['water'])))
        for f in species
    }
    return {**quote, 'prices': prices,
            'announcement': f"第 {quote['round_no']} 轮 · {quote['weather']}，基准价 {base} 小镇币/条。"}
