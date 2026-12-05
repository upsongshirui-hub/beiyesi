"""经营一家咖啡连锁（管理学 · 经营模拟）。

故事：你接手“栖木咖啡”三家门店，经营六个季度。第二季度末对手“鹿角咖啡”降价，
第四季度末咖啡豆涨价，员工士气与董事会的现金底线贯穿始终。共四个结局。

模型（每季、每店，单位：杯）：
  需求 = 基数 × (本店价/对手价)^弹性 × 营销系数 × 人手系数 × 门店数^-0.15 × 口碑系数
  营销系数 = 1 + 0.22·ln(1 + 营销/5)，人手系数 = min(1, 0.55 + 0.11·每店店员)
参数写在 assumptions 中，学生随时可看；结果不代表真实行业数据。
"""
import math

from ..yinqing import ActError, Package, clamp, log

ROLES = {
    "narrator": dict(name="旁白", title="", tone="#7b8478"),
    "zhou": dict(name="周董", title="栖木咖啡董事长", tone="#8a5a35"),
    "lin": dict(name="林晓", title="运营店长", tone="#3f6b55"),
    "jie": dict(name="阿杰", title="市场负责人", tone="#3d5a78"),
    "gu": dict(name="老顾", title="咖啡豆供应商", tone="#7a4b3a"),
    "you": dict(name="你", title="新任总经理", tone="#233c31"),
}

FIELDS = [
    dict(key="price", label="杯均价", type="range", min=16, max=40, step=1, unit="元", concept="elasticity",
         help="价格越高单杯赚得多，但销量会按弹性下降。"),
    dict(key="stores", label="门店数", type="range", min=1, max=8, step=1, unit="家",
         help="每季最多增减 1 家；新开一家一次性投入 25 万元，同城门店会互相分流。"),
    dict(key="staff", label="每店店员", type="range", min=2, max=7, step=1, unit="人",
         help="人手不足会拖慢出杯、拉低口碑和士气；每人每季成本 1.8 万元。"),
    dict(key="marketing", label="营销预算", type="range", min=0, max=40, step=1, unit="万元",
         help="营销效果递减：前 10 万最有效。"),
]

ASSUMPTIONS = [
    "单店季度需求基数 12,000 杯；需求价格弹性 −1.5（推出会员后为 −1.2）。",
    "营销系数 = 1 + 0.22 × ln(1 + 营销/5)；差异化定位时营销效率提高 30%。",
    "人手系数 = min(1, 0.55 + 0.11 × 每店店员)；同城分流系数 = 门店数^−0.15。",
    "成本：外采豆 4.5 元/杯（第 5 季起现货 7.0）、其他变动成本 3.0 元/杯、人工 1.8 万/人·季、租金 6 万/店·季。",
    "自建烘焙：一次性投入 60 万元，之后豆成本 3.2 元/杯，另有固定成本 8 万元/季。",
    "这是教学简化模型，不代表真实行业数据，不构成经营建议。",
]


def setup(state, rng, params):
    hard = params.get("difficulty") == "hard"
    state["data"].update(base=12000 * (0.92 if hard else 1.0) * rng.uniform(.97, 1.03), rival=28.0,
                         rival_after=21.0 if hard else 22.0, quarter=0, bean=4.5,
                         breakeven=round(80000 / (7.0 - 3.2)))
    state["data"]["last"] = dict(price=28, stores=3, staff=4, marketing=8)


def bean_cost(state):
    if "roast" in state["flags"]:
        return 3.2
    if "contract" in state["flags"]:
        return 6.0
    return 7.0 if state["data"]["quarter"] >= 4 else 4.5


def demand(state, price, stores, staff, marketing, rival):
    elastic = -1.2 if "loyalty" in state["flags"] else -1.5
    mk = marketing * (1.3 if "differentiate" in state["flags"] else 1.0)
    rep = state["vars"]["reputation"]
    per = (state["data"]["base"] * (price / rival) ** elastic * (1 + .22 * math.log(1 + mk / 5))
           * min(1, .55 + .11 * staff) * stores ** -.15 * (.8 + rep / 250))
    return per


def simulate(state, decision):
    d = state["data"]
    q = d["quarter"] + 1
    rival = d["rival_after"] if q >= 3 else d["rival"]
    price, stores, staff, marketing = decision["price"], decision["stores"], decision["staff"], decision["marketing"]
    per = demand(state, price, stores, staff, marketing, rival)
    cups = per * stores
    bean = bean_cost(state)
    revenue = price * cups / 1e4
    cost_var = (bean + 3.0) * cups / 1e4
    labor = 1.8 * staff * stores
    rent = 6 * stores
    fixed_roast = 8 if "roast" in state["flags"] else 0
    opening = 25 * max(0, stores - d["last"]["stores"])
    profit = revenue - cost_var - labor - rent - marketing - fixed_roast
    # 拆解单店销量变化：自己调价贡献多少、对手调价带走多少（其他条件不变）。
    last = d["last"]
    last_rival = d["rival_after"] if q - 1 >= 3 else d["rival"]
    prev = demand(state, last["price"], last["stores"], last["staff"], last["marketing"], last_rival)
    own = demand(state, price, last["stores"], last["staff"], last["marketing"], last_rival)
    with_rival = demand(state, price, last["stores"], last["staff"], last["marketing"], rival)
    parts = [dict(label="自己调价", value=round((own - prev) / prev * 100, 1)),
             dict(label="对手调价", value=round((with_rival - own) / prev * 100, 1)),
             dict(label="营销、人手与门店", value=round((per - with_rival) / prev * 100, 1))]
    morale_delta = (staff - 4) * 4 - (3 if price < 20 else 0)
    rep_delta = (staff - 4) * 2 + (2 if marketing >= 10 else 0) + (3 if "loyalty" in state["flags"] else 0)
    rep_delta += -4 if per > 14000 and staff <= 3 else 0
    report = dict(quarter=q, price=price, rival=rival, stores=stores, staff=staff, marketing=marketing,
                  cups=round(cups), per_store=round(per), revenue=round(revenue, 1), bean=bean,
                  costs=dict(豆子=round(bean * cups / 1e4, 1), 其他变动=round(3 * cups / 1e4, 1), 人工=round(labor, 1),
                             租金=round(rent, 1), 营销=marketing, 烘焙固定=fixed_roast, 开店=opening),
                  profit=round(profit, 1), parts=parts, margin=round(profit / revenue * 100, 1) if revenue else 0)
    notes = []
    if q >= 3 and parts[1]["value"] < -3:
        notes.append(f"对手降价让单店销量少了约 {-parts[1]['value']:.0f}%。只看“我降价后销量涨了多少”会低估弹性——要把对手的变化剥离出去，这就是“其他条件不变”。")
    if staff <= 3 and per > 12500:
        notes.append("门店排队过长：人手不足在拖累口碑与士气。")
    if marketing > 25:
        notes.append("营销投入已进入收益递减区间，多花的钱换来的客流越来越少。")
    if "roast" in state["flags"]:
        notes.append(f"自建烘焙的盈亏平衡销量约为每季 {d['breakeven']:,} 杯，本季全店卖出 {round(cups):,} 杯。")
    report["notes"] = notes
    return report, dict(cash=round(profit - opening, 1), reputation=rep_delta, morale=morale_delta), profit


def sim(mode, pkg, sid, scene, state, payload):
    d = state["data"]
    if mode == "view":
        q = d["quarter"] + 1
        return dict(round=q, rounds=6, fields=FIELDS, last=d["last"], rival=d["rival_after"] if q >= 3 else d["rival"],
                    bean=bean_cost(state), history=state["rounds"], assumptions=ASSUMPTIONS, reason_min=15,
                    preview=True)
    try:
        decision = {f["key"]: int(payload.get(f["key"], d["last"][f["key"]])) for f in FIELDS}
    except (TypeError, ValueError):
        raise ActError("决策中有无效的数值。") from None
    for f in FIELDS:
        if not f["min"] <= decision[f["key"]] <= f["max"]:
            raise ActError(f"{f['label']}应在 {f['min']}–{f['max']}{f['unit']} 之间。")
    if abs(decision["stores"] - d["last"]["stores"]) > 1:
        raise ActError("每个季度最多新开或关闭 1 家门店。")
    reason = str(payload.get("reason", "")).strip()
    if payload.get("preview"):
        report, _, _ = simulate(state, decision)
        return dict(retry=True, detail=dict(preview=dict(cups=report["cups"], revenue=report["revenue"], profit=report["profit"])))
    if len(reason) < 15:
        raise ActError("请写下至少 15 字的决策理由，复盘时会和结果对照。")
    report, effects, profit = simulate(state, decision)
    d["quarter"] += 1
    d["last"] = decision
    report["reason"] = reason[:300]
    state["rounds"].append(report)
    quality = "good" if profit > 0 and decision["staff"] >= 3 else "ok" if profit > -15 else "poor"
    log(state, sid, scene, action="sim", quality=quality, moment=(
        f"第 {report['quarter']} 季度：净利润 {report['profit']} 万元。" + (report["notes"][0] if report["notes"] else "")),
        concept="elasticity" if report["parts"][1]["value"] < -3 else None,
        tone="good" if profit > 20 else "bad" if profit < 0 else "neutral")
    effects["profit_total"] = round(profit, 1)
    tone = "good" if profit > 15 else "bad" if profit < 0 else "neutral"
    return dict(effects=effects, detail=dict(report=report),
                feedback=dict(tone=tone, title=f"第 {report['quarter']} 季度报告", text=" ".join(report["notes"][:1])))


def dims(state):
    v = state["vars"]
    result = clamp(40 + (v["cash"] - 300) / 4, 0, 100)
    floor = min([300] + [300 + sum(r["profit"] for r in state["rounds"][:i + 1]) for i in range(len(state["rounds"]))])
    risk = clamp(100 - max(0, 150 - floor) * .6 - max(0, 60 - v["morale"]) * 1.2 - max(0, 55 - v["reputation"]), 0, 100)
    reasons = [len(r.get("reason", "")) for r in state["rounds"]]
    decision_bonus = sum(min(1, n / 40) for n in reasons) / len(reasons) * 15 if reasons else 0
    qualities = [e for e in state["log"] if e.get("quality")]
    from ..yinqing import QUALITY
    decision = (sum(QUALITY[e["quality"]] for e in qualities) / len(qualities) if qualities else 60) * .85 + decision_bonus
    return dict(result=result, risk=risk, decision=decision)


def L(role, text):
    return (role, text)


SPEC = dict(
    id="coffee-chain", engine="sim", discipline="管理学", form="经营模拟", minutes=50, people="单人",
    title="经营一家咖啡连锁", subtitle="栖木咖啡 · 六个季度",
    summary="你是“栖木咖啡”的新任总经理：定价、开店、排班、做营销，还要决定咖啡豆外采还是自建烘焙。对手会降价，豆价会上涨，董事会盯着现金底线。",
    cover="sim", prerequisites=["elasticity", "marginal", "transaction"], concepts=["elasticity", "ceteris", "transaction", "marginal"],
    roles=ROLES, assumptions=ASSUMPTIONS,
    vars=dict(cash=dict(label="现金", unit="万元", initial=300.0, good="up"),
              reputation=dict(label="口碑", unit="", initial=60.0, max=100, good="up"),
              morale=dict(label="员工士气", unit="", initial=70.0, max=100, good="up"),
              profit_total=dict(label="累计利润", unit="万元", initial=0.0, good="up")),
    labels=dict(follow="选择跟进降价", differentiate="选择差异化", loyalty="推出会员", roast="自建烘焙", contract="签锁价合同",
                raised="给员工加薪"),
    params=dict(difficulty=dict(label="难度", value="standard", options=[("standard", "标准"), ("hard", "进阶：对手降得更狠、客流更少")]),
                hint_limit=dict(label="提示上限（0 为不限）", value=0, min=0, max=20),
                hints_cost=dict(label="提示计入理论运用扣分", value=False)),
    rubric=dict(result=.3, decision=.3, risk=.2, theory=.2),
    chapters=[dict(id="c1", title="第一章 · 接手"), dict(id="c2", title="第二章 · 价格战"),
              dict(id="c3", title="第三章 · 豆价风暴"), dict(id="c4", title="第四章 · 董事会")],
    start="intro",
    scenes={
        "intro": dict(type="story", chapter="c1", title="周一早上九点的交接", lines=[
            L("narrator", "城东老街的三家“栖木咖啡”已经营业四年。上一任总经理离开时，只留下一份季度报表和一句话：“别只盯着价格。”"),
            L("zhou", "你来得正好。账上还有 300 万，三家店都在赚钱，但不多。董事会给你六个季度——我想看到一个能长大的栖木。"),
            L("lin", "店里现在每家四个人，高峰期排队要十分钟。顾客多是附近写字楼的上班族，对价格挺敏感的。"),
            L("zhou", "先说说你的思路吧：你打算把栖木做成什么样的店？")],
            choices=[
                dict(id="quality", label="精品路线：先稳住口碑和复购", desc="不急着扩张，先把出杯速度和服务做好。",
                     effects=dict(reputation=4), quality="good", tag="稳健",
                     result="周董点点头：“慢一点没关系，口碑是复利。”口碑 +4。",
                     moment="开局选择精品路线，把口碑作为第一目标。"),
                dict(id="scale", label="规模路线：尽快开到五家店", desc="用门店密度换品牌曝光。",
                     effects=dict(morale=-3), quality="risky", tag="激进", flags=["scale_mind"],
                     result="林晓有些担心：“新店要人，现在的人手已经很紧了。”士气 −3。",
                     moment="开局选择规模路线：同城门店会互相分流，开店要算边际收益。"),
                dict(id="data", label="先摸清数据，再定方向", desc="看一个季度的真实反馈再说。",
                     effects=dict(), quality="good", tag="理性", flags=["data_mind"],
                     result="周董笑了：“好，先用第一个季度交学费。”你获得了历史报表：价格每涨 10%，单店销量大约少 14%。")],
            next="q_elastic"),
        "q_elastic": dict(type="quiz", chapter="c1", title="先算一笔账", concept="elasticity",
                          question="假设栖木的需求价格弹性是 −1.5。如果把杯均价从 28 元提到 30.8 元（涨 10%），总营收大约会怎样变化？",
                          options=["增加约 10%", "基本不变", "减少约 5%", "减少约 15%"], answer=2,
                          wrong={"0": "只算了价格涨幅，没有算销量下降。销量会下降约 1.5 × 10% = 15%。",
                                 "3": "15% 是销量的变化，营收 = 价格 × 销量，还要把涨价的 10% 算回来。"},
                          explain="营收变化 ≈ 1.10 × 1.10^−1.5 − 1 ≈ −4.6%。弹性绝对值大于 1 时，涨价会让总营收下降；这也是为什么价格不能只凭“多赚一点”来定。",
                          hints=["营收 = 价格 × 销量，两者同时在变。", "销量变化 ≈ 弹性 × 价格变化 = −1.5 × 10%。"],
                          moment="定价前先用弹性估算营收：弹性大于 1 时涨价会让营收下降。", next="r1"),
        "r1": dict(type="sim", chapter="c1", title="第 1 季度决策", concept="elasticity", next="r2",
                   hints=["先保持现状跑一个季度，观察成本结构里哪一项最大。", "人工和租金是固定的，销量越大，每杯分摊越少。"]),
        "r2": dict(type="sim", chapter="c1", title="第 2 季度决策", next="pricewar"),
        "pricewar": dict(type="story", chapter="c2", title="鹿角咖啡开到了对面", lines=[
            L("jie", "坏消息：鹿角咖啡在对面开业了，下季度起杯均价只要 {rival_after:.0f} 元，比我们便宜一截。"),
            L("lin", "这两天已经有老顾客去对面尝鲜了。店员都在问我们会不会也降价。"),
            L("zhou", "价格战烧的是现金。你怎么接？")],
            choices=[
                dict(id="follow", label="跟进降价，守住客流", desc="把价格降到和对手接近。",
                     flags=["follow"], quality="risky", tag="价格战",
                     result="你决定跟进。阿杰提醒：降价能挽回客流，但每杯毛利会变薄，记得在下季度决策里调整价格。",
                     moment="面对对手降价选择跟进：弹性决定了降价能换回多少销量。"),
                dict(id="differentiate", label="守住价格，做差异化", desc="强调手冲与空间体验，营销效率提高 30%。",
                     flags=["differentiate"], effects=dict(cash=-6), quality="good", tag="差异化",
                     result="你花 6 万元重做了菜单与门店陈列。之后的营销投入效果提高 30%。",
                     moment="选择差异化而非价格战，用营销效率而不是价格竞争。"),
                dict(id="loyalty", label="推出会员，锁定老顾客", desc="一次性投入 10 万元做会员系统，顾客对价格不再那么敏感。",
                     flags=["loyalty"], effects=dict(cash=-10, reputation=3), quality="good", tag="会员",
                     result="会员上线后，老顾客的转换成本提高，需求价格弹性从 −1.5 变成 −1.2。",
                     moment="推出会员降低了需求弹性：转换成本让顾客对价格不那么敏感。")],
            next="q_ceteris"),
        "q_ceteris": dict(type="quiz", chapter="c2", title="销量涨了，说明什么？", concept="ceteris",
                          question="假设你在第 3 季度把价格降了 10%，单店销量只涨了 3%。能据此得出“需求弹性只有 −0.3”吗？",
                          options=["能，3% ÷ 10% = 0.3", "不能，同期对手也降价了，要剥离对手的影响", "不能，弹性只能用一年的数据算"],
                          answer=1, explain="同一季度对手也在降价，它带走了一部分客流。只有在“其他条件不变”时，销量变化才全部归因于自己的价格。季度报告里的“销量拆解”就是在做这件事。",
                          hints=["这个季度除了你的价格，还有什么变了？"], moment="辨析了“其他条件不变”：对手同时降价时，不能直接用销量变化算弹性。",
                          next="r3"),
        "r3": dict(type="sim", chapter="c2", title="第 3 季度决策", concept="ceteris", next="r4",
                   hints=["对手价格变成了 {rival_after:.0f} 元，你的相对价格变了。", "看报告里的“销量拆解”：对手调价带走了多少？"]),
        "r4": dict(type="sim", chapter="c2", title="第 4 季度决策", next=[
            dict(when=dict(var="morale", lt=58), to="strike"), dict(to="beans")]),
        "strike": dict(type="story", chapter="c2", title="林晓的辞职信", lines=[
            L("lin", "我想了很久……这几个月每家店都只有三个人顶班，大家真的撑不住了。有两个咖啡师已经在看别的工作。"),
            L("narrator", "员工士气只剩 {morale:.0f}。如果核心店员流失，口碑会跟着下滑。")],
            choices=[
                dict(id="raise", label="加薪并补招人手", desc="一次性奖金 15 万元。", effects=dict(cash=-15, morale=20, reputation=2),
                     flags=["raised"], quality="good", tag="留人", result="林晓收回了辞职信。士气回升到 {morale:.0f}。",
                     moment="士气低谷时加薪留人：压缩人手换来的短期利润，会在口碑和士气上还回去。"),
                dict(id="ignore", label="说服她再坚持一个季度", desc="不增加开支。", effects=dict(morale=-8, reputation=-8),
                     quality="poor", tag="硬扛", result="两位咖啡师还是走了，高峰期出杯更慢，口碑下降。",
                     moment="忽视士气预警，口碑与士气同时下滑。")], next="beans"),
        "beans": dict(type="story", chapter="c3", title="老顾带来的坏消息", lines=[
            L("gu", "产区减产，明年的豆子要涨 55%。现货价从下季度起是每杯 7 块的成本，我能给你签一年锁价，6 块，但要先付 5 万定金。"),
            L("jie", "也有人建议我们自己烘焙：买设备一次性 60 万，之后每杯豆子 3.2 块，不过每季要多 8 万的固定成本。"),
            L("zhou", "这是一个“自己做还是外包”的问题。科斯会怎么想？")],
            choices=[
                dict(id="roast", label="自建烘焙工坊", desc="一次性投入 60 万元。", effects=dict(cash=-60), flags=["roast"],
                     quality="good", tag="纵向一体化", result="你把烘焙收回了企业内部：不再需要每季和供应商谈价、验货，但要自己承担设备与管理的固定成本。",
                     moment="选择自建烘焙：用内部组织替代市场交易，比较的是交易成本与管理成本。"),
                dict(id="contract", label="和老顾签一年锁价合同", desc="每杯 6.0 元，定金 5 万元。", effects=dict(cash=-5), flags=["contract"],
                     quality="ok", tag="长期契约", result="一份较长的合同替代了一连串短期议价——这也是在节省交易成本。",
                     moment="签长期锁价合同：长期契约同样可以降低反复议价的交易成本。"),
                dict(id="spot", label="继续现货外采", desc="每杯 7.0 元，保持灵活。", quality="risky", tag="现货",
                     result="你保留了灵活性，但每杯成本上升了 2.5 元。", moment="继续现货外采，承担了豆价上涨的全部风险。")],
            next=[dict(when=dict(flag="roast"), to="q_breakeven"), dict(to="r5")]),
        "q_breakeven": dict(type="numeric", chapter="c3", title="烘焙工坊要卖多少杯才划算？", concept="transaction", key="breakeven",
                            prompt="自建烘焙后，每季多出 8 万元固定成本，每杯豆子成本从现货的 7.0 元降到 3.2 元。不计一次性设备投入，全店每季至少要卖出多少杯，自建才比现货外采划算？",
                            unit="杯", tolerance=.03, digits=0, retry="盈亏平衡销量 = 新增固定成本 ÷ 每杯节省的成本。注意 8 万元要换算成元。",
                            explain="80,000 ÷ (7.0 − 3.2) ≈ 21,053 杯。全店每季销量通常远超这个数字，所以自建在这里划算；但销量下滑时，固定成本会变成负担。",
                            hints=["每杯节省多少钱？", "固定成本 ÷ 每杯节省 = 盈亏平衡销量。"], next="r5"),
        "r5": dict(type="sim", chapter="c3", title="第 5 季度决策", next="r6",
                   hints=["豆价上涨后，每杯的边际成本变了，最优价格也要跟着重新算。"]),
        "r6": dict(type="sim", chapter="c3", title="第 6 季度决策", next=[
            dict(when=dict(var="cash", lt=150), to="crisis"), dict(to="board")]),
        "crisis": dict(type="story", chapter="c4", title="现金跌破底线", lines=[
            L("zhou", "账上只剩 {cash:.0f} 万了，低于董事会的 150 万底线。鹿角那边托人来问，有没有兴趣谈谈收购。"),
            L("narrator", "你必须在董事会前给出一个方案。")],
            choices=[
                dict(id="shrink", label="关掉最弱的一家店，收缩求生", effects=dict(cash=20, morale=-6), flags=["shrink"],
                     quality="ok", tag="收缩", result="关店回收了部分押金与设备，现金回到 {cash:.0f} 万。",
                     moment="现金跌破底线后收缩门店：先活下来，再谈增长。"),
                dict(id="sell", label="接受鹿角的收购谈判", flags=["sold"], quality="risky", tag="出售",
                     result="栖木将并入鹿角。你的经营故事在这里画上了句号。", moment="现金枯竭，接受了竞争对手的收购谈判。")],
            next="board"),
        "board": dict(type="story", chapter="c4", title="年终董事会", lines=[
            L("narrator", "六个季度过去了。会议室的投影上是你的全部决策与结果：现金 {cash:.0f} 万元，口碑 {reputation:.0f}，士气 {morale:.0f}，累计利润 {profit_total:.1f} 万元。"),
            L("zhou", "在我们看结论之前，我想先听你自己复盘。")], next="reflect"),
        "reflect": dict(type="reflect", chapter="c4", title="写给董事会的复盘", min=40,
                        prompt="回顾六个季度，哪一个决策你最想重做？用一个概念（如需求价格弹性、其他条件不变、交易成本、边际分析）解释原因，并说明如果重来你会怎样做。",
                        next="end"),
        "end": dict(type="end", chapter="c4", title="结局"),
    },
    endings=[
        dict(id="sold", title="并入鹿角", tone="bad", when=dict(flag="sold"),
             text="栖木咖啡并入了鹿角。价格战消耗了现金，也消耗了选择的余地。复盘时看看是哪一个季度开始，利润再也没有回到正数。"),
        dict(id="expand", title="一座城市的栖木", tone="good",
             when=dict(all=[dict(var="cash", gte=380), dict(var="reputation", gte=62)]),
             text="你在价格战和豆价风暴中都守住了利润，账上现金超过开局。董事会批准了下一年的扩张计划。"),
        dict(id="steady", title="稳健的街角品牌", tone="good",
             when=dict(all=[dict(var="cash", gte=250), dict(var="morale", gte=55)]),
             text="栖木没有变成连锁巨头，但现金健康、团队稳定，老顾客还在。董事会决定再给你一年。"),
        dict(id="survive", title="艰难求生", tone="warn", when=None,
             text="栖木活了下来，但现金与团队都很紧。复盘里那几个亏损的季度，值得再算一遍。"),
    ],
)

PACKAGE = Package(SPEC, handlers=dict(sim=sim), setup=setup, dims=dims)
