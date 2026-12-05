"""Editorial catalog shipped with the first academy release."""
from copy import deepcopy
from types import SimpleNamespace

from .renge import PERSONAS
from .ziliaoku import work_key

SMITH, KEYNES, WOODFORD = "亚当·斯密", "约翰·梅纳德·凯恩斯", "迈克尔·伍德福德"
WEALTH = "《国富论》"
GENERAL = "《就业、利息和货币通论》"
PEACE = "《和约的经济后果》"
EMPLOYMENT = "《就业通论》（1937 年论文）"
INTEREST = "Interest and Prices"
COMMUNICATION = "Central Bank Communication and Policy Effectiveness"
FISCAL = "Fiscal Requirements for Price Stability"


def section(title, *claims):
    return {"title": title, "steps": [
        {"claim": claim, "concept": concept, "anchor": location}
        for concept, location, claim in claims
    ]}


def book(title, slug, author, year, url, concept, introduction, themes, guide, question,
         chapters, *, license="guide", doi="", isbn="", excerpts=()):
    return dict(id=work_key({"title": title}), title=title, kind="work", year=year,
                category="经济思想与经典" if slug == "smith" else "宏观与货币",
                authors=[author], scholars=[slug], access_url=url, doi=doi, isbn=isbn,
                concept=concept, introduction=introduction, themes=themes, reading_guide=guide,
                discussion=question, chapters=chapters, license=license, excerpts=list(excerpts),
                source_type="公开英文原文与教学导读" if license == "full" else "书目与教学导读")


WORKS = [
    book(WEALTH, "smith", SMITH, "1776", "https://www.econlib.org/library/Smith/smWN.html", "division",
         "从制针工场出发，解释分工怎样提高劳动生产率、交换怎样支撑专业化，以及市场范围为何限制分工的深度。",
         ["劳动分工", "市场范围", "自然价格"],
         ["从第一编第一章的制针例子归纳三种提效机制。", "读第三章，比较村庄、港口和全国市场对专业化的支持。",
          "读第七章，把短期市场价格与工资、利润、地租按通常水平支付时的自然价格区分开。"],
         "平台让卖家触达更多买家后，哪些产品会先出现更细的专业分工？",
         [section("第一编第一章 · 论分工",
                  ("division", "制针工场", "工序分解可提高熟练度、节省换工时间，并促成适合特定工序的工具。")),
          section("第一编第三章 · 市场范围限制分工",
                  ("market", "开篇", "专门从事一道工序，需要有足够的交换机会来消化超出自己消费的产出。")),
          section("第一编第七章 · 自然价格和市场价格",
                  ("natural-price", "自然价格定义", "市场价格随实际供给和有支付能力的需求变化，自然价格提供一个比较基准。"))],
         license="full",
         excerpts=[dict(text="分工提高了劳动的生产能力。", original=
                        "The greatest improvement in the productive powers of labour, and the greater part of the skill, dexterity, and judgment with which it is any where directed, or applied, seem to have been the effects of the division of labour.",
                        anchor="第一编第一章开篇", license="英文公版原文 · 中文教学转述")]),
    book(GENERAL, "keynes", KEYNES, "1936", "https://doi.org/10.1007/978-3-319-70344-2", "demand",
         "解释经济为什么可能在未充分就业的水平上运行。企业对销售收入的预期、投资决策和公众持有货币的意愿共同影响产出与就业。",
         ["有效需求", "投资乘数", "流动性偏好", "长期预期"],
         ["读第 3 章，画出总供给价格与总需求预期相交的示意图。", "读第 10 章，在价格与产能约束明确的简化情境中理解乘数。",
          "对照第 12、13 章，想清楚投资预期转弱与流动性偏好上升怎样影响就业。"],
         "消费信心走弱时，降息通过哪些渠道影响投资？在哪些条件下效果有限？",
         [section("第 3 章 · 有效需求原理",
                  ("demand", "第 3 章", "企业选择就业水平时比较预期销售所得与维持这一就业水平所需的收入。")),
          section("第 10 章 · 边际消费倾向与乘数",
                  ("multiplier", "第 10 章", "在简单定价与支出假设下，一轮新增支出变成收入，随后的消费支出继续增加收入。")),
          section("第 12、13 章 · 预期与利率",
                  ("long-term-expectation", "第 12 章", "投资依赖对未来收益的判断与对这些判断的信心。"),
                  ("liquidity-preference", "第 13 章", "利率与放弃流动性的补偿以及公众的货币持有意愿有关。"))],
         doi="10.1007/978-3-319-70344-2"),
    book(PEACE, "keynes", KEYNES, "1919", "https://www.econlib.org/library/YPDBooks/Keynes/kynsCP.html", "reparations",
         "在一战后的欧洲经济背景中考察赔款、贸易、生产能力和国际复苏，特别关注书面义务与实际支付能力的差异。",
         ["战后重建", "赔款", "国际支付"],
         ["读第 2 章，梳理战前欧洲的生产、人口与贸易条件。", "读第 5 章，分开估算承担的义务与通过资源、出口实现支付的能力。"],
         "一国以本国货币筹资后，还需要哪些条件才能向国外实际转移资源？",
         [section("第 2、5 章 · 欧洲经济结构与赔款",
                  ("reparations", "第 5 章", "赔款的名义金额与持续对外支付的可行性，取决于不同的经济约束。"))],
         license="full"),
    book(EMPLOYMENT, "keynes", KEYNES, "1937", "https://doi.org/10.2307/1882087", "long-term-expectation",
         "凯恩斯在论文中回应对《通论》的评论，集中说明难以量化的未来不确定性、货币持有和投资波动如何影响就业。",
         ["不确定性", "投资", "就业"],
         ["区分可用概率描述的风险与缺乏可靠概率依据的不确定性。", "再读《通论》第 12 章，理解惯例为何能暂时支撑预期。"],
         "当预测依据突然失效，企业为何可能推迟投资，即使银行利率没有变化？",
         [section("QJE 51(2)，209–223 页",
                  ("long-term-expectation", "209–223 页", "长期投资面对无法可靠计算的未来，信心变化可使投资大幅波动。"),
                  ("liquidity-preference", "209–223 页", "持有货币可作为应对不确定性的一种选择。"))],
         doi="10.2307/1882087"),
    book(INTEREST, "woodford", WOODFORD, "2003", "https://doi.org/10.1515/9781400830169", "expectations",
         "以跨期选择和价格调整为基础，说明名义利率路径如何经由预期实际利率影响支出与通胀，以及政策规则怎样改变经济主体的预期。",
         ["预期实际利率", "价格黏性", "政策规则"],
         ["先读第 1 章，理解以利率为政策工具的分析框架。",
          "对照第 2、3 章的模型，再读第 4 章的实际利率传导。",
          "在政策规则部分比较临时调整利率和持续改变规则对预期的不同影响。"],
         "名义利率维持不变时，预计通胀下降会怎样影响实际利率与支出？",
         [section("第 1、2、4 章 · 利率与价格水平",
                  ("expectations", "第 4 章 · 利率政策与跨期选择", "预期未来实际利率会影响家庭把支出放在今天还是未来。"),
                  ("policy-rule", "利率规则", "私人部门的预期取决于理解决策者在不同通胀与产出条件下将如何反应。")),
          section("第 3 章 · 价格黏性模型",
                  ("price-stickiness", "价格调整摩擦", "当价格调整存在摩擦时，需求变化可影响短期实际活动。"))],
         doi="10.1515/9781400830169", isbn="9781400830169"),
    book(COMMUNICATION, "woodford", WOODFORD, "2005", "https://www.nber.org/papers/w11898", "policy-communication",
         "研究央行沟通如何帮助公众理解政策目的与未来反应。市场对未来政策路径的认识会改变当前金融条件。",
         ["央行沟通", "政策预期", "利率路径"],
         ["从论文开篇读起，区分决策者披露经济前景与解释政策反应。",
          "阅读政策意图的讨论，比较有条件的信号和会被误解为确定承诺的信号。"],
         "两次会议都维持利率，为什么其中一次仍能引起长期利率变化？",
         [section("NBER Working Paper 11898",
                  ("policy-communication", "政策意图与可预测性", "沟通向市场传达政策判断与反应方式，可以在当前政策利率变化很小的情况下影响预期。"),
                  ("expectations", "远期利率", "影响长期融资条件的一个因素是市场对一系列未来短期利率的预期。"))],
         doi="10.3386/w11898"),
    book(FISCAL, "woodford", WOODFORD, "2001", "https://www.nber.org/papers/w8072", "fiscal-price",
         "讨论货币政策与财政政策之间的配合怎样影响价格稳定。分析特别依赖财政余额如何随公共债务调整的假设。",
         ["财政与货币协调", "价格水平", "公共债务"],
         ["先读摘要，辨认价格稳定的政策目标与财政假设。",
          "列出财政盈余如何随债务变化的两种情形，再比较价格水平的含义。"],
         "在分析价格稳定时，为什么需要知道未来财政盈余如何回应债务变化？",
         [section("NBER Working Paper 8072",
                  ("fiscal-price", "财政政策与价格稳定", "货币政策的定价结论需要结合财政规则及其对公共债务的反应来理解。"))],
         doi="10.3386/w8072"),
]


def scholar(slug, name, field, years, question, **details):
    works = [work for work in WORKS if slug in work["scholars"]]
    return {**PERSONAS.get(slug, {}), **details, "slug": slug, "name": name, "field": field,
            "years": years, "question": question, "work": works[0]["title"],
            "works": [work["title"] for work in works], "source_type": "著作与教学导读",
            "sources": [dict(level="A" if index == 0 else "B", title=work["title"],
                             scope="英文公开原文" if work["license"] == "full" else "书目、论证导读与出处")
                        for index, work in enumerate(works)]}


SCHOLARS = [
    scholar("smith", SMITH, "古典政治经济学与道德哲学", "1723–1790",
            "市场变大，为什么会改变人们分工的方式？", portrait="smith",
            opening="我们可以从一家作坊或一个集市谈起。你想弄清分工、价格，还是人与人如何判断彼此的行为？"),
    scholar("keynes", KEYNES, "宏观经济学与国际经济", "1883–1946",
            "企业对未来销售的判断变化时，就业会如何变化？", portrait="keynes"),
    scholar("woodford", WOODFORD, "货币经济学与宏观政策 · 哥伦比亚大学", "1955 年生",
            "如果央行只改变市场对未来的预期，今天的支出会怎样变化？",
            portrait="woodford", portrait_credit="© Ill. Niklas Elmehed / Nobel Prize Outreach",
            award_year=2026, award_source="https://www.nobelprize.org/prizes/economic-sciences/2026/woodford/facts/",
            award_motivation="宏观经济稳定的微观经济基础",
            moves=["区分名义与实际", "比较政策规则", "追问预期如何形成", "检验模型假设"],
            style="从明确假设出发，用简化模型解释政策与预期的传导，区分不同政策条件。",
            cutoff=2005, accent="#3f6459",
            era=[dict(year=2001, label="价格稳定的财政条件"), dict(year=2003, label="Interest and Prices", key=True),
                 dict(year=2005, label="央行沟通研究"), dict(year=2026, label="诺贝尔经济学奖")],
            opening="先想一想家庭和企业预计未来利率会怎样走。即使今天的利率不变，这种判断也可能改变今天的决策。",
            starters=["利率没变，预计通胀下降会怎样？", "央行沟通为什么能影响长期利率？", "价格黏性在模型里起什么作用？"],
            voice=dict(character="male", rate=0.96, label="合成教学音色")),
]


def node(key, name, x, y, field, explanation, title, location, *, perspective=None, formula="", question=""):
    value = dict(id=key, name=name, x=x, y=y, field=field, source="book", explanation=explanation,
                 evidence=[dict(title=title, location=location)], formula=formula, question=question)
    if perspective:
        slug, author, view = perspective
        value["perspectives"] = [dict(scholar=slug, name=author, view=view)]
    return value


NODES = [
    node("division", "劳动分工", -620, -125, "斯密 · 分工与市场",
         "专门承担某道工序能提高熟练程度、减少工序切换，并使专用工具更值得采用。其效果也取决于协调成本与可销售的产量。",
         WEALTH, "第一编第一章", perspective=("smith", SMITH, "用制针工场分解提效机制，再检查市场是否足够大。")),
    node("market", "市场范围", -390, -250, "斯密 · 分工与市场",
         "可参与交换并形成有效购买的规模。扩大运输与交易网络，有时让小众产品的专门化生产得以维持。",
         WEALTH, "第一编第三章"),
    node("natural-price", "自然价格与市场价格", -380, 10, "斯密 · 分工与市场",
         "斯密用自然价格描述按通常工资、利润和地租支付时的价格。市场价格还受投入市场的数量与有效购买需要影响。",
         WEALTH, "第一编第七章"),
    node("demand", "有效需求", -110, -165, "凯恩斯 · 产出与就业",
         "在《通论》的总量框架中，有效需求对应总需求函数与总供给函数的交点。这一交点决定企业愿意雇用的劳动量，可能低于充分就业。",
         GENERAL, "第 3 章", perspective=("keynes", KEYNES, "先问企业预期能卖出多少，再判断它愿意雇用多少人。")),
    node("multiplier", "投资乘数", -120, -330, "凯恩斯 · 产出与就业",
         "在简单封闭、无政府且价格固定的模型里，新增投资带来的收入引致更多消费，产出变动大于初始投资。",
         GENERAL, "第 10 章", formula=r"\Delta Y=\frac{1}{1-c}\Delta I",
         question="若边际消费倾向为 0.75，投资增加 10，简化模型中的总收入增加多少？"),
    node("long-term-expectation", "长期预期与投资", 120, -95, "凯恩斯 · 产出与就业",
         "投资方会评估长期收益，也会估计自己有多相信这项预测。不确定性加大时，信心可能比融资成本更早变化。",
         EMPLOYMENT, "QJE 51(2)，209–223 页"),
    node("liquidity-preference", "流动性偏好", -95, 50, "凯恩斯 · 产出与就业",
         "交易、预防和投机等动机会影响公众持有货币的意愿，并与货币供给条件共同影响利率。存钱与买债的选择会随利率预期变化。",
         GENERAL, "第 13、15 章"),
    node("reparations", "对外支付与赔款", -120, 250, "凯恩斯 · 国际经济",
         "对外支付依赖可转移的资源与获得外汇的能力。名义赔款安排需要同出口、融资与战后生产恢复的条件一并分析。",
         PEACE, "第 5 章"),
    node("expectations", "预期实际利率", 395, -118, "伍德福德 · 货币政策",
         "近似地，预期实际利率为名义利率减去预期通胀。给定名义利率，更低的预期通胀提高实际融资成本。在模型中，未来路径也会影响当期选择。",
         INTEREST, "第 4 章", formula=r"r_t\approx i_t-\mathbb{E}_t\pi_{t+1}",
         perspective=("woodford", WOODFORD, "比较预期实际利率与经济条件相容的实际利率，同时考虑未来政策。")),
    node("policy-rule", "利率政策规则", 635, -245, "伍德福德 · 货币政策",
         "用规则描述央行如何回应通胀和实体活动。要判断规则是否稳定经济，需要说明公众预期、价格调整和财政政策的假设。",
         INTEREST, "第 1、2 章"),
    node("price-stickiness", "价格黏性", 387, 70, "伍德福德 · 货币政策",
         "部分卖方在短期内不能及时调整价格，或调整存在成本。需求变化因而可在短期内影响真实产出与就业。",
         INTEREST, "第 3 章"),
    node("policy-communication", "央行沟通", 678, 18, "伍德福德 · 货币政策",
         "预测、政策条件和对未来反应的解释影响金融市场预期。沟通效果取决于公众怎样理解这些信息、以及政策是否可信。",
         COMMUNICATION, "NBER Working Paper 11898", question="央行怎样表达未来利率判断，才能让市场理解它附带的条件？"),
    node("fiscal-price", "财政规则与价格稳定", 640, 225, "伍德福德 · 货币政策",
         "未来财政盈余如何回应公共债务会影响货币政策关于价格水平的结论。结论应连同财政规则和家庭预期一起解读。",
         FISCAL, "NBER Working Paper 8072"),
]

RELATIONS = [
    ("market", "division", "市场容量影响分工深度", "prerequisite", "专门化生产需要足够的买家来消化产出。"),
    ("market", "natural-price", "市场价格与长期成本", "related", "市场价格随供求波动，自然价格用于比较通常生产条件。"),
    ("demand", "multiplier", "总支出影响产出", "applies", "在简化需求决定产出的模型中，乘数刻画新增支出的连锁变化。"),
    ("long-term-expectation", "demand", "预期影响投资与就业", "applies", "企业对长期回报的信心影响投资，投资变化影响有效需求。"),
    ("liquidity-preference", "long-term-expectation", "不确定性下的两种选择", "related", "不确定性改变投资信心，也可能增加资产持有者对流动性的需求。"),
    ("demand", "price-stickiness", "两种分析框架中的需求", "contrast", "凯恩斯的就业分析与新凯恩斯模型的短期价格摩擦有联系，各自的模型假设需要分开。"),
    ("long-term-expectation", "expectations", "预期的不同作用", "contrast", "投资信心与预期实际利率是不同渠道，可共同影响支出。"),
    ("policy-rule", "expectations", "政策路径塑造预期", "applies", "私人部门根据预期政策反应安排当期与未来支出。"),
    ("policy-communication", "expectations", "沟通影响预期路径", "applies", "公众对政策意图的理解可改变预期利率路径。"),
    ("fiscal-price", "policy-rule", "财政与货币政策配合", "related", "评估利率规则时需要说明配套的财政行为。"),
    ("reparations", "fiscal-price", "比较支付与预算约束", "contrast", "战后跨境赔款与现代财政价格水平模型面对不同约束，适合比较而非互相套用。"),
]

PRACTICE_CONCEPTS = ("elasticity", "ceteris", "pareto", "selection")


def launch_library():
    from shijian.gainian import CONCEPTS, LINKS

    locations = [(50, 335), (255, 305), (235, 510), (470, 450)]
    methods = [next(item for item in CONCEPTS if item["id"] == key) for key in PRACTICE_CONCEPTS]
    nodes = deepcopy(NODES) + [
        {**deepcopy(item), "x": x, "y": y,
         "evidence": [dict(title="电商平台用户价值挖掘", location="经管实验室")]}
        for item, (x, y) in zip(methods, locations)
    ]
    relations = [*RELATIONS, *(row for row in LINKS if set(row[:2]) <= set(PRACTICE_CONCEPTS)),
                 ("market", "elasticity", "由市场结构到需求反应", "extends",
                  "市场扩展可能改变可选替代品。估算价格弹性仍需要数据和可比较的实验条件。")]
    edges = [dict(start=start, end=end, label=label, type=kind, explanation=explanation,
                  source="book" if index < len(RELATIONS) else "extension")
             for index, (start, end, label, kind, explanation) in enumerate(relations)]
    return SimpleNamespace(scholars=deepcopy(SCHOLARS), works=deepcopy(WORKS),
                           graph=dict(nodes=nodes, edges=edges))
