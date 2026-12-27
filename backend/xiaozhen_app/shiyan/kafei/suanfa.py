"""计算引擎：每个操作 = 一次真实计算 + 一段等价代码。

所有计算都调用 gongju.py 里的函数；导出的笔记本也内嵌同一份 gongju.py，
所以学生在工作台上看到的数字，与运行导出代码得到的数字一致。
"""
from __future__ import annotations

import math
import secrets

import numpy as np
import pandas as pd
try:
    from statsmodels.stats.diagnostic import acorr_ljungbox
    from statsmodels.tsa.seasonal import seasonal_decompose
    from statsmodels.tsa.stattools import acf, adfuller, pacf
except ImportError:  # Python 3.14 local runtime fallback
    from ._compat_ts import acf, acorr_ljungbox, adfuller, pacf, seasonal_decompose

from . import gongju as G
from . import shuju

WEEK = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
SERIES = {"sales": dict(col="sales", name="门店日销量", unit="杯", Y="y", TR="train", VA="valid", TE="test", TV="tv"),
          "bean": dict(col="price", name="老顾咖啡豆收购价", unit="元/公斤", Y="p", TR="p_train", VA="p_valid", TE="p_test", TV="p_tv")}
MODEL_NAMES = {"naive": "Naive", "snaive": "Seasonal Naive", "ma": "移动平均", "ses": "简单指数平滑 SES",
               "holt": "Holt 线性趋势", "hw_add": "Holt-Winters 加性季节", "hw_mul": "Holt-Winters 乘性季节"}


class OpError(Exception):
    def __init__(self, msg, egg=None):
        super().__init__(msg)
        self.egg = egg


def r(x, n=2):
    if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))):
        return None
    return round(float(x), n)


# ---------------------------------------------------------------- 数据
class Data:
    """一个学生的全部数据（含隐藏的测试集与未来）。"""

    def __init__(self, xuehao: str, store: str | None = None):
        g = shuju.generate(xuehao, store)
        self.store = g["store"]
        self.seed = g["seed"]
        self.df = g["sales"].copy()
        self.future = g["future"].copy()
        self.bean_df = g["bean"].copy()
        self.series = {
            "sales": self.df.set_index("date")["sales"].astype(float).asfreq("D"),
            "bean": self.bean_df.set_index("date")["price"].astype(float).asfreq("D"),
        }

    def parts(self, s):
        y = self.series[s]
        tr, va, te = G.split(y)
        return y, tr, va, te, pd.concat([tr, va])

    def rows(self, s, opened: bool):
        y, tr, va, te, tv = self.parts(s)
        if s == "sales":
            d = self.df.copy()
            val = d["sales"].astype(float)
        else:
            d = self.bean_df.copy()
            val = d["price"].astype(float)
        hide = (d["date"] > pd.Timestamp(shuju.VALID_END)) & (not opened)
        out = dict(dates=d["date"].dt.strftime("%Y-%m-%d").tolist(),
                   values=[None if h else v for h, v in zip(hide, val.tolist())])
        if s == "sales":
            out.update(promo=d["is_promo"].tolist(), holiday=d["is_holiday"].tolist(), weather=d["weather"].tolist())
        out["split"] = dict(train_end=shuju.TRAIN_END, valid_end=shuju.VALID_END, end=str(shuju.END))
        return out


# ---------------------------------------------------------------- 模型规格
def spec_label(spec):
    m, p = spec["model"], spec.get("params") or {}
    if m == "ma":
        return f"移动平均 MA({p.get('k', 7)})"
    if m == "ses":
        return f"SES（α={p.get('alpha')}）"
    base = MODEL_NAMES[m]
    if m in ("holt", "hw_add", "hw_mul"):
        if p:
            parts = [f"α={p['alpha']}"] + ([f"β={p['beta']}"] if p.get("beta") is not None else []) + \
                    ([f"γ={p['gamma']}"] if p.get("gamma") is not None and m != "holt" else [])
            return f"{base}（手动 {' '.join(parts)}）"
        return f"{base}（自动）"
    return base


def spec_key(spec):
    p = spec.get("params") or {}
    return spec["model"] + ("" if not p else ":" + ",".join(f"{k}={p[k]}" for k in sorted(p) if p[k] is not None))


def make_fp(spec, train):
    m, p = spec["model"], spec.get("params") or {}
    if m == "naive":
        return G.naive(), {}
    if m == "snaive":
        return G.seasonal_naive(), {}
    if m == "ma":
        return G.moving_average(int(p.get("k", 7))), {}
    if m == "ses":
        return G.ses(float(p["alpha"]), train), {"alpha": float(p["alpha"])}
    trend = "add"
    seasonal = {"holt": None, "hw_add": "add", "hw_mul": "mul"}[m]
    if seasonal == "mul" and (train <= 0).any():
        n0 = int((train <= 0).sum())
        raise OpError(f"乘性季节模型要求序列全部为正，但你的训练数据里有 {n0} 天销量为 0。"
                      "乘性模型用“水平 × 季节系数”描述数据，0 没法被拆成比例。可以改用加性季节，"
                      "或在报告里讨论：这些 0 是什么日子？", egg="mul_zero")
    params = None
    if p:
        params = dict(alpha=float(p["alpha"]), beta=float(p["beta"]) if p.get("beta") is not None else None,
                      gamma=float(p["gamma"]) if p.get("gamma") is not None and seasonal else None)
    return G.exp_smoothing(train, trend=trend, seasonal=seasonal, params=params)


def evaluate(spec, history, target, protocol):
    fp, info = make_fp(spec, history)
    ev = G.rolling if protocol == "rolling" else G.direct
    pred = ev(fp, history, target)
    return pred, info


def breakdown(actual, pred):
    """周内 / 周末分开看误差：MAPE 在低销量日会被放大。"""
    wk = actual.index.dayofweek < 5
    a, b = G.score(actual[wk], pred[wk]), G.score(actual[~wk], pred[~wk])
    return dict(weekday={k: r(v) for k, v in a.items()}, weekend={k: r(v) for k, v in b.items()})


def clean_score(sc):
    return {k: r(v) if not isinstance(v, int) else v for k, v in sc.items()}


# ---------------------------------------------------------------- 各项操作
def op_describe(D: Data, s="sales"):
    y, tr, va, te, tv = D.parts(s)
    wk = tv.groupby(tv.index.dayofweek).mean()
    mon = tv.groupby(tv.index.to_period("M")).mean()
    moy = tv.groupby(tv.index.month).mean()
    out = dict(mean=r(tv.mean()), std=r(tv.std()), min=r(tv.min()), max=r(tv.max()), n=int(len(tv)),
               weekday=[dict(name=WEEK[i], mean=r(wk.iloc[i])) for i in range(7)],
               monthly=[dict(month=str(k), mean=r(v)) for k, v in mon.items()],
               month_of_year=[dict(month=f"{k}月", mean=r(v)) for k, v in moy.items()])
    if s == "sales":
        w = D.df.set_index("date").loc[tv.index, "weather"]
        bw = tv.groupby(w).agg(["mean", "count"])
        out["weather"] = [dict(name=k, mean=r(v["mean"]), n=int(v["count"])) for k, v in bw.iterrows()]
    return out


def op_decompose(D: Data, model="additive", period=7, s="sales"):
    y, tr, va, te, tv = D.parts(s)
    if model == "multiplicative" and (tv <= 0).any():
        raise OpError(f"乘性分解要求序列全部为正，你的数据里有 {int((tv <= 0).sum())} 天为 0。"
                      "可以先看加性分解，或在报告中讨论这些 0 出现在什么日子。", egg="mul_zero")
    res = seasonal_decompose(tv, model=model, period=int(period))
    trend, resid = res.trend, res.resid
    ok = trend.notna() & resid.notna()
    t, e = trend[ok], resid[ok]
    q = pd.qcut(t, 3, labels=["低水平", "中水平", "高水平"])
    if model == "additive":
        spread = e.groupby(q, observed=True).std()
        rel = (e / t).groupby(q, observed=True).std() * 100
        tertiles = [dict(level=k, sd=r(spread[k], 1), rel=r(rel[k], 1)) for k in spread.index]
        ratio = spread.iloc[-1] / spread.iloc[0]
    else:
        rel = ((e - 1) * 100).groupby(q, observed=True).std()
        tertiles = [dict(level=k, sd=None, rel=r(rel[k], 1)) for k in rel.index]
        ratio = rel.iloc[-1] / rel.iloc[0]
    seas = res.seasonal
    week = seas.groupby(seas.index.dayofweek).mean() if period == 7 else None
    return dict(model=model, period=int(period), dates=[d.strftime("%Y-%m-%d") for d in tv.index],
                observed=[r(v) for v in tv], trend=[r(v) for v in trend], seasonal=[r(v, 3) for v in seas],
                resid=[r(v, 3) for v in resid], tertiles=tertiles, spread_ratio=r(ratio),
                week_pattern=[dict(name=WEEK[i], v=r(week.iloc[i], 3)) for i in range(7)] if week is not None else None)


def op_diagnose(D: Data, diff=0, lags=35, s="sales"):
    y, tr, va, te, tv = D.parts(s)
    x = tv.diff().dropna() if diff else tv
    lags = max(int(lags), 35 if s == "sales" else 20)
    a = acf(x, nlags=lags, fft=True)
    pa = pacf(x, nlags=lags, method="ywm")
    conf = 1.96 / math.sqrt(len(x))
    lb = acorr_ljungbox(x, lags=[7, 14, 30], return_df=True)
    adf = adfuller(x, autolag="AIC")
    return dict(diff=int(diff), lags=lags, n=int(len(x)), acf=[r(v, 3) for v in a], pacf=[r(v, 3) for v in pa],
                conf=r(conf, 3),
                lb=[dict(lag=int(i), stat=r(row["lb_stat"]), p=float(f"{row['lb_pvalue']:.3g}")) for i, row in lb.iterrows()],
                adf=dict(stat=r(adf[0], 3), p=float(f"{adf[1]:.3g}"), usedlag=int(adf[2]),
                         crit={k: r(v, 3) for k, v in adf[4].items()}),
                values=[r(v) for v in x], dates=[d.strftime("%Y-%m-%d") for d in x.index])


def op_ma_grid(D: Data, protocol, ks=(5, 7, 14, 21, 28), s="sales"):
    y, tr, va, te, tv = D.parts(s)
    rows, preds = [], {}
    for k in ks:
        pred, _ = evaluate(dict(model="ma", params=dict(k=k)), tr, va, protocol)
        e = va - pred
        sc = G.score(va, pred)
        rows.append(dict(k=k, RMSE=r(sc["RMSE"]), MAE=r(sc["MAE"]), bias=r(-e.mean()), pred_sd=r(pred.std()),
                         err_sd=r(e.std())))
        preds[k] = [r(v) for v in pred]
    best = min(rows, key=lambda d: d["RMSE"])["k"]
    return dict(rows=rows, best=best, preds=preds, dates=[d.strftime("%Y-%m-%d") for d in va.index],
                actual=[r(v) for v in va])


def op_ses_grid(D: Data, protocol, s="sales"):
    y, tr, va, te, tv = D.parts(s)
    alphas = np.round(np.arange(0.02, 1.0, 0.02), 2)
    curve = []
    for a in alphas:
        pred, _ = evaluate(dict(model="ses", params=dict(alpha=float(a))), tr, va, protocol)
        curve.append(dict(alpha=float(a), RMSE=r(G.score(va, pred)["RMSE"])))
    best = min(curve, key=lambda d: d["RMSE"])["alpha"]
    return dict(curve=curve, best=best)


def op_fit(D: Data, spec, protocol, s="sales"):
    y, tr, va, te, tv = D.parts(s)
    pred, info = evaluate(spec, tr, va, protocol)
    sc = G.score(va, pred)
    return dict(spec=spec, label=spec_label(spec), key=spec_key(spec), params={k: r(v, 4) for k, v in info.items() if v is not None},
                score=clean_score(sc), breakdown=breakdown(va, pred), pred=[r(v) for v in pred],
                dates=[d.strftime("%Y-%m-%d") for d in va.index], actual=[r(v) for v in va])


def op_vault(D: Data, specs, main_key, protocol, s="sales"):
    """打开测试集：候选模型 + 两个基准，用训练+验证集重新拟合，在测试期上评估一次。"""
    y, tr, va, te, tv = D.parts(s)
    base = [dict(model="naive"), dict(model="snaive")]
    allspecs = base + [sp for sp in specs if sp["model"] not in ("naive", "snaive")]
    rows, preds = [], {}
    for sp in allspecs:
        pred, info = evaluate(sp, tv, te, protocol)
        sc = G.score(te, pred)
        k = spec_key(sp)
        rows.append(dict(key=k, label=spec_label(sp), spec=sp, baseline=sp["model"] in ("naive", "snaive"),
                         main=k == main_key, score=clean_score(sc), breakdown=breakdown(te, pred)))
        preds[k] = [r(v) for v in pred]
    ref = "naive" if s == "bean" else "snaive"
    ref_score = next(x for x in rows if x["key"] == ref)["score"]["RMSE"]
    main = next((x for x in rows if x["main"]), None)
    verdict = None
    if main:
        delta = ref_score - main["score"]["RMSE"]
        verdict = dict(beat=delta > 0, gain=r(delta / ref_score * 100, 1) if ref_score else None, baseline=ref)
    return dict(rows=rows, preds=preds, dates=[d.strftime("%Y-%m-%d") for d in te.index],
                actual=[r(v) for v in te], verdict=verdict, protocol=protocol)


def op_resid(D: Data, spec, protocol, s="sales"):
    y, tr, va, te, tv = D.parts(s)
    pred, _ = evaluate(spec, tv, te, protocol)
    e = (te - pred)
    a = acf(e, nlags=28, fft=True)
    lb = acorr_ljungbox(e, lags=[7, 14], return_df=True)
    hist, edges = np.histogram(e, bins=20)
    wk = e.groupby(e.index.dayofweek).mean()
    return dict(label=spec_label(spec), acf=[r(v, 3) for v in a], conf=r(1.96 / math.sqrt(len(e)), 3),
                lb=[dict(lag=int(i), stat=r(row["lb_stat"]), p=float(f"{row['lb_pvalue']:.3g}")) for i, row in lb.iterrows()],
                hist=[int(v) for v in hist], edges=[r(v, 1) for v in edges], mean=r(e.mean()), sd=r(e.std()),
                weekday_bias=[dict(name=WEEK[i], v=r(wk.iloc[i], 1)) for i in range(7)],
                resid=[r(v) for v in e], dates=[d.strftime("%Y-%m-%d") for d in e.index])


def op_future(D: Data, spec, protocol):
    """主模型用 2023–2025 全部数据重新拟合，预测 2026-01-01 起 14 天；区间来自测试期的实际误差。"""
    y, tr, va, te, tv = D.parts("sales")
    full = y[:pd.Timestamp(shuju.END)]
    pred_te, _ = evaluate(spec, tv, te, protocol)
    err = te - pred_te
    lo, hi = np.quantile(err, [0.1, 0.9])
    fp, _ = make_fp(spec, full)
    f = np.asarray(fp(full, 14), float)
    idx = pd.date_range("2026-01-01", periods=14, freq="D")
    rows = [dict(date=d.strftime("%Y-%m-%d"), week=WEEK[d.dayofweek], pred=r(max(v, 0), 0),
                 lo=r(max(v + lo, 0), 0), hi=r(max(v + hi, 0), 0)) for d, v in zip(idx, f)]
    hist = full[-28:]
    return dict(label=spec_label(spec), rows=rows, err_q=[r(lo, 1), r(hi, 1)],
                history=dict(dates=[d.strftime("%Y-%m-%d") for d in hist.index], values=[r(v) for v in hist]))


# ---------------------------------------------------------------- 14 天模拟营业
ECON = dict(price=18.0, cost=6.0, staff_cost=200.0, cap={"A": 110, "B": 100, "C": 80})


def add_booking(future, store, previous):
    if previous:
        if "booking" in previous:
            future["booking"] = previous["booking"]
        return
    groups = {"A": ("学苑教研组", "图书馆读书会"), "B": ("海滩旅行团", "滨海摄影队"), "C": ("港口轮班组", "船厂培训班")}
    row = secrets.choice(future["rows"])
    future["booking"] = dict(date=row["date"], customer=secrets.choice(groups[store]),
                             cups=secrets.choice(range(20, 65, 5)))


def simulate(D: Data, orders, staff, booking=None):
    demand = D.future["sales"].values[:14].astype(int)
    dates = D.future["date"].dt.strftime("%Y-%m-%d").values[:14]
    reserved = [booking["cups"] if booking and date == booking["date"] else 0 for date in dates]
    demand = demand + reserved
    cap = ECON["cap"][D.store]
    weather = D.future["weather"].values[:14]

    def run(od, st):
        out = []
        for i in range(14):
            o, s_ = max(int(od[i]), 0), max(int(st[i]), 1)
            sold = int(min(demand[i], o, s_ * cap))
            lost_stock = int(max(min(demand[i], s_ * cap) - o, 0))
            lost_queue = int(max(demand[i] - s_ * cap, 0)) if demand[i] > s_ * cap else 0
            waste = o - sold
            profit = ECON["price"] * sold - ECON["cost"] * o - ECON["staff_cost"] * s_
            out.append(dict(date=str(dates[i]), week=WEEK[pd.Timestamp(dates[i]).dayofweek], weather=str(weather[i]),
                            demand=int(demand[i]), reserved=reserved[i], order=o, staff=s_, sold=sold, waste=int(waste),
                            lost_stock=lost_stock, lost_queue=lost_queue, profit=r(profit, 0)))
        tot = dict(profit=r(sum(d["profit"] for d in out), 0), waste=sum(d["waste"] for d in out),
                   lost=sum(d["lost_stock"] + d["lost_queue"] for d in out),
                   waste_money=r(sum(d["waste"] for d in out) * ECON["cost"], 0),
                   lost_money=r(sum(d["lost_stock"] + d["lost_queue"] for d in out) * (ECON["price"] - ECON["cost"]), 0),
                   queue_days=sum(1 for d in out if d["lost_queue"] > 0))
        return out, tot

    days, tot = run(orders, staff)
    y = D.series["sales"]
    last = y[pd.Timestamp("2025-12-25"):pd.Timestamp("2025-12-31")].values
    snv = [int(last[i % 7]) for i in range(14)]
    _, t_snv = run(snv, [max(1, math.ceil(v / cap)) for v in snv])
    _, t_best = run(list(demand), [max(1, math.ceil(v / cap)) for v in demand])
    return dict(days=days, total=tot, baseline=t_snv, perfect=t_best, cap=cap, econ=ECON)


# ---------------------------------------------------------------- 等价代码
def _ev(protocol):
    return "rolling" if protocol == "rolling" else "direct"


def fp_code(spec, train_var):
    m, p = spec["model"], spec.get("params") or {}
    if m == "naive":
        return "naive()"
    if m == "snaive":
        return "seasonal_naive(7)"
    if m == "ma":
        return f"moving_average({int(p.get('k', 7))})"
    if m == "ses":
        return f"ses({p['alpha']}, {train_var})"
    seasonal = {"holt": "None", "hw_add": '"add"', "hw_mul": '"mul"'}[m]
    par = ""
    if p:
        items = [f'alpha={p["alpha"]}', f'beta={p.get("beta")}'] + ([f'gamma={p.get("gamma")}'] if m != "holt" else [])
        par = ", params=dict(" + ", ".join(items) + ")"
    return f'exp_smoothing({train_var}, trend="add", seasonal={seasonal}{par})[0]'


def code_for(key: str, prm: dict, st: dict) -> str:
    """根据操作与参数生成等价 Python 代码（导出笔记本时按任务顺序拼接）。"""
    s = prm.get("s", "sales")
    V = SERIES[s]
    Y, TR, VA, TE, TV = V["Y"], V["TR"], V["VA"], V["TE"], V["TV"]
    proto = st.get("protocol") or "rolling"
    kind = key.split(":")[0]
    if kind == "overview":
        return f"""# 任务一 · 全貌图：2023-01 至今的日销量，标出促销日与节假日
fig, ax = plt.subplots(figsize=(12, 3.5))
ax.plot({TV}.index, {TV}.values, lw=.8, color="#3f6b55", label="日销量")
ax.scatter({TV}.index[df.loc[{TV}.index, "is_promo"] == 1], {TV}[df.loc[{TV}.index, "is_promo"] == 1], s=10, color="#b8924a", label="促销日")
ax.scatter({TV}.index[df.loc[{TV}.index, "is_holiday"] == 1], {TV}[df.loc[{TV}.index, "is_holiday"] == 1], s=10, color="#c0504d", label="节假日")
ax.set_title("日销量全貌"); ax.legend(); show("任务一_全貌图")"""
    if kind == "zoom":
        return f"""# 任务一 · 最近三个月放大图
last3 = {TV}[{TV}.index[-1] - pd.Timedelta(days=90):]
fig, ax = plt.subplots(figsize=(12, 3.5))
ax.plot(last3.index, last3.values, marker="o", ms=3, lw=1, color="#3f6b55")
for d in last3.index[df.loc[last3.index, "is_promo"] == 1]: ax.axvline(d, color="#b8924a", alpha=.4)
for d in last3.index[df.loc[last3.index, "is_holiday"] == 1]: ax.axvline(d, color="#c0504d", alpha=.25)
ax.set_title("最近三个月（金色=促销，红色=节假日）"); show("任务一_近三月")"""
    if kind == "describe":
        return f"""# 任务一 · 描述性统计：总体、周内各日、月度
print("均值 %.1f，标准差 %.1f" % ({TV}.mean(), {TV}.std()))
weekday_mean = {TV}.groupby({TV}.index.dayofweek).mean().rename(index=dict(enumerate(["周一","周二","周三","周四","周五","周六","周日"])))
monthly_mean = {TV}.groupby({TV}.index.to_period("M")).mean()
print(weekday_mean.round(1)); print(monthly_mean.round(1))"""
    if kind == "weather":
        return f"""# 彩蛋 · 天气与销量（weather 只用于事后解释，禁止作为模型输入）
print({TV}.groupby(df.loc[{TV}.index, "weather"]).agg(["mean", "count"]).round(1))"""
    if kind == "decomp":
        model, period = prm["model"], prm["period"]
        name = "加性" if model == "additive" else "乘性"
        v = f"dec_{'add' if model == 'additive' else 'mul'}_{period}"
        return f"""# 任务一 · 经典分解（{name}，周期 {period}）
{v} = seasonal_decompose({TV}, model="{model}", period={period})
{v}.plot().set_size_inches(11, 7); show("任务一_{name}分解_{period}")
# 残差是否随水平放大：按趋势高低分三档，比较残差的离散程度
_t, _e = {v}.trend.dropna(), {v}.resid.dropna()
_q = pd.qcut(_t, 3, labels=["低水平", "中水平", "高水平"])
print({'_e.groupby(_q, observed=True).std().round(1))  # 单位：杯' if model == 'additive' else '((_e - 1) * 100).groupby(_q, observed=True).std().round(1))  # 乘性残差是比例，换算成百分点'}"""
    if kind == "diag":
        d = prm.get("diff", 0)
        x = f"{TV}.diff().dropna()" if d else TV
        tag = "一阶差分" if d else "原序列"
        lags = prm.get("lags", 35)
        t = "任务五" if s == "bean" else "任务二"
        return f"""# {t} · 平稳性与自相关诊断（{tag}）
x = {x}
fig, axes = plt.subplots(1, 2, figsize=(12, 3.2))
plot_acf(x, lags={lags}, ax=axes[0]); plot_pacf(x, lags={lags}, ax=axes[1], method="ywm"); show("{t}_{tag}_ACF_PACF")
print(acorr_ljungbox(x, lags=[7, 14, 30], return_df=True))        # Ljung-Box：p 很小 → 不是白噪声
adf_stat, adf_p, *_ = adfuller(x, autolag="AIC")
print("ADF 统计量 %.3f，p 值 %.4f" % (adf_stat, adf_p))           # p < 0.05 → 拒绝“有单位根”"""
    if kind == "protocol":
        return f"""# 任务三/四 · 评估协议（全程保持一致）：{"滚动起点，每 14 天一个起点" if proto == "rolling" else "直接外推"}
EVAL = {_ev(proto)}
val_scores, val_preds = {{}}, {{}}
p_val_scores, p_val_preds = {{}}, {{}}"""
    if kind == "ma_grid":
        sv = "p_" if s == "bean" else ""
        return f"""# {"任务五" if s == "bean" else "任务三"} · 朴素移动平均：比较窗口 k，用验证集 RMSE 选 k
ma_rows = []
for k in [5, 7, 14, 21, 28]:
    pred = EVAL(moving_average(k), {TR}, {VA})
    err = {VA} - pred
    ma_rows.append(dict(k=k, RMSE=score({VA}, pred)["RMSE"], 偏差=-err.mean(), 预测波动=pred.std()))
ma_table = pd.DataFrame(ma_rows).set_index("k").round(2); print(ma_table)
best_k = int(ma_table["RMSE"].idxmin())
{sv}val_preds[f"移动平均 MA({{best_k}})"] = EVAL(moving_average(best_k), {TR}, {VA})
{sv}val_scores[f"移动平均 MA({{best_k}})"] = score({VA}, {sv}val_preds[f"移动平均 MA({{best_k}})"])"""
    if kind == "ses_grid":
        return f"""# {"任务五" if s == "bean" else "任务三"} · SES：在 α∈(0,1) 上网格搜索，用验证集 RMSE 选 α
alphas = np.round(np.arange(0.02, 1.0, 0.02), 2)
ses_rmse = pd.Series({{a: score({VA}, EVAL(ses(a, {TR}), {TR}, {VA}))["RMSE"] for a in alphas}})
best_alpha = float(ses_rmse.idxmin())
ax = ses_rmse.plot(figsize=(7, 3)); ax.axvline(best_alpha, ls="--", color="#b8924a")
ax.set_xlabel("α"); ax.set_ylabel("验证集 RMSE"); ax.set_title(f"SES 最优 α = {{best_alpha}}"); show("SES_网格_{s}")
{"p_" if s == "bean" else ""}val_preds[f"SES（α={{best_alpha}}）"] = EVAL(ses(best_alpha, {TR}), {TR}, {VA})
{"p_" if s == "bean" else ""}val_scores[f"SES（α={{best_alpha}}）"] = score({VA}, {"p_" if s == "bean" else ""}val_preds[f"SES（α={{best_alpha}}）"])"""
    if kind == "fit":
        spec = prm["spec"]
        sv = "p_" if s == "bean" else ""
        lab = spec_label(spec)
        return f"""# {"任务五" if s == "bean" else "任务三"} · {lab}：只用训练集拟合，在验证集上评估
{sv}val_preds["{lab}"] = EVAL({fp_code(spec, TR)}, {TR}, {VA})
{sv}val_scores["{lab}"] = score({VA}, {sv}val_preds["{lab}"])
print(pd.Series({sv}val_scores["{lab}"]).round(2))"""
    if kind == "vault":
        specs = prm["specs"]
        sv = "p_" if s == "bean" else ""
        lines = [f'{sv}final["{spec_label(sp)}"] = EVAL({fp_code(sp, TV)}, {TV}, {TE})' for sp in specs
                 if sp["model"] not in ("naive", "snaive")]
        body = "\n".join(lines)
        return f"""# {"任务五" if s == "bean" else "任务四"} · 打开测试集（只用一次）：候选模型用“训练+验证”重新拟合，与两个基准一起评估
{sv}final = {{}}
{sv}final["Naive"] = EVAL(naive(), {TV}, {TE})
{sv}final["Seasonal Naive"] = EVAL(seasonal_naive(7), {TV}, {TE})
{body}
{sv}test_table = pd.DataFrame({{k: score({TE}, v) for k, v in {sv}final.items()}}).T.round(2)
print({sv}test_table)
fig, ax = plt.subplots(figsize=(12, 3.5)); ax.plot({TE}.index, {TE}.values, color="#222", lw=1, label="实际")
for k, v in {sv}final.items(): ax.plot(v.index, v.values, lw=.9, label=k)
ax.legend(fontsize=8); ax.set_title("测试集：实际 vs 预测"); show("测试集对比_{s}")"""
    if kind == "resid":
        lab = spec_label(prm["spec"])
        sv = "p_" if s == "bean" else ""
        return f"""# {"任务五" if s == "bean" else "任务四"} · 最优模型残差诊断：残差里还有没有可提取的规律？
resid = {TE} - {sv}final["{lab}"]
fig, axes = plt.subplots(1, 2, figsize=(12, 3.2))
plot_acf(resid, lags=28, ax=axes[0]); axes[1].hist(resid, bins=20, color="#3f6b55"); axes[1].set_title("残差直方图")
show("残差诊断_{s}")
print(acorr_ljungbox(resid, lags=[7, 14], return_df=True))
print(resid.groupby(resid.index.dayofweek).mean().round(1))   # 某个星期几系统性偏高/偏低？"""
    if kind == "future":
        spec = prm["spec"]
        lab = spec_label(spec)
        return f"""# 备忘录 · 用 2023–2025 全部数据重新拟合主模型，预测 2026 年 1 月前 14 天
full = y[:"2025-12-31"]
err = test - final["{lab}"]                    # 测试期的真实误差，用来给预测加一个 80% 区间
lo, hi = np.quantile(err, [0.1, 0.9])
fp = {fp_code(spec, "full")}
fc = pd.Series(fp(full, 14), index=pd.date_range("2026-01-01", periods=14, freq="D"))
memo = pd.DataFrame({{"预测": fc.clip(lower=0).round(), "下限": (fc + lo).clip(lower=0).round(), "上限": (fc + hi).clip(lower=0).round()}})
print(memo)"""
    if kind == "valtable":
        return """# 任务三 · 验证集对比表
print(pd.DataFrame(val_scores).T.round(2).sort_values("RMSE"))"""
    return f"# {key}"
