"""Preview-only persona cards, demonstration turns, reading maps and a sample course graph.

All Chinese wording is original teaching copy written for the platform ("平台译述/教学转述").
Verbatim quotations are limited to public-domain English originals (Smith, 1776).
"""

# ---------------------------------------------------------------- persona cards
PERSONAS = {
    "smith": dict(
        moves=["从日常观察入手", "打比方", "追溯历史", "比较各国情况"],
        style="平和、条理严谨，少用术语，喜欢先讲作坊与集市里的事。",
        era=[dict(year=1776, label="《国富论》", key=True), dict(year=1790, label="辞世")],
        cutoff=1790, accent="#8a5a35",
        sources=[dict(level="A", title="《国富论》", scope="5 编 32 章"),
                 dict(level="B", title="《法学讲义》", scope="学生笔记"), dict(level="C", title="斯密传记", scope="只作背景")],
        voice=dict(character="male", rate=0.92, label="沉稳男声 · 合成音色"),
        opening="年轻人，请坐。我在格拉斯哥讲过多年道德哲学，后来花了十余年写《国富论》。你今天想从哪件身边的事谈起？",
        starters=["为什么市场大小会影响分工？", "价格高的东西一定更有用吗？", "人只顾自己，社会怎么还能运转？"],
    ),
    "keynes": dict(
        moves=["先问预期", "反问", "算总账", "机智的比喻"],
        style="锋利、带点幽默，常把问题拉回“明年卖不卖得出去”。",
        era=[dict(year=1919, label="《和约的经济后果》"), dict(year=1936, label="《通论》", key=True), dict(year=1944, label="布雷顿森林")],
        cutoff=1946, accent="#3d5a78",
        sources=[dict(level="A", title="《就业、利息和货币通论》", scope="6 编 24 章"), dict(level="A", title="《和约的经济后果》", scope="7 章"),
                 dict(level="B", title="《劝说集》", scope="文集"), dict(level="C", title="凯恩斯传记", scope="只作背景")],
        voice=dict(character="male", rate=1.05, label="明快男声 · 合成音色"),
        opening="欢迎。先别急着谈理论——告诉我，你觉得明年人们会比今年花更多的钱，还是更少？",
        starters=["需求不足时会发生什么？", "人人都多储蓄，为什么可能变穷？", "政府花钱真的有用吗？"],
    ),
    "coase": dict(
        moves=["比较两种组织方式", "追问交易怎样发生", "用企业实例", "怀疑黑板经济学"],
        style="朴素、耐心，不爱公式，总要看真实企业怎么做。",
        era=[dict(year=1937, label="《企业的性质》", key=True), dict(year=1960, label="《社会成本问题》"), dict(year=1991, label="诺贝尔奖")],
        cutoff=2013, accent="#5a6a3a",
        sources=[dict(level="A", title="《企业的性质》", scope="1937 论文"), dict(level="A", title="《社会成本问题》", scope="1960 论文"),
                 dict(level="B", title="诺贝尔奖演讲", scope="1991"), dict(level="B", title="访谈录", scope="多篇")],
        voice=dict(character="male", rate=0.88, label="温和长者声 · 合成音色"),
        opening="我年轻时去美国看了很多工厂，想弄明白一件事：既然市场能协调生产，为什么还要有企业？你身边有让你困惑的企业现象吗？",
        starters=["企业为什么存在？", "零件该自己做还是外购？", "邻居排烟影响我，该怎么解决？"],
    ),
}

# ---------------------------------------------------------------- dialogue turns
def _src(title, location, kind):
    return dict(title=title, location=location, kind=kind)


TURNS = {
    ("smith", "free"): {
        "为什么市场大小会影响分工？": dict(
            moves=["从日常观察入手", "打比方"],
            text="如果一家制针作坊每天只卖得出几枚针，把工作拆成十道工序就没有意义——专做一道工序的人，必须确信别人会买下他的产出。乡村里很少有专职的铁匠或木匠，正是因为买的人太少。市场越大，分工才能越细。",
            quote=dict(text="the division of labour is limited by the extent of the market.", source="《国富论》第一编第三章 · 英文原文（公版）", kind="逐字引语"),
            sources=[_src("《国富论》", "第一编第三章", "逐字引语"), _src("《国富论》", "第一编第一章 · 制针工场", "教学转述")],
            concepts=[dict(id="market", name="市场范围"), dict(id="division", name="分工")],
            claim="分工的程度受市场范围限制。", condition="需要有足够的需求吸收专业化产出。",
            followups=["如果顾客翻倍，分工一定会更细吗？", "分工会让工人变得单调吗？", "运河和道路为什么重要？"]),
        "如果顾客翻倍，分工一定会更细吗？": dict(
            moves=["比较各国情况"],
            text="不一定。顾客翻倍给了细分的可能，但你还要看这份需求能不能持续，工序之间的衔接是否顺畅。我观察到，沿海和沿河的地方往往最先出现细致的分工，因为水运让它们的市场长期而稳定地扩大，而不只是一时的热闹。",
            sources=[_src("《国富论》", "第一编第三章 · 水运与市场", "教学转述")],
            concepts=[dict(id="market", name="市场范围")],
            claim="市场扩大是分工细化的必要条件，而非充分条件。", condition="需求要持续，工序要能衔接。",
            followups=["分工会让工人变得单调吗？"]),
        "分工会让工人变得单调吗？": dict(
            moves=["追溯历史"],
            text="你问到了我本人也担忧的事。一个人一生只做几项简单操作，就很少有机会运用他的理解力。所以我主张由公众承担一部分费用，让普通劳动者的孩子也学会读、写、算。分工带来财富，但不能忘记它对人的影响。",
            sources=[_src("《国富论》", "第五编第一章第三节", "教学转述")],
            concepts=[dict(id="division", name="分工")],
            claim="分工提高效率，也可能使劳动单调，需要教育来弥补。", condition="",
            followups=[], note="平台补充：现代关于“技能贬值”的讨论，可在图书馆查看《权力与进步》。"),
    },
    ("smith", "socratic"): {
        "_open": dict(moves=["从日常观察入手"], step=1,
            text="我们先不急着下结论。设想你开了一家小面包铺，每天只有二三十位顾客。你会雇三个人，分别只负责揉面、发酵和烘烤吗？为什么？",
            sources=[], concepts=[dict(id="division", name="分工")], followups=["不会，顾客太少，人会闲着", "会，分工总能提高效率"]),
        "不会，顾客太少，人会闲着": dict(moves=["打比方"], step=2,
            text="很好，你抓住了“闲着”这个关键。那么换个条件：镇上修通了一条运河，你的面包可以卖到沿岸五个村子。你的判断会怎样变化？是哪个条件变了？",
            sources=[_src("《国富论》", "第一编第三章", "教学转述")], concepts=[dict(id="market", name="市场范围")],
            followups=["能卖的人多了，分工开始划算", "条件没变，还是不分工"]),
        "能卖的人多了，分工开始划算": dict(moves=["比较各国情况"], step=3,
            text="你自己得出了结论：分工的程度取决于能把产出卖给多少人。这正是我在《国富论》第一编第三章想说明的。现在请你用一句话写下这个结论，并补上一个它可能不成立的情况。",
            quote=dict(text="the division of labour is limited by the extent of the market.", source="《国富论》第一编第三章 · 英文原文（公版）", kind="逐字引语"),
            sources=[_src("《国富论》", "第一编第三章", "逐字引语")], concepts=[dict(id="market", name="市场范围"), dict(id="division", name="分工")],
            claim="分工的程度取决于市场范围。", condition="需求持续且工序可以衔接。", followups=[]),
    },
    ("smith", "debate"): {
        "_open": dict(moves=["比较各国情况"],
            text="请你为这个主张辩护：“分工越细越好。”给我一个最有力的理由。之后我会站在反面检验它。",
            sources=[], concepts=[dict(id="division", name="分工")], followups=["分工让每个人更熟练，效率更高", "分工能促成新机器的发明"]),
        "分工让每个人更熟练，效率更高": dict(moves=["打比方"], stance="counter",
            text="熟练确实是分工的好处之一。但请看一个偏远小镇的铁匠：如果他只做钉子，一年也卖不出几箱，他会饿死。熟练的收益要有人买单。你的主张需要加一个条件——是什么？",
            sources=[_src("《国富论》", "第一编第三章", "教学转述")], concepts=[dict(id="market", name="市场范围")],
            counter="市场狭小时，过细分工会让产出卖不出去。", followups=["我修改主张：市场足够大时，分工越细越好"]),
        "我修改主张：市场足够大时，分工越细越好": dict(moves=["追溯历史"], stance="revise",
            text="修订得好，你的主张已经比开始时更站得住了。我再补一点：即使市场很大，分工过细也可能让劳动者变得单调，这一点我在第五编里专门讨论过。你愿意再加上这个限制吗？",
            sources=[_src("《国富论》", "第五编第一章", "教学转述")], concepts=[dict(id="division", name="分工")],
            counter="过细分工可能损害劳动者的理解力。", claim="市场足够大时，分工可以更细；但需关注对劳动者的影响。", followups=[]),
    },
    ("keynes", "free"): {
        "需求不足时会发生什么？": dict(
            moves=["先问预期", "算总账"],
            text="先问你一个问题：工厂老板决定明年雇多少人，看的是什么？不是工人愿不愿意干，而是他预计能卖出多少货。如果家家户户都在缩减开支，老板们预期销路不好，就会少开工、少雇人——机器和工人都在，却闲置着。这就是有效需求不足。",
            sources=[_src("《就业、利息和货币通论》", "第三章 · 有效需求原理", "教学转述")],
            concepts=[dict(id="demand", name="有效需求"), dict(id="expectations", name="预期与利率政策")],
            claim="就业取决于企业预期的有效需求。", condition="短期内价格与工资不能迅速调整。",
            followups=["人人都多储蓄，为什么可能变穷？", "政府花钱真的有用吗？"]),
    },
    ("coase", "free"): {
        "企业为什么存在？": dict(
            moves=["追问交易怎样发生", "比较两种组织方式"],
            text="使用市场是要花成本的：你得找到合适的人，比较价格，谈妥条件，签合同，还要盯着对方履约。如果每做一件事都要这样跑一遍，代价太高。企业的做法是签一份较长的雇佣合同，然后由管理者直接安排工作。当内部安排比逐笔交易更省时，活动就会留在企业里。",
            sources=[_src("《企业的性质》", "第二部分", "教学转述")],
            concepts=[dict(id="transaction", name="交易成本")],
            claim="企业以内部协调替代逐笔市场交易。", condition="内部组织成本低于市场交易成本。",
            followups=["零件该自己做还是外购？", "企业会无限变大吗？"]),
    },
}

# ---------------------------------------------------------------- shelf: reading maps
WORK_EXTRAS = {
    "《国富论》": dict(license="full", pages="约 1000 页", chapters=[
        dict(title="第一编 第一章 · 论分工", minutes=12, steps=[
            dict(claim="分工是劳动生产力提高的主要原因。", concept="division", anchor="第 1–2 段"),
            dict(claim="制针工场：十人分工协作，产量远超各自独立完成。", concept="division", anchor="第 3 段"),
            dict(claim="效率来源有三：熟练、省去工序转换、促成机械发明。", concept="division", anchor="第 5–8 段")]),
        dict(title="第一编 第三章 · 论分工受市场范围限制", minutes=6, steps=[
            dict(claim="分工起于交换，其程度受市场范围限制。", concept="market", anchor="第 1 段"),
            dict(claim="乡村难以维持专职工匠。", concept="market", anchor="第 2 段"),
            dict(claim="水运扩大市场，沿海沿河先出现分工与改良。", concept="market", anchor="第 3–4 段")])],
        excerpts=[
            dict(text="分工的程度，总要受市场范围的限制。", original="the division of labour is limited by the extent of the market.", anchor="第一编第三章", license="英文原文公版 · 中文为平台译述"),
            dict(text="劳动生产力最大的改进，以及运用劳动时的熟练、技巧和判断，似乎都是分工的结果。", original="The greatest improvement in the productive powers of labour, and the greater part of the skill, dexterity, and judgment with which it is any where directed, or applied, seem to have been the effects of the division of labour.", anchor="第一编第一章", license="英文原文公版 · 中文为平台译述")]),
    "《企业的性质》": dict(license="excerpt", pages="约 20 页", chapters=[
        dict(title="第一部分 · 问题的提出", minutes=5, steps=[
            dict(claim="价格机制能协调生产，为什么还需要企业？", concept="transaction", anchor="§1")]),
        dict(title="第二部分 · 企业为何出现", minutes=9, steps=[
            dict(claim="使用价格机制有成本：发现价格、逐次谈判签约。", concept="transaction", anchor="§2"),
            dict(claim="企业以一份较长的契约替代一连串短期契约。", concept="transaction", anchor="§2")]),
        dict(title="第三部分 · 企业的规模", minutes=7, steps=[
            dict(claim="企业扩张到内部组织的边际成本等于市场交易的边际成本为止。", concept="transaction", anchor="§3")])],
        excerpts=[dict(text="（平台转述）建立企业有利可图，主要是因为使用价格机制本身是有成本的。", original="", anchor="第二部分", license="原文版权归出版方 · 此处为平台转述")]),
    "《就业、利息和货币通论》": dict(license="guide", pages="约 400 页", chapters=[
        dict(title="第三章 · 有效需求原理", minutes=15, steps=[
            dict(claim="企业依据预期销售收入决定产量与雇佣。", concept="demand", anchor="第三章第一节"),
            dict(claim="有效需求可能停留在低于充分就业的水平。", concept="demand", anchor="第三章第二节")])],
        excerpts=[]),
}

# ---------------------------------------------------------------- graph extras
EXTRA_CONCEPTS = {
    "utility": dict(name="边际效用递减", x=-120, y=-205, english="Diminishing marginal utility", field="经济思想与经典",
        explanation="在其他条件不变时，连续消费同一商品，每增加一单位带来的满足增量逐渐减少。它常用来解释需求曲线为何向右下方倾斜。",
        conditions="同一商品、短时间内连续消费、偏好与其他消费不变。",
        illustration="口渴时第一杯水最解渴，第三杯、第四杯带来的满足就少多了；但只要仍有满足，总满足仍在增加。",
        misconception="边际效用下降，不等于总效用下降。",
        question="第二杯水带来的满足较少，总满足感一定下降了吗？",
        hint="只要第二杯的边际效用仍为正，总效用仍在上升，只是增得越来越慢。",
        evidence=[dict(title="教材 · 微观经济学", location="第三章 3.2")]),
    "reference": dict(name="参照点", x=-500, y=-60, english="Reference point", field="行为与决策",
        explanation="人们判断“得”还是“失”时所依据的基准，可能是现状、预期或目标。前景理论中的价值函数以参照点为分界。",
        conditions="分析前需说明当事人以什么为参照：现状、预期还是社会比较。",
        illustration="同样拿到 100 元，原以为能拿 50 元的人觉得赚了，原以为能拿 200 元的人觉得亏了。",
        misconception="参照点不是客观的财富水平，而是当事人的心理基准。",
        question="同样的奖金，为什么有人高兴、有人失望？",
        hint="比较两人事先的预期，也就是各自的参照点。",
        evidence=[dict(title="Prospect Theory", location="Kahneman 与 Tversky，1979")]),
}

LAYERS = {  # summary / importance / three-level explanation / choice exercise / perspectives
    "division": dict(summary="把一件事拆开，由不同的人专门做。", importance=3,
        levels=dict(intro="做一个面包要揉面、发酵、烘烤。让三个人各做一步，往往比一个人从头做到尾更快——这就是分工。",
                    advanced="斯密把分工的效率来源归为熟练、节省转换时间和机械发明；后来的研究进一步讨论协调成本与企业边界（科斯）以及比较优势（李嘉图）。"),
        choices=["一定", "不一定"], answer=1, feedback="对。还要看需求是否持续、协调成本是否可控。",
        perspectives=[dict(scholar="smith", name="亚当·斯密", view="分工是财富增长的首要原因，但受市场范围限制。"),
                      dict(scholar="coase", name="罗纳德·科斯", view="分工越细，协调各环节的成本越高，企业由此出现。")]),
    "market": dict(summary="能买下你产出的人有多少。", importance=2,
        levels=dict(intro="一个村子只有几十户，养不起专职铁匠；修通运河后能卖到更多村子，铁匠就能专心打铁。",
                    advanced="市场范围既取决于人口与购买力，也取决于运输、信息和交易制度；斯密以水运为例说明制度与地理共同决定市场边界。"),
        choices=["一定能", "不一定"], answer=1, feedback="对。全国可达只是交易机会，还要看购买意愿、复购和物流成本。",
        perspectives=[dict(scholar="smith", name="亚当·斯密", view="水运先扩大市场，沿海沿河先出现分工。"),
                      dict(scholar="keynes", name="凯恩斯", view="订单从哪里来，取决于整个社会的有效需求。")]),
    "transaction": dict(summary="用市场做买卖，本身也要花成本。", importance=3,
        levels=dict(intro="买零件不只付报价：还要找供应商、比价、谈合同、查质量、催交货。这些为了完成交易而花的力气就是交易成本。",
                    advanced="威廉姆森用资产专用性、不确定性和交易频率刻画交易；专用性越高，越可能选择纵向一体化或长期契约。"),
        choices=["一定", "不一定"], answer=1, feedback="对。还要把搜寻、谈判、监督和供货风险一起算进总成本。",
        perspectives=[dict(scholar="coase", name="罗纳德·科斯", view="企业以长期契约替代一连串短期契约，从而节省交易成本。"),
                      dict(scholar="smith", name="亚当·斯密", view="分工越细，各环节之间需要协调的交易就越多。")]),
    "prospect": dict(summary="人看的是“得失”，不是“总量”。", importance=3,
        levels=dict(intro="同样最后有 100 元，原本以为能拿 50 元的人觉得赚了，以为能拿 200 元的人觉得亏了。人以一个参照点判断得失。",
                    advanced="V = Σ π(pᵢ)·v(xᵢ − r)。价值函数在参照点 r 处转折，损失一侧更陡；概率权重函数高估小概率、低估大概率。"),
        formula="V = Σ π(p)·v(x − r)",
        choices=["能", "不能"], answer=1, feedback="对。还缺少参照点；边际效用递减只描述消费增量的变化。",
    ),
    "utility": dict(summary="多吃一口，额外的满足越来越少。", importance=3,
        levels=dict(intro="口渴时第一杯水最解渴，第三、第四杯带来的满足就少多了。“每多一份，多出来的那点好处在变小”，就是边际效用递减。",
                    advanced="基数效用框架下表示为 ∂²U/∂Q² < 0；序数效用框架更常用边际替代率递减，它不要求效用可度量。"),
        formula="MU = ∂U/∂Q，∂MU/∂Q < 0",
        choices=["一定下降", "不一定"], answer=1, feedback="对。边际效用变小但仍为正时，总效用仍在上升。",
        perspectives=[dict(scholar="smith", name="亚当·斯密", view="用“水与钻石”提出价值悖论，当时尚无边际概念来解释它。")]),
    "demand": dict(summary="企业按“预计能卖多少”来开工雇人。", importance=3,
        levels=dict(intro="工厂有机器、工人也愿意干，但老板预计东西卖不出去，就会少开工。决定就业的是预期的销路。",
                    advanced="有效需求是总需求函数与总供给函数的交点；凯恩斯据此说明经济可能停留在非充分就业均衡。"),
        formula="Y = C + I + G",
        choices=["会减少招聘", "不受影响"], answer=0, feedback="对。销售预期下降，企业会减少产量与用工。",
        perspectives=[dict(scholar="keynes", name="凯恩斯", view="就业取决于企业预期的有效需求，而非工人是否愿意工作。")]),
}

RELATION_TYPES = {  # (start, end) -> type
    ("division", "market"): "prerequisite", ("division", "transaction"): "extends", ("market", "prices"): "extends",
    ("knowledge", "prices"): "derives", ("prices", "freedom"): "applies",
    ("money", "expectations"): "extends", ("transaction", "property"): "derives", ("transaction", "institutions"): "extends",
    ("prospect", "loss"): "derives", ("prospect", "nudge"): "applies", ("winner", "prices"): "applies",
    ("institutions", "technology"): "derives", ("technology", "innovation"): "extends", ("innovation", "destruction"): "derives",
    ("demand", "consumption"): "prerequisite", ("demand", "expectations"): "extends", ("consumption", "expectations"): "extends",
    ("money", "demand"): "contrast", ("institutions", "innovation"): "applies",
}
EXTRA_LINKS = [
    ("utility", "prospect", "理论辨析", "extension", "contrast", "都讲“敏感性递减”，但前景理论相对参照点衡量得失，边际效用递减衡量消费增量。"),
    ("reference", "prospect", "判断得失的基准", "book", "prerequisite", "判断得失之前，必须先确定参照点。"),
    ("reference", "loss", "先有参照才有损失", "book", "prerequisite", "先定参照点，才谈得上“损失”。"),
    ("market", "demand", "订单从哪里来", "dialogue", "contrast", "学生在斯密与凯恩斯两段会话中都追问“订单从哪里来”：斯密看市场规模，凯恩斯看总需求。经编辑审核后连接。"),
    ("division", "utility", "价值与交换", "extension", "extends", "斯密在讨论交换价值时提出水与钻石的悖论，后来由边际效用理论解释。"),
]

# ---------------------------------------------------------------- sample course graph
COURSE_SAMPLE = dict(
    example=True,
    nodes=[
        dict(id="c31", name="边际分析", x=-150, y=-120, source="course", section="3.1", shared=None, extension="transaction", importance=2,
             summary="比较“多做一点”的额外收益与额外成本。",
             explanation="比较多做一单位行动带来的额外收益与额外成本，据此决定是否继续。", question="为什么考前最后一小时复习的价值，可能和第一小时不同？",
             hint="额外一小时带来的分数提升（边际收益）在变化，需要与边际成本比较。", choices=["价值相同", "价值可能不同"], answer=1, feedback="对。边际收益会随投入变化。",
             evidence=[dict(title="教材 · 第三章", location="3.1 节第 2 段")]),
        dict(id="c32", name="边际效用递减", x=20, y=-10, source="course", section="3.2", shared="utility", extension="prospect", importance=3,
             summary="多吃一口，额外的满足越来越少。",
             explanation="在其他条件相同的情况下，连续消费同一商品，新增一单位带来的满足感会逐渐下降。", question="第二杯水带来的满足较少，总满足感一定下降了吗？",
             hint="只要边际效用仍为正，总效用仍在上升。", choices=["一定下降", "不一定"], answer=1, feedback="对。边际效用为正时总效用仍增加。",
             formula="MU = ∂U/∂Q，∂MU/∂Q < 0", evidence=[dict(title="教材 · 第三章", location="3.2 节 例 3-2")]),
        dict(id="c33", name="无差异曲线", x=200, y=-140, source="course", section="3.3", shared=None, extension=None, importance=2,
             summary="满足程度相同的商品组合连成的线。",
             explanation="给消费者带来相同满足程度的两种商品组合连成的曲线，通常凸向原点。", question="两条无差异曲线可以相交吗？",
             hint="若相交，同一组合会对应两个满足水平，违背偏好的传递性。", choices=["可以", "不可以"], answer=1, feedback="对。相交会违背传递性。",
             evidence=[dict(title="教材 · 第三章", location="3.3 节 图 3-4")]),
        dict(id="c34", name="预算约束", x=-110, y=150, source="course", section="3.4", shared=None, extension=None, importance=2,
             summary="收入和价格决定你买得起什么。",
             explanation="在给定收入与价格下，消费者能够买得起的全部商品组合。", question="收入翻倍、两种商品价格也都翻倍，预算线会怎样？",
             hint="斜率与截距都不变。", choices=["向外移动", "不变"], answer=1, feedback="对。实际购买力没有变化。",
             evidence=[dict(title="教材 · 第三章", location="3.4 节 式 3-6")]),
        dict(id="c35", name="消费者均衡", x=170, y=130, source="course", section="3.5", shared=None, extension=None, importance=3,
             summary="每一元钱花在哪里，带来的额外满足都相等。",
             explanation="在预算约束下，消费者选择使效用最大的商品组合，此时无差异曲线与预算线相切。", question="一元钱买苹果的边际效用大于买梨，应该怎样调整？",
             hint="多买苹果、少买梨，直到每元边际效用相等。", choices=["多买苹果", "多买梨"], answer=0, feedback="对。直到两者每元边际效用相等。",
             formula="MUx / Px = MUy / Py", evidence=[dict(title="教材 · 第三章", location="3.5 节 式 3-8")]),
        dict(id="xprospect", name="前景理论", x=-330, y=-30, source="extension", shared="prospect", extension=None, importance=2,
             summary="人看的是“得失”，不是“总量”。",
             explanation="课外拓展：以参照点衡量收益与损失，可与本课 3.2 对照辨析。", question="", hint=""),
        dict(id="xreference", name="参照点", x=-360, y=150, source="extension", shared="reference", extension=None, importance=1,
             summary="判断得失时的心理基准。", explanation="课外拓展：现状、预期或目标都可能成为参照点。", question="", hint=""),
        dict(id="xtransaction", name="交易成本", x=-180, y=-300, source="extension", shared="transaction", extension=None, importance=2,
             summary="用市场做买卖，本身也要花成本。", explanation="课外拓展：科斯用边际比较说明企业边界——企业扩张到内部组织与市场交易的边际成本相等为止。", question="", hint=""),
    ],
    edges=[
        dict(start="c31", end="c32", label="分析方法", source="course", type="prerequisite", explanation="把边际方法用于效用：每多消费一单位带来的满足增量。"),
        dict(start="c32", end="c33", label="推出凸性", source="course", type="derives", explanation="边际替代率递减使无差异曲线凸向原点。"),
        dict(start="c33", end="c35", label="切点条件", source="course", type="prerequisite", explanation="无差异曲线与预算线相切处达到均衡。"),
        dict(start="c34", end="c35", label="约束条件", source="course", type="prerequisite", explanation="预算约束划定可选择的组合。"),
        dict(start="c32", end="c35", label="边际条件", source="course", type="derives", explanation="每元边际效用相等是均衡的边际条件。"),
        dict(start="c32", end="xprospect", label="课外辨析", source="extension", type="contrast", explanation="都讲敏感性递减，但前景理论相对参照点衡量得失。"),
        dict(start="xreference", end="xprospect", label="判断基准", source="extension", type="prerequisite", explanation="先有参照点，才能区分得与失。"),
        dict(start="c31", end="xtransaction", label="边际比较的应用", source="extension", type="applies", explanation="企业边界由内部组织与市场交易的边际成本比较决定。"),
    ],
)
