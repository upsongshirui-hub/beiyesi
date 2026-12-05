"""电商平台用户价值挖掘（数字经济 · 数据实验室）。

故事：你是“拾光优选”增长组的新分析师。增长副总裁想砍掉每季 120 万元的优惠券补贴，
给你一周时间用数据说话。数据为按学号种子生成的合成数据（2,000 位用户一年订单），
结构相同、数值各异。引导模式：每一步选择分析方法，系统在服务端计算并展示结果与对应代码。
"""
import random

from ..yinqing import ActError, Package, clamp, log, concept_result

ROLES = {
    "narrator": dict(name="旁白", title="", tone="#7b8478"),
    "he": dict(name="何总", title="增长副总裁", tone="#8a5a35"),
    "su": dict(name="苏晴", title="数据组组长", tone="#3f6b55"),
    "ops": dict(name="小谭", title="用户运营", tone="#3d5a78"),
}


def build(seed):
    """按种子生成整份数据。用户明细不写进作答记录，需要时按同一种子重算。"""
    rng = random.Random(seed)
    users = []
    for uid in range(2000):
        active = rng.random()
        recency = int(clamp(rng.expovariate(1 / (25 if active > .55 else 140)), 1, 365))
        freq = max(1, int(rng.lognormvariate(1.0 if active > .55 else .2, .7)))
        avg = rng.lognormvariate(5.2, .55)
        coupon = rng.random() < (.62 if active > .55 else .28)
        users.append([uid, recency, freq, round(freq * avg, 1), coupon])
    orders = sum(u[2] for u in users)
    dup = int(orders * rng.uniform(.028, .036))
    exact = dup // 2
    dup_value = sum(rng.lognormvariate(5.2, .55) for _ in range(dup))
    revenue = sum(u[3] for u in users)
    e = -rng.uniform(1.6, 2.1)
    qa = int(rng.uniform(1100, 1400))
    qb = int(qa * (89 / 99) ** e)
    arc = ((qb - qa) / ((qa + qb) / 2)) / ((89 - 99) / ((89 + 99) / 2))
    retention = dict(coupon=[100] + [round(100 * (.58 * .86 ** m + rng.uniform(-.015, .015)), 1) for m in range(1, 7)],
                     plain=[100] + [round(100 * (.36 * .82 ** m + rng.uniform(-.015, .015)), 1) for m in range(1, 7)])
    return dict(users=users, orders=orders, dup=dup, exact=exact, dup_value=round(dup_value),
                revenue=round(revenue), qa=qa, qb=qb, arc=round(arc, 3), retention=retention)


def setup(state, rng, params):
    state["data"].update({k: v for k, v in build(state["seed"]).items() if k != "users"})


def users_of(state):
    return build(state["seed"])["users"]


def segments(users, method):
    if method == "quantile":
        def score(values, reverse=False):
            ranked = sorted(range(len(values)), key=lambda i: values[i], reverse=reverse)
            out = [0] * len(values)
            for rank, i in enumerate(ranked):
                out[i] = 1 + rank * 5 // len(values)
            return out
        r = score([-u[1] for u in users])  # 越近越高分
        f = score([u[2] + u[0] * 1e-6 for u in users])
        m = score([u[3] for u in users])
    else:
        r = [5 if u[1] <= 30 else 3 if u[1] <= 90 else 1 for u in users]
        f = [5 if u[2] >= 5 else 3 if u[2] >= 3 else 1 for u in users]
        m = [5 if u[3] >= 2000 else 3 if u[3] >= 800 else 1 for u in users]
    names = ["高价值", "潜力新客", "需要唤醒", "沉睡用户", "一般用户"]
    table = {n: [0, 0.0] for n in names}
    for i, u in enumerate(users):
        if r[i] >= 4 and f[i] >= 4 and m[i] >= 4:
            key = "高价值"
        elif r[i] >= 4:
            key = "潜力新客"
        elif r[i] <= 2 and f[i] >= 3:
            key = "需要唤醒"
        elif r[i] <= 2:
            key = "沉睡用户"
        else:
            key = "一般用户"
        table[key][0] += 1
        table[key][1] += u[3]
    return [(n, c, round(v)) for n, (c, v) in table.items()]


CODE = {
    "dedupe_id": "orders = orders.drop_duplicates(subset='order_id', keep='first')",
    "dedupe_exact": "orders = orders.drop_duplicates()",
    "keep": "# 不做处理，直接进入分析",
    "quantile": "rfm['R'] = pd.qcut(-rfm.recency, 5, labels=False) + 1\nrfm['F'] = pd.qcut(rfm.frequency.rank(method='first'), 5, labels=False) + 1\nrfm['M'] = pd.qcut(rfm.monetary, 5, labels=False) + 1",
    "fixed": "rfm['R'] = np.select([rfm.recency<=30, rfm.recency<=90], [5,3], 1)\nrfm['F'] = np.select([rfm.frequency>=5, rfm.frequency>=3], [5,3], 1)\nrfm['M'] = np.select([rfm.monetary>=2000, rfm.monetary>=800], [5,3], 1)",
}


def lab(mode, pkg, sid, scene, state, payload):
    d = state["data"]
    step = scene["step"]
    if mode == "view":
        view = dict(options=[dict(id=o["id"], label=o["label"], desc=o.get("desc", ""), code=CODE.get(o["id"], ""))
                             for o in scene["options"]], viz=[])
        if step == "explore":
            sample = users_of(state)[:6]
            view["viz"] = [dict(kind="table", title="用户汇总表（前 6 行）", columns=["user_id", "最近一次下单距今（天）", "下单次数", "累计消费（元）", "领过券"],
                                rows=[[f"U{u[0]:04d}", u[1], u[2], f"{u[3]:,.0f}", "是" if u[4] else "否"] for u in sample]),
                           dict(kind="stats", items=[["用户", "2,000"], ["订单记录", f"{d['orders'] + d['dup']:,}"],
                                                     ["记录中的营收", f"{(d['revenue'] + d['dup_value']) / 1e4:,.1f} 万元"],
                                                     ["重复的订单号", f"{d['dup']:,}"]])]
        if step == "rfm":
            view["viz"] = [dict(kind="hist", title="用户累计消费分布（元）", unit="人",
                                items=histogram([u[3] for u in users_of(state)], [0, 300, 600, 1000, 1500, 2000, 3000, 5000, 1e9]))]
        return view
    option = next((o for o in scene["options"] if o["id"] == payload.get("choice")), None)
    if not option:
        raise ActError("请选择一种处理方式。")
    log(state, sid, scene, action="lab", choice=option["id"], label=option["label"], quality=option.get("quality"),
        moment=option.get("moment"), tone={"good": "good", "poor": "bad"}.get(option.get("quality"), "neutral"))
    if step == "explore":
        return dict(flags=option.get("flags"), feedback=dict(tone="neutral", title=option["label"], text=option["result"]))
    if step == "clean":
        removed = d["dup"] if option["id"] == "dedupe_id" else d["exact"] if option["id"] == "dedupe_exact" else 0
        value = d["dup_value"] if option["id"] == "dedupe_id" else d["dup_value"] * d["exact"] / d["dup"] if removed else 0
        state["data"]["clean_revenue"] = round(d["revenue"] + d["dup_value"] - value)
        left = d["dup"] - removed
        flags = ["clean"] if left == 0 else ["dirty"]
        state["vars"]["quality"] = 100 if left == 0 else 55 if left < d["dup"] else 20
        viz = [dict(kind="bars", title="清洗前后", unit="万元", items=[
            dict(label="清洗前营收", value=round((d["revenue"] + d["dup_value"]) / 1e4, 1)),
            dict(label="清洗后营收", value=round(state["data"]["clean_revenue"] / 1e4, 1), hl=True)]),
               dict(kind="stats", items=[["删除记录", f"{removed:,}"], ["仍残留的重复订单号", f"{left:,}"]])]
        tone = "good" if left == 0 else "warn" if removed else "bad"
        text = ("所有重复订单都已去除：其中一半是日志重发，时间戳相差几秒，只有按订单号去重才能识别。" if left == 0 else
                f"还有 {left:,} 条重复订单号残留：这些记录时间戳不同，不是“完全重复行”，但订单号相同。" if removed else
                f"{d['dup']:,} 条重复记录会让营收虚高约 {d['dup_value'] / 1e4:.1f} 万元，后面的分群都会受影响。")
        return dict(flags=flags, detail=dict(viz=viz), feedback=dict(tone=tone, title="清洗完成" if left == 0 else "清洗不彻底", text=text))
    if step == "rfm":
        table = segments(users_of(state), option["id"])
        total = sum(t[2] for t in table)
        top = table[0]
        state["data"]["share_users"] = round(top[1] / 2000 * 100, 1)
        state["data"]["share_revenue"] = round(top[2] / total * 100, 1)
        state["data"]["segment_table"] = dict(kind="table", title="RFM 分群结果", columns=["分群", "用户数", "累计消费（元）"],
                                              rows=[[t[0], f"{t[1]:,}", f"{t[2]:,}"] for t in table] + [["合计", "2,000", f"{total:,}"]])
        flags = ["quantile"] if option["id"] == "quantile" else ["fixed"]
        state["vars"]["quality"] = state["vars"].get("quality", 50) + (0 if option["id"] == "quantile" else -15)
        warn = top[1] < 60
        text = ("五等分打分让每个分数段的人数大致相同，分群不依赖你拍脑袋的阈值。" if option["id"] == "quantile" else
                f"固定阈值下，“高价值”只有 {top[1]} 人。消费分布是右偏的长尾，阈值定在 2,000 元会把大多数人挤到低分段。" if warn else
                "固定阈值的结果依赖阈值设定，换一个数字分群就会大变。")
        return dict(flags=flags, detail=dict(viz=[state["data"]["segment_table"],
                                                  dict(kind="bars", title="各群用户数", unit="人", items=[dict(label=t[0], value=t[1], hl=i == 0) for i, t in enumerate(table)])]),
                    feedback=dict(tone="good" if option["id"] == "quantile" else "warn", title="分群完成", text=text))
    raise ActError("未知的分析步骤。")


def histogram(values, edges):
    labels = ["<300", "300–600", "600–1k", "1k–1.5k", "1.5k–2k", "2k–3k", "3k–5k", "≥5k"]
    counts = [0] * (len(edges) - 1)
    for v in values:
        for i in range(len(edges) - 1):
            if edges[i] <= v < edges[i + 1]:
                counts[i] += 1
                break
    return [dict(label=labels[i], value=c) for i, c in enumerate(counts)]


def chart(mode, pkg, sid, scene, state, payload):
    """展示型场景：给出图表，再接一道概念题（作答逻辑复用 quiz）。"""
    from ..yinqing import quiz
    d = state["data"]
    if mode == "view":
        view = quiz("view", pkg, sid, scene, state, payload)
        if scene["step"] == "retention":
            view["viz"] = [dict(kind="lines", title="月留存率（%）", unit="%", x=["首月", "1", "2", "3", "4", "5", "6"],
                                series=[dict(name="领过券的用户", values=d["retention"]["coupon"]),
                                        dict(name="没领过券的用户", values=d["retention"]["plain"])])]
        if scene["step"] == "ab":
            view["viz"] = [dict(kind="table", title="定价 A/B 测试（同一周、随机分组）", columns=["组别", "价格（元）", "购买人数"],
                                rows=[["A 组", "99", f"{d['qa']:,}"], ["B 组", "89", f"{d['qb']:,}"]])]
        if scene["step"] == "segments":
            view["viz"] = [d["segment_table"]]
        return view
    return quiz("act", pkg, sid, scene, state, payload)


def numeric_view(mode, pkg, sid, scene, state, payload):
    from ..yinqing import numeric
    result = numeric(mode, pkg, sid, scene, state, payload)
    if mode == "view":
        d = state["data"]
        result["viz"] = [d["segment_table"]] if scene["key"] == "share_revenue" else [
            dict(kind="table", title="定价 A/B 测试（同一周、随机分组）", columns=["组别", "价格（元）", "购买人数"],
                 rows=[["A 组", "99", f"{d['qa']:,}"], ["B 组", "89", f"{d['qb']:,}"]])]
    elif not result.get("retry") and scene["key"] == "arc":
        ok = state["log"][-1].get("correct")
        state["vars"]["quality"] = state["vars"].get("quality", 50) + (15 if ok else -10)
    return result


def dims(state):
    v = state["vars"]
    flags = state["flags"]
    result = {"targeted": 92, "cutall": 38, "double": 30}.get(next((f for f in flags if f in ("targeted", "cutall", "double")), ""), 55)
    result = clamp(result - (25 if "dirty" in flags else 0), 0, 100)
    risk = clamp(v.get("quality", 50), 0, 100)
    return dict(result=result, risk=risk)


def L(role, text):
    return (role, text)


SPEC = dict(
    id="ecommerce-rfm", engine="data", discipline="数字经济", form="数据分析", minutes=45, people="单人",
    title="电商平台用户价值挖掘", subtitle="拾光优选 · 优惠券要不要砍",
    summary="增长副总裁想砍掉每季 120 万元的优惠券补贴。你拿到 2,000 位用户一年的订单，要清洗数据、做 RFM 分群、读留存曲线、估计价格弹性，再给出你的建议。",
    cover="data", prerequisites=["elasticity", "ceteris"], concepts=["pareto", "selection", "elasticity", "ceteris"],
    roles=ROLES,
    vars=dict(quality=dict(label="分析可信度", unit="", initial=50.0, max=100, good="up"),
              budget=dict(label="季度补贴", unit="万元", initial=120.0, good="none")),
    labels=dict(clean="数据已彻底清洗", dirty="数据仍有重复", quantile="分位数分群", fixed="固定阈值分群",
                targeted="定向补贴", cutall="全面取消", double="补贴翻倍"),
    params=dict(hint_limit=dict(label="提示上限（0 为不限）", value=0, min=0, max=20),
                hints_cost=dict(label="提示计入理论运用扣分", value=False)),
    rubric=dict(result=.25, decision=.25, risk=.2, theory=.3),
    chapters=[dict(id="c1", title="第一章 · 一封邮件"), dict(id="c2", title="第二章 · 清洗与分群"),
              dict(id="c3", title="第三章 · 留存与弹性"), dict(id="c4", title="第四章 · 周五的汇报")],
    start="intro",
    scenes={
        "intro": dict(type="story", chapter="c1", title="周一的邮件", lines=[
            L("narrator", "入职第三天，你收到一封抄送全组的邮件。"),
            L("he", "优惠券每季度花掉 120 万，我看不出它带来了什么。周五前给我一个结论：砍，还是不砍？"),
            L("su", "别急着站队。先把数据看清楚——这份订单表是从三个系统里拼出来的，我不保证它是干净的。")],
            choices=[
                dict(id="ask", label="先问苏晴：数据有哪些已知问题？", quality="good", flags=["asked"],
                     result="苏晴提醒你：订单系统在大促期间重发过日志，可能有重复订单。", moment="动手前先了解数据来源与已知问题。"),
                dict(id="dive", label="直接打开数据开始分析", quality="ok", result="你打开了订单表。")],
            next="explore"),
        "explore": dict(type="lab", step="explore", chapter="c1", title="认识数据", concept="selection",
                        lines=[L("su", "先别算任何指标，看看表里有什么。")],
                        options=[dict(id="look_dup", label="检查订单号是否唯一", quality="good", flags=["saw_dup"],
                                      result="订单号并不唯一：有一批订单号出现了两次。这会让营收和下单次数都被高估。",
                                      moment="分析前先检查主键唯一性，发现了重复订单。"),
                                 dict(id="look_sum", label="先看总营收与人均消费", quality="ok",
                                      result="总营收看起来不错。但你还没有确认这些记录是否可信。")],
                        hints=["一张订单表里，什么字段应该是唯一的？"], next="clean"),
        "clean": dict(type="lab", step="clean", chapter="c2", title="清洗与去重",
                      lines=[L("su", "重复记录有两种：完全一样的行，和订单号相同但时间戳差几秒的日志重发。你打算怎么处理？")],
                      options=[dict(id="dedupe_id", label="按订单号去重，保留首条", quality="good",
                                    moment="按订单号去重，彻底清除了日志重发造成的重复。"),
                               dict(id="dedupe_exact", label="删除完全重复的行", quality="ok",
                                    moment="只删除完全重复行，残留了时间戳不同的重复订单。"),
                               dict(id="keep", label="数量不多，先不处理", quality="poor",
                                    moment="没有处理重复订单，后续指标都被高估。")],
                      hints=["日志重发时，哪个字段会保持不变，哪个字段会变？"], next="rfm"),
        "rfm": dict(type="lab", step="rfm", chapter="c2", title="RFM 用户分群", concept="pareto",
                    lines=[L("ops", "我们一般按 R（最近一次消费）、F（频次）、M（金额）给用户打 1–5 分。之前有人用过固定阈值，你看看分布再决定。")],
                    options=[dict(id="quantile", label="按分位数五等分打分", quality="good", moment="用分位数打分，分群不依赖主观阈值。"),
                             dict(id="fixed", label="按固定阈值打分（30 天 / 5 次 / 2,000 元）", quality="risky",
                                  moment="固定阈值遇到右偏分布，高价值群被压缩。")],
                    hints=["看看累计消费的分布：大多数用户集中在哪个区间？", "阈值高于大多数人的消费时，大部分人都会落在低分段。"],
                    next="share"),
        "share": dict(type="numeric_view", chapter="c2", title="谁贡献了营收？", concept="pareto", key="share_revenue",
                      prompt="根据分群结果，“高价值”用户贡献了全部累计消费的百分之多少？（保留一位小数）", unit="%",
                      tolerance=.8, relative=False, digits=1, retry="营收占比 = 该群累计消费 ÷ 合计累计消费 × 100。",
                      explain="高价值用户占 {share_users}% 的人数，却贡献了 {share_revenue}% 的营收——这就是帕累托式的集中。砍补贴时，最怕伤到的就是这一群人。",
                      hints=["找到表格最后一行的合计。"], moment="算出高价值用户的营收占比，看到了帕累托式的集中。", next="retention"),
        "retention": dict(type="chart", step="retention", chapter="c3", title="留存曲线会说话吗？", concept="selection",
                          lines=[L("he", "你看，领过券的用户留存高这么多！这不正说明优惠券有用吗？等等——那我为什么要砍它？")],
                          question="领过券的用户 3 个月留存明显更高。能据此说明“优惠券提高了留存”吗？",
                          options=["能，两条曲线差距很明显", "不能直接说明：更活跃的用户本来就更爱领券，存在选择偏差", "不能，留存率不能用来衡量用户价值"],
                          answer=1, explain="领券不是随机分配的：本来就活跃的用户更可能看到并领取优惠券。要回答“券有没有用”，需要随机实验或可比的对照组——这正是下一步 A/B 测试要做的。",
                          hints=["谁更可能去领优惠券？", "如果把券随机发给一半用户，结果还会一样吗？"],
                          moment="识别了留存对比中的选择偏差：相关不等于因果。", next="ab"),
        "ab": dict(type="numeric_view", chapter="c3", title="估计价格弹性", concept="elasticity", key="arc",
                   prompt="上个月平台做了随机定价测试：A 组看到 99 元，B 组看到 89 元。用弧弹性公式估计需求价格弹性（保留两位小数，结果为负数）。",
                   unit="", tolerance=.06, relative=False, digits=2,
                   retry="弧弹性 = [(Q₂−Q₁)/((Q₁+Q₂)/2)] ÷ [(P₂−P₁)/((P₁+P₂)/2)]，价格下降时数量上升，结果应为负。",
                   explain="弧弹性约为 {arc}。随机分组保证了“其他条件不变”，所以这个数字可以当作因果效应。弹性绝对值大于 1：适度的价格优惠能换来更多的成交。",
                   hints=["先算数量的相对变化，再算价格的相对变化。", "两个相对变化都用中点作分母。"],
                   moment="用随机实验估计价格弹性：随机分组保证了其他条件不变。", next="decide"),
        "decide": dict(type="story", chapter="c4", title="周五的汇报", lines=[
            L("narrator", "会议室里，何总、苏晴和运营组都在。你的分析可信度为 {quality:.0f}。"),
            L("he", "结论是什么？砍，还是不砍？")],
            choices=[
                dict(id="targeted", label="不一刀切：保留高价值与需唤醒用户的定向券，停掉对沉睡用户的泛发", flags=["targeted"],
                     quality="good", tag="定向", effects=dict(budget=-55),
                     result="补贴降到每季约 65 万元。高价值用户的复购没有受到影响，沉睡用户里只有少量被召回。",
                     moment="提出定向补贴：按分群与弹性分配补贴，而不是一刀切。"),
                dict(id="cutall", label="全部取消，补贴归零", flags=["cutall"], quality="poor", tag="一刀切", effects=dict(budget=-120),
                     result="省下了 120 万。但下一个季度，高价值用户的复购率下滑了，营收损失超过了节省的补贴。",
                     moment="全面取消补贴，伤到了贡献大部分营收的高价值用户。"),
                dict(id="double", label="补贴翻倍，抢市场份额", flags=["double"], quality="poor", tag="烧钱", effects=dict(budget=120),
                     result="成交量上去了，但新增成交大多来自本来就会买的用户。每多花 1 元补贴，只换回不到 1 元的毛利。",
                     moment="补贴翻倍：没有识别补贴的边际效果。")],
            next=[dict(when=dict(flag="dirty"), to="audit"), dict(to="reflect")]),
        "audit": dict(type="story", chapter="c4", title="一周后的复核", lines=[
            L("su", "财务对账时发现，你报告里的营收比财务口径高了一截——重复订单没有清干净。"),
            L("he", "这样的话，你的分群和占比还能信吗？")],
            choices=[dict(id="admit", label="承认问题，按订单号重算并更新报告", quality="good", effects=dict(quality=20),
                          result="你重新跑了一遍。结论方向没变，但数字变了不少。何总说：“下次先对账。”",
                          moment="发现数据问题后主动重算并更正结论。"),
                     dict(id="defend", label="坚持原结论：误差不影响方向", quality="poor", effects=dict(quality=-10),
                          result="苏晴摇了摇头：“方向也许没错，但没人会再相信你的数字。”", moment="面对数据质疑没有重算。")],
            next="reflect"),
        "reflect": dict(type="reflect", chapter="c4", title="写在报告末尾", min=40,
                        prompt="如果何总只看你报告的最后一段，你会写什么？请用“选择偏差”或“价格弹性”中的至少一个概念，说明你的建议为什么成立，以及它在什么条件下会失效。",
                        next="end"),
        "end": dict(type="end", chapter="c4", title="结局"),
    },
    endings=[
        dict(id="misled", title="被数字误导", tone="bad", when=dict(all=[dict(flag="dirty"), dict(var="quality", lt=60)]),
             text="重复订单让每一个指标都偏高，结论失去了说服力。数据分析的第一步不是算，而是验。"),
        dict(id="precise", title="精准运营", tone="good", when=dict(flag="targeted"),
             text="补贴按价值和弹性重新分配：花得更少，留住了最重要的用户。何总把你的分群方法推广到了全平台。"),
        dict(id="cutall", title="一刀切的代价", tone="warn", when=dict(flag="cutall"),
             text="省下的补贴没能抵消高价值用户流失的损失。帕累托分布意味着：少数人的反应决定了整体结果。"),
        dict(id="burn", title="烧钱换来的增长", tone="warn", when=None,
             text="成交量好看了，利润却更薄了。补贴的效果要看边际：多花的一元钱，换回了多少本来不会发生的成交？"),
    ],
)

PACKAGE = Package(SPEC, handlers=dict(lab=lab, chart=chart, numeric_view=numeric_view), setup=setup, dims=dims)
