"""初创公司的第一个月（会计学 · 账务实训）。

故事：青禾科技 11 月成立。你是第一位会计，跟着财务主管林姐处理十张原始凭证。
中途创始人陈总希望把下月才签的合同提前确认为收入，你的选择会在审计时回来找你。
规则按《企业会计准则》简化：不涉及增值税；凭证一律标注“实训样票 · 非真实票据”。
"""
from ..yinqing import ActError, Package, clamp, log, concept_result

ROLES = {
    "narrator": dict(name="旁白", title="", tone="#7b8478"),
    "lin": dict(name="林姐", title="财务主管", tone="#3f6b55"),
    "chen": dict(name="陈总", title="创始人", tone="#8a5a35"),
    "wang": dict(name="王老师", title="外部审计", tone="#3d5a78"),
}

ACCOUNTS = {
    "银行存款": "asset", "应收账款": "asset", "预付账款": "asset", "固定资产": "asset", "累计折旧": "contra",
    "短期借款": "liability", "应付账款": "liability", "应付职工薪酬": "liability",
    "实收资本": "equity", "主营业务收入": "revenue", "管理费用": "expense", "销售费用": "expense", "财务费用": "expense",
}
ELEMENT = {"asset": "资产", "contra": "资产的备抵", "liability": "负债", "equity": "所有者权益", "revenue": "收入", "expense": "费用"}


def setup(state, rng, params):
    pick = lambda a, b: a if rng.random() < .5 else b  # noqa: E731
    state["data"].update(capital=1_000_000, laptops=pick(48_000, 60_000), rent=pick(120_000, 144_000), loan=200_000,
                         sales=pick(150_000, 180_000), office=3_000, salary=pick(80_000, 90_000))
    d = state["data"]
    d["collected"] = d["sales"] * 3 // 5
    d["rent_month"] = d["rent"] // 12
    d["depr"] = d["laptops"] // 48
    d["profit"] = round((d["sales"] - d["office"] - d["salary"] - d["rent_month"] - d["depr"]) / 1e4, 2)
    state["data"]["journal"] = []


def money(v):
    return f"{v:,.0f}"


VOUCHERS = {
    "v1": dict(title="股东投资款到账", doc="银行进账单", issuer="城东商业银行", items=[("付款人", "陈某等三位股东"), ("摘要", "投资款"), ("金额", "{capital}")],
               lines=[("银行存款", "debit", "capital"), ("实收资本", "credit", "capital")], concept="accounting_eq"),
    "v2": dict(title="购入办公电脑", doc="采购发票与付款回单", issuer="明远电子", items=[("品名", "笔记本电脑 6 台"), ("合计", "{laptops}"), ("付款方式", "银行转账")],
               lines=[("固定资产", "debit", "laptops"), ("银行存款", "credit", "laptops")], concept="accounting_eq"),
    "v3": dict(title="预付全年房租", doc="租赁合同与付款回单", issuer="云栖园物业", items=[("租期", "12 个月（11 月起）"), ("合计", "{rent}"), ("付款方式", "银行转账，一次付清")],
               lines=[("预付账款", "debit", "rent"), ("银行存款", "credit", "rent")], concept="accrual"),
    "v4": dict(title="取得短期借款", doc="借款合同与入账通知", issuer="城东商业银行", items=[("期限", "6 个月"), ("金额", "{loan}"), ("年利率", "4.2%")],
               lines=[("银行存款", "debit", "loan"), ("短期借款", "credit", "loan")], concept="accounting_eq"),
    "v5": dict(title="完成首个软件项目", doc="验收单与开票记录", issuer="客户：禾丰农业", items=[("项目", "农场管理小程序"), ("验收", "已通过"), ("金额", "{sales}"), ("收款", "尚未收到")],
               lines=[("应收账款", "debit", "sales"), ("主营业务收入", "credit", "sales")], concept="accrual"),
    "v6": dict(title="购买办公用品", doc="购物小票", issuer="文具店", items=[("品名", "打印纸、白板笔等"), ("金额", "{office}"), ("付款方式", "银行卡")],
               lines=[("管理费用", "debit", "office"), ("银行存款", "credit", "office")], concept="accounting_eq"),
    "v7": dict(title="收回部分项目款", doc="银行进账单", issuer="城东商业银行", items=[("付款人", "禾丰农业"), ("摘要", "项目首期款"), ("金额", "{collected}")],
               lines=[("银行存款", "debit", "collected"), ("应收账款", "credit", "collected")], concept="accrual"),
    "v8": dict(title="计提本月工资", doc="工资计算表", issuer="青禾科技人事", items=[("人数", "5 人"), ("应发合计", "{salary}"), ("发放日", "下月 10 日")],
               lines=[("管理费用", "debit", "salary"), ("应付职工薪酬", "credit", "salary")], concept="accrual"),
    "v9": dict(title="摊销本月房租", doc="费用摊销表", issuer="青禾科技财务", items=[("预付总额", "{rent}"), ("本月摊销", "{rent_month}")],
               lines=[("管理费用", "debit", "rent_month"), ("预付账款", "credit", "rent_month")], concept="accrual"),
    "v10": dict(title="计提电脑折旧", doc="折旧计算表", issuer="青禾科技财务", items=[("原值", "{laptops}"), ("年限", "4 年，直线法，无残值"), ("本月折旧", "{depr}")],
                lines=[("管理费用", "debit", "depr"), ("累计折旧", "credit", "depr")], concept="accrual"),
}


def balances(journal):
    totals = {}
    for entry in journal:
        for account, side, amount in entry["lines"]:
            totals.setdefault(account, [0, 0])[0 if side == "debit" else 1] += amount
    return totals


def equation(state):
    """按已过账分录重算会计恒等式；利润计入所有者权益。"""
    b = balances(state["data"]["journal"])
    net = lambda a: b.get(a, [0, 0])[0] - b.get(a, [0, 0])[1]  # noqa: E731
    assets = sum(net(a) for a, k in ACCOUNTS.items() if k in ("asset", "contra"))
    liabilities = -sum(net(a) for a, k in ACCOUNTS.items() if k == "liability")
    profit = -sum(net(a) for a, k in ACCOUNTS.items() if k in ("revenue", "expense"))
    equity = -net("实收资本") + profit
    state["vars"].update(assets=round(assets / 1e4, 2), liabilities=round(liabilities / 1e4, 2),
                         equity=round(equity / 1e4, 2), month_profit=round(profit / 1e4, 2))


def trial_table(state):
    b = balances(state["data"]["journal"])
    rows, dr, cr = [], 0, 0
    for account in ACCOUNTS:
        if account not in b:
            continue
        net = b[account][0] - b[account][1]
        rows.append([account, ELEMENT[ACCOUNTS[account]], money(net) if net > 0 else "", money(-net) if net < 0 else ""])
        dr += max(net, 0)
        cr += max(-net, 0)
    rows.append(["合计", "", money(dr), money(cr)])
    return dict(kind="table", title="试算平衡表（期末余额，元）", columns=["科目", "要素", "借方余额", "贷方余额"], rows=rows)


def ledger(mode, pkg, sid, scene, state, payload):
    d = state["data"]
    voucher = VOUCHERS[scene["voucher"]]
    if mode == "view":
        items = [[k, money(d[v[1:-1]]) + " 元" if v.startswith("{") else v] for k, v in voucher["items"]]
        return dict(doc=dict(title=voucher["doc"], issuer=voucher["issuer"], items=items, no=scene["voucher"].upper(),
                             stamp="实训样票 · 非真实票据"),
                    accounts=[dict(name=a, element=ELEMENT[k]) for a, k in ACCOUNTS.items()],
                    journal=[dict(no=e["no"], title=e["title"], lines=[[a, s, money(v)] for a, s, v in e["lines"]]) for e in d["journal"]],
                    trial=trial_table(state) if d["journal"] else None, voucher_title=voucher["title"])
    raw = payload.get("lines") or []
    try:
        lines = [(str(l["account"]), str(l["side"]), round(float(l["amount"]))) for l in raw if l.get("account")]
    except (KeyError, TypeError, ValueError):
        raise ActError("分录里有无效的金额。") from None
    if not lines:
        raise ActError("请至少填写一借一贷两行分录。")
    if any(a not in ACCOUNTS or s not in ("debit", "credit") or v <= 0 for a, s, v in lines):
        raise ActError("请为每一行选择科目、借贷方向，并填写正数金额。")
    debit = sum(v for _, s, v in lines if s == "debit")
    credit = sum(v for _, s, v in lines if s == "credit")
    if debit != credit:
        raise ActError(f"借贷不平衡：借方 {money(debit)}，贷方 {money(credit)}。有借必有贷，借贷必相等。", "PRACTICE_UNBALANCED")
    expected = sorted((a, s, d[k]) for a, s, k in voucher["lines"])
    got = sorted(lines)
    ok = got == expected
    first = state["attempts"][sid] == 1
    if first:
        concept_result(state, voucher["concept"], ok)
    if not ok:
        tag, text = diagnose(expected, got, scene["voucher"])
        state["mistakes"][tag] = state["mistakes"].get(tag, 0) + 1
        state["vars"]["errors"] = state["vars"].get("errors", 0) + 1
        if state["attempts"][sid] < 3:
            return dict(retry=True, feedback=dict(tone="bad", title="分录还不对", text=text, concept=voucher["concept"]))
    entry = dict(no=scene["voucher"].upper(), title=voucher["title"], lines=[list(x) for x in expected])
    d["journal"].append(entry)
    equation(state)
    log(state, sid, scene, action="ledger", correct=ok, first_try=ok and first, quality="good" if ok and first else "ok" if ok else "poor",
        moment=None if ok and first else f"{voucher['title']}：" + ("经提示后改正。" if ok else "三次未通过，已按正确分录过账。"),
        concept=voucher["concept"], tone="good" if ok else "warn")
    shown = "；".join(f"{'借' if s == 'debit' else '贷'}：{a} {money(v)}" for a, s, v in expected)
    return dict(feedback=dict(tone="good" if ok else "warn", title="过账成功" if ok else "已按正确分录过账",
                              text=("恒等式两边同时变化了。" if ok else "正确分录：" + shown), concept=voucher["concept"]),
                detail=dict(entry=entry, equation=dict(assets=state["vars"]["assets"], liabilities=state["vars"]["liabilities"],
                                                       equity=state["vars"]["equity"])))


def diagnose(expected, got, voucher):
    exp_accounts = {a: s for a, s, _ in expected}
    for a, s, v in got:
        if a not in exp_accounts:
            kind = ACCOUNTS[a]
            if voucher == "v3" and a == "管理费用":
                return "accrual_prepaid", "按权责发生制，全年房租在付款时还没有被“耗用”：它先是一项资产（预付账款），再按月摊销进费用。"
            if voucher == "v5" and a == "银行存款":
                return "accrual_revenue", "项目已验收、收入已实现，但钱还没到账：先确认一项债权（应收账款），而不是银行存款。"
            if voucher == "v8" and a == "银行存款":
                return "accrual_salary", "工资下月才发：本月的费用已经发生，同时形成一项负债（应付职工薪酬），银行存款此时没有变化。"
            right = next((x for x in exp_accounts if ACCOUNTS[x] != kind), None)
            return "element", (f"“{a}”属于{ELEMENT[kind]}。想一想：这笔业务让哪一类会计要素发生了变化？"
                               + (f"其中一方应当是{ELEMENT[ACCOUNTS[right]]}类科目。" if right else ""))
    for a, s, v in got:
        if exp_accounts.get(a) and exp_accounts[a] != s:
            kind = ELEMENT[ACCOUNTS[a]]
            return "direction", f"“{a}”的方向反了。{kind}类科目增加记{'借方' if ACCOUNTS[a] in ('asset', 'expense') else '贷方'}，减少记相反方向。"
    return "amount", "科目和方向都对了，检查一下金额：凭证上的数字是否需要换算（例如按月摊销）？"


def numeric_trial(mode, pkg, sid, scene, state, payload):
    from ..yinqing import numeric
    result = numeric(mode, pkg, sid, scene, state, payload)
    if mode == "view":
        result["viz"] = [trial_table(state)]
    return result


def inflate(state):
    d = state["data"]
    d["journal"].append(dict(no="X1", title="提前确认的下月合同", lines=[["应收账款", "debit", 200_000], ["主营业务收入", "credit", 200_000]]))
    equation(state)


def story_ext(mode, pkg, sid, scene, state, payload):
    from ..yinqing import story
    result = story(mode, pkg, sid, scene, state, payload)
    if mode == "act":
        choice = payload.get("choice")
        if sid == "pressure" and choice == "comply":
            inflate(state)
        if sid == "audit" and choice == "correct":
            state["data"]["journal"] = [e for e in state["data"]["journal"] if e["no"] != "X1"]
            equation(state)
    else:
        result["viz"] = [trial_table(state)] if sid in ("audit", "closing") else []
    return result


def dims(state):
    mistakes = sum(state["mistakes"].values())
    first = sum(1 for e in state["log"] if e.get("action") == "ledger" and e.get("first_try"))
    result = clamp(first * 10, 0, 100)
    risk = 100 - (55 if "inflated" in state["flags"] else 0) + (25 if "corrected" in state["flags"] else 0) - min(30, mistakes * 3)
    return dict(result=result, risk=clamp(risk, 0, 100))


def L(role, text):
    return (role, text)


def voucher_scene(no, chapter, nxt, hints=()):
    return dict(type="ledger", voucher=no, chapter=chapter, title=VOUCHERS[no]["title"], concept=VOUCHERS[no]["concept"],
                hints=list(hints), next=nxt)


SCENES = {
    "intro": dict(type="story", chapter="c1", title="一间刚刷完漆的办公室", lines=[
        L("narrator", "11 月 1 日，青禾科技在云栖园挂牌。五个人、六台电脑，还有一个空白的账簿。"),
        L("chen", "我们是做软件的，账的事我不懂。下个月投资人要来看报表，拜托你了。"),
        L("lin", "别紧张。每一张原始凭证，你都先问自己两个问题：哪些会计要素变了？变多了还是变少了？")],
        choices=[dict(id="ready", label="开始编制第一张凭证")], next="v1"),
    "v1": voucher_scene("v1", "c1", "v2", ["股东投入的钱，让公司多了什么？又让谁的权益增加了？"]),
    "v2": voucher_scene("v2", "c1", "v3", ["一种资产换成了另一种资产，总资产变了吗？"]),
    "v3": voucher_scene("v3", "c1", "v4", ["付款时，这 12 个月的房子你已经用掉了吗？", "还没被耗用的支出，是资产还是费用？"]),
    "v4": voucher_scene("v4", "c1", "v5", ["借来的钱要还：它形成了哪一类要素？"]),
    "v5": voucher_scene("v5", "c2", "pressure", ["项目已验收：收入实现了吗？", "钱没收到，公司拥有的是什么权利？"]),
    "pressure": dict(type="story", chapter="c2", title="陈总的请求", lines=[
        L("chen", "我看了一下，这个月利润有点难看。我们下个月要和明德签一个 20 万的单子，基本稳了——能不能先记成这个月的收入？"),
        L("chen", "投资人只看这一次，下个月再调回来就行。")],
        choices=[
            dict(id="refuse", label="解释收入确认原则，坚持不提前确认", quality="good", tag="原则",
                 result="陈总沉默了一会儿：“好吧，你说得对。那我们把真实的进展讲清楚。”", flags=["honest"],
                 moment="拒绝提前确认收入：收入在履约义务完成时确认，而不是签约前。"),
            dict(id="ask_lin", label="先去问林姐怎么处理", quality="good", tag="请教",
                 result="林姐说：“合同还没签、服务还没提供，这笔收入就不存在。可以在报表附注里说明在谈的项目。”", flags=["honest"],
                 moment="遇到压力时请教主管，用报表附注而不是虚增收入来沟通。"),
            dict(id="comply", label="先按陈总说的记上", quality="poor", tag="妥协", flags=["inflated"],
                 result="你记了一笔 20 万元的应收账款和收入。账面利润好看了。", moment="按要求提前确认了未实现的收入。")],
        next="v6"),
    "v6": voucher_scene("v6", "c2", "v7", ["办公用品买来就用掉了：这是资产还是费用？"]),
    "v7": voucher_scene("v7", "c2", "v8", ["收到钱的同时，哪一项债权减少了？"]),
    "v8": voucher_scene("v8", "c3", "v9", ["本月员工已经工作了：费用发生了吗？", "工资还没发，公司欠着谁？"]),
    "v9": voucher_scene("v9", "c3", "v10", ["每个月用掉 1/12 的房子。"]),
    "v10": voucher_scene("v10", "c3", "q_accrual", ["原值 ÷ 48 个月。", "折旧不直接冲减固定资产，而是记在它的备抵科目。"]),
    "q_accrual": dict(type="quiz", chapter="c3", title="为什么不是一次记完？", concept="accrual",
                      question="青禾科技 11 月一次付清了全年房租，为什么 11 月只把其中 1/12 记为费用？",
                      options=["因为现金流量表只记一个月", "按权责发生制，费用在受益期间确认，未耗用的部分仍是资产",
                               "因为税法规定房租必须分月扣除"], answer=1,
                      explain="权责发生制按“归属期间”而不是“付款时间”确认收入与费用。全年房租付出去时，未来 11 个月的使用权还在公司手里，所以先是预付账款（资产）。",
                      moment="理解了权责发生制：费用按受益期间确认。", next="profit"),
    "profit": dict(type="numeric_trial", chapter="c3", title="本月赚了多少？", concept="accounting_eq", key="profit",
                   prompt="根据你过账后的试算平衡表，计算青禾科技 11 月的净利润（万元，保留两位小数；不考虑所得税）。如果你提前确认过合同收入，请按真实发生的业务计算。",
                   unit="万元", tolerance=.011, relative=False, digits=2,
                   retry="净利润 = 收入 − 费用。只用损益类科目（主营业务收入、管理费用）。",
                   explain="真实净利润为 {profit:.2f} 万元。注意：工资和房租摊销虽然没有付现金，却是本月的费用；收回的货款是现金流入，却不是收入。",
                   hints=["只看收入和费用科目。", "收入 − 办公用品 − 工资 − 房租摊销 − 折旧。"], next=[
                       dict(when=dict(flag="inflated"), to="audit"), dict(to="closing")]),
    "audit": dict(type="story", chapter="c4", title="王老师的抽凭", lines=[
        L("wang", "我抽到一笔 20 万元的收入，没有合同，也没有验收单。这笔收入的依据是什么？"),
        L("lin", "（低声）现在改，还来得及。")],
        choices=[dict(id="correct", label="说明情况，冲回这笔收入", quality="ok", flags=["corrected"], tag="更正",
                      result="你冲回了这笔分录，并在附注里说明了在谈项目。王老师在底稿上写下：“已调整。”",
                      moment="审计发现问题后主动更正：差错更正比掩盖代价小得多。"),
                 dict(id="insist", label="坚持这是“基本确定”的收入", quality="poor", flags=["insisted"], tag="坚持",
                      result="王老师合上了文件夹：“那我只能出具保留意见。”", moment="坚持虚增的收入，审计出具了保留意见。")],
        next="closing"),
    "closing": dict(type="story", chapter="c4", title="月末结账", lines=[
        L("narrator", "试算平衡表借贷相等。资产 {assets:.2f} 万元 = 负债 {liabilities:.2f} 万元 + 所有者权益 {equity:.2f} 万元。"),
        L("lin", "第一个月就这样过来了。说说你的体会？")], next="reflect"),
    "reflect": dict(type="reflect", chapter="c4", title="写给下一位实习生", min=40,
                    prompt="这一个月里，哪一张凭证让你最犹豫？请用“权责发生制”或“会计恒等式”解释它应该怎样记，以及记错会让报表哪一项失真。",
                    next="end"),
    "end": dict(type="end", chapter="c4", title="结局"),
}

SPEC = dict(
    id="startup-ledger", engine="ledger", discipline="会计学", form="账务实训", minutes=40, people="单人",
    title="初创公司的第一个月", subtitle="青禾科技 · 十张凭证",
    summary="青禾科技刚成立：从股东投资到计提工资，你要逐张编制记账凭证、过账、试算平衡。创始人还会请你“帮个忙”。",
    cover="ledger", prerequisites=["accounting_eq"], concepts=["accounting_eq", "accrual"],
    roles=ROLES,
    vars=dict(assets=dict(label="资产", unit="万元", initial=0.0, good="none"),
              liabilities=dict(label="负债", unit="万元", initial=0.0, good="none"),
              equity=dict(label="所有者权益", unit="万元", initial=0.0, good="none"),
              month_profit=dict(label="本月利润", unit="万元", initial=0.0, good="none"),
              errors=dict(label="差错次数", unit="次", initial=0, good="down")),
    labels=dict(inflated="提前确认了收入", honest="坚持真实确认", corrected="主动更正", insisted="坚持虚增"),
    params=dict(hint_limit=dict(label="提示上限（0 为不限）", value=0, min=0, max=20),
                hints_cost=dict(label="提示计入理论运用扣分", value=False),
                standard=dict(label="会计准则", value="enterprise", options=[("enterprise", "企业会计准则"), ("small", "小企业会计准则")])),
    rubric=dict(result=.4, decision=.2, risk=.2, theory=.2),
    chapters=[dict(id="c1", title="第一章 · 开张"), dict(id="c2", title="第二章 · 第一笔收入"),
              dict(id="c3", title="第三章 · 月末计提"), dict(id="c4", title="第四章 · 结账与审计")],
    start="intro", scenes=SCENES,
    endings=[
        dict(id="qualified", title="保留意见", tone="bad", when=dict(flag="insisted"),
             text="审计出具了保留意见，投资人暂缓了下一轮。一笔提前确认的收入，换来的是整份报表的可信度。"),
        dict(id="adjusted", title="审计调整", tone="warn", when=dict(flag="corrected"),
             text="差错被发现并更正了。报表最终是真实的，但你多了一次艰难的解释。"),
        dict(id="rework", title="账要重做", tone="warn", when=dict(var="errors", gte=8),
             text="错误太多，林姐决定和你一起把这个月重做一遍。"),
        dict(id="clean", title="账实相符", tone="good", when=None,
             text="十张凭证、一张平衡的试算表、一份真实的利润表。陈总把报表直接发给了投资人。"),
    ],
)

PACKAGE = Package(SPEC, handlers=dict(ledger=ledger, numeric_trial=numeric_trial, story=story_ext), setup=setup, dims=dims)
