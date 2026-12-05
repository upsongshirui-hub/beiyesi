"""Seeded order mining and a two-sided platform growth decision."""
from collections import Counter
from math import isfinite
from random import Random

from ..yinqing import ActError, Package, log, numeric
from .dianshang import ROLES


GROUPS = ("高价值", "活跃普通", "可唤醒", "低频流失", "未转化")
STRATEGIES = {
    "targeted": ("分群触达", ("可唤醒", "未转化"), 10),
    "broad": ("全站发券", GROUPS, 14),
    "merchant": ("小商家专区试点", GROUPS, 8),
}
AFTER_RFM = [dict(when=dict(var="dedupe_left", gt=0), to="audit"), dict(to="briefing")]


def dataset(seed):
    """Generate daily order events and separate eligibility/merchant attributes."""
    rng = Random(seed)
    rows = []
    users = {}
    for index in range(480):
        uid = f"U{index + 1:04}"
        activity = rng.random()
        users[uid] = (rng.random() < .84, rng.random() < .36, round(activity, 3))
        orders = rng.choices([0, 1, 2, 3, 5, 8], [7, 12, 16, 17, 12, 5])[0]
        for order in range(orders):
            order_id = f"{uid}-{order + 1}"
            days = int(rng.random() ** (1 + 2 * activity) * 120)
            amount = rng.randrange(8, 181)
            status = rng.choices(["已支付", "已退款", "已取消"], [87, 8, 5])[0]
            row = (order_id, uid, days, amount, status, 0)
            rows.append(row)
            if rng.random() < .10:
                rows.append(row if order % 2 else (*row[:-1], 1))
    # Keep the data-quality tasks available for every assigned seed.
    rows.extend([
        ("U0001-audit", "U0001", 12, 79, "已支付", 0),
        ("U0001-audit", "U0001", 12, 79, "已支付", 0),
        ("U0001-audit", "U0001", 12, 79, "已支付", 2),
        ("U0002-audit", "U0002", 3, 129, "已退款", 0),
        ("U0003-audit", "U0003", 4, 66, "已取消", 0),
    ])
    return rows, users


def clean(rows, method):
    if method == "dedupe_id":
        seen = set()
        kept = []
        for row in rows:
            if row[0] not in seen:
                seen.add(row[0])
                kept.append(row)
    elif method == "dedupe_exact":
        kept = list(dict.fromkeys(rows))
    else:
        kept = rows
    return [row for row in kept if row[4] == "已支付"]


def features(rows, users):
    points = {uid: [121, 0, 0] for uid in users}
    for _, uid, days, amount, _, _ in rows:
        point = points[uid]
        point[0] = min(point[0], days)
        point[1] += 1
        point[2] += amount
    return points


def segment(points, method, recent_days=28):
    buyers = {uid: point for uid, point in points.items() if point[1]}
    if not buyers:
        return dict.fromkeys(points, "未转化")
    if method == "quantile":
        def at(column, share):
            values = sorted(p[column] for p in buyers.values())
            return values[int((len(values) - 1) * share)]
        recent, stale, frequent, valuable = at(0, .4), at(0, .75), at(1, .7), at(2, .75)
    else:
        recent, stale, frequent, valuable = recent_days, 72, 4, 320
    groups = {}
    for uid, (days, times, spend) in points.items():
        if not times:
            group = "未转化"
        elif days <= recent and times >= frequent and spend >= valuable:
            group = "高价值"
        elif days <= stale:
            group = "活跃普通"
        elif times >= 2:
            group = "可唤醒"
        else:
            group = "低频流失"
        groups[uid] = group
    return groups


def trial(seed, users):
    """A randomized pilot by stratum with separate baseline and coupon outcomes."""
    rng = Random(seed ^ 0x18A4)
    strata = {True: [], False: []}
    for uid, (consent, small, _) in users.items():
        if consent:
            strata[small].append(uid)
    rows = []
    for small, ids in strata.items():
        rng.shuffle(ids)
        first = rng.randrange(2)
        for index, uid in enumerate(ids):
            assigned = index % 2 == first
            propensity = .12 + .33 * users[uid][2]
            purchased = rng.random() < propensity + (.13 if assigned else 0)
            rows.append((small, assigned, purchased))
    return rows


def rollout(seed, users, groups, strategy, budget):
    _, eligible_groups, cost = STRATEGIES[strategy]
    selected = [uid for uid, (consent, small, _) in users.items()
                if consent and groups[uid] in eligible_groups and (strategy != "merchant" or small)]
    rng = Random(seed ^ 0xB315)
    outcome = {uid: (rng.random(), rng.randrange(18, 54)) for uid in users}
    priorities = list(users)
    rng.shuffle(priorities)
    eligible = set(selected)
    selected = [uid for uid in priorities if uid in eligible]
    selected = selected[:budget // cost]
    clean_rows, _ = dataset(seed)
    reference = segment(features(clean(clean_rows, "dedupe_id"), users), "quantile")
    added, redeemed, gross, small_reach = 0, 0, 0, 0
    for uid in selected:
        draw, contribution = outcome[uid]
        _, small, activity = users[uid]
        baseline = .14 + activity * .37 if reference[uid] != "未转化" else .06
        effect = {"高价值": .035, "活跃普通": .06, "可唤醒": .27,
                  "低频流失": .095, "未转化": .17}[reference[uid]]
        purchased = draw < baseline + effect
        incremental = baseline <= draw < baseline + effect
        redeemed += purchased
        added += incremental
        gross += contribution if incremental else 0
        small_reach += small
    spend = redeemed * cost
    return dict(reach=len(selected), spend=spend, lift_orders=added, redeemed=redeemed,
                increment=gross - spend, small_reach=small_reach, consent_excluded=sum(not u[0] for u in users.values()))


def table(title, columns, rows):
    return dict(kind="table", title=title, columns=columns, rows=rows)


def metrics(title, items):
    return table(title, ["指标", "结果"], [[label, value] for label, value in items])


def trial_table(rows):
    return table("已授权用户随机分组（按分配统计）", ["组别", "分配人数", "下单人数"], [
        [label, sum(r[1] == allocated for r in rows), sum(r[1] == allocated and r[2] for r in rows)]
        for label, allocated in [("对照组", False), ("发券组", True)]
    ])


def setup(state, _rng, _params):
    rows, users = dataset(state["seed"])
    sample = rows[:5] + rows[-5:]
    pilot = trial(state["seed"], users)
    trial_view = trial_table(pilot)
    _, control_n, control_buy = trial_view["rows"][0]
    _, treated_n, treated_buy = trial_view["rows"][1]
    lift = treated_buy / treated_n - control_buy / control_n
    data = state["data"]
    data.update(raw=table("订单事件抽样", ["订单号", "用户", "距基准日（天）", "订单额（元）", "状态", "重发秒差"], sample),
                pilot=trial_view, lift=round(lift * 100, 2), margin=round(lift * treated_n * 32 - treated_buy * 10, 2),
                problems=0)


OPTIONS = {
    "clean": [
        ("dedupe_id", "按订单号保留首条，再筛已支付", "用订单号识别日志重发，同时剔除退款和取消。"),
        ("dedupe_exact", "只删除整行重复，再筛已支付", "秒差不同的日志会保留。"),
        ("keep", "仅筛已支付，保留日志行", "先保留所有已支付日志，观察误差。"),
    ],
    "rfm": [
        ("quantile", "按本批数据的分位数分群", "按近期性、频次和净消费的分布设边界。"),
        ("fixed", "使用可调的运营阈值", "自行设置最近支付上限。频次、金额和唤醒线按统一口径。"),
    ],
}


def lab(mode, pkg, sid, scene, state, payload):
    rows, users = dataset(state["seed"])
    data = state["data"]
    options = OPTIONS[sid]
    if mode == "view":
        viz = [data["raw"]] if sid == "clean" else [data["clean_report"], data["feature_sample"]]
        return dict(viz=viz, options=[dict(id=key, label=label, desc=desc, code="") for key, label, desc in options])
    choice = payload.get("choice")
    option = next((o for o in options if o[0] == choice), None)
    if not option:
        raise ActError("请选择一个处理方法。")
    if sid == "clean":
        data["method"] = choice
        paid = clean(rows, choice)
        left = len(paid) - len({row[0] for row in paid})
        data["problems"] = left
        data["clean_report"] = metrics("订单清洗与核对", [("原始事件", len(rows)), ("有效支付行", len(paid)),
                                                          ("剩余重复订单行", left), ("成交金额（元）", sum(row[3] for row in paid))])
        views = [data["clean_report"]]
        sample = features(paid, users)
        data["feature_sample"] = table(
            "按本次清洗结果汇总的用户样本",
            ["用户", "最近支付距今（天）", "支付笔数", "净消费（元）"],
            [[uid, days if times else "无支付", times, amount]
             for uid, (days, times, amount) in list(sample.items())[:5]],
        )
        message = f"当前口径剩余 {left} 条重复支付行。以下 RFM 将直接用这次清洗结果重算。"
        quality = "good" if not left else "risky"
    else:
        data["segment"] = choice
        state["vars"]["custom_rfm"] = int(choice == "fixed")
        if choice == "fixed":
            log(state, sid, scene, action="lab", choice=choice, label=option[1], quality="good")
            return {}
        return complete_rfm(sid, scene, state, rows, users, choice, option[1], 28)
    log(state, sid, scene, action="lab", choice=choice, label=option[1], quality=quality, moment=message)
    return dict(feedback=dict(tone="good" if quality == "good" else "warn", title=option[1], text=message),
                detail=dict(viz=views))


def complete_rfm(sid, scene, state, rows, users, choice, label, recent_days):
    data = state["data"]
    data["recent_days"] = recent_days
    points = features(clean(rows, data["method"]), users)
    groups = segment(points, choice, recent_days)
    counts = Counter(groups.values())
    amounts = Counter()
    for uid, group in groups.items():
        amounts[group] += points[uid][2]
    total = max(1, sum(amounts.values()))
    data["concentration"] = round(amounts["高价值"] / total * 100, 2)
    data["segments"] = table("用户分群与净消费", ["分群", "用户数", "净消费（元）", "净消费占比"],
                             [[group, counts[group], amounts[group], f"{amounts[group] / total:.1%}"
                               if group != "高价值" else "待计算"] for group in GROUPS]
                             + [["合计", len(users), sum(amounts.values()), "100%"]])
    state["vars"]["dedupe_left"] = data["problems"]
    message = f"高价值群共 {counts['高价值']} 人，可唤醒群共 {counts['可唤醒']} 人。分群结果会决定试点可触达的人群。"
    log(state, sid, scene, action="lab", choice=choice, label=label, quality="good", moment=message)
    return dict(feedback=dict(tone="good", title=label, text=message), detail=dict(viz=[data["segments"]]))


def integer_input(payload, minimum, maximum, label):
    raw = str(payload.get("value", "")).strip()
    if not (raw.isascii() and raw.isdigit() and len(raw) <= len(str(maximum))):
        raise ActError(f"请输入 {minimum}–{maximum} 之间的整数{label}。")
    value = int(raw)
    if not minimum <= value <= maximum:
        raise ActError(f"请输入 {minimum}–{maximum} 之间的整数{label}。")
    return value


def threshold_step(mode, pkg, sid, scene, state, payload):
    if mode == "view":
        return dict(prompt="设定高价值候选的最近支付上限（7–60 天）。候选还须满足至少 4 笔及 320 元；"
                           "超过 72 天的用户进入可唤醒或低频流失群。",
                    unit="天", table=state["data"]["feature_sample"])
    days = integer_input(payload, 7, 60, "天数")
    rows, users = dataset(state["seed"])
    return complete_rfm(sid, scene, state, rows, users, "fixed", f"最近支付不超过 {days} 天", days)


def finite_numeric(mode, pkg, sid, scene, state, payload):
    if mode == "act":
        try:
            value = float(str(payload.get("value", "")).replace(",", "").replace("%", ""))
        except ValueError:
            raise ActError("请输入一个数字。") from None
        if not isfinite(value):
            raise ActError("请输入一个普通数字。")
    return numeric(mode, pkg, sid, scene, state, payload)


def budget_step(mode, pkg, sid, scene, state, payload):
    data = state["data"]
    if mode == "view":
        return dict(prompt="输入你批准的试点预算（0–3000 元，整数）。平台按每张券的面额预留预算，实际只为核销付费。",
                    unit="元", viz=[data["segments"]])
    budget = integer_input(payload, 0, 3000, "预算")
    strategy = next(key for key in STRATEGIES if key in state["flags"])
    rows, users = dataset(state["seed"])
    groups = segment(features(clean(rows, data["method"]), users), data["segment"], data["recent_days"])
    result = rollout(state["seed"], users, groups, strategy, budget)
    state["vars"].update(budget=budget, spend=result["spend"], increment=result["increment"])
    data.update(result, budget=budget)
    stats = metrics("试点回传 · 模拟结果", [
        ("实际触达用户", result["reach"]), ("新增下单用户", result["lift_orders"]),
        ("券核销数", result["redeemed"]), ("实际补贴（元）", result["spend"]),
        ("增量贡献（元）", result["increment"]), ("小商家活动触达", result["small_reach"]),
        ("因缺少授权排除的用户", result["consent_excluded"]),
    ])
    explanation = (f"批准 {budget} 元，实际补贴 {result['spend']} 元，新增下单 {result['lift_orders']} 人，"
                   f"净增量贡献 {result['increment']} 元。模拟器用同一用户的有券与无券潜在结果计算增量。")
    log(state, sid, scene, action="numeric", label=f"预算 {budget} 元", value=budget, moment=explanation)
    return dict(feedback=dict(tone="good" if result["increment"] > 0 else "warn", title="试点已结算", text=explanation),
                detail=dict(viz=[stats]))


def dims(state):
    data = state["data"]
    return dict(result=max(0, min(100, 60 + data.get("increment", 0) / 10)),
                risk=max(0, 100 - (35 if data.get("problems") else 0)
                         - (35 if "expand" in state["flags"] else 0)))


def decision(key, label, destination, **extra):
    return dict(id=key, label=label, next=destination, **extra)


SCRIPT = dict(
    intro=dict(type="story", chapter="c1", title="大促复盘：成交涨了，钱去哪了？",
               lines=[("he", "大促成交创纪录，财务却说补贴在亏钱。你有三天找出原因，决定下周的试点。"),
                      ("su", "日志、退款和领券记录在三处。请先确定订单口径。用户仅用实验编号，优惠券只能触达已授权的人。")],
               choices=[decision("inspect", "打开订单证据", "clean")]),
    clean=dict(type="lab", chapter="c1", title="查订单日志",
               lines=[("su", "同一订单号可能重发，秒差会变化。选一种清洗方案；你的结果会流入分群。")],
               hints=["先检查订单号重复，再看支付状态。"], next="rfm"),
    rfm=dict(type="lab", chapter="c2", title="从事件行生成 RFM",
             lines=[("ops", "先按用户汇总最近一次支付、支付次数、净消费。没有支付记录的用户单列为未转化。")],
             hints=["相同消费额的用户共用阈值。分位数适合比较同一批用户，固定阈值方便跨期比较。"],
             next=[dict(when=dict(var="custom_rfm", eq=1), to="threshold"), dict(to="concentration")]),
    threshold=dict(type="numeric_view", chapter="c2", title="设定最近支付阈值",
                   lines=[("ops", "你可以缩紧或放宽最近支付门槛。先看用户样本，输入你的阈值，再看分群大小是否变化。")],
                   next="concentration"),
    concentration=dict(type="numeric", chapter="c2", title="核算高价值群的消费集中度", concept="pareto",
                       key="concentration", table="segments", unit="%", tolerance=.11, relative=False, digits=2,
                       prompt="用分群表中的金额计算高价值群占全体净消费的百分比，保留一位小数。",
                       retry="用高价值分群的净消费除以表末合计，再乘 100。",
                       explain="当前口径下，高价值群贡献 {concentration}% 的净消费。该比率描述收入集中度，尚需另外验证这群人收到券后会增加多少下单。",
                       next=AFTER_RFM),
    audit=dict(type="story", chapter="c2", title="财务退回分群报告",
               lines=[("su", "这批支付日志里还剩 {problems} 条重复。运营现在可以继续，但指标会带着这个误差。")],
               choices=[decision("repair", "返回清洗并重跑分群", "clean", quality="good",
                                 result="重新计算，不沿用上一轮的分群。"),
                        decision("ignore", "保留这份报告，注明口径风险", "briefing", quality="risky",
                                 result="报告已保留；发布会上必须解释这项风险。")]),
    briefing=dict(type="story", chapter="c3", title="两组证人，只能先问一个",
                  lines=[("ops", "我能给你按随机分组汇总的下单记录。"), ("he", "财务知道补贴给了谁，但我更关心每发一张券赚不赚钱。")],
                  choices=[decision("retention", "问增长组：这个券带来多少额外成交？", "retention_check"),
                           decision("finance", "问财务：扣除补贴后赚了多少？", "finance_check")]),
    retention_check=dict(type="numeric", chapter="c3", title="增长线：随机发券带来多少增量？", concept="selection",
                         key="lift", table="pilot", unit="百分点", tolerance=.12, relative=False, digits=2,
                         prompt="计算发券组下单率减对照组下单率（百分点，保留两位）。分母用各自的全部分配人数。",
                         retry="先分别算两组下单人数 ÷ 分配人数，再相减并乘以 100。",
                         explain="试点估计的下单率差为 {lift} 个百分点。抽样波动、商家供给和大促环境都可能影响放量后的结果。",
                         next="decide"),
    finance_check=dict(type="numeric", chapter="c3", title="财务线：把流水换成增量贡献", concept="selection",
                       key="margin", table="pilot", unit="元", tolerance=2, relative=False, digits=2,
                       prompt="每笔新增下单贡献 32 元，发券组每笔下单都核销 10 元券。按两组下单率差估算发券组新增单数，再算扣除全部券后的净增量贡献。中间计算保留原精度。",
                       retry="（发券组下单率 − 对照组下单率）× 发券组人数 × 32 − 发券组下单人数 × 10。",
                       explain="估计净增量贡献为 {margin} 元。优惠券也可能补给原本会下单的人。",
                       next="decide"),
    decide=dict(type="story", chapter="c4", title="你决定把券放在哪里",
                lines=[("he", "我授权一场小试点。选布置方案，然后给出你愿意支付的上限。"),
                       ("ops", "商城连接买家和商家。小商家专区能提高小商家触达，但覆盖有限；全站券覆盖面更大，成本也不同。")],
                choices=[decision(key, label, "budget", flags=[key], desc=f"面额 {cost} 元")
                         for key, (label, _, cost) in STRATEGIES.items()]),
    budget=dict(type="numeric_trial", chapter="c4", title="审批预算并运行试点",
                hints=["面额越高，每元预算能触达的人越少。预算为 0 时可保留观察，系统会给出零支出结果。"],
                next="guardrail"),
    guardrail=dict(type="story", chapter="c4", title="发布会前最后一次确认",
                   lines=[("ops", "这轮触达 {reach} 人，小商家对应触达 {small_reach} 人。实际增量贡献 {increment} 元。"),
                          ("su", "放量前，必须说明监测什么以及何时停止。")],
                   choices=[decision("monitor", "限量继续，监测净贡献、商家曝光和用户退出", "reflect",
                                     flags=["monitor"], quality="good",
                                     result="下一轮保留随机对照，按商家规模监测曝光，并遵守退出授权。"),
                            decision("expand", "立即批准全站扩张", "reflect", flags=["expand"], quality="risky",
                                     result="目前只有一次模拟试点，外推结论的证据有限。"),
                            decision("hold", "暂停扩张，补证据后再审", "reflect", flags=["hold"], quality="good",
                                     result="保留报告。下一轮先核对异常样本和商家分层。")]),
    reflect=dict(type="reflect", chapter="c4", title="提交试点复盘",
                 min=40, prompt="用你这轮的一个具体数字，写出清洗或对照口径、试点结论，以及下轮至少一个停止条件。",
                 next="end"),
    end=dict(type="end", chapter="c4", title="查看结局"),
)


SPEC = dict(
    id="ecommerce-rfm-v2", engine="data", discipline="数字经济", form="数据分析", minutes=45, people="单人",
    title="电商平台用户价值挖掘", subtitle="拾光优选 · 补贴试点调查",
    summary="接手一次补贴复盘。清洗实际模拟订单，提取 RFM 用户特征，跟进增长组或财务线，再用你的预算运行平台试点。",
    cover="data", roles=ROLES, prerequisites=["selection"], concepts=["selection", "pareto"],
    chapters=[dict(id=key, title=title) for key, title in [
        ("c1", "核对数据"), ("c2", "挖掘用户价值"), ("c3", "调查试点证据"), ("c4", "投放与复盘")]],
    start="intro", scenes=SCRIPT, chapter_progress=True,
    vars=dict(budget=dict(label="试点预算", unit="元", initial=0, good="none"),
              spend=dict(label="实际补贴", unit="元", initial=0, good="none"),
              increment=dict(label="增量贡献", unit="元", initial=0, good="up")),
    labels=dict(dedupe_left="未清理的重复记录", custom_rfm="手动设置阈值"),
    params=dict(hint_limit=dict(label="提示上限（0 为不限）", value=0, min=0, max=20),
                hints_cost=dict(label="提示计入理论运用扣分", value=False)),
    assumptions=["订单、试点与平台响应均为合成数据。",
                 "同一订单的重发只改变事件秒差。RFM 以观察窗内已支付、未退款交易为准。",
                 "同一用户在各方案中的购买倾向和单位贡献由同一个实验种子决定，分群方法只改变实际能触达的人。"],
    rubric=dict(result=.30, decision=.20, risk=.20, theory=.30),
    endings=[
        dict(id="pause", title="先对账再投放", tone="warn", when=dict(var="dedupe_left", gt=0),
             text="重复记录仍在特征里。试点报告需要重新核对订单口径后再执行。"),
        dict(id="hold", title="保留预算，补足证据", tone="neutral",
             when=dict(any=[dict(flag="hold"), dict(var="budget", eq=0)]),
             text="你保留了试点报告。在下次审查补上可信的增量证据和停止条件。"),
        dict(id="loss", title="成交增长，贡献转负", tone="bad", when=dict(var="increment", lt=0),
             text="部分券补给原本会购买的人。下一轮先比较新增下单毛利与总核销成本。"),
        dict(id="scale", title="小步扩大有效投放", tone="good",
             when=dict(all=[dict(flag="monitor"), dict(var="increment", gt=0)]),
             text="试点出现正的净增量贡献。下一轮保留对照，观察商家曝光和退订。"),
        dict(id="iterate", title="数据还不足以押注", tone="warn", when=None,
             text="一次小样本试点只提供初步证据。再跑一轮，并预先设定放量标准。"),
    ],
)


PACKAGE = Package(SPEC, handlers=dict(lab=lab, numeric_trial=budget_step, numeric_view=threshold_step,
                                      numeric=finite_numeric),
                  setup=setup, dims=dims)
