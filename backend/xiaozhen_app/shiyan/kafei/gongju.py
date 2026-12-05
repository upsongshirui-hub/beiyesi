# ===== 工具函数：工作台和你导出的笔记本用的是同一份代码 =====
# 约定：y 为按日频（asfreq("D")）索引的销量序列；train / valid / test 按时间顺序切分，禁止随机切分。
# 预测函数统一写成 fit_predict(history, h) -> 长度为 h 的数组：只看 history（起点之前的数据），预测接下来 h 天。
import warnings

import numpy as np
import pandas as pd
try:
    from statsmodels.tsa.holtwinters import ExponentialSmoothing, SimpleExpSmoothing
except ImportError:  # Python 3.14 local runtime fallback
    from ._compat_ts import ExponentialSmoothing, SimpleExpSmoothing

warnings.filterwarnings("ignore")
H = 14  # 预测步长：未来 14 天


def split(y, train_end="2024-12-31", valid_end="2025-06-30"):
    """按时间顺序切分：训练集 / 验证集 / 测试集。"""
    t0, t1 = pd.Timestamp(train_end), pd.Timestamp(valid_end)
    return y[:t0], y[t0 + pd.Timedelta(days=1):t1], y[t1 + pd.Timedelta(days=1):]


def mape(actual, pred):
    """安全的 MAPE：实际值为 0 的日子无法计算百分比误差，剔除并单独报告剔除了几天。"""
    a, p = np.asarray(actual, float), np.asarray(pred, float)
    ok = a > 0
    return float(np.mean(np.abs((a[ok] - p[ok]) / a[ok])) * 100) if ok.any() else float("nan"), int((~ok).sum())


def score(actual, pred):
    a, p = np.asarray(actual, float), np.asarray(pred, float)
    m, dropped = mape(a, p)
    return {"MAE": float(np.mean(np.abs(a - p))), "RMSE": float(np.sqrt(np.mean((a - p) ** 2))),
            "MAPE": m, "MAPE剔除天数": dropped}


# ---------- 两种评估协议（全程只能选一种并保持一致） ----------
def rolling(fit_predict, history, target, h=H):
    """滚动起点：每 h 天设一个起点，用起点之前的全部真实数据预测接下来 h 天。"""
    out = []
    for s in range(0, len(target), h):
        hist = pd.concat([history, target.iloc[:s]])
        out.append(np.asarray(fit_predict(hist, min(h, len(target) - s)), float))
    return pd.Series(np.concatenate(out), index=target.index)


def direct(fit_predict, history, target, h=None):
    """直接外推：站在 history 的最后一天，一口气预测整个 target 区间。"""
    return pd.Series(np.asarray(fit_predict(history, len(target)), float), index=target.index)


# ---------- 基准方法 ----------
def naive():
    """Naive：预测值 = 起点前一天的实际值。"""
    return lambda hist, h: np.repeat(hist.iloc[-1], h)


def seasonal_naive(m=7):
    """Seasonal Naive：预测值 = 上周同一个星期几的实际值。"""
    def fp(hist, h):
        last = hist.iloc[-m:].values
        return np.array([last[i % m] for i in range(h)])
    return fp


# ---------- 平滑方法 ----------
def moving_average(k):
    """朴素移动平均：预测值 = 起点前 k 天的平均。"""
    return lambda hist, h: np.repeat(hist.iloc[-k:].mean(), h)


def ses(alpha, train):
    """简单指数平滑，平滑系数 alpha 固定；初始水平取训练集第一天。"""
    l0 = float(train.iloc[0])

    def fp(hist, h):
        r = SimpleExpSmoothing(hist, initialization_method="known", initial_level=l0).fit(
            smoothing_level=alpha, optimized=False)
        return r.forecast(h).values
    return fp


def exp_smoothing(train, trend="add", seasonal=None, m=7, params=None):
    """Holt（seasonal=None）/ Holt-Winters（seasonal="add" 或 "mul"）。

    参数只在 train 上估计一次（params=None 时自动优化；也可以手动给 alpha/beta/gamma）。
    之后每个预测起点只用新数据更新水平、趋势、季节状态，不再重估参数。
    返回 (fit_predict, 参数字典)。
    """
    kw = dict(trend=trend, seasonal=seasonal, seasonal_periods=m if seasonal else None)
    if params:
        res = ExponentialSmoothing(train, initialization_method="heuristic", **kw).fit(
            smoothing_level=params.get("alpha"), smoothing_trend=params.get("beta") if trend else None,
            smoothing_seasonal=params.get("gamma") if seasonal else None, optimized=False)
    else:
        res = ExponentialSmoothing(train, initialization_method="estimated", **kw).fit()
    p = res.params
    init = dict(initial_level=p["initial_level"])
    if trend:
        init["initial_trend"] = p["initial_trend"]
    if seasonal:
        init["initial_seasonal"] = np.asarray(p["initial_seasons"])
    fixed = dict(smoothing_level=p["smoothing_level"], optimized=False)
    if trend:
        fixed["smoothing_trend"] = p["smoothing_trend"]
    if seasonal:
        fixed["smoothing_seasonal"] = p["smoothing_seasonal"]

    def fp(hist, h):
        r = ExponentialSmoothing(hist, initialization_method="known", **init, **kw).fit(**fixed)
        return r.forecast(h).values
    info = {"alpha": float(p["smoothing_level"]),
            "beta": float(p["smoothing_trend"]) if trend else None,
            "gamma": float(p["smoothing_seasonal"]) if seasonal else None}
    return fp, info
