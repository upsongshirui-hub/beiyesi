"""栖木咖啡 · 剧情模式「林晓的两周」：用玩的方式走完一次日销量预测。

和工作台共用同一份数据与计算（suanfa.py），但交互不再是填空，而是一章一种玩法：
  序章  画出你心中的一周      —— 在 7 根柱子上拖出预测的周内形状，与真实形状比相关度
  一    账本侦探              —— 在三年走势图上圈出“异常段”，系统判断你圈中了哪些真实事件
  二    周五打烊后估周六，用历史小票验证杯差与比例
  三    决定翻几天前的流水，用自相关系数检查周内规律
  四    检查最近一天销量该占多大权重
  五    对比备货预测方法
  六    签下判断，开封测试期的账本
  七    核对十四天冷链配送单和排班
  八    给早班留交接便签
  终章  14 天营业回放 + 结局 + 评价

存档：data/shiyan/kafei_story/<学号>.json
"""
from __future__ import annotations

import json
import math
import os
import re
import threading
import time
from pathlib import Path

import numpy as np
import pandas as pd
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from . import shuju, suanfa as S
from .luyou import Store, data_of, selected_store, state_path

ROOT = Path(__file__).resolve().parents[4] / "xiaozhen"
SAVE = Path(os.environ.get("KAFEI_STORY_SAVE") or ROOT / "data" / "shiyan" / "kafei_story")
PAGE = ROOT / "frontend" / "shiyan" / "kafei_juqing.html"


def configure_storage(save_dir: Path):
    global SAVE
    SAVE = save_dir / "shiyan" / "kafei_story"
router = APIRouter()
_lock = threading.Lock()
WEEK = S.WEEK

ROLES = {
    "linxiao": dict(name="林晓", title="栖木咖啡店长", color="#3f6b55"),
    "luo": dict(name="罗老师", title="数字经济与大数据老师", color="#3d5a78"),
    "suqing": dict(name="苏晴", title="学苑统计学讲师", color="#7a4b6b"),
    "mia": dict(name="米娅", title="学苑学生", color="#b8924a"),
    "laogu": dict(name="老顾", title="咖啡豆供应商", color="#8a5a35"),
    "narr": dict(name="", title="", color="#6c7a71"),
}
CHAPTERS = ["prologue", "detective", "bet", "acf", "alpha", "audition", "vault", "orders", "memo", "finale"]
CH_TITLE = {
    "prologue": "序章 · 画出你心中的一周", "detective": "第一章 · 账本侦探", "bet": "第二章 · 周五打烊，周六备几杯",
    "acf": "第三章 · 该翻几天前的小票", "alpha": "第四章 · 昨天的流水该占几成", "audition": "第五章 · 哪种办法算得准",
    "vault": "第六章 · 拆封下半年的账本", "orders": "第七章 · 冷链配送单", "memo": "第八章 · 给林晓的话", "finale": "终章 · 两周之后",
}


def _r(x, n=2):
    return S.r(x, n)


def _safe(xh):
    xh = (xh or "").strip()
    if not re.fullmatch(r"[0-9A-Za-z_\-]{1,32}", xh):
        raise HTTPException(400, "学号只能包含字母、数字、下划线或连字符（1–32 位）")
    return xh


def load(xh, store: Store | None = None):
    f = state_path(SAVE, xh, store)
    if not f.exists():
        raise HTTPException(404, "还没有开始剧情")
    return json.loads(f.read_text(encoding="utf-8"))


def save(st):
    st["updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
    path = state_path(SAVE, st["xh"], st["store"])
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_suffix(".tmp")
    draft.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    draft.replace(path)


def L(who, text, mood=None):
    return dict(who=who, **ROLES[who], text=text, mood=mood)


# ============================================================ 每章的“题面”（发给前端的素材）
def _weekly_true(D):
    y, tr, va, te, tv = D.parts("sales")
    wk = tv.groupby(tv.index.dayofweek).mean()
    return [float(v) for v in wk.values]


EVENTS = {
    # 事件 id: (名称, 判定函数(日期索引) -> 布尔掩码, 适用门店)
    "summer": ("暑假：学生回家", lambda idx: shuju._mask(idx, shuju.BREAKS) & np.isin(idx.month, [7, 8]), "A"),
    "winter": ("寒假：校园空了", lambda idx: shuju._mask(idx, shuju.BREAKS) & np.isin(idx.month, [1, 2]), "A"),
    "holiday": ("国庆/五一长假", lambda idx: shuju._mask(idx, [(a,b) for a,b in shuju.HOLIDAYS if a[5:7] in ("05","10") or a[5:10] in ("04-29","09-29")]), "AB"),
    "peak": ("盛夏旅游旺季", lambda idx: np.isin(idx.month, [7, 8]), "B"),
    "growth": ("一年比一年火", None, "B"),
    "spring": ("春节：档口客流骤降", lambda idx: shuju._mask(idx, shuju.SPRING_FESTIVAL), "C"),
    "moratorium": ("休渔期：渔船停港", lambda idx: ((idx.month * 100 + idx.day) >= 501) & ((idx.month * 100 + idx.day) <= 916), "C"),
}


def _detective_events(store):
    return [k for k, v in EVENTS.items() if store in v[2] and v[1] is not None]


LEDGER_CLUES = {
    "A": [("米娅的还书单", "图书馆连着几周提早关门，吧台把第二台奶缸收了。", "2024-07-08", "2024-07-21"),
          ("一封寄回家的信", "宿舍楼熄了大半的灯，广场的外带杯也用得慢了。", "2025-01-13", "2025-01-24")],
    "B": [("露台的遮阳伞借条", "沿海栈道加开了晚班接驳车，领班连续两周多借了遮阳伞。", "2024-07-15", "2024-07-28"),
          ("码头接驳车时刻表", "十月头几天加开旅游专线，收银夹里挤满了外地客人的票根。", "2024-10-01", "2024-10-07")],
    "C": [("周伯的早班簿", "二月这一页，连着几天没有船员签到。旁边夹着一张返乡车票。", "2024-02-09", "2024-02-17"),
          ("冷柜的交接单", "六月船还系在岸上，修网的人来得比出海的人多。", "2024-06-10", "2024-06-21")],
}


def _weekend_case(train, valid):
    """Estimate Friday-to-Saturday rules in 2023–24 and compare on later receipts."""
    def pairs(series):
        receipts = pd.DataFrame({"fri": series.shift(1), "sat": series})
        return receipts.loc[receipts.index.dayofweek == 5].dropna()

    past, check = pairs(train), pairs(valid)
    change = float((past.sat - past.fri).mean())
    factor = float(past.sat.sum() / past.fri.sum())
    examples = [dict(year=int(year), n=len(rows), fri=_r(rows.fri.mean(), 1), sat=_r(rows.sat.mean(), 1))
                for year, rows in past.groupby(past.index.year)]
    predictions = {"add": (check.fri + change).clip(lower=0), "mul": check.fri * factor}
    mae = {key: _r((values - check.sat).abs().mean(), 2) for key, values in predictions.items()}
    return dict(examples=examples, change=_r(change, 2), factor=_r(factor, 5), n=len(check), mae=mae,
                date=check.index[0].strftime("%Y-%m-%d"), fri=int(check.fri.iloc[0]), sat=int(check.sat.iloc[0]),
                forecasts={key: _r(values.iloc[0], 1) for key, values in predictions.items()})


def _handover(store, sales):
    """Use only closed training/validation books for the manager's comparison."""
    dates = sales.index
    weekday = dates.dayofweek < 5
    holiday = shuju._mask(dates, shuju.HOLIDAYS)
    if store == "A":
        exams = shuju._mask(dates, shuju.EXAMS)
        term = weekday & ~holiday & ~shuju._mask(dates, shuju.BREAKS)
        title = "米娅送来的考试安排"
        letter = "1 月 5 日开始考试。上回自习室一开门就来了两拨人。早班如果要加人，我得在今晚通知同学。"
        groups = [("考试期工作日", term & exams), ("其余在校工作日", term & ~exams)]
    elif store == "B":
        title = "露台领班的元旦交接"
        letter = "假期游客常常一道下车。奶到了也得有人打泡，帮我算算哪天该多排一个人。"
        groups = [("节假日", holiday), ("普通工作日", weekday & ~holiday)]
    else:
        title = "周伯捎来的早班口信"
        letter = "工人要赶第一班船，过了开工点就没人等了。周末开半天也得付一个班的钱，别把周五的奶一直订到周日。"
        groups = [("普通工作日", weekday & ~holiday), ("普通周末", ~weekday & ~holiday)]
    return dict(title=title, letter=letter, period=f"{dates[0]:%Y-%m-%d} 至 {dates[-1]:%Y-%m-%d}",
                groups=[dict(label=label, days=int(mask.sum()), mean=_r(sales[mask].mean(), 1),
                             zero=int((sales[mask] == 0).sum())) for label, mask in groups])


def chapter_payload(st, ch):
    D = data_of(st["xh"], st["store"])
    store = st["store"]
    info = shuju.STORES[store]
    y, tr, va, te, tv = D.parts("sales")
    if ch == "prologue":
        slips = [dict(date=d.strftime("%Y-%m-%d"), week=WEEK[d.dayofweek], sales=int(v))
                 for d, v in tv.tail(7).items()]
        return dict(week=WEEK, mean=_r(tv.mean(), 0), slips=slips, handover=_handover(store, tv), lines=[
            L("narr", f"12 月 31 日，{info['place']}。林晓把抹布搭在咖啡机边，从收银台下抽出一本旧账。"),
            L("linxiao", INTRO_STORY[store], "worry"),
            L("linxiao", "我把上半年封账前最后七张小票留下了。挑一天看看，再估一下平常一周的形状。元旦的鲜奶和早班都等你签字。"),
        ])
    if ch == "detective":
        vis = tv
        register = D.df.set_index("date").loc[vis.index]
        return dict(dates=[d.strftime("%Y-%m-%d") for d in vis.index], values=[_r(v, 0) for v in vis.values],
                    evidence=dict(weather=register.weather.tolist(), promo=register.is_promo.tolist(),
                                  holiday=register.is_holiday.tolist()),
                    clues=[dict(name=n, text=t, start=a, end=b) for n,t,a,b in LEDGER_CLUES[store]],
                    need=2, lines=[
                        L("linxiao", "这是我这两年半的账本，每天一个点。有几段特别奇怪——要么突然掉下去，要么一下冲上来。"),
                        L("suqing", "先翻两份交班记录。点开日期，就能看到当时的流水，再按线索填原因。想查其他日子，也可以自己框选。"),
                    ], options=[dict(id=k, name=EVENTS[k][0]) for k in EVENTS if store in EVENTS[k][2]] +
                    [dict(id="random", name="只是随机波动")])
    if ch == "bet":
        return dict(case=_weekend_case(tr, va), lines=[
            L("linxiao", "刚才查的是特殊日子。我还欠早班一个交代：平常周五打烊时，该怎么从今天的销量估明天？"),
            L("suqing", "我拿前两年的周五、周六算了两种办法，再用今年上半年每个周六的小票核对。试算两种办法，把平均少算或多算得更少的那种写进交班簿。"),
        ])
    if ch == "acf":
        cards = _acf_cards(D)
        return dict(cards=cards, lags=[2,7,10], lines=[
            L("linxiao", "刚才只算了周六。可老顾要整整十四天的单子。我平时会翻上周同一天的账，这招到底有依据吗？"),
            L("luo", "先看本店销量图。我把隔两天、七天和十天的数字抄在旁边，越接近 1，两天的忙闲越同步。你觉得该先翻几天前的小票？")])
    if ch == "alpha":
        res = S.op_ses_grid(D, "rolling")
        sn = S.op_fit(D, dict(model="snaive"), "rolling")
        return dict(curve=res["curve"], dates=sn["dates"], actual=sn["actual"], snaive=_r(sn["score"]["RMSE"], 1),
                    first_sales=[int(v) for v in tr.iloc[:2]], lines=[
            L("mia", "如果昨天突然忙起来，我想在新估计里多算一点昨天的销量。拖动权重，看看它能不能追上实际销量。"),
            L("mia", "每个点都拿 2025 年上半年收银小票核过。同一个办法，误差杯数越低越好。选一个你愿意留下的权重。"),
        ])
    if ch == "audition":
        cast = [dict(id="naive", name="照最近一天", tag="朴素预测 · Naive", spec=dict(model="naive")),
                dict(id="snaive", name="照上周同日", tag="林晓的老办法 · Seasonal Naive", spec=dict(model="snaive")),
                dict(id="ma", name="取最近七天的平均", tag="移动平均 · MA(7)", spec=dict(model="ma", params=dict(k=7))),
                dict(id="ses", name="给近期流水更多权重", tag=f"指数平滑 · α={st.get('alpha', {}).get('chosen', .3)}",
                     spec=dict(model="ses", params=dict(alpha=st.get("alpha", {}).get("chosen", .3)))),
                dict(id="holt", name="顺着近期趋势估", tag="趋势平滑 · Holt", spec=dict(model="holt")),
                dict(id="hw_add", name="趋势加星期杯差", tag="Holt-Winters · 加性季节", spec=dict(model="hw_add")),
                dict(id="hw_mul", name="趋势乘星期比例", tag="Holt-Winters · 乘性季节", spec=dict(model="hw_mul"))]
        rule = st.get("answers", {}).get("bet", {}).get("rule")
        recap = "周六备货簿已经签过了。"
        if rule in ("add", "mul"):
            case = _weekend_case(tr, va)
            label = "固定杯数" if rule == "add" else "固定比例"
            recap = f"你给周六留的是{label}，上半年平均差 {case['mae'][rule]} 杯。"
        return dict(cast=cast, slots=3, history=[int(v) for v in tr.tail(7)], lines=[
            L("linxiao", recap + "现在要把工作日也算上。沿用这个思路、照上周同日，还是用刚试过的近期权重？帮我把整周核一遍。"),
            L("suqing", "用同一批上半年的收银小票，挑最多三种办法。看哪种漏估得少，周末又能不能跟上。留一个方案去核下半年那本封账。"),
        ])
    if ch == "vault":
        a = st.get("audition", {})
        return dict(main=a.get("main_name"), lines=[
            L("suqing", f"写进交班簿的是「{a.get('main_name')}」。保险箱里是 2025 年下半年的真实销量，只能打开一次。"),
            L("suqing", "开箱之前先回答：你有几成把握，选定办法的误差会低于照上周同日的老办法？先记下判断，再对账。"),
        ])
    if ch == "orders":
        fut = st.get("future") or _future(st)
        return dict(future=fut, cap=S.ECON["cap"][store], econ=S.ECON, draft=st.get("order_draft"), handover=_handover(store, tv),
                    model=st["audition"]["main_name"], vault_gain=st["vault"]["gain"], lines=[
            L("linxiao", "明天就是 2026 年 1 月 1 日了。这是你选的办法估出的十四天销量。旁边还有偏淡、偏旺两种客流量，我想都算过再签。"),
            L("laogu", "17:45 开单，18:00 冷链车封单。你可以直接签，也可以让我核一版原料和人手，每次走五分钟店内时间。第三次就按手上这版发车。"),
        ])
    if ch == "memo":
        return dict(cards=[{k:c[k] for k in ("id","text","tag")} for c in _memo_cards(st)], pick=3,
                    ticket=st.get("orders"), lines=[
            L("linxiao", "最后，能给我写几句话吗？我要贴在后厨墙上的那种——我看不懂公式哦。"),
            L("narr", "从下面的短语卡里挑 3 张，组成给林晓的备忘录。"),
        ])
    return {}


INTRO_STORY = {
    "A": "元旦之后就是考试周，学生们要在馆里复习。往年我只记得周末生意淡，一遇到考试周就拿不准该让谁来早班。",
    "B": "露台店今年火得离谱，元旦又是三天假。上次假期我备少了，好多游客等不及走掉了。这次我不想再猜了。",
    "C": "码头档口的生意，工作日早上忙到飞起，周末几乎没人。元旦一放假……我真不知道该备多少。",
}

MEMO_CARDS = [
    dict(id="weekday", text="工作日按预测的中间值备，周末少备一些。", good=True, jargon=False, tag="周内结构"),
    dict(id="band", text="遇上比预计更多的客人，先核对冷柜余量和吧台人手。", good=True, jargon=False, tag="不确定性"),
    dict(id="holiday", text="元旦那三天不按平常算，前一天下午看看天气再决定。", good=True, jargon=False, tag="异常日"),
    dict(id="watch", text="头三天每天晚上对一下实际卖了多少，差太多就叫我改。", good=True, jargon=False, tag="复盘"),
    dict(id="rmse", text="主模型验证集 RMSE 比 Seasonal Naive 低，残差 ACF 在 7 阶已不显著。", good=False, jargon=True, tag="行话"),
    dict(id="alpha", text="α 取最优值，Holt-Winters 季节周期设为 7。", good=False, jargon=True, tag="行话"),
    dict(id="same", text="每天都备一样多，最省心。", good=False, jargon=False, tag="偷懒"),
    dict(id="lastweek", text="照上周同一天订货就好，模型也差不多。", good=None, jargon=False, tag="基准"),
]


def _memo_cards(st):
    cards = [dict(c) for c in MEMO_CARDS]
    ticket = st.get("orders")
    if ticket:
        focus_day, reason = {"A": (4, "考试周第一天"), "B": (2, "元旦假期的周六"), "C": (3, "码头周日半天班")}[st["store"]]
        cards[0]["text"] = (f"1 月 {focus_day + 1} 日是{reason}。按签单备 {ticket['orders'][focus_day]} 杯，"
                            f"{ticket['staff'][focus_day]} 人到岗，开门先核对冷柜。")
    cards[1]["text"] = "遇到比预计更多的客人，先看冷柜余量和吧台人手，再告诉队尾还要等多久。"
    cards[2]["text"] = "元旦三天每天记一笔节日流水，和上周同日分开，留给下个假期备货用。"
    cards[3]["text"] = "头三天收档时记下卖了多少、倒了多少，把没等到咖啡的客人也单独记上。"
    if st.get("vault"):
        cards[-1]["good"] = not st["vault"]["beat"]
    return cards


def _acf_cards(D):
    y, tr, va, te, tv = D.parts("sales")
    sales = tv
    bean = D.series["bean"][:pd.Timestamp(shuju.VALID_END)]
    rng = np.random.default_rng(7)
    noise = pd.Series(rng.normal(0, 1, len(tv)), index=tv.index)
    try:
        from statsmodels.tsa.stattools import acf
    except ImportError:
        from ._compat_ts import acf
    def a(x, n=35):
        return [_r(v, 3) for v in acf(x, nlags=n, fft=True)]
    conf = _r(1.96 / math.sqrt(len(tv)), 3)
    return [dict(id="sales", name="本店每天卖出几杯", hint="周季节 + 趋势", acf=a(sales), conf=conf),
            dict(id="diff", name="比前一天多卖或少卖几杯", hint="一阶差分", acf=a(sales.diff().dropna()), conf=conf),
            dict(id="bean", name="老顾的豆价", hint="像随机游走", acf=a(bean), conf=conf),
            dict(id="noise", name="独立抽样的白噪声", hint="逐日独立", acf=a(noise), conf=conf)]


def _future(st):
    D = data_of(st["xh"], st["store"])
    spec = st.get("audition", {}).get("main_spec") or dict(model="snaive")
    try:
        f = S.op_future(D, spec, "rolling")
    except S.OpError:
        f = S.op_future(D, dict(model="snaive"), "rolling")
    if "orders" not in st:
        S.add_booking(f, D.store, st.get("future"))
    st["future"] = f
    return f


# ============================================================ 每章的判定
def judge(st, ch, ans):
    D = data_of(st["xh"], st["store"])
    store = st["store"]
    y, tr, va, te, tv = D.parts("sales")
    out = dict(lines=[], score=0)
    if ch == "prologue":
        guess = np.asarray([float(v) for v in ans.get("bars", [])][:7])
        truth = np.asarray(_weekly_true(D))
        if len(guess) != 7 or np.ptp(guess) < 1e-6:
            corr = 0.0
        else:
            corr = float(np.corrcoef(guess, truth)[0, 1])
        busiest, quiet = int(np.argmax(truth)), int(np.argmin(truth))
        sc = max(0, round(corr * 100))
        out.update(truth=[_r(v, 0) for v in truth], corr=_r(corr, 2), score=sc)
        if corr > .85:
            out["lines"] = [L("linxiao", f"哇，你跟我感觉一模一样！最忙是{WEEK[busiest]}，最闲是{WEEK[quiet]}。", "happy")]
        elif corr > .4:
            out["lines"] = [L("linxiao", f"有点像了！不过最忙其实是{WEEK[busiest]}，{WEEK[quiet]}最闲哦。", "smile")]
        else:
            out["lines"] = [L("linxiao", f"哈哈，跟实际差得有点远——{WEEK[busiest]}最忙，{WEEK[quiet]}最冷清。所以我们得看数据呀。", "worry")]
        out["lines"].append(L("suqing", "这就是“周季节”：每 7 天重复一次的起伏。记住它，后面每一章都会用到。"))
    elif ch == "detective":
        boxes = ans.get("boxes", [])          # [{start, end, label}]
        found, wrong = [], 0
        idx = tv.index
        evs = _detective_events(store)
        for b in boxes:
            try:
                s0, s1 = pd.Timestamp(b["start"]), pd.Timestamp(b["end"])
            except Exception:
                continue
            m = (idx >= s0) & (idx <= s1)
            if m.sum() < 2:
                continue
            hit = None
            best = 0
            for e in evs:
                em = EVENTS[e][1](idx)
                ov = (m & em).sum() / m.sum()
                if ov > best:
                    best, hit = ov, e
            ok = bool(best >= .5)
            label_ok = ok and b.get("label") == hit
            # 圈到的段落均值与全年均值比较
            seg = tv[m].mean()
            dev = (seg - tv.mean()) / tv.mean() * 100
            found.append(dict(start=b["start"], end=b["end"], hit=EVENTS[hit][0] if ok else None, label_ok=label_ok,
                              dev=_r(dev, 0), guess=b.get("label")))
            if not ok:
                wrong += 1
        uniq = {f["hit"] for f in found if f["hit"]}
        sc = min(100, len(uniq) * 40 + sum(1 for f in found if f["label_ok"]) * 10 - wrong * 10)
        out.update(found=found, score=max(0, sc), events=[EVENTS[e][0] for e in evs])
        if len(uniq) >= 2:
            out["lines"] = [L("linxiao", f"对对对！{'、'.join(uniq)}——这些日子我都记得，完全不是“随机”。", "happy")]
        elif uniq:
            out["lines"] = [L("linxiao", f"找到了一处：{next(iter(uniq))}。还有别的吗？我记得不止这一段。", "smile")]
        else:
            out["lines"] = [L("linxiao", "嗯……你圈的这几段我没什么印象。再看看那些特别低或者特别高的“坑”和“峰”？", "worry")]
        out["lines"].append(L("suqing", "这些异常是“事件”，不是周季节，也不是趋势。平滑模型学不到它们——要写进报告的“异常事件”里。"))
    elif ch == "bet":
        choice = ans.get("rule")
        if choice not in ("add", "mul"):
            raise HTTPException(400, "请选择按杯数调整或按比例调整")
        case = _weekend_case(tr, va)
        best = min(case["mae"].values())
        correct = case["mae"][choice] == best
        labels = {"add": "按固定杯差", "mul": "按固定比例"}
        out.update(chosen=choice, correct=correct, score=100 if correct else 0, mae=case["mae"])
        additive = S.op_decompose(D, "additive", 7)
        out["saturday_offset"] = additive["week_pattern"][5]["v"]
        out["saturday_factor"] = None
        if (tv > 0).all():
            multiplicative = S.op_decompose(D, "multiplicative", 7)
            out["saturday_factor"] = multiplicative["week_pattern"][5]["v"]
        out["lines"] = [L("linxiao", f"我记下了：你选{labels[choice]}。上半年 {case['n']} 个周六，"
                          f"这样算，平均每次差 {case['mae'][choice]} 杯。" +
                          ("这是两种办法里误差较小的结果。" if correct else f"另一种办法平均只差 {best} 杯，下次周五一起对照。")),
                        L("suqing", "这次只核了周五到周六。要签十四天的单子，还得看看隔几天的生意最相似。")]
    elif ch == "acf":
        lag = ans.get("lag")
        if type(lag) is not int or lag not in (2, 7, 10):
            raise HTTPException(400, "请从账本里选择要回看的天数")
        values = _acf_cards(D)[0]["acf"]
        best = max((2, 7, 10), key=lambda k: values[k])
        correct = values[lag] == values[best]
        out.update(score=100 if correct else 0, best=best, chosen=lag, correct=correct)
        out["lines"] = [L("luo", f"隔 {lag} 天的相似度是 {values[lag]}。三个读数里，隔 {best} 天最高（{values[best]}）。"
                          "这个结果可以帮我们选一个比较对象，具体差几杯还得另算。"),
                        L("linxiao", "那我把上周同日的小票留下。米娅还有个办法，想让最近一天的流水多算一点，我们也试试。")]
    elif ch == "alpha":
        chosen = round(float(ans.get("alpha", .3)), 2)
        res = S.op_ses_grid(D, "rolling")
        best = res["best"]
        curve = {c["alpha"]: c["RMSE"] for c in res["curve"]}
        if chosen not in curve:
            raise HTTPException(400, "请在 0.02 到 0.98 的网格上选择 α")
        mine = curve[chosen]
        bestv = curve[best]
        tries = int(ans.get("tries", 1))
        gap = (mine - bestv) / bestv * 100
        sc = max(0, 100 - gap * 8)
        st.setdefault("alpha", {}).update(chosen=chosen, best=best, mine=mine, bestv=bestv)
        sn = S.op_fit(D, dict(model="snaive"), "rolling")["score"]["RMSE"]
        out.update(best=best, mine=_r(mine), bestv=_r(bestv), gap=_r(gap, 1), score=round(sc), snaive=sn)
        out["lines"] = [L("mia", f"最近一天的流水占 {chosen:.0%}，误差 {mine:.1f} 杯；误差最小时权重为 {best:.0%}（{bestv:.1f} 杯）。" +
                          ("几乎一样！" if gap < 2 else "差一点点～" if gap < 8 else "还有更低的地方哦。"))]
        out["lines"].append(L("linxiao", f"按近期流水加权，接下来两周天天报同一个数。这条线能跟上周末的起伏吗？"
                                         f"照上周同一天订货的误差是 {sn:.1f} 杯呢。", "worry"))
        out["lines"].append(L("suqing", "改权重能调整整条线的高低，但这张单子没有星期几的位置。接下来把能区分星期的办法也拿来对账。"))
    elif ch == "audition":
        picks = [p for p in ans.get("picks", [])][:3]
        cast = {c["id"]: c for c in chapter_payload(st, "audition")["cast"]}
        shows = []
        for pid in picks:
            c = cast.get(pid)
            if not c:
                continue
            try:
                f = S.op_fit(D, c["spec"], "rolling")
                shows.append(dict(id=pid, name=c["name"], ok=True, rmse=f["score"]["RMSE"], mae=f["score"]["MAE"],
                                  pred=f["pred"], dates=f["dates"], actual=f["actual"], weekend=f["breakdown"]["weekend"]["MAE"],
                                  weekday=f["breakdown"]["weekday"]["MAE"]))
            except S.OpError as e:
                shows.append(dict(id=pid, name=c["name"], ok=False, msg=str(e).split("。")[0] + "。"))
        st["audition_shows"] = shows
        out.update(shows=shows, step="shows")
        lines = []
        for s_ in shows:
            if not s_["ok"]:
                lines.append(L("suqing", f"「{s_['name']}」无法用于这份账本。{s_['msg']}"))
        okk = [s_ for s_ in shows if s_["ok"]]
        if okk:
            b = min(okk, key=lambda x: x["rmse"])
            lines.append(L("linxiao", f"「{b['name']}」在选中的办法里误差最小。平均每天差 {b['mae']:.0f} 杯左右。"))
        lines.append(L("suqing", "点选一种办法签进交班簿。下半年是另一批小票，这次选定后再拆封。"))
        out["lines"] = lines
    elif ch == "audition_main":
        main = ans.get("main")
        shows = {s_["id"]: s_ for s_ in st.get("audition_shows", []) if s_["ok"]}
        if main not in shows:
            raise HTTPException(400, "请选择已完成历史核对的办法")
        cast = {c["id"]: c for c in chapter_payload(st, "audition")["cast"]}
        best = min(shows.values(), key=lambda x: x["rmse"])
        st["audition"] = dict(main=main, main_name=cast[main]["name"], main_spec=cast[main]["spec"],
                              picks=list(shows), best_valid=best["id"])
        sc = 100 if main == best["id"] else 60
        if "snaive" not in shows:
            sc -= 20
        out.update(score=max(0, sc))
        out["lines"] = [L("linxiao", f"那就把「{cast[main]['name']}」写进交班簿。")]
        if "snaive" not in shows:
            out["lines"].append(L("suqing", "提醒一句：你没有核对照上周同日的老办法。开封后记得和它放在一起看。"))
        ch = "audition"
    elif ch == "vault":
        conf = max(0.0, min(1.0, float(ans.get("confidence", .5))))
        a = st.get("audition", {})
        spec = a.get("main_spec")
        specs = [spec] if spec["model"] not in ("naive", "snaive") else []
        res = S.op_vault(D, specs, S.spec_key(spec), "rolling")
        rows = {r_["key"]: r_ for r_ in res["rows"]}
        main_row = rows[S.spec_key(spec)]
        sn_row = next(r_ for r_ in res["rows"] if r_["spec"]["model"] == "snaive")
        beat = main_row["score"]["RMSE"] < sn_row["score"]["RMSE"]
        gain = (sn_row["score"]["RMSE"] - main_row["score"]["RMSE"]) / sn_row["score"]["RMSE"] * 100
        brier = (conf - (1.0 if beat else 0.0)) ** 2
        sc = round((1 - brier) * 100)
        st["vault"] = dict(beat=beat, gain=_r(gain, 1), conf=conf, brier=_r(brier, 3), main_rmse=main_row["score"]["RMSE"],
                           sn_rmse=sn_row["score"]["RMSE"], rows=[dict(label=r_["label"], rmse=r_["score"]["RMSE"],
                                                                         mae=r_["score"]["MAE"], main=r_["main"],
                                                                         baseline=r_["baseline"]) for r_ in res["rows"]],
                           dates=res["dates"], actual=res["actual"], pred_main=res["preds"][S.spec_key(spec)],
                           pred_sn=res["preds"][S.spec_key(dict(model="snaive"))])
        out.update(st["vault"], score=sc)
        if beat:
            out["lines"] = [L("linxiao", f"赢了！比我“照上周同一天”的办法准了 {gain:.0f}%。", "happy")]
        elif main_row["score"]["RMSE"] == sn_row["score"]["RMSE"]:
            out["lines"] = [L("linxiao", f"账对上了，两套预测的误差都是 {sn_row['score']['RMSE']} 杯。按我们开箱前约好的标准，这次是平手。")]
        else:
            out["lines"] = [L("linxiao", f"……没赢过我的老办法呀，差了 {-gain:.0f}%。", "worry"),
                            L("suqing", "没赢过基准不丢人，这是一个诚实的结论。不过后面订货时，你要想想该信谁。")]
        out["lines"].append(L("luo", f"拆封前你估了 {conf * 100:.0f}% 的把握。按这次的实际结果和当时的把握，你得了 {sc} 分。"
                                     "把握填得越高，判断落空时扣分就越多。"))
        _future(st)
    elif ch == "orders" or ch == "order_quote":
        orders, staff = ans.get("orders"), ans.get("staff")
        for values, low in ((orders, 0), (staff, 1)):
            if not isinstance(values, list) or len(values) != 14 or any(type(v) is not int or not low <= v <= 10000 for v in values):
                raise HTTPException(400, "请核对 14 天的整杯订货量和每日排班人数")
        tick = st.get("order_draft", {}).get("tick", 0)
        if ch == "order_quote":
            if ans.get("tick") != tick:
                raise HTTPException(409, "核单时间已更新，请刷新交班页")
            tick += 1
            st["order_draft"] = dict(tick=tick, orders=orders, staff=staff)
            if tick < 3:
                return dict(tick=tick, sealed=False)
            ch = "orders"
            st["chapter"] = "memo"
        out.update(tick=tick, sealed=True)
        st["orders"] = dict(orders=orders, staff=staff)
        out["lines"] = [L("linxiao", "收到！订单已经发给老顾了，班表也贴好了。")]
        out["score"] = 0
    elif ch == "memo":
        picks = [p for p in ans.get("picks", [])][:3]
        if len(picks) != 3 or len(set(picks)) != 3 or any(p not in {c["id"] for c in MEMO_CARDS} for p in picks):
            raise HTTPException(400, "请选三张不同的交班卡")
        cards = {c["id"]: c for c in _memo_cards(st)}
        chosen = [cards[p] for p in picks if p in cards]
        good = sum(1 for c in chosen if c["good"])
        jar = [c for c in chosen if c["jargon"]]
        st["memo"] = dict(picks=picks, good=good, jargon=len(jar))
        sc = good * 30 + (10 if not jar else 0) - (15 if any(c["id"] == "same" for c in chosen) else 0)
        out["score"] = max(0, min(100, sc))
        lines = []
        for c in jar:
            lines.append(L("linxiao", "这句……“%s”是什么意思呀？我看不懂呢。" % c["text"][:12], "worry"))
        if any(c["id"] == "same" for c in chosen):
            direction = "露台周末来客更多" if store == "B" else "我们周末来客更少"
            lines.append(L("linxiao", f"每天都一样多？{direction}，我得知道哪天要换个排法。", "worry"))
        if good >= 3:
            lines.append(L("linxiao", "我全看懂了！贴在后厨墙上了。", "happy"))
        elif good:
            lines.append(L("linxiao", "大部分看懂了，谢谢你！"))
        out["lines"] = lines
    st.setdefault("scores", {})[ch] = out.get("score", 0)
    st.setdefault("answers", {})[ch] = ans
    return out


# ============================================================ 终章：营业 → 结局 → 评价
def finale(st):
    D = data_of(st["xh"], st["store"])
    o = st["orders"]
    fut = st.get("future") or _future(st)
    booking = fut.get("booking")
    res = S.simulate(D, o["orders"], o["staff"], booking)
    t, b, p = res["total"], res["baseline"], res["perfect"]
    # 结果分：在“照上周订货”与“完美预知”之间的位置
    span = max(1.0, p["profit"] - b["profit"])
    pos = (t["profit"] - b["profit"]) / span
    vault = st.get("vault", {})
    memo = st.get("memo", {})
    if pos >= .45 and t["queue_days"] <= 1 and memo.get("jargon", 0) == 0:
        end = ("star", "门口的长队", "栖木咖啡成了小镇最准的店。林晓把你的备忘录裱起来挂在吧台后面，老顾说下个季度的豆子优先给她留。")
    elif pos >= .1:
        end = ("steady", "稳稳当当的两周", "林晓拿着两张结算单核了半天，把你的班表夹进下个月的值班本。")
    elif pos > -.1:
        end = ("draw", "和老办法打了个平手", "这两周和“照上周同一天订货”差不多。林晓说：至少现在我知道为什么了。")
    elif t["waste"] > t["lost"]:
        end = ("waste", "倒不完的牛奶", "订得太多，每天打烊都在倒牛奶。林晓心疼地叹气：下次我们少备一点吧。")
    else:
        end = ("queue", "等不及的客人", "林晓在收银纸背面把没等到咖啡的人记了一遍，准备和早班一起对照每天的冷柜和人手。")
    # 若在保险箱一章就输给基准却仍完全照模型订货 → 特殊结局提示
    followed_model = o["orders"] == [row["pred"] for row in fut["rows"]]
    if vault and not booking and not vault.get("beat") and pos < 0 and followed_model:
        end = ("humble", "该信老办法的时候", "保险箱已经告诉你模型没赢过基准，订货时仍照着模型来，结果果然吃亏。诚实的结论，要用在决策里。")
    # 评价六维
    sc = st.get("scores", {})
    dims = [
        dict(id="sense", name="数据直觉", v=round((sc.get("prologue", 0) + sc.get("detective", 0)) / 2),
             why="序章画周曲线的相关度、账本侦探找出的真实事件"),
        dict(id="structure", name="结构判断", v=round((sc.get("bet", 0) + sc.get("acf", 0)) / 2),
             why="按历史误差选周六备货规则、按销量相似度选参照日"),
        dict(id="model", name="建模与调参", v=round((sc.get("alpha", 0) + sc.get("audition", 0)) / 2),
             why="近期流水的权重、是否比较老办法、用历史误差选择预测方法"),
        dict(id="calib", name="不确定性校准", v=sc.get("vault", 0), why="开箱前信心的 Brier 分数"),
        dict(id="decision", name="经营决策", v=round(max(0, min(100, 50 + pos * 50))),
             why="14 天利润在“照上周订货”与“完美预知”之间的位置"),
        dict(id="comm", name="沟通表达", v=sc.get("memo", 0), why="备忘录是否实用、有没有行话"),
    ]
    total = round(sum(d["v"] for d in dims) / len(dims))
    grade = "A" if total >= 85 else "B" if total >= 70 else "C" if total >= 55 else "D"
    strong = max(dims, key=lambda d: d["v"])
    weak = min(dims, key=lambda d: d["v"])
    comment = COMMENT[grade].format(strong=strong["name"], weak=weak["name"])
    advice = ADVICE[weak["id"]]
    # 反事实：其他做法会怎样
    pred = [r_["pred"] for r_ in fut["rows"]]
    hi = [r_["hi"] for r_ in fut["rows"]]
    cap = res["cap"]
    alt = []
    for name, od in [("按选定办法的预计销量订货", pred), ("备在预计销量与偏旺客流的中间", [round((a + b_) / 2) for a, b_ in zip(pred, hi)]),
                     ("照上周同一天订货（林晓的老办法）", None)]:
        if od is None:
            alt.append(dict(name=name, profit=b["profit"], waste=b["waste"], lost=b["lost"]))
            continue
        r2 = S.simulate(D, od, [max(1, math.ceil(v / cap)) for v in od], booking)["total"]
        alt.append(dict(name=name, profit=r2["profit"], waste=r2["waste"], lost=r2["lost"]))
    alt.append(dict(name="预知客流、全量备货排班", profit=p["profit"], waste=p["waste"], lost=p["lost"]))
    peak_loss = max(res["days"], key=lambda day: day["lost_queue"] + day["lost_stock"])
    shift_note = {"A": "米娅把考试周的取餐单订回了账本。", "B": "露台领班收好游客排队时记下的小票。", "C": "周伯下早班，带来了码头最后一张取餐单。"}[D.store]
    peak_text = (f"流失最多的是 {peak_loss['date']}，缺料流失 {peak_loss['lost_stock']} 人，"
                 f"产能不足流失 {peak_loss['lost_queue']} 人。" if t["lost"] else "十四天里，来客都喝到了咖啡。")
    out = dict(sim=res, ending=dict(id=end[0], title=end[1], text=end[2]), dims=dims, total=total, grade=grade,
               comment=comment, advice=advice, alternatives=alt, pos=_r(pos, 2),
               lines=[L("narr", shift_note + peak_text),
                      L("linxiao", f"扣掉鲜奶、水果和排班工资，两周经营利润 {t['profit']:.0f} 元。报废的鲜奶和水果合计 {t['waste_money']:.0f} 元。"
                        + ENDING_LINE[end[0]], "happy" if end[0] in ("star", "steady") else "worry")])
    if not st.get("finale"):
        st["finale"] = dict(ending=end[0], title=end[1], total=total, grade=grade, profit=t["profit"], at=time.strftime("%Y-%m-%d %H:%M"))
        st.setdefault("history", []).append(dict(ending=end[1], total=total, grade=grade, at=st["finale"]["at"]))
    return out


ENDING_LINE = {
    "star": "门口排起了长队——不是等不到咖啡，是大家都想来！谢谢你。",
    "steady": "比按上周同日订货多赚了一些，我把这份排班留着。",
    "draw": "跟我的老办法差不多……不过现在我知道为什么了，这也很好。",
    "waste": "牛奶……又倒了好多。下次我们少备一点吧？",
    "queue": "下次我想分开记，究竟是奶先见底，还是人手先忙不过来。",
    "humble": "保险箱都说了模型没赢过老办法……下次我们记得听它的话。",
}
COMMENT = {
    "A": "出色。你的{strong}尤其突出，整条链路——看数据、判结构、选模型、给信心、做决策、写给店长——都走得扎实。",
    "B": "良好。{strong}是你的长项；{weak}还有提升空间，补上它，这份预测就能真正指导经营。",
    "C": "合格。你完成了完整流程，{strong}表现不错；建议重点回看{weak}这一环。",
    "D": "需要再来一次。别灰心——剧情可以重玩，每次的选择都会带来不同结局。先从{weak}开始补。",
}
ADVICE = {
    "sense": "先多看图：全貌、放大最近三个月、按星期几求平均。直觉是从“看过足够多的数据”里长出来的。",
    "structure": "重新翻周五和周六的收银记录，比较两种订法平均差几杯，再看看哪两天的忙闲最相似。",
    "model": "每次都与照上周同日的订法比较。调参前先问：这个模型有没有能力表达我看到的结构？",
    "calib": "开箱前的信心要和证据匹配：验证集只领先一点点时，别说 95%。",
    "decision": "预测不是订货量。分别试算偏淡和偏旺的日子，再核对缺货与报废的代价，再决定每天备多少。",
    "comm": "写给店长的话不用行话：说清楚每天备多少、哪几天要小心、什么时候该调整。",
}


# ============================================================ 接口
class StartReq(BaseModel):
    xuehao: str
    name: str = ""
    restart: bool = False


class AnsReq(BaseModel):
    xh: str
    ch: str
    ans: dict = {}


@router.get("/shiyan/kafei/juqing")
def page():
    return FileResponse(PAGE)


def _view(st):
    cur = st.get("chapter", "prologue")
    return dict(xh=st["xh"], name=st.get("name"), store=st["store"], store_info=shuju.STORES[st["store"]],
                chapter=cur, chapters=[dict(id=c, title=CH_TITLE[c], done=c in st.get("scores", {}) or (c == "finale" and "finale" in st))
                                        for c in CHAPTERS],
                scores=st.get("scores", {}), finale=st.get("finale"), history=st.get("history", []), roles=ROLES)


@router.post("/api/kafei/story/start")
def start(r: StartReq, store: Store | None = None):
    xh = _safe(r.xuehao)
    with _lock:
        f = state_path(SAVE, xh, store)
        if f.exists() and not r.restart:
            st = load(xh, store)
        else:
            hist = load(xh, store).get("history", []) if f.exists() else []
            D = data_of(xh, store)
            st = dict(xh=xh, name=r.name.strip()[:16], store=D.store, chapter="prologue", scores={}, answers={},
                      history=hist, created=time.strftime("%Y-%m-%d %H:%M:%S"))
        if r.name.strip():
            st["name"] = r.name.strip()[:16]
        save(st)
    return _view(st)


@router.get("/api/kafei/story/chapter")
def chapter(xh: str, ch: str, store: Store | None = None):
    xh = _safe(xh)
    with _lock:
        st = load(xh, store)
        if ch not in CHAPTERS:
            raise HTTPException(400, "未知章节")
        if ch != st.get("chapter", "prologue"):
            raise HTTPException(409, "请从当前交班进度继续")
        if ch == "finale":
            if "orders" not in st or "memo" not in st:
                raise HTTPException(400, "先签收订单和备忘录")
            out = finale(st)
            save(st)
            return dict(**out, view=_view(st))
        p = chapter_payload(st, ch)
        save(st)
    return dict(ch=ch, title=CH_TITLE[ch], **p, view=_view(st))


@router.post("/api/kafei/story/answer")
def answer(r: AnsReq, store: Store | None = None):
    xh = _safe(r.xh)
    with _lock:
        st = load(xh, store)
        parent = {"audition_main": "audition", "order_quote": "orders"}.get(r.ch, r.ch)
        if parent != st.get("chapter", "prologue") or parent not in CHAPTERS[:-1]:
            raise HTTPException(409, "该步骤已封存或尚未开始，请刷新交班页")
        out = judge(st, r.ch, r.ans)
        if r.ch in CHAPTERS and r.ch != "audition":
            i = CHAPTERS.index(r.ch)
            st["chapter"] = CHAPTERS[min(i + 1, len(CHAPTERS) - 1)]
        if r.ch == "audition_main":
            st["chapter"] = "vault"
        save(st)
    return dict(**out, view=_view(st))


@router.get("/api/kafei/story/ses")
def ses_line(xh: str, alpha: float, store: Store | None = None):
    """α 调音台：返回某个 α 下 SES 在验证集上的走线与 RMSE（实时拖动用）。"""
    D = data_of(_safe(xh), store)
    a = round(min(.98, max(.02, round(alpha / .02) * .02)), 2)
    f = S.op_fit(D, dict(model="ses", params=dict(alpha=a)), "rolling")
    return dict(alpha=a, pred=f["pred"], rmse=f["score"]["RMSE"])


@router.get("/api/kafei/story/summary")
def summary(xh: str, store: Store | None = None):
    """小镇侧用：取该学生的最近结局，用于回流（店门口排队、林晓台词）。"""
    f = state_path(SAVE, xh, store if store is not None else selected_store(xh))
    if not f.exists():
        return dict(started=False)
    st = json.loads(f.read_text(encoding="utf-8"))
    return dict(started=True, chapter=st.get("chapter"), finale=st.get("finale"), history=st.get("history", []))
