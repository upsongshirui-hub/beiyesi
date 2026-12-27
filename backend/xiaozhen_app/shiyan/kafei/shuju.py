"""小镇数据工厂 · 栖木咖啡三家门店日销量 + 老顾咖啡豆收购价。

思路：先生成整个小镇共用的"世界驱动因素"（天气、学苑校历、法定节假日、旅游季、休渔期），
再由驱动因素推出各店销量。同一个学号在同一门店永远得到同一份数据（平行年份），不同学号数字不同、结构相同。

公开给学生的数据：2023-01-01 至 2025-12-31（1096 天）。
另生成 2026-01-01 至 2026-01-31 作为"隐藏的未来"，只用于备忘录之后的 14 天模拟营业，不下发。
"""
from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
import pandas as pd

START = date(2023, 1, 1)
END = date(2025, 12, 31)          # 学生可见数据的最后一天
FUTURE_END = date(2026, 1, 31)    # 隐藏未来
TRAIN_END, VALID_END = "2024-12-31", "2025-06-30"

STORES = {
    "A": dict(name="广场主店", short="主店", place="学苑旁·广场", guest="学苑师生",
              like="校园店", feature="工作日高、周末回落，寒暑假骤降，趋势平缓", milk_ml=160, fruit_g=15),
    "B": dict(name="海滩露台店", short="露台", place="海滩·咖啡露台", guest="游客",
              like="商圈店", feature="周末高峰显著，夏季与节假日冲高，增长趋势强", milk_ml=120, fruit_g=45),
    "C": dict(name="码头早班档口", short="档口", place="码头", guest="渔民与港口工人",
              like="写字楼店", feature="工作日高、周末断崖，休渔期与春节骤降，趋势近乎为零", milk_ml=90, fruit_g=5),
}

# 法定节假日窗口（含调休放假日）
HOLIDAYS = [
    ("2023-01-01", "2023-01-02"), ("2023-01-21", "2023-01-27"), ("2023-04-05", "2023-04-05"),
    ("2023-04-29", "2023-05-03"), ("2023-06-22", "2023-06-24"), ("2023-09-29", "2023-10-06"),
    ("2023-12-30", "2024-01-01"), ("2024-02-10", "2024-02-17"), ("2024-04-04", "2024-04-06"),
    ("2024-05-01", "2024-05-05"), ("2024-06-08", "2024-06-10"), ("2024-09-15", "2024-09-17"),
    ("2024-10-01", "2024-10-07"), ("2025-01-01", "2025-01-01"), ("2025-01-28", "2025-02-04"),
    ("2025-04-04", "2025-04-06"), ("2025-05-01", "2025-05-05"), ("2025-05-31", "2025-06-02"),
    ("2025-10-01", "2025-10-08"), ("2026-01-01", "2026-01-03"),
]
SPRING_FESTIVAL = [("2023-01-19", "2023-01-29"), ("2024-02-08", "2024-02-19"), ("2025-01-26", "2025-02-06")]
# 学苑校历：寒暑假、考试周
BREAKS = [("2023-01-14", "2023-02-19"), ("2023-07-08", "2023-08-31"), ("2024-01-13", "2024-02-25"),
          ("2024-07-06", "2024-08-31"), ("2025-01-11", "2025-02-16"), ("2025-07-05", "2025-08-31"),
          ("2026-01-17", "2026-02-28")]
EXAMS = [("2023-01-03", "2023-01-13"), ("2023-06-26", "2023-07-07"), ("2024-01-02", "2024-01-12"),
         ("2024-06-24", "2024-07-05"), ("2024-12-30", "2025-01-10"), ("2025-06-23", "2025-07-04"),
         ("2026-01-05", "2026-01-16")]

WEATHER = ["晴", "多云", "小雨", "大雨", "雪", "台风"]


def seed_of(xuehao: str) -> int:
    return int(hashlib.sha256(f"qimu-kafei::{xuehao.strip()}".encode()).hexdigest()[:8], 16)


def store_of(xuehao: str) -> str:
    """未选店时按学号尾号确定默认门店：0–3 主店(A)，4–6 露台(B)，7–9 档口(C)；尾号不是数字时按哈希分配。"""
    last = xuehao.strip()[-1:] if xuehao.strip() else "0"
    d = int(last) if last.isdigit() else seed_of(xuehao) % 10
    return "A" if d <= 3 else ("B" if d <= 6 else "C")


def _mask(idx: pd.DatetimeIndex, spans) -> np.ndarray:
    m = np.zeros(len(idx), dtype=bool)
    for a, b in spans:
        m |= (idx >= a) & (idx <= b)
    return m


def _weather(idx: pd.DatetimeIndex, rng: np.random.Generator) -> np.ndarray:
    """带持续性的天气（马尔可夫链）：今天下雨，明天多半也阴着——这就是自相关。"""
    out = []
    wet = False
    for d in idx:
        m = d.month
        p_rain = {12: .16, 1: .14, 2: .18, 3: .26, 4: .32, 5: .34, 6: .42, 7: .36, 8: .33, 9: .27, 10: .2, 11: .18}[m]
        p = min(.85, p_rain + (.33 if wet else 0))
        if rng.random() < p:
            if m in (12, 1, 2) and rng.random() < .45:
                w = "雪"
            elif m in (7, 8, 9) and rng.random() < .09:
                w = "台风"
            else:
                w = "大雨" if rng.random() < .3 else "小雨"
            wet = True
        else:
            w = "晴" if rng.random() < .62 else "多云"
            wet = False
        out.append(w)
    return np.array(out)


@dataclass
class World:
    idx: pd.DatetimeIndex
    weather: np.ndarray
    holiday: np.ndarray
    spring: np.ndarray
    school_break: np.ndarray
    summer_break: np.ndarray
    exam: np.ndarray
    moratorium: np.ndarray   # 休渔期 5/1–9/16
    t_years: np.ndarray


def make_world(rng: np.random.Generator) -> World:
    idx = pd.date_range(START, FUTURE_END, freq="D")
    md = idx.month * 100 + idx.day
    sb = _mask(idx, BREAKS)
    return World(
        idx=idx, weather=_weather(idx, rng), holiday=_mask(idx, HOLIDAYS), spring=_mask(idx, SPRING_FESTIVAL),
        school_break=sb, summer_break=sb & np.isin(idx.month, [7, 8]), exam=_mask(idx, EXAMS),
        moratorium=(md >= 501) & (md <= 916), t_years=(idx - pd.Timestamp(START)).days.values / 365.25)


def _promo(idx, rng, per_month: float, avoid=None) -> np.ndarray:
    p = np.zeros(len(idx), dtype=bool)
    for _, grp in pd.Series(range(len(idx)), index=idx).groupby([idx.year, idx.month]):
        k = rng.poisson(per_month)
        cands = grp.values if avoid is None else [i for i in grp.values if not avoid[i]]
        if k and len(cands):
            p[rng.choice(cands, size=min(k, len(cands)), replace=False)] = True
    # 每月 8 号会员日（主店、露台）
    return p


def _jit(rng, x, s=.08):
    return x * (1 + rng.uniform(-s, s))


def store_series(store: str, w: World, rng: np.random.Generator) -> pd.DataFrame:
    idx, dow, n = w.idx, w.idx.dayofweek.values, len(w.idx)
    wx = w.weather
    if store == "A":   # 校园店：加性结构
        level = _jit(rng, 225) + _jit(rng, 7) * w.t_years
        week = np.array([26, 21, 23, 18, 8, -44, -52]) * (1 + rng.uniform(-.1, .1))
        promo = _promo(idx, rng, 1.6)
        mu = level + week[dow]
        mu = mu - np.where(w.summer_break, _jit(rng, 118), np.where(w.school_break, _jit(rng, 86), 0))
        mu = mu + np.where(w.exam, _jit(rng, 30), 0) - np.where(w.holiday, _jit(rng, 62), 0)
        mu = mu + promo * _jit(rng, 34) + np.select([np.isin(wx, ["小雨", "大雨"]), wx == "雪"], [11, 6], 0)
        sales = mu + rng.normal(0, _jit(rng, 13), n)
    elif store == "B":  # 商圈店：乘性结构，强增长
        level = _jit(rng, 118) * np.exp(_jit(rng, .21) * w.t_years)
        week = np.array([.80, .77, .82, .88, 1.10, 1.58, 1.47]) * (1 + rng.uniform(-.04, .04, 7))
        week = week / week.mean()
        doy = idx.dayofyear.values
        season = 1 + _jit(rng, .27) * np.cos(2 * np.pi * (doy - 205) / 365.25)
        promo = _promo(idx, rng, 2.4)
        wf = np.select([wx == "晴", wx == "小雨", wx == "大雨", wx == "台风", wx == "雪"], [1.08, .8, .62, .35, .75], 1.0)
        mu = level * week[dow] * season * np.where(w.holiday, _jit(rng, 1.65), 1) * np.where(promo, _jit(rng, 1.22), 1) * wf
        sales = mu * np.exp(rng.normal(0, _jit(rng, .085), n))
    else:              # 写字楼型：工作日高、周末断崖
        level = _jit(rng, 152) - _jit(rng, 1.5) * w.t_years
        week = np.array([1.06, 1.0, 1.01, .99, .97, .30, .10]) * (1 + rng.uniform(-.05, .05, 7))
        promo = _promo(idx, rng, .8)
        mu = level * week[dow]
        mu = mu * np.where(w.spring, _jit(rng, .13), 1) * np.where(w.moratorium & (dow < 5), _jit(rng, .8), 1)
        mu = mu * np.where(w.holiday & ~w.spring, .45, 1) * np.where(wx == "台风", .45, 1) * np.where(promo, 1.15, 1)
        sales = mu + rng.normal(0, _jit(rng, 8.5), n)
    sales = np.clip(np.round(sales), 0, None).astype(int)
    return pd.DataFrame({"date": idx, "store": store, "sales": sales,
                         "is_promo": promo.astype(int), "is_holiday": w.holiday.astype(int), "weather": wx})


def bean_price(idx: pd.DatetimeIndex, rng: np.random.Generator) -> pd.DataFrame:
    """老顾咖啡豆收购价：几何随机游走（他自称看得准涨跌，其实不可预测）。"""
    r = rng.normal(0, .017, len(idx))
    p = _jit(rng, 46, .1) * np.exp(np.cumsum(r))
    return pd.DataFrame({"date": idx, "price": np.round(p, 2)})


def generate(xuehao: str, store: str | None = None) -> dict:
    rng = np.random.default_rng(seed_of(xuehao))
    w = make_world(rng)
    store = store_of(xuehao) if store is None else store
    if store not in STORES:
        raise ValueError("未知门店")
    df = store_series(store, w, rng)
    bean = bean_price(w.idx, rng)
    vis = df["date"] <= pd.Timestamp(END)
    return dict(store=store, seed=seed_of(xuehao), sales=df[vis].reset_index(drop=True),
                future=df[~vis].reset_index(drop=True), bean=bean[vis.values].reset_index(drop=True),
                bean_future=bean[~vis.values].reset_index(drop=True))


def health_check(g: dict) -> list[tuple[str, bool, str]]:
    """体检：生成后自动检查数据是否合乎常理、结构是否符合门店设定。"""
    s = g["sales"].set_index("date")["sales"].astype(float)
    st = g["store"]
    out = []
    out.append(("长度 1096 天且无缺失", len(s) == 1096 and s.notna().all(), f"{len(s)} 天"))
    out.append(("销量非负", (s >= 0).all(), f"最小 {s.min():.0f}"))
    wk = s.groupby(s.index.dayofweek).mean()
    ac7 = s.autocorr(7)
    out.append(("周季节明显（滞后 7 自相关 > 0.3）", ac7 > .3, f"{ac7:.2f}"))
    y1, y3 = s["2023"].mean(), s["2025"].mean()
    if st == "A":
        summer = s[(s.index.month.isin([7, 8]))].mean() / s[s.index.month.isin([4, 5, 10, 11])].mean()
        out.append(("暑期骤降", summer < .7, f"暑期/学期 = {summer:.2f}"))
        out.append(("周末回落", wk[5:].mean() < wk[:5].mean() * .85, f"周末/工作日 = {wk[5:].mean() / wk[:5].mean():.2f}"))
        out.append(("趋势平缓", abs(y3 / y1 - 1) < .15, f"2025/2023 = {y3 / y1:.2f}"))
    elif st == "B":
        out.append(("增长趋势强", y3 / y1 > 1.3, f"2025/2023 = {y3 / y1:.2f}"))
        out.append(("周末高峰", wk[5:].mean() > wk[:5].mean() * 1.3, f"周末/工作日 = {wk[5:].mean() / wk[:5].mean():.2f}"))
        sd = s.groupby(s.index.year).std() / s.groupby(s.index.year).mean()
        r = s.groupby(s.index.year).std()
        out.append(("波动随水平放大（乘性）", r.iloc[-1] > r.iloc[0] * 1.2, f"年标准差 {r.iloc[0]:.0f}→{r.iloc[-1]:.0f}"))
    else:
        out.append(("周末断崖", wk[6] < wk[:5].mean() * .2, f"周日/工作日 = {wk[6] / wk[:5].mean():.2f}"))
        out.append(("趋势近乎为零", abs(y3 / y1 - 1) < .1, f"2025/2023 = {y3 / y1:.2f}"))
        sf = s["2024-02-10":"2024-02-17"].mean() / s["2024-03"].mean()
        out.append(("春节骤降", sf < .35, f"春节/三月 = {sf:.2f}"))
    b = g["bean"].set_index("date")["price"]
    rr = np.log(b).diff().dropna()
    out.append(("豆价接近随机游走（收益率自相关≈0）", abs(rr.autocorr(1)) < .1, f"{rr.autocorr(1):.3f}"))
    return out


if __name__ == "__main__":
    import sys
    for xh in sys.argv[1:] or ["2023010101", "2023010105", "2023010109"]:
        g = generate(xh)
        print(xh, g["store"], STORES[g["store"]]["name"], "均值", round(g["sales"]["sales"].mean(), 1))
        for name, ok, info in health_check(g):
            print("  ", "✓" if ok else "✗", name, info)
