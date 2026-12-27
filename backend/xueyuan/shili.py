"""Preview-only bibliographic examples. No excerpts or generated dialogue."""
from types import SimpleNamespace
from .daodu import CONCEPT_NOTES, RELATION_NOTES, WORK_NOTES
from .renge import EXTRA_CONCEPTS, EXTRA_LINKS, LAYERS, PERSONAS, RELATION_TYPES, WORK_EXTRAS

NOBEL_SOURCE = "https://www.nobelprize.org/prizes/economic-sciences/{year}/summary/"

RECENT_LAUREATES = (
    (2021, "card", "戴维·卡德", "劳动经济学", "最低工资提高后，就业会怎样变化？"),
    (2021, "angrist", "约书亚·安格里斯特", "因果推断", "怎样用自然实验估计教育的回报？"),
    (2021, "imbens", "吉多·因本斯", "计量经济学", "一个因果估计适用于哪些人？"),
    (2022, "bernanke", "本·伯南克", "金融危机", "银行倒闭为什么会加深经济衰退？"),
    (2022, "diamond", "道格拉斯·戴蒙德", "金融中介", "银行如何同时提供存款和长期贷款？"),
    (2022, "dybvig", "菲利普·迪布维格", "银行挤兑", "为什么人们会同时到银行取款？"),
    (2023, "goldin", "克劳迪娅·戈尔丁", "劳动经济史", "为什么性别工资差距会随职业阶段变化？"),
)

PEOPLE = [
    dict(slug="smith", name="亚当·斯密", field="古典经济学", years="1723–1790", portrait="smith",
         works=["《国富论》"], source_type="文本摘编",
         question="市场范围为什么会限制分工？", concepts=["division"]),
    dict(slug="keynes", name="约翰·梅纳德·凯恩斯", field="宏观经济学", years="1883–1946", portrait="keynes",
         works=["《就业、利息和货币通论》"], source_type="文本摘编",
         question="需求不足时，产出与就业如何变化？", concepts=["demand"]),
    dict(slug="hayek", name="弗里德里希·哈耶克", field="自由主义经济学", award_year=1974,
         works=["《通往奴役之路》", "《价格与生产》"], source_type="文本摘编",
         question="价格如何协调分散的知识？", concepts=["knowledge", "prices"]),
    dict(slug="friedman", name="米尔顿·弗里德曼", field="货币主义", award_year=1976,
         works=["《资本主义与自由》", "《美国货币史》"], source_type="文本摘编",
         question="货币变化如何影响经济运行？", concepts=["freedom", "money"]),
    dict(slug="coase", name="罗纳德·科斯", field="制度经济学", years="1910–2013", portrait="coase", award_year=1991,
         works=["《企业的性质》", "《社会成本问题》"], source_type="论文摘编",
         question="企业为什么存在？", concepts=["transaction", "property"]),
    dict(slug="kahneman", name="丹尼尔·卡尼曼", field="行为经济学", award_year=2002,
         works=["《思考，快与慢》"], source_type="文本摘编",
         question="相同结果为什么会带来不同的得失感？", concepts=["prospect"]),
    dict(slug="thaler", name="理查德·塞勒", field="行为经济学", award_year=2017,
         works=["《助推》", "《赢家的诅咒》"], source_type="文本摘编",
         question="选择环境如何影响日常决策？", concepts=["nudge", "winner"]),
    dict(slug="acemoglu", name="达伦·阿西莫格鲁", field="发展经济学", award_year=2024,
         works=["《国家为何失败》", "《权力与进步》"], source_type="文本摘编",
         question="制度与技术怎样影响长期繁荣？", concepts=["institutions", "technology"]),
    dict(slug="johnson", name="西蒙·约翰逊", field="制度与技术变迁", award_year=2024,
         works=["《权力与进步》"], source_type="文本摘编",
         question="技术进步的收益如何分配？", concepts=["technology"]),
    dict(slug="robinson", name="詹姆斯·A. 罗宾逊", field="政治经济学与发展", award_year=2024,
         works=["《国家为何失败》"], source_type="文本摘编",
         question="不同制度为什么产生不同的发展路径？", concepts=["institutions"]),
    dict(slug="mokyr", name="乔尔·莫基尔", field="经济史与创新增长", award_year=2025,
         works=["《增长的文化》"], source_type="文本摘编",
         question="持续的技术进步需要什么条件？", concepts=["innovation"]),
    dict(slug="aghion", name="菲利普·阿吉翁", field="创新与经济增长", award_year=2025,
         works=["《创造性破坏的力量》", "A Model of Growth Through Creative Destruction"], source_type="著作与论文摘编",
         question="创造性破坏怎样带来持续增长？", concepts=["destruction", "destruction"]),
    dict(slug="howitt", name="彼得·豪伊特", field="内生增长理论", award_year=2025,
         works=["A Model of Growth Through Creative Destruction"], source_type="论文摘编",
         question="创新激励与市场竞争如何共同影响增长？", concepts=["destruction"]),
    dict(slug="hall", name="罗伯特·E. 霍尔", field="宏观经济学的微观基础",
         works=["Stochastic Implications of the Life Cycle–Permanent Income Hypothesis"], source_type="论文摘编",
         question="消费选择与预期怎样影响宏观运行？", concepts=["consumption"]),
    dict(slug="woodford", name="迈克尔·伍德福德", field="货币经济学与宏观稳定",
         works=["Interest and Prices"], source_type="著作与论文摘编",
         question="预期与利率政策如何共同作用？", concepts=["expectations"]),
]

# Coordinates keep thematic groups stable when the view is re-centred.
TOPICS = [
    ("division", "分工", 0, 0, "生产工序由不同劳动者专门承担。"),
    ("market", "市场范围", 130, -100, "可通过交换吸收专业化产出的需求规模。"),
    ("knowledge", "分散知识", 210, 35, "经济信息分布在不同主体与具体情境中。"),
    ("prices", "价格信号", 380, -65, "价格变化向不同主体传递稀缺性信息。"),
    ("freedom", "经济自由", 490, -165, "关于经济选择、竞争与制度安排的讨论。"),
    ("money", "货币与产出", 530, 60, "货币条件与经济活动之间的联系。"),
    ("transaction", "交易成本", 110, 155, "搜寻、谈判和执行市场交易所需的成本。"),
    ("property", "产权与外部性", 325, 160, "权利安排、交易条件与外部影响的联系。"),
    ("prospect", "前景理论", -225, 180, "相对参照点评价收益、损失与风险的决策理论。"),
    ("loss", "损失厌恶", -350, 75, "相对参照点，同等规模的损失可能带来更强反应。"),
    ("nudge", "选择架构", -350, 310, "选项顺序、默认设置等选择环境安排。"),
    ("winner", "赢家的诅咒", -100, 340, "共同价值拍卖中，胜出者可能高估标的价值。"),
    ("institutions", "制度与繁荣", 215, 340, "激励、权力安排与长期发展路径之间的关系。"),
    ("technology", "技术与分配", 440, 300, "技术选择与收益分配受到制度及权力关系影响。"),
    ("innovation", "创新驱动增长", 535, 445, "持续技术进步与知识积累带动经济增长。"),
    ("destruction", "创造性破坏", 300, 515, "新技术替代既有生产方式，改变竞争与增长。"),
    ("demand", "有效需求", -30, 525, "企业的销售预期与生产、就业决策之间的联系。"),
    ("consumption", "消费与收入预期", -225, 500, "家庭结合预期收入与跨期约束安排消费。"),
    ("expectations", "预期与利率政策", 40, 700, "政策规则、预期形成与宏观稳定之间的联系。"),
]
LINKS = [
    ("division", "market", "受市场范围约束", "book"),
    ("division", "transaction", "协调方式的延伸", "extension"),
    ("market", "prices", "交换与价格", "extension"),
    ("knowledge", "prices", "传递稀缺信息", "book"),
    ("prices", "freedom", "市场协调", "extension"),
    ("money", "expectations", "货币政策的分析视角", "extension"),
    ("transaction", "property", "交易条件与权利安排", "book"),
    ("transaction", "institutions", "组织与制度", "extension"),
    ("prospect", "loss", "价值函数的特征", "book"),
    ("prospect", "nudge", "行为研究的应用延伸", "extension"),
    ("winner", "prices", "拍卖形成价格", "extension"),
    ("institutions", "technology", "制度影响技术收益", "book"),
    ("technology", "innovation", "技术进步与增长", "extension"),
    ("innovation", "destruction", "创新与替代机制", "book"),
    ("demand", "consumption", "消费需求", "book"),
    ("demand", "expectations", "需求与政策预期", "extension"),
    ("consumption", "expectations", "跨期选择", "extension"),
    ("money", "demand", "宏观分析的不同视角", "extension"),
    ("institutions", "innovation", "创新激励", "extension"),
]


def sample_library():
    scholars = []
    works = {}
    categories = {
        "smith": "经济思想与经典", "hayek": "经济思想与经典",
        "keynes": "宏观与货币", "friedman": "宏观与货币", "hall": "宏观与货币", "woodford": "宏观与货币",
        "coase": "制度与发展", "acemoglu": "制度与发展", "johnson": "制度与发展", "robinson": "制度与发展",
        "kahneman": "行为与决策", "thaler": "行为与决策",
        "mokyr": "创新与增长", "aghion": "创新与增长", "howitt": "创新与增长",
    }
    for person in sorted(PEOPLE, key=lambda item: not bool(item.get("portrait"))):
        scholar = {**person, **PERSONAS.get(person["slug"], {}), "work": person["works"][0], "example": True}
        if person.get("award_year"):
            scholar["award_source"] = NOBEL_SOURCE.format(year=person["award_year"])
        scholars.append(scholar)
        for title, concept in zip(person["works"], person["concepts"]):
            item = works.setdefault(title, dict(
                title=title, category=categories[person["slug"]], kind="work", concept=concept,
                authors=[], scholars=[], source_type=person["source_type"], example=True))
            item["authors"].append(person["name"])
            item["scholars"].append(person["slug"])
    scholars.extend(dict(slug=slug, name=name, field=field, question=question, award_year=year,
                         award_source=NOBEL_SOURCE.format(year=year), example=True)
                    for year, slug, name, field, question in RECENT_LAUREATES)
    for title, item in works.items():
        year, introduction, themes, reading_guide, discussion = WORK_NOTES[title]
        item.update(year=year, introduction=introduction, themes=themes,
                    reading_guide=reading_guide, discussion=discussion, license="guide")
        item.update(WORK_EXTRAS.get(title, {}))
    positions = {
        "division": (0, -80), "market": (10, -245),
        "knowledge": (250, -245), "prices": (395, -110), "freedom": (460, -325),
        "money": (450, 85), "transaction": (195, 55), "property": (455, 245),
        "prospect": (-285, -80), "loss": (-465, -205), "nudge": (-460, 80),
        "winner": (-250, 145), "institutions": (190, 260), "technology": (360, 410),
        "innovation": (120, 480), "destruction": (-100, 355),
        "demand": (-60, 100), "consumption": (-420, 330), "expectations": (-170, 515),
    }
    nodes = [dict(id=key, name=name, x=positions[key][0], y=positions[key][1], source="book",
                  **CONCEPT_NOTES[key], **LAYERS.get(key, {}))
             for key, name, _x, _y, _definition in TOPICS]
    nodes += [dict(id=key, source="book", **note, **LAYERS.get(key, {})) for key, note in EXTRA_CONCEPTS.items()]
    edges = [dict(start=start, end=end, label=label, source=source, type=RELATION_TYPES.get((start, end), "related"),
                  explanation=RELATION_NOTES[(start, end)])
             for start, end, label, source in LINKS]
    edges += [dict(start=start, end=end, label=label, source=source, type=kind, explanation=text)
              for start, end, label, source, kind, text in EXTRA_LINKS]
    from shijian.gainian import CONCEPTS as PRACTICE_CONCEPTS, LINKS as PRACTICE_LINKS
    nodes += [dict(item) for item in PRACTICE_CONCEPTS]
    edges += [dict(start=start, end=end, label=label, source="extension", type=kind, explanation=text)
              for start, end, label, kind, text in PRACTICE_LINKS]
    graph = dict(example=True, nodes=nodes, edges=edges)
    return SimpleNamespace(scholars=scholars, works=list(works.values()), graph=graph)

