"""双向拍卖：市场怎样找到价格（经济学 · 课堂实验 · 单人版）。

故事：周末的“河湾农夫集市”。你和 11 位交易者（程序模拟，零智能约束策略）一起买卖苹果箱。
每轮你抽到一张身份卡：买家（保留价）或卖家（成本），给出一个报价。
前两轮自由交易，看价格是否会向均衡收敛；第三轮由你决定是否尝试价格上限或交易税，
三条分支各有一个结局。课堂多人版沿用同一套撮合与统计，由教师端发起。
"""
import random

from ..yinqing import ActError, Package, clamp, log

ROLES = {
    "narrator": dict(name="旁白", title="", tone="#7b8478"),
    "mei": dict(name="梅姨", title="集市管理处", tone="#8a5a35"),
    "tao": dict(name="陶陶", title="果农", tone="#3f6b55"),
    "ke": dict(name="柯老师", title="经济学老师", tone="#3d5a78"),
}

BUYERS = [132, 121, 112, 104, 96, 88]
SELLERS = [48, 57, 66, 74, 83, 92]


def setup(state, rng, params):
    shift = rng.randint(-4, 4)
    state["data"].update(buyers=[v + shift for v in BUYERS], sellers=[c + shift for c in SELLERS], round=0, means=[])
    cards = [("buyer", 116 + shift), ("seller", 62 + shift), ("buyer", 108 + shift)]
    state["data"]["cards"] = cards
    state["data"]["eq"] = equilibrium(state["data"]["buyers"] + [cards[0][1]], state["data"]["sellers"])


def equilibrium(buyers, sellers):
    b, s = sorted(buyers, reverse=True), sorted(sellers)
    q = 0
    while q < min(len(b), len(s)) and b[q] >= s[q]:
        q += 1
    low = max(s[q - 1], b[q] if q < len(b) else 0)
    high = min(b[q - 1], s[q] if q < len(s) else 999)
    return dict(q=q, low=low, high=high, price=round((low + high) / 2), surplus=sum(b[i] - s[i] for i in range(q)))


def run_market(state, role, value, quote, treatment, rng):
    d = state["data"]
    buyers = [dict(kind="buyer", v=v, bot=True) for v in d["buyers"]]
    sellers = [dict(kind="seller", v=c, bot=True) for c in d["sellers"]]
    me = dict(kind=role, v=value, bot=False, quote=quote)
    (buyers if role == "buyer" else sellers).append(me)
    prev = d["means"][-1] if d["means"] else None
    ceiling = 70 if treatment == "ceiling" else None
    tax = 20 if treatment == "tax" else 0
    bids, asks, trades = [], [], []
    traders = buyers + sellers
    entry = rng.randint(6, 24)
    for tick in range(90):
        pool = [t for t in traders if t["bot"] and not t.get("done")]
        if tick == entry or (not pool and not me.get("entered")):
            agent = me
            me["entered"] = True
        elif not pool:
            break
        else:
            agent = rng.choice(pool)
        if agent.get("done"):
            continue
        if agent["bot"]:
            if agent["kind"] == "buyer":
                floor = max(20, prev - 18) if prev else 20
                limit = agent["v"] - tax if tax else agent["v"]
                price = rng.uniform(min(floor, limit), limit)
            else:
                cap = min(170, prev + 18) if prev else 170
                price = rng.uniform(agent["v"], max(cap, agent["v"]))
        elif agent.get("posted"):
            continue  # 你的报价只挂一次，留在盘口等待成交
        else:
            price = agent["quote"]
            agent["posted"] = True
        if ceiling:
            price = min(price, ceiling)
            if agent["kind"] == "seller" and agent["v"] > ceiling:
                continue
        price = round(price)
        if agent["kind"] == "buyer":
            ask = min(asks, key=lambda a: a[0], default=None)
            if ask and price >= ask[0]:
                trade(trades, agent, ask[1], ask[0], tick, tax)
                asks.remove(ask)
                bids[:] = [b for b in bids if b[1] is not agent]
            else:
                bids[:] = [b for b in bids if b[1] is not agent] + [(price, agent)]
        else:
            bid = max(bids, key=lambda b: b[0], default=None)
            if bid and price <= bid[0]:
                trade(trades, bid[1], agent, bid[0], tick, tax)
                bids.remove(bid)
                asks[:] = [a for a in asks if a[1] is not agent]
            else:
                asks[:] = [a for a in asks if a[1] is not agent] + [(price, agent)]
    surplus = sum(t["buyer_v"] - t["seller_v"] for t in trades)
    eq = equilibrium([b["v"] for b in buyers], [s["v"] for s in sellers])
    mine = next((t for t in trades if t["me"]), None)
    profit = 0
    if mine:
        profit = (value - mine["price"]) if role == "buyer" else (mine["price"] - tax - value)
    return dict(trades=[dict(price=t["price"], tick=t["tick"], me=t["me"]) for t in trades], eq=eq,
                efficiency=round(100 * surplus / eq["surplus"], 1) if eq["surplus"] else 0, profit=profit, traded=bool(mine),
                mean=round(sum(t["price"] for t in trades) / len(trades), 1) if trades else None,
                demand=sorted([b["v"] for b in buyers], reverse=True), supply=sorted([s["v"] for s in sellers]),
                ceiling=ceiling, tax=tax, count=len(trades))


def trade(trades, buyer, seller, price, tick, tax):
    trades.append(dict(price=price, tick=tick, buyer_v=buyer["v"], seller_v=seller["v"],
                       me=not buyer["bot"] or not seller["bot"]))
    buyer["done"] = seller["done"] = True


def market(mode, pkg, sid, scene, state, payload):
    d = state["data"]
    index = scene["round"]
    role, value = d["cards"][index]
    treatment = "ceiling" if "ceiling" in state["flags"] and index == 2 else "tax" if "tax" in state["flags"] and index == 2 else ""
    if mode == "view":
        return dict(round=index + 1, rounds=3, card=dict(role=role, value=value),
                    rule=dict(ceiling=70 if treatment == "ceiling" else None, tax=20 if treatment == "tax" else 0),
                    history=[dict(round=r["round"], mean=r["mean"], efficiency=r["efficiency"], trades=r["trades"]) for r in state["rounds"]],
                    traders=12)
    try:
        quote = int(payload.get("quote"))
    except (TypeError, ValueError):
        raise ActError("请输入一个整数报价。") from None
    if not 1 <= quote <= 200:
        raise ActError("报价应在 1–200 元之间。")
    rng = random.Random(state["seed"] * 7 + index)
    result = run_market(state, role, value, quote, treatment, rng)
    result["round"] = index + 1
    result["role"], result["value"], result["quote"] = role, value, quote
    state["rounds"].append(result)
    if result["mean"]:
        d["means"].append(result["mean"])
    losing = (role == "buyer" and quote > value) or (role == "seller" and quote < value)
    state["vars"]["earnings"] = round(state["vars"]["earnings"] + result["profit"], 1)
    state["vars"]["efficiency"] = result["efficiency"]
    quality = "poor" if losing else "good" if result["traded"] and result["profit"] > 0 else "ok"
    log(state, sid, scene, action="market", quality=quality, tone="bad" if losing else "neutral",
        moment=(f"第 {index + 1} 轮：成交均价 {result['mean']} 元，市场效率 {result['efficiency']}%。"
                + ("你的报价越过了自己的保留价，成交就会亏损。" if losing else "")), concept="equilibrium")
    if losing and result["traded"]:
        text = "你的报价越过了身份卡上的价格，这笔成交让你亏了钱。理性的报价不会超过买家的保留价、不会低于卖家的成本。"
    elif result["traded"]:
        text = f"你以 {next(t['price'] for t in result['trades'] if t['me'])} 元成交，获利 {result['profit']} 元。"
    else:
        text = "你的报价没有找到愿意成交的对手。报价越保守，成交的机会越小。"
    return dict(detail=dict(result=result),
                feedback=dict(tone="bad" if losing else "good" if result["traded"] else "neutral",
                              title=f"第 {index + 1} 轮收市", text=text, concept="equilibrium"))


def dims(state):
    rounds = state["rounds"]
    result = clamp(50 + state["vars"]["earnings"] * 1.2, 0, 100)
    losing = sum(1 for e in state["log"] if e.get("action") == "market" and e.get("quality") == "poor")
    return dict(result=result, risk=clamp(100 - losing * 35, 0, 100),
                decision=clamp(sum(r["efficiency"] for r in rounds) / len(rounds) if rounds else 60, 0, 100))


def L(role, text):
    return (role, text)


SPEC = dict(
    id="double-auction", engine="market", discipline="经济学", form="课堂实验", minutes=25, people="单人 / 全班",
    title="双向拍卖：市场怎样找到价格", subtitle="河湾农夫集市 · 三轮交易",
    summary="每人抽一张买家或卖家身份卡，自由报价成交。没有人知道别人的底价，价格会不会自己走到均衡附近？第三轮，你来决定要不要试试价格管制。",
    cover="market", prerequisites=["prices", "knowledge"], concepts=["equilibrium", "prices", "knowledge", "deadweight"],
    roles=ROLES,
    vars=dict(earnings=dict(label="累计收益", unit="元", initial=0.0, good="up"),
              efficiency=dict(label="市场效率", unit="%", initial=0.0, max=100, good="up")),
    labels=dict(ceiling="价格上限", tax="交易税", free="不干预"),
    params=dict(hint_limit=dict(label="提示上限（0 为不限）", value=0, min=0, max=20),
                hints_cost=dict(label="提示计入理论运用扣分", value=False)),
    rubric=dict(result=.25, decision=.25, risk=.2, theory=.3),
    chapters=[dict(id="c1", title="第一章 · 开市"), dict(id="c2", title="第二章 · 价格的形成"), dict(id="c3", title="第三章 · 管制实验")],
    start="intro",
    scenes={
        "intro": dict(type="story", chapter="c1", title="河湾集市的清晨", lines=[
            L("narrator", "周六早上七点，河湾集市的苹果摊陆续开张。今天有 6 位买家、6 位卖家，每人手里有一张别人看不到的身份卡。"),
            L("ke", "规则很简单：买家的卡上写着最多愿意出多少钱，卖家的卡上写着成本。谁都可以喊价，一方的价格让对方满意，就成交。"),
            L("tao", "我只知道我自己的成本，可不知道别人怎么想。")],
            choices=[dict(id="start", label="抽取第一张身份卡")], next="m1"),
        "m1": dict(type="market", round=0, chapter="c1", title="第 1 轮 · 你是买家", concept="equilibrium", next="talk1",
                   hints=["报价不要超过身份卡上的保留价。", "出价越低，赚得越多，但越可能买不到。"]),
        "talk1": dict(type="story", chapter="c2", title="收市后的闲聊", lines=[
            L("tao", "第一轮价格乱得很，有人 60 块就卖了，有人 120 块才买到。"),
            L("ke", "看看成交价的走势图。下一轮，大家会不会参考这一轮的价格？")],
            choices=[dict(id="next", label="抽取第二张身份卡")], next="m2"),
        "m2": dict(type="market", round=1, chapter="c2", title="第 2 轮 · 你是卖家", concept="equilibrium", next="q_converge",
                   hints=["报价不要低于自己的成本。", "参考上一轮的成交均价。"]),
        "q_converge": dict(type="quiz", chapter="c2", title="价格为什么会收敛？", concept="knowledge",
                           question="没有人知道别人的保留价和成本，第二轮的成交价却比第一轮更集中在均衡价附近。最好的解释是：",
                           options=["管理处在背后统一了价格", "每一笔成交价都在传递信息，交易者据此调整报价", "卖家串通好了价格"],
                           answer=1, explain="价格把分散在每个人手里的信息汇总了起来：没有人需要知道全部的供求，只要看到成交价，就能判断自己的报价是高是低。这正是哈耶克所说的“价格体系是一种传递信息的机制”。",
                           moment="理解了价格汇总分散知识：没有中央计划，成交价自己走向了均衡。", next="policy"),
        "policy": dict(type="story", chapter="c3", title="梅姨的提议", lines=[
            L("mei", "有居民反映苹果太贵了。管理处想试一试：要么规定一箱最多卖 70 元，要么每成交一箱收 20 元的卫生费。"),
            L("ke", "第三轮正好可以做个实验。你来决定试哪一种。")],
            choices=[
                dict(id="ceiling", label="试试价格上限：每箱最多 70 元", flags=["ceiling"], quality="ok", tag="限价",
                     result="规则改了：报价超过 70 元无效，成本高于 70 元的卖家只能退出。", moment="选择实验价格上限。"),
                dict(id="tax", label="试试交易税：每成交一箱收 20 元", flags=["tax"], quality="ok", tag="征税",
                     result="规则改了：卖家每成交一箱，实际只拿到成交价减去 20 元。", moment="选择实验交易税。"),
                dict(id="free", label="不干预，再跑一轮自由市场", flags=["free"], quality="ok", tag="对照",
                     result="第三轮保持原规则，作为对照组。", moment="选择不干预，作为对照组。")],
            next="m3"),
        "m3": dict(type="market", round=2, chapter="c3", title="第 3 轮 · 你是买家", concept="equilibrium",
                   next=[dict(when=dict(flag="ceiling"), to="q_ceiling"), dict(when=dict(flag="tax"), to="q_tax"), dict(to="q_free")]),
        "q_ceiling": dict(type="quiz", chapter="c3", title="限价之后发生了什么？", concept="deadweight",
                          question="价格上限 70 元低于均衡价。与前两轮相比，最可能出现的情况是：",
                          options=["成交量增加，所有人都受益", "愿意卖的人变少，想买的人买不到，出现短缺", "价格上限对成交没有影响"],
                          answer=1, explain="限价低于均衡价时，成本高于 70 元的卖家退出，需求量大于供给量，形成短缺。原本可以达成、对双方都有利的交易消失了，这部分损失就是无谓损失。",
                          moment="观察到价格上限造成的短缺与无谓损失。", next="q_hayek"),
        "q_tax": dict(type="quiz", chapter="c3", title="20 元的楔子", concept="deadweight",
                      question="每成交一箱收 20 元。与前两轮相比，最可能出现的情况是：",
                      options=["买家支付的价格与卖家拿到的价格之间出现差额，成交量下降",
                               "税全部由卖家承担，买家价格不变", "成交量不变，只是管理处多了收入"],
                      answer=0, explain="税在买价与卖价之间打进了一个楔子：一部分原本能成交的买卖因为差额不够而放弃了，成交量下降，形成无谓损失。税负由买卖双方按弹性分担。",
                      moment="观察到交易税在买卖价之间形成楔子，成交量下降。", next="q_hayek"),
        "q_free": dict(type="quiz", chapter="c3", title="第三轮的对照", concept="equilibrium",
                       question="第三轮没有干预。如果成交价进一步向均衡价集中，市场效率接近 100%，说明了什么？",
                       options=["所有交易者都赚到了相同的钱", "能带来正剩余的交易基本都达成了", "价格已经被固定下来，不会再变"],
                       answer=1, explain="市场效率衡量实际实现的总剩余占理论最大剩余的比例。接近 100% 意味着保留价高于成本的买卖基本都配对成交了——即使每个人只关心自己的收益。",
                       moment="用对照组确认：自由交易让市场效率接近理论最大值。", next="q_hayek"),
        "q_hayek": dict(type="quiz", chapter="c3", title="把实验带回学苑", concept="prices",
                        question="如果管理处想“直接定一个最合理的价格”来代替自由报价，它最大的困难是什么？",
                        options=["算力不够", "合理价格取决于分散在每个人手中的保留价和成本，管理处无从得知", "居民不愿意遵守"],
                        answer=1, explain="制定“正确的价格”需要知道每个人的保留价与成本，而这些知识分散在交易者手里。市场价格不需要任何人掌握全部信息，就能把它们汇总起来。",
                        moment="把实验连回哈耶克的论证：价格汇总了分散的知识。", next="reflect"),
        "reflect": dict(type="reflect", chapter="c3", title="实验记录", min=30,
                        prompt="用你三轮的实际数据（成交均价、市场效率、是否成交）说明：价格是怎样被“找到”的？第三轮的规则改变了什么？",
                        next="end"),
        "end": dict(type="end", chapter="c3", title="结局"),
    },
    endings=[
        dict(id="ceiling", title="排队的集市", tone="warn", when=dict(flag="ceiling"),
             text="苹果变便宜了，可很多人空手而归。限价没有让苹果变多，只是改变了谁能买到。"),
        dict(id="tax", title="被楔子分开的买卖", tone="warn", when=dict(flag="tax"),
             text="管理处收到了卫生费，集市却少了几笔原本皆大欢喜的交易。税的成本不只是税款本身。"),
        dict(id="free", title="看不见的手", tone="good", when=None,
             text="没有人统一价格，成交价却自己聚拢到了均衡附近。你亲手做了一次市场实验。"),
    ],
)

PACKAGE = Package(SPEC, handlers=dict(market=market), setup=setup, dims=dims)
