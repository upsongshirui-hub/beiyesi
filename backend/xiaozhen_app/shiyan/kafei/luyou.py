"""栖木咖啡 · 日销量预测：API 路由、会话存档、笔记本导出。

挂进小镇：   app.include_router(kafei.luyou.router)
单独运行：   python -m backend.shiyan.kafei      → http://127.0.0.1:8731/shiyan/kafei
"""
from __future__ import annotations

import io
import json
import os
import re
import threading
import time
import zipfile
from functools import lru_cache
from pathlib import Path
from typing import Literal

import pandas as pd
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from . import shuju, suanfa as S, tishi as T

ROOT = Path(__file__).resolve().parents[4] / "xiaozhen"
SAVE = Path(os.environ.get("KAFEI_SAVE") or ROOT / "data" / "shiyan" / "kafei")
PAGE = ROOT / "frontend" / "shiyan" / "kafei.html"
GONGJU = Path(__file__).with_name("gongju.py")


def configure_storage(save_dir: Path):
    global SAVE
    SAVE = save_dir / "shiyan" / "kafei"

router = APIRouter()
_session_locks = [threading.RLock() for _ in range(128)]
Store = Literal["A", "B", "C"]


def _session_lock(xh):
    return _session_locks[hash(_safe(xh)) % len(_session_locks)]


# ---------------------------------------------------------------- 会话
def _safe(xh: str) -> str:
    xh = (xh or "").strip()
    if not re.fullmatch(r"[0-9A-Za-z_\-]{1,32}", xh):
        raise HTTPException(400, "学号只能包含字母、数字、下划线或连字符（1–32 位）")
    return xh


def store_id(xh: str, store: Store | None) -> Store:
    if store is not None and store not in shuju.STORES:
        raise HTTPException(422, "请选择有效的咖啡门店。")
    return store if store is not None else shuju.store_of(xh)


def state_path(root: Path, xh: str, store: Store | None = None) -> Path:
    """默认店沿用原文件；其他店不拼接学号，避免与既有账号重名。"""
    xh = _safe(xh)
    branch = store_id(xh, store)
    folder = root if branch == shuju.store_of(xh) else root / "stores" / branch
    return folder / f"{xh}.json"


def selected_store(xh: str) -> Store:
    # 仅供入口和只读交接使用。已打开的任务固定带店号，不能随另一页的偏好变动。
    path = SAVE / "selected" / f"{_safe(xh)}.txt"
    value = path.read_text(encoding="utf-8").strip() if path.is_file() else None
    return store_id(xh, value if value in shuju.STORES else None)


def select_store(xh: str, store: Store):
    path = SAVE / "selected" / f"{_safe(xh)}.txt"
    with _session_lock(xh):
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp")
        temp.write_text(store_id(xh, store), encoding="utf-8")
        temp.replace(path)


@lru_cache(maxsize=64)
def _data(xh: str, store: Store) -> S.Data:
    return S.Data(xh, store)


def data_of(xh: str, store: Store | None = None) -> S.Data:
    return _data(xh, store_id(xh, store))


def load(xh: str, store: Store | None = None) -> dict:
    f = state_path(SAVE, xh, store)
    if not f.exists():
        raise HTTPException(404, "还没有开始实验，请先输入学号")
    return json.loads(f.read_text(encoding="utf-8"))


def save(st: dict):
    st["updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
    path = state_path(SAVE, st["xh"], st["store"])
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    temp.replace(path)


def log(st, what, **kw):
    st.setdefault("log", []).append(dict(t=time.strftime("%m-%d %H:%M:%S"), what=what, **kw))


def egg(st, eid, out):
    if eid in T.EGGS and eid not in st.setdefault("eggs", []):
        st["eggs"].append(eid)
        out.setdefault("eggs", []).append(dict(id=eid, name=T.EGGS[eid][0], desc=T.EGGS[eid][1]))


def lines(key, store=None):
    v = T.REACT.get(key)
    if isinstance(v, dict):
        v = v.get(store, [])
    return [dict(who=w, **T.ROLES[w], text=t) for w, t in (v or []) if t]


def view(st: dict) -> dict:
    D = data_of(st["xh"], st["store"])
    return dict(xh=st["xh"], name=st.get("name"), store=st["store"], store_info=shuju.STORES[st["store"]],
                seed=D.seed, protocol=st.get("protocol"), fits={s: list(v.values()) for s, v in st.get("fits", {}).items()},
                candidates=st.get("candidates", {}), main=st.get("main", {}), vault=st.get("vault", {}),
                answers=st.get("answers", {}), memo=st.get("memo", {}), sim=st.get("sim"), future=st.get("future"),
                eggs=[dict(id=e, name=T.EGGS[e][0], desc=T.EGGS[e][1]) for e in st.get("eggs", [])],
                checklist=T.checklist(st), hints=st.get("hints", {}), done=list(st.get("done", {}).keys()),
                all_eggs=[dict(id=k, name=v[0]) for k, v in T.EGGS.items()],
                codes={k: S.code_for(k, dict(p or {"s": "sales"}), st) for k, p in st.get("done", {}).items() if not k.startswith("tried:")})


# ---------------------------------------------------------------- 请求体
class StartReq(BaseModel):
    xuehao: str
    name: str = ""


class OpReq(BaseModel):
    xh: str
    op: str
    s: str = "sales"
    params: dict = {}


class AnsReq(BaseModel):
    xh: str
    key: str
    text: str


class CandReq(BaseModel):
    xh: str
    s: str = "sales"
    keys: list[str]
    main: str


class HintReq(BaseModel):
    xh: str
    task: str


class MemoReq(BaseModel):
    xh: str
    orders: list[int]
    staff: list[int]
    stock_text: str = ""
    staff_text: str = ""
    risk_text: str = ""
    submit: bool = False


class SimReq(BaseModel):
    xh: str


# ---------------------------------------------------------------- 接口
@router.get("/shiyan/kafei")
def page():
    return FileResponse(PAGE)


@router.post("/api/kafei/start")
def start(r: StartReq, store: Store | None = None):
    xh = _safe(r.xuehao)
    with _session_lock(xh):
        f = state_path(SAVE, xh, store)
        if f.exists():
            st = load(xh, store)
            if r.name.strip():
                st["name"] = r.name.strip()[:16]
            fresh = False
        else:
            D = data_of(xh, store)
            st = dict(xh=xh, name=r.name.strip()[:16], store=D.store, created=time.strftime("%Y-%m-%d %H:%M:%S"),
                      done={}, fits={}, answers={}, vault={}, candidates={}, main={}, eggs=[], hints={}, log=[])
            log(st, "开始实验")
            fresh = True
        save(st)
    out = view(st)
    out["fresh"] = fresh
    out["lines"] = [dict(who="linxiao", **T.ROLES["linxiao"], text=T.INTRO[st["store"]])]
    return out


@router.get("/api/kafei/state")
def state(xh: str, store: Store | None = None):
    return view(load(_safe(xh), store))


@router.get("/api/kafei/data")
def data(xh: str, s: str = "sales", store: Store | None = None):
    st = load(_safe(xh), store)
    if s not in S.SERIES:
        raise HTTPException(400, "未知序列")
    opened = s in st.get("vault", {})
    rows = data_of(xh, store).rows(s, opened)
    if s == "sales" and not opened:
        for field in ("promo", "holiday", "weather"):
            rows[field] = [value if day <= shuju.VALID_END else None
                           for day, value in zip(rows["dates"], rows[field])]
    return rows


@router.get("/api/kafei/cards")
def cards():
    return dict(cards=[dict(title=a, text=b) for a, b in T.CARDS], questions=T.QUESTIONS, roles=T.ROLES)


@router.post("/api/kafei/answer")
def answer(r: AnsReq, store: Store | None = None):
    with _session_lock(r.xh):
        st = load(_safe(r.xh), store)
        if r.key not in T.QUESTIONS:
            raise HTTPException(400, "未知问题")
        st.setdefault("answers", {})[r.key] = r.text[:3000]
        save(st)
    return dict(ok=True, checklist=T.checklist(st))


@router.post("/api/kafei/hint")
def hint(r: HintReq, store: Store | None = None):
    with _session_lock(r.xh):
        st = load(_safe(r.xh), store)
        hs = T.HINTS.get(r.task, [])
        n = st.setdefault("hints", {}).get(r.task, 0)
        if not hs:
            return dict(lines=[])
        w, t = hs[min(n, len(hs) - 1)]
        st["hints"][r.task] = n + 1
        log(st, "求助", task=r.task)
        save(st)
    return dict(lines=[dict(who=w, **T.ROLES[w], text=t)], used=n + 1, total=len(hs))


@router.post("/api/kafei/candidates")
def candidates(r: CandReq, store: Store | None = None):
    with _session_lock(r.xh):
        st = load(_safe(r.xh), store)
        if r.s in st.get("vault", {}):
            raise HTTPException(409, "保险箱已经打开，候选模型不能再改了")
        fits = st.get("fits", {}).get(r.s, {})
        keys = [k for k in r.keys if k in fits]
        if r.main not in keys:
            raise HTTPException(400, "主模型必须在候选模型里")
        st.setdefault("candidates", {})[r.s] = keys
        st.setdefault("main", {})[r.s] = r.main
        log(st, "确定候选模型", s=r.s, keys=keys, main=r.main)
        save(st)
    return view(st)


@router.post("/api/kafei/op")
def op(r: OpReq, store: Store | None = None):
    xh = _safe(r.xh)
    with _session_lock(xh):
        return _run_op(r, xh, store)


def _run_op(r, xh, store):
    st = load(xh, store)
    D = data_of(xh, store)
    s = r.s if r.s in S.SERIES else "sales"
    p = r.params or {}
    out: dict = {}
    key = None
    prm: dict = {"s": s}
    react = None
    try:
        if r.op in ("overview", "zoom"):
            key, react = r.op, r.op
            if r.op == "overview" and st["store"] == "A":
                egg(st, "summer", out)
        elif r.op == "describe":
            key, react = "describe", "describe"
            out["result"] = S.op_describe(D, s)
        elif r.op == "weather":
            key, react = "weather", "weather"
            out["result"] = S.op_describe(D, "sales")["weather"]
            egg(st, "weather", out)
        elif r.op == "decompose":
            model = "multiplicative" if p.get("model") == "multiplicative" else "additive"
            period = 365 if int(p.get("period", 7)) == 365 else 7
            key = f"decomp:{model}:{period}"
            prm.update(model=model, period=period)
            react = "decomp_add" if model == "additive" else "decomp_mul"
            out["result"] = S.op_decompose(D, model, period, s)
        elif r.op == "diagnose":
            d = 1 if int(p.get("diff", 0)) else 0
            key = f"diag:{s}:{d}"
            prm.update(diff=d, lags=max(int(p.get("lags", 35)), 35 if s == "sales" else 20))
            react = ("bean_diff" if d else "bean_start") if s == "bean" else ("diag1" if d else "diag0")
            out["result"] = S.op_diagnose(D, d, prm["lags"], s)
        elif r.op == "protocol":
            if st.get("vault"):
                raise S.OpError("保险箱已经打开过，评估协议不能再换了——全程必须一致。")
            name = "direct" if p.get("name") == "direct" else "rolling"
            if st.get("protocol") and st["protocol"] != name:
                st["fits"] = {}
                st["candidates"], st["main"] = {}, {}
                for k in [k for k in st["done"] if k.startswith(("fit:", "ma_grid", "ses_grid"))]:
                    st["done"].pop(k)
                out["notice"] = "协议换了，之前在验证集上的结果都作废，需要重新跑一遍。"
            st["protocol"] = name
            key = "protocol"
        else:
            proto = st.get("protocol")
            if r.op in ("ma_grid", "ses_grid", "fit") and not proto:
                raise S.OpError("先在建模台顶部选定评估协议（滚动起点 / 直接外推），之后所有比较都用它。")
            if r.op in ("ma_grid", "ses_grid", "fit") and s in st.get("vault", {}):
                raise S.OpError("这个序列的保险箱已经打开，不能再在验证集上调模型了。")
            if r.op == "ma_grid":
                key, react = f"ma_grid:{s}", "ma_grid"
                res = S.op_ma_grid(D, proto, s=s)
                out["result"] = res
                spec = dict(model="ma", params=dict(k=res["best"]))
                f = S.op_fit(D, spec, proto, s)
                st.setdefault("fits", {}).setdefault(s, {})[f["key"]] = dict(spec=spec, label=f["label"], key=f["key"], score=f["score"])
            elif r.op == "ses_grid":
                key = f"ses_grid:{s}"
                res = S.op_ses_grid(D, proto, s)
                out["result"] = res
                spec = dict(model="ses", params=dict(alpha=res["best"]))
                f = S.op_fit(D, spec, proto, s)
                out["fit"] = f
                st.setdefault("fits", {}).setdefault(s, {})[f["key"]] = dict(spec=spec, label=f["label"], key=f["key"], score=f["score"])
                react = "ses" if s == "sales" else None
                if s == "sales":
                    egg(st, "ses_flat", out)
            elif r.op == "fit":
                spec = p.get("spec") or {}
                if spec.get("model") not in S.MODEL_NAMES:
                    raise S.OpError("未知模型")
                pr = {k: v for k, v in (spec.get("params") or {}).items() if v is not None}
                spec = dict(model=spec["model"], params=pr or None)
                try:
                    f = S.op_fit(D, spec, proto, s)
                except S.OpError:
                    st["done"][f"tried:{s}:{spec['model']}"] = {"s": s}
                    raise
                out["result"] = f
                key = f"fit:{s}:{f['key']}"
                prm["spec"] = spec
                st.setdefault("fits", {}).setdefault(s, {})[f["key"]] = dict(spec=spec, label=f["label"], key=f["key"], score=f["score"])
                m = spec["model"]
                react = None if s == "bean" else {"ses": "ses", "holt": "holt", "hw_add": "hw", "hw_mul": "hw",
                                                  "naive": "naive", "snaive": "snaive"}.get(m)
                if m == "ses" and s == "sales":
                    egg(st, "ses_flat", out)
                b = f["breakdown"]
                if s == "sales" and b["weekend"]["MAPE"] and b["weekday"]["MAPE"] and b["weekend"]["MAPE"] > 2.5 * b["weekday"]["MAPE"]:
                    egg(st, "mape_boom", out)
            elif r.op == "vault":
                if s in st.get("vault", {}):
                    out["result"] = st["vault"][s]
                    out["notice"] = "保险箱已经打开过了，这里显示的是当时的结果。"
                    return {**out, "state": view(st)}
                main = st.get("main", {}).get(s)
                if not main:
                    raise S.OpError("开箱之前先确定候选模型和主模型（在验证集对比表里勾选）。")
                fits = st["fits"][s]
                specs = [fits[k]["spec"] for k in st["candidates"][s]]
                res = S.op_vault(D, specs, main, proto, s)
                res["opened_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
                st.setdefault("vault", {})[s] = res
                key = f"vault:{s}"
                prm["specs"] = specs
                out["result"] = res
                egg(st, "vault", out)
                if s == "bean":
                    react = "bean_vault"
                    nv = next(x for x in res["rows"] if x["spec"]["model"] == "naive")["score"]["RMSE"]
                    if all(x["score"]["RMSE"] >= nv - 1e-9 for x in res["rows"] if not x["baseline"]):
                        egg(st, "random_walk", out)
                else:
                    v = res["verdict"]
                    react = "vault_win" if v and v["beat"] else "vault_lose"
                    if v and not v["beat"]:
                        egg(st, "lose_base", out)
                log(st, "打开保险箱", s=s)
            elif r.op == "resid":
                if s not in st.get("vault", {}):
                    raise S.OpError("残差诊断要在测试集上做，先打开保险箱。")
                main = st["main"][s]
                spec = st["fits"][s][main]["spec"]
                out["result"] = S.op_resid(D, spec, proto, s)
                key = f"resid:{s}"
                prm["spec"] = spec
            elif r.op == "future":
                if "sales" not in st.get("vault", {}):
                    raise S.OpError("先完成任务四（打开保险箱），再用主模型预测未来 14 天。")
                spec = st["fits"]["sales"][st["main"]["sales"]]["spec"]
                res = S.op_future(D, spec, proto)
                S.add_booking(res, D.store, st.get("future"))
                st["future"] = res
                key, react = "future", "future"
                prm["spec"] = spec
                out["result"] = res
            else:
                raise S.OpError("未知操作")
    except S.OpError as e:
        if e.egg:
            egg(st, e.egg, out)
            if e.egg == "mul_zero":
                out["limitation"] = "zero_sales"
                st["done"]["tried:decomp:mul" if r.op == "decompose" else f"tried:{s}:hw_mul"] = {"s": s}
        log(st, "操作被拒", op=r.op, msg=str(e))
        save(st)
        return {**out, "error": str(e), "lines": lines(e.egg) if e.egg else [], "state": view(st)}
    if key:
        st.setdefault("done", {})[key] = prm
        out["code"] = S.code_for(key, prm, st)
        out["code_key"] = key
    out["lines"] = lines(react, st["store"]) if react else []
    log(st, r.op, s=s, key=key)
    save(st)
    out["state"] = view(st)
    return out


@router.post("/api/kafei/memo")
def memo(r: MemoReq, store: Store | None = None):
    with _session_lock(r.xh):
        st = load(_safe(r.xh), store)
        if not st.get("future"):
            raise HTTPException(400, "先生成未来 14 天的预测")
        if st.get("memo", {}).get("submitted") and st.get("sim"):
            raise HTTPException(409, "备忘录已经交给林晓，并且已经营业了，不能再改")
        if len(r.orders) != 14 or len(r.staff) != 14 or any(v < 0 for v in r.orders) or any(v < 1 or v > 6 for v in r.staff):
            raise HTTPException(400, "请填写完整的 14 天计划，每天订货至少 0 杯，排班 1 至 6 人。")
        text = " ".join([r.stock_text, r.staff_text, r.risk_text])
        asks = []
        for term, q in T.JARGON.items():
            if term.lower() in text.lower() and not any(a["term"].lower() == term.lower() for a in asks):
                asks.append(dict(term=term, text=q))
        st["memo"] = dict(orders=[max(0, int(v)) for v in r.orders[:14]], staff=[max(1, int(v)) for v in r.staff[:14]],
                          stock_text=r.stock_text[:2000], staff_text=r.staff_text[:2000], risk_text=r.risk_text[:2000],
                          jargon=[a["term"] for a in asks], submitted=bool(r.submit))
        log(st, "备忘录", submitted=r.submit, jargon=len(asks))
        save(st)
    ls = [dict(who="linxiao", **T.ROLES["linxiao"], text=a["text"]) for a in asks[:3]]
    missing = [name for name, value in (("备货", r.stock_text), ("排班", r.staff_text), ("风险提醒", r.risk_text)) if not value.strip()]
    if missing:
        note = "、".join(missing)
        ls.append(dict(who="linxiao", **T.ROLES["linxiao"], text=f"表上的数量我收到了，{note}还没写。给早班留一句具体的交代，好让我知道碰到什么情况要调整。"))
    elif r.submit and not asks:
        ls.append(dict(who="linxiao", **T.ROLES["linxiao"], text="我都看懂啦！明天就按这个订货排班。"))
    elif r.submit:
        ls.append(dict(who="linxiao", **T.ROLES["linxiao"], text="有几个词我看不懂……不过我先照着做吧。"))
    return dict(lines=ls, jargon=asks, state=view(st))


@router.post("/api/kafei/simulate")
def simulate(r: SimReq, store: Store | None = None):
    with _session_lock(r.xh):
        st = load(_safe(r.xh), store)
        m = st.get("memo", {})
        if not m.get("submitted"):
            raise HTTPException(400, "先把备忘录交给林晓")
        if st.get("sim"):
            res = st["sim"]
        else:
            res = S.simulate(data_of(st["xh"], st["store"]), m["orders"], m["staff"], st["future"].get("booking"))
            st["sim"] = res
            log(st, "模拟营业", profit=res["total"]["profit"])
            save(st)
    t, b = res["total"], res["baseline"]
    if t["profit"] == b["profit"]:
        txt = f"两周算下来，你的方案和照上周同日订货都赚了 {t['profit']:.0f} 元。" if t["profit"] >= 0 else f"两种订货办法都亏了 {-t['profit']:.0f} 元。"
    elif t["profit"] > b["profit"]:
        txt = f"这两周比我照上周订货多赚了 {t['profit'] - b['profit']:.0f} 元！"
    else:
        txt = f"这两周比我照上周订货少赚了 {b['profit'] - t['profit']:.0f} 元……我们一起看看是哪几天出的问题吧。"
    if t["queue_days"]:
        txt += f" 有 {t['queue_days']} 天人手不够，排了长队。"
    return dict(result=res, lines=[dict(who="linxiao", **T.ROLES["linxiao"], text=txt)], state=view(st))


# ---------------------------------------------------------------- 导出
ORDER = ["overview", "zoom", "describe", "weather", "decomp:additive:7", "decomp:multiplicative:7",
         "decomp:additive:365", "decomp:multiplicative:365", "diag:sales:0", "diag:sales:1", "protocol",
         "ma_grid:sales", "ses_grid:sales", "fit:sales:", "valtable", "vault:sales", "resid:sales",
         "diag:bean:0", "diag:bean:1", "ma_grid:bean", "ses_grid:bean", "fit:bean:", "vault:bean", "resid:bean", "future"]

HEAD_PY = '''import matplotlib
matplotlib.use("Agg")
'''


def _header(st, fmt):
    store = st["store"]
    D = data_of(st["xh"], st["store"])
    show = ('import os\nos.makedirs("图表", exist_ok=True)\n\ndef show(name):\n    plt.tight_layout(); plt.savefig(f"图表/{name}.png", dpi=120); plt.close("all")\n'
            if fmt == "py" else 'def show(name):\n    plt.tight_layout(); plt.show()\n')
    setup = f'''# 栖木咖啡 · 日销量预测 —— 实验笔记本（由工作台按你的操作自动生成）
# 学号：{st["xh"]}  门店：{shuju.STORES[store]["name"]}（{store}）  随机种子：{D.seed}
{HEAD_PY if fmt == "py" else ""}import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from statsmodels.tsa.seasonal import seasonal_decompose
from statsmodels.graphics.tsaplots import plot_acf, plot_pacf
from statsmodels.stats.diagnostic import acorr_ljungbox
from statsmodels.tsa.stattools import adfuller

SEED = {D.seed % 100000}
np.random.seed(SEED)
plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "PingFang SC", "Noto Sans CJK SC", "WenQuanYi Zen Hei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False
{show}'''
    tools = GONGJU.read_text(encoding="utf-8")
    load_ = f'''# 读入数据，按时间顺序切分（禁止随机切分）
df = pd.read_csv("store_{store}.csv", parse_dates=["date"]).set_index("date").asfreq("D")
y = df["sales"].astype(float)
train, valid, test = split(y)
tv = pd.concat([train, valid])
bean = pd.read_csv("laogu_bean_price.csv", parse_dates=["date"]).set_index("date").asfreq("D")
p = bean["price"].astype(float)
p_train, p_valid, p_test = split(p)
p_tv = pd.concat([p_train, p_valid])
print("训练集", train.index.min().date(), "~", train.index.max().date(), len(train), "天")
print("验证集", valid.index.min().date(), "~", valid.index.max().date(), len(valid), "天")
print("测试集", test.index.min().date(), "~", test.index.max().date(), len(test), "天（打开保险箱之前为空）")'''
    return setup, tools, load_


def _cells(st, fmt):
    done = st.get("done", {})
    setup, tools, load_ = _header(st, fmt)
    cells = [("md", f"# 栖木咖啡 · 日销量预测\n\n学号 {st['xh']}，门店：{shuju.STORES[st['store']]['name']}。"
                    "本笔记本由工作台按你的操作自动生成，可从第一格直接运行到最后一格。"),
             ("code", setup), ("md", "## 工具函数（与工作台共用同一份）"), ("code", tools), ("code", load_)]
    keys = [k for k in done if not k.startswith("tried:")]
    if any(k.startswith("fit:sales:") for k in keys):
        keys.append("valtable")
    used = set()
    section = None
    titles = {"t1": "## 任务一 数据认知与分解", "t2": "## 任务二 平稳性与自相关诊断", "t3": "## 任务三 移动平均与指数平滑建模",
              "t4": "## 任务四 预测评估与基准对比", "t5": "## 任务五 对照实验：老顾的豆价", "memo": "## 给林晓的备忘录"}
    sec_of = lambda k: ("t1" if k.split(":")[0] in ("overview", "zoom", "describe", "weather", "decomp") else
                        "t2" if k.startswith("diag:sales") else
                        "t5" if ":bean" in k else
                        "t3" if k.split(":")[0] in ("protocol", "ma_grid", "ses_grid", "fit", "valtable") and not k.startswith("fit:sales:naive") and not k.startswith("fit:sales:snaive") else
                        "t4" if k.split(":")[0] in ("vault", "resid", "fit") else "memo")
    ans_after = {"t1": ["t1_choice", "t1_statement"], "t2": ["t2_q"], "t3": ["t3_q"], "t4": ["t4_q"], "t5": ["t5_q"]}

    def flush(sec):
        for a in ans_after.get(sec, []):
            txt = (st.get("answers", {}).get(a) or "").strip()
            cells.append(("md", f"**{T.QUESTIONS[a]}**\n\n" + (txt or "（尚未作答）")))

    for pref in ORDER:
        for k in keys:
            if k in used or not (k == pref or (pref.endswith(":") and k.startswith(pref))):
                continue
            used.add(k)
            sec = sec_of(k)
            if sec != section:
                if section:
                    flush(section)
                cells.append(("md", titles[sec]))
                section = sec
            prm = dict(done.get(k) or {"s": "sales"})
            cells.append(("code", S.code_for(k, prm, st)))
    if section:
        flush(section)
    return cells


def to_py(cells):
    out = []
    for kind, src in cells:
        out.append("# %%" + (" [markdown]" if kind == "md" else ""))
        out.append("\n".join("# " + l for l in src.splitlines()) if kind == "md" else src)
        out.append("")
    return "\n".join(out)


def to_ipynb(cells):
    nb = dict(nbformat=4, nbformat_minor=5, metadata=dict(kernelspec=dict(name="python3", display_name="Python 3", language="python"),
                                                           language_info=dict(name="python")), cells=[])
    for i, (kind, src) in enumerate(cells):
        lines_ = src.splitlines(keepends=True)
        c = dict(cell_type="markdown" if kind == "md" else "code", id=f"c{i}", metadata={}, source=lines_)
        if kind == "code":
            c.update(execution_count=None, outputs=[])
        nb["cells"].append(c)
    return json.dumps(nb, ensure_ascii=False, indent=1)


def report_md(st):
    store = shuju.STORES[st["store"]]
    L = [f"# 实验六 栖木咖啡日销量预测 · 实验记录与报告草稿", "",
         f"- 学号：{st['xh']}　姓名：{st.get('name') or ''}　门店：{store['name']}（对应指导书的{store['like']}）",
         f"- 评估协议：{'滚动起点（每 14 天一个起点）' if st.get('protocol') == 'rolling' else '直接外推' if st.get('protocol') else '未选'}",
         f"- 求助次数：{sum(st.get('hints', {}).values())}　数据图鉴：{'、'.join(T.EGGS[e][0] for e in st.get('eggs', [])) or '无'}", "",
         "> 本草稿由工作台生成，包含你的作答与关键表格。正式报告请按指导书要求补充图表编号与论述（正文不超过 8 页）。", ""]
    for tid, title, pts in T.TASKS:
        L += [f"## {title}", ""]
        for a, q in T.QUESTIONS.items():
            if a.startswith(tid + "_"):
                L += [f"**{q}**", "", (st.get("answers", {}).get(a) or "（尚未作答）"), ""]
        if tid == "t3" and st.get("fits", {}).get("sales"):
            L += ["验证集对比表：", "", "| 方法 | MAE | RMSE | MAPE(%) |", "|---|---|---|---|"]
            for v in sorted(st["fits"]["sales"].values(), key=lambda v: v["score"]["RMSE"] or 1e9):
                sc = v["score"]
                L.append(f"| {v['label']} | {sc['MAE']} | {sc['RMSE']} | {sc['MAPE']} |")
            L.append("")
        for s, tt in (("sales", "t4"), ("bean", "t5")):
            if tid == tt and s in st.get("vault", {}):
                L += [f"测试集对比表（打开时间 {st['vault'][s]['opened_at']}）：", "", "| 方法 | MAE | RMSE | MAPE(%) |", "|---|---|---|---|"]
                for row in st["vault"][s]["rows"]:
                    sc = row["score"]
                    L.append(f"| {row['label']}{'（主模型）' if row['main'] else ''} | {sc['MAE']} | {sc['RMSE']} | {sc['MAPE']} |")
                L.append("")
        if tid == "memo" and st.get("memo"):
            m = st["memo"]
            booking = (st.get("future") or {}).get("booking")
            if booking:
                L.append(f"{booking['date']} 收到{booking['customer']}预约 {booking['cups']} 杯，须在表中常规预测外另计；按实售结算。")
            L += ["**给林晓的备忘录**", "", f"按本店模拟菜单，每杯折合鲜奶 {store['milk_ml']} 毫升、水果 {store['fruit_g']} 克。", "",
                  "| 日期 | 预测（杯） | 备货（杯） | 鲜奶（升） | 水果（公斤） | 排班（人） |", "|---|---|---|---|---|---|"]
            for i, row in enumerate((st.get("future") or {}).get("rows", [])):
                order = m['orders'][i]
                L.append(f"| {row['date']} {row['week']} | {row['pred']}（{row['lo']}–{row['hi']}） | {order} | "
                         f"{order * store['milk_ml'] / 1000:.2f} | {order * store['fruit_g'] / 1000:.3f} | {m['staff'][i]} |")
            L += ["", f"备货建议：{m['stock_text']}", "", f"排班建议：{m['staff_text']}", "", f"风险提示：{m['risk_text']}", ""]
        if tid == "sim" and st.get("sim"):
            t, b, pf = st["sim"]["total"], st["sim"]["baseline"], st["sim"]["perfect"]
            L += [f"模拟营业 14 天：利润 {t['profit']} 元（照上周同日订货 {b['profit']} 元，按实际需求备货排班 {pf['profit']} 元）；"
                  f"报废 {t['waste']} 杯，缺货与排队流失 {t['lost']} 杯，排队 {t['queue_days']} 天。", ""]
            econ = st["sim"]["econ"]
            L += ["| 日期 | 需求 | 实售 | 收入（元） | 进货（元） | 工资（元） | 报废（杯） | 缺料流失 | 排队流失 | 利润（元） |",
                  "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
            for day in st["sim"]["days"]:
                L.append(f"| {day['date']} | {day['demand']} | {day['sold']} | {day['sold'] * econ['price']:.0f} | "
                         f"{day['order'] * econ['cost']:.0f} | {day['staff'] * econ['staff_cost']:.0f} | "
                         f"{day['waste']} | {day['lost_stock']} | {day['lost_queue']} | {day['profit']:.0f} |")
            L.append("")
    return "\n".join(L)


def _csvs(st):
    D = data_of(st["xh"], st["store"])
    d = D.df.copy()
    if "sales" not in st.get("vault", {}):
        for field in ("sales", "is_promo", "is_holiday", "weather"):
            d[field] = d[field].convert_dtypes()
            d.loc[d["date"] > pd.Timestamp(shuju.VALID_END), field] = pd.NA
    b = D.bean_df.copy()
    if "bean" not in st.get("vault", {}):
        b.loc[b["date"] > pd.Timestamp(shuju.VALID_END), "price"] = None
    d["date"] = d["date"].dt.strftime("%Y-%m-%d")
    b["date"] = b["date"].dt.strftime("%Y-%m-%d")
    return d.to_csv(index=False), b.to_csv(index=False)


@router.get("/api/kafei/export")
def export(xh: str, fmt: str = "zip", store: Store | None = None):
    st = load(_safe(xh), store)
    name = f"{st['xh']}_{st.get('name') or ''}_实验六".replace("__", "_")
    if store is not None:
        name += "_" + shuju.STORES[st["store"]]["name"]
    if fmt == "py":
        return Response(to_py(_cells(st, "py")), media_type="text/x-python; charset=utf-8")
    sales_csv, bean_csv = _csvs(st)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"{name}/实验六_笔记本.ipynb", to_ipynb(_cells(st, "ipynb")))
        z.writestr(f"{name}/实验六_代码.py", to_py(_cells(st, "py")))
        z.writestr(f"{name}/store_{st['store']}.csv", sales_csv)
        z.writestr(f"{name}/laogu_bean_price.csv", bean_csv)
        z.writestr(f"{name}/实验记录与报告草稿.md", report_md(st))
        z.writestr(f"{name}/说明.txt", "运行环境：Python 3.9+，pandas、numpy、matplotlib、statsmodels。\n"
                   "在本文件夹里运行：python 实验六_代码.py（图表保存在 图表/ 目录），或用 Jupyter 打开 .ipynb。\n"
                   "测试集在工作台里打开保险箱之后才会出现在 CSV 中。\n")
    from urllib.parse import quote
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}.zip"})
