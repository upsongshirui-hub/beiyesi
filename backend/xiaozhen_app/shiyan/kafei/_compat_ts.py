"""Pure NumPy/SciPy/Pandas compatibility fallbacks when statsmodels is unavailable."""
from __future__ import annotations

from dataclasses import dataclass
import math
from types import SimpleNamespace

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.stats import chi2


@dataclass
class _ForecastResult:
    values: np.ndarray


class _FittedETS:
    def __init__(self, params: dict, trend: str | None, seasonal: str | None, period: int,
                 level: float, b_val: float, season_state: np.ndarray | None):
        self.params = params
        self._trend = trend
        self._seasonal = seasonal
        self._period = period
        self._level = float(level)
        self._b = float(b_val)
        self._season_state = season_state.copy() if season_state is not None else None

    def forecast(self, steps: int = 1) -> _ForecastResult:
        h = max(1, int(steps))
        out = np.empty(h, dtype=float)
        m = self._period
        for k in range(1, h + 1):
            base = self._level + (k * self._b if self._trend else 0.0)
            if self._seasonal and self._season_state is not None:
                s_val = float(self._season_state[(k - 1) % m])
                out[k - 1] = base + s_val if self._seasonal == "add" else base * max(s_val, 1e-6)
            else:
                out[k - 1] = base
        return _ForecastResult(values=out)


def _run_ets_recursion(y: np.ndarray, alpha: float, beta: float | None, gamma: float | None,
                       trend: str | None, seasonal: str | None, m: int,
                       l0: float, b0: float, s0: np.ndarray | None):
    n = len(y)
    level = float(l0)
    b_val = float(b0) if trend else 0.0
    season = s0.copy() if s0 is not None else None
    sse = 0.0
    for t in range(n):
        idx = t % m if season is not None else 0
        s_prev = float(season[idx]) if season is not None else (0.0 if seasonal == "add" else 1.0)
        if seasonal == "add":
            yhat = level + (b_val if trend else 0.0) + s_prev
            err = y[t] - yhat
            new_l = alpha * (y[t] - s_prev) + (1.0 - alpha) * (level + (b_val if trend else 0.0))
            if trend:
                new_b = float(beta) * (new_l - level) + (1.0 - float(beta)) * b_val
            else:
                new_b = 0.0
            new_s = float(gamma) * (y[t] - new_l) + (1.0 - float(gamma)) * s_prev
            season[idx] = new_s
        elif seasonal == "mul":
            denom_s = s_prev if abs(s_prev) > 1e-6 else 1.0
            yhat = (level + (b_val if trend else 0.0)) * denom_s
            err = y[t] - yhat
            new_l = alpha * (y[t] / denom_s) + (1.0 - alpha) * (level + (b_val if trend else 0.0))
            if trend:
                new_b = float(beta) * (new_l - level) + (1.0 - float(beta)) * b_val
            else:
                new_b = 0.0
            denom_l = new_l if abs(new_l) > 1e-6 else 1.0
            new_s = float(gamma) * (y[t] / denom_l) + (1.0 - float(gamma)) * s_prev
            season[idx] = new_s
        else:
            yhat = level + (b_val if trend else 0.0)
            err = y[t] - yhat
            new_l = alpha * y[t] + (1.0 - alpha) * (level + (b_val if trend else 0.0))
            if trend:
                new_b = float(beta) * (new_l - level) + (1.0 - float(beta)) * b_val
            else:
                new_b = 0.0
        sse += err * err
        level = new_l
        b_val = new_b
    # Roll season buffer so index 0 is the next forecast season
    if season is not None:
        shift = n % m
        tail_season = np.roll(season, -shift)
    else:
        tail_season = None
    return sse, level, b_val, tail_season


def _heuristic_init(y: np.ndarray, trend: str | None, seasonal: str | None, m: int):
    if seasonal and len(y) >= 2 * m:
        season_means = np.array([y[i:2 * m:m].mean() for i in range(m)], dtype=float)
        base_mean = float(y[:m].mean())
        if seasonal == "add":
            s0 = season_means - float(season_means.mean())
            l0 = base_mean
            b0 = float((y[m:2 * m].mean() - y[:m].mean()) / m) if trend else 0.0
        else:
            denom = float(season_means.mean()) or 1.0
            s0 = np.clip(season_means / denom, 0.05, 20.0)
            l0 = base_mean
            b0 = float((y[m:2 * m].mean() - y[:m].mean()) / m) if trend else 0.0
        return l0, b0, s0
    l0 = float(y[0])
    b0 = float((y[min(len(y) - 1, 6)] - y[0]) / max(1, min(len(y) - 1, 6))) if (trend and len(y) > 1) else 0.0
    s0 = (np.zeros(m) if seasonal == "add" else np.ones(m)) if seasonal else None
    return l0, b0, s0


class SimpleExpSmoothing:
    def __init__(self, endog, initialization_method="known", initial_level=None):
        self._y = np.asarray(endog, dtype=float)
        self._l0 = float(initial_level) if initial_level is not None else float(self._y[0])

    def fit(self, smoothing_level=0.3, optimized=False):
        alpha = float(np.clip(smoothing_level if smoothing_level is not None else 0.3, 1e-4, 0.9999))
        _, level, _, _ = _run_ets_recursion(self._y, alpha, None, None, None, None, 1, self._l0, 0.0, None)
        params = {"smoothing_level": alpha, "initial_level": self._l0}
        return _FittedETS(params, None, None, 1, level, 0.0, None)


class ExponentialSmoothing:
    def __init__(self, endog, trend=None, seasonal=None, seasonal_periods=None,
                 initialization_method="estimated", initial_level=None,
                 initial_trend=None, initial_seasonal=None):
        self._y = np.asarray(endog, dtype=float)
        self._trend = trend
        self._seasonal = seasonal
        self._m = int(seasonal_periods or 1)
        l0_h, b0_h, s0_h = _heuristic_init(self._y, trend, seasonal, self._m)
        self._l0 = float(initial_level) if initial_level is not None else l0_h
        self._b0 = float(initial_trend) if initial_trend is not None else b0_h
        self._s0 = np.asarray(initial_seasonal, dtype=float).copy() if initial_seasonal is not None else s0_h

    def fit(self, smoothing_level=None, smoothing_trend=None, smoothing_seasonal=None, optimized=True):
        y = self._y
        l0, b0, s0 = self._l0, self._b0, self._s0
        m = self._m
        trend, seasonal = self._trend, self._seasonal

        if not optimized and smoothing_level is not None:
            alpha = float(np.clip(smoothing_level, 1e-4, 0.9999))
            beta = float(np.clip(smoothing_trend if smoothing_trend is not None else 0.05, 1e-4, 0.9999)) if trend else None
            gamma = float(np.clip(smoothing_seasonal if smoothing_seasonal is not None else 0.1, 1e-4, 0.9999)) if seasonal else None
        else:
            x0 = [0.2]
            bounds = [(0.005, 0.99)]
            if trend:
                x0.append(0.05)
                bounds.append((0.001, 0.6))
            if seasonal:
                x0.append(0.15)
                bounds.append((0.001, 0.8))

            def obj(vec):
                a = vec[0]
                idx = 1
                bt = vec[idx] if trend else None
                if trend:
                    idx += 1
                gm = vec[idx] if seasonal else None
                sse, _, _, _ = _run_ets_recursion(y, a, bt, gm, trend, seasonal, m, l0, b0, s0)
                return sse

            opt = minimize(obj, x0, method="L-BFGS-B", bounds=bounds, options={"maxiter": 80})
            vec = opt.x if opt.x is not None else x0
            alpha = float(vec[0])
            idx = 1
            beta = float(vec[idx]) if trend else None
            if trend:
                idx += 1
            gamma = float(vec[idx]) if seasonal else None

        _, level, b_val, tail_s = _run_ets_recursion(y, alpha, beta, gamma, trend, seasonal, m, l0, b0, s0)
        params = {
            "smoothing_level": alpha,
            "smoothing_trend": beta if trend else np.nan,
            "smoothing_seasonal": gamma if seasonal else np.nan,
            "initial_level": l0,
            "initial_trend": b0 if trend else np.nan,
            "initial_seasons": s0.copy() if s0 is not None else np.array([]),
        }
        return _FittedETS(params, trend, seasonal, m, level, b_val, tail_s)


def acf(x, nlags=40, fft=True):
    arr = np.asarray(x, dtype=float)
    n = len(arr)
    nlags = min(int(nlags), max(0, n - 1))
    arr = arr - np.mean(arr)
    denom = float(np.dot(arr, arr))
    if denom == 0.0:
        out = np.zeros(nlags + 1, dtype=float)
        out[0] = 1.0
        return out
    out = np.empty(nlags + 1, dtype=float)
    out[0] = 1.0
    for k in range(1, nlags + 1):
        out[k] = float(np.dot(arr[:-k], arr[k:]) / denom)
    return out


def pacf(x, nlags=40, method="ywm"):
    arr = np.asarray(x, dtype=float)
    nlags = min(int(nlags), max(0, len(arr) - 1))
    r = acf(arr, nlags=nlags, fft=True)
    out = np.empty(nlags + 1, dtype=float)
    out[0] = 1.0
    if nlags == 0:
        return out
    phi = np.zeros((nlags + 1, nlags + 1), dtype=float)
    sig = np.ones(nlags + 1, dtype=float)
    phi[1, 1] = r[1]
    sig[1] = max(1e-12, 1.0 - r[1] * r[1])
    out[1] = r[1]
    for k in range(2, nlags + 1):
        num = r[k] - sum(phi[k - 1, j] * r[k - j] for j in range(1, k))
        den = sig[k - 1] if abs(sig[k - 1]) > 1e-12 else 1e-12
        phi[k, k] = float(np.clip(num / den, -0.999, 0.999))
        for j in range(1, k):
            phi[k, j] = phi[k - 1, j] - phi[k, k] * phi[k - 1, k - j]
        sig[k] = max(1e-12, sig[k - 1] * (1.0 - phi[k, k] ** 2))
        out[k] = phi[k, k]
    return out


def acorr_ljungbox(x, lags=None, return_df=True):
    arr = np.asarray(x, dtype=float)
    n = len(arr)
    if lags is None:
        lags = [min(10, max(1, n // 5))]
    elif isinstance(lags, int):
        lags = [lags]
    max_lag = max(lags)
    r = acf(arr, nlags=max_lag, fft=True)
    rows = {}
    for h in lags:
        ks = np.arange(1, h + 1)
        q_stat = float(n * (n + 2) * np.sum((r[1:h + 1] ** 2) / np.maximum(1, n - ks)))
        pval = float(chi2.sf(q_stat, df=max(1, h)))
        rows[h] = {"lb_stat": q_stat, "lb_pvalue": pval}
    return pd.DataFrame.from_dict(rows, orient="index")


def adfuller(x, maxlag=None, regression="c", autolag="AIC"):
    arr = np.asarray(x, dtype=float)
    arr = arr[np.isfinite(arr)]
    n = len(arr)
    if maxlag is None:
        maxlag = min(int(math.floor(12.0 * (n / 100.0) ** 0.25)), max(1, (n - 4) // 3))
    dy = np.diff(arr)
    best_aic = float("inf")
    best_stat = -2.0
    best_lag = 0
    for p in range(0, max(0, maxlag) + 1):
        start = p
        if len(dy) - start <= p + 4:
            continue
        dep = dy[start:]
        y_lag1 = arr[start:len(arr) - 1]
        cols = [np.ones(len(dep)), y_lag1]
        for k in range(1, p + 1):
            cols.append(dy[start - k:len(dy) - k])
        X = np.column_stack(cols)
        coef, *_ = np.linalg.lstsq(X, dep, rcond=None)
        resid = dep - X @ coef
        m_obs = len(dep)
        sigma2 = float(np.dot(resid, resid) / max(1, m_obs - X.shape[1]))
        cov = sigma2 * np.linalg.pinv(X.T @ X)
        se = math.sqrt(max(1e-18, float(cov[1, 1])))
        t_stat = float(coef[1] / se)
        aic = m_obs * math.log(max(1e-18, float(np.mean(resid ** 2)))) + 2 * X.shape[1]
        if aic < best_aic:
            best_aic = aic
            best_stat = t_stat
            best_lag = p
    crit = {"1%": -3.437, "5%": -2.864, "10%": -2.568}
    # Piecewise normal/MacKinnon-style monotone approximation anchored at standard ADF criticals
    if best_stat <= -3.9:
        pval = 0.001
    elif best_stat <= -3.437:
        pval = 0.01 * math.exp(1.5 * (best_stat + 3.437))
    elif best_stat <= -2.864:
        pval = 0.01 + 0.04 * (best_stat - (-3.437)) / (3.437 - 2.864)
    elif best_stat <= -2.568:
        pval = 0.05 + 0.05 * (best_stat - (-2.864)) / (2.864 - 2.568)
    elif best_stat <= -1.94:
        pval = 0.10 + 0.21 * (best_stat - (-2.568)) / (2.568 - 1.94)
    else:
        pval = float(min(0.999, 0.31 + 0.68 * (1.0 / (1.0 + math.exp(-0.8 * (best_stat + 1.4))))))
    nobs = max(1, n - best_lag - 1)
    return best_stat, float(pval), best_lag, nobs, crit, best_aic


def seasonal_decompose(x, model="additive", period=7):
    series = x if isinstance(x, pd.Series) else pd.Series(x)
    p = max(2, int(period))
    if p % 2 == 0:
        half = p // 2
        w = series.rolling(p, center=True, min_periods=p).mean()
        trend = (w + w.shift(-1)) / 2.0
    else:
        trend = series.rolling(p, center=True, min_periods=p).mean()
    if model == "multiplicative":
        detrended = series / trend
        means = detrended.groupby(np.arange(len(series)) % p).mean()
        means = means / float(means.mean() or 1.0)
        seasonal = pd.Series([float(means.iloc[i % p]) for i in range(len(series))], index=series.index)
        resid = detrended / seasonal
    else:
        detrended = series - trend
        means = detrended.groupby(np.arange(len(series)) % p).mean()
        means = means - float(means.mean())
        seasonal = pd.Series([float(means.iloc[i % p]) for i in range(len(series))], index=series.index)
        resid = detrended - seasonal
    return SimpleNamespace(observed=series, trend=trend, seasonal=seasonal, resid=resid)
