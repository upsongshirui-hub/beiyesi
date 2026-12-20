"""R5: extract course-grounded candidates. Nothing here calls an external model."""

from __future__ import annotations
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
import re

from .kecheng import (
    EXERCISE,
    NON_READING,
    NUMBER,
    block_text,
    concept_key,
    heading,
    mention_pattern,
    structured_text,
    term_key,
    formula_text,
    TECHNICAL_MENTIONS,
    EXPLANATORY,
)
from .neizhi_tupu import embedded_graph

ENGINE = "course-atlas/5.1"
MAX_NODES = 600
MAX_EDGES = 6000


def digest(value):
    return sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def source_key(lesson):
    """Exclude volatile audiences, author, narration dates and personal state."""
    interactive = lesson.get("interactive") or {}
    return digest(
        [
            lesson.get("course", {}).get("id"),
            lesson["sections"],
            interactive.get("blocks"),
            interactive.get("wordSite"),
            interactive.get("sectionAnchors"),
            interactive.get("resources"),
        ]
    )


def compact(s):
    return " ".join(s.split()) if isinstance(s, str) else ""


def reading(lesson, storage=None):
    """Only text the student can actually reach. Do not index answers or scripts."""
    blocks = {
        b.get("block_id"): b
        for b in (lesson.get("interactive") or {}).get("blocks", [])
        if isinstance(b, dict)
    }
    result = {}
    for s in lesson["sections"]:
        title = NUMBER.sub("", heading(s["title"])).strip()
        if EXERCISE.match(title) or s["id"] == "chapter_exercises":
            continue
        for b in s["blocks"]:
            raw = blocks.get(b["id"], {})
            if (
                b.get("type") in NON_READING
                or raw.get("block_type") in NON_READING
                or b.get("title") == "教材图示"
                or EXERCISE.match(b.get("title") or "")
            ):
                continue
            text = compact(max(block_text(b), structured_text(raw.get("content")), key=len))
            if text and not re.match(
                r"^(?:点击|请点击|返回目录|上一页|下一页|提交答案|正确答案|本章小测|参考答案|答案解析)", text
            ):
                result[b["id"]] = dict(
                    text=text,
                    title=s["title"],
                    sid=s["id"],
                    number=s.get("number", ""),
                    explicit=b.get("title") in ("术语", "概念定义"),
                    formula=formula_text(b),
                )
    if storage and (lesson.get("interactive") or {}).get("wordSite"):
        from .neizhi_tupu import visible_passages

        for anchor, row in visible_passages(lesson, storage, result).items():
            result[anchor] = row
    return result


# Both Chinese and English definitions. A loose match produces a review suggestion,
# not an assertion that the term has this meaning.
_NAME = r"[\u3400-\u9fffA-Za-z][\u3400-\u9fffA-Za-z0-9 .+/#·()（）\-]{1,34}?"
_HEAD = re.compile(
    r"^(?:所谓|术语[：:]|概念[：:]|定义[：:])?\s*[“「`]*(" + _NAME + r")[”」`]*\s*"
    r"(是指|指的是|被定义为|定义为|是(?:一种|一类|一个|一项|一门|用于)?|指(?!数|标|令|向)|表示|用来|用于|衡量|描述|称为|[：:]|\s+(?:is|means|refers to)\s+)(.{5,})$",
    re.I,
)
_MARK = re.compile(r"\*\*([^*\n]{2,36})\*\*|「([^」]{2,30})」|《([^》]{2,30})》|`([a-zA-Z][\w.]{1,24})`")
_EN = re.compile(r"(?<![a-zA-Z0-9_.])[A-Za-z][A-Za-z0-9-]{2,26}(?![a-zA-Z0-9_.])")
_BAD = re.compile(
    r"^(?:若|对|该|让|她|第[一二三四五六七八九十]+类|当|从|由|通过|此|这种|一种|如果|本|要|把|将|这|它|其|以|在|为|更|你|我|他|先|小结|学习|注意|答案|选项|例|条件|提示|第\d+|例题|讨论|怎么|重新|实验|目标|请|哪|只有|为什么|读者|下面|可以|应当|如何|是否|判断|点击|返回|选择|正确|错误|任务|步骤|说明|观察|因此|但是)|(?:的|意义|方法是|结论|小结|如下|区别|如何|怎么|为什么|是什么|多少|指的是)$|(?:本章|本节|应该|我们|可以|因为|如果|为了|需要|问题|答案|不一定|是否|不是)"
)
_STOP = set(
    "the and for from print true false none not import with data get var let const return input output self class code def zip txt csv html pdf docx png jpg http https readme start stop label button reset type index value title test lab model plot result example default xt city wage year level status update normalize".split()
)


_TOPICS = re.compile(
    r"(?:原理|效应|系统|机制|现象|方程|定律|方法|定理|过程|系数|常数|分布|作用|模型|指标|速率|函数|变量|算法|指数|效用|成本|市场|风险|曲线|序列|色素|叶绿素|蛋白质|激素|物质|分析法|反应|理论|结构|概念|主义|运动|数据|概率|化合物|能量|物理量|回归|检验|均值|统计量|矩阵|向量|控制|估计量|误差|弹性|实验法|环境|索引|平衡|特征|估计|原子|细胞|电流|技术|策略|现值|资本|价格|结点|向量|协议|网络|需求|供给|均衡|收入|税率|利率|效率|周期|偏差|模型|样本|方差|比率|权重|熵)$"
)
_FILLER = re.compile(
    r"(^图|^表|^代码|^直觉|^读|^来源|^思考|^回到|^资料|^前面|^场景|^演示|^教学|^教材|^交互|^还|^前者|^后者|^前提|^再|^然后|^同时|^上面|^第二|^第一|^最后|^右|^左|^数据来源|^当|^关键|^小结|^注意|^示意|^操作|^一个|^两个|^三个|^每|^基于|^根据|^此外|^那么|^只有|^工具栏|^式[（(]|^本|^做法|^例如|^原因|^结果|^下一|^下图|^再看|^怎么|^尝试|^简单说|^一般|^这里|^那里|^可以|^试着|^所谓|^小节|^编造|^重置|^找到|^能否|^前面|^图谱|^切换|^演练|^回想|^若|^界面|^简言|^常见|^下列|^导读|^关于|^步骤|^上节|^输出|^后面|^其他|^以上|^其中|^此时|^最|^通常|^最后|^有时|^分拣|^定义|^算一|^按钮|^正文|^课件|^下方|^平时|^接着|^例子|^练习|^请|^一旦|^另|^可能|^想|^如何|^说明|^表格|^说明|已经|不要|读者|生成的|^(?:原|该|同一)份|可以|可能|需要|(?:做|里|叫|会|要|想|能|都|就|只|不|才|可|了|也|到|还|并|为|没|说|有|因此|正|意味着|那么|则|里|往往|始终|出现|的|上|从|决定|就是|和|跟|与|位置|页面|背景|演示|摘要|时被|说明|要求|示例|顺序|形状|台|列|结论|表格|做法|提醒|思路|说法|按钮|答案|示意|来源|角色|正确|清单|做法|一句|示例|操作|选项|备注|展示|用法|教程|页码|步骤|介绍|老师|本身|同学|中的|出发点|说法|部分|以后|刚好|当中|不仅)$)"
)
_SKILL = Path(__file__).with_name("skills") / "student-knowledge"
_GUIDES = {
    f: (_SKILL / f).read_text(encoding="utf-8-sig")
    for f in (
        "SKILL.md",
        "references/terms.txt",
        "references/selection.md",
        "references/audit.md",
        "references/regression.md",
    )
}
SKILL_REVISION = digest(_GUIDES)
SKILL_VERSION = re.search(r'version: "([0-9.]+)"', _GUIDES["SKILL.md"])[1]
SELECTION_PROMPT = _GUIDES["references/selection.md"] + "\n" + _GUIDES["references/audit.md"]
_GLOSSARY = _GUIDES["references/terms.txt"].split()
_KEYWORD = mention_pattern(_GLOSSARY)
_ASCII_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9\-]{2,25}$")


def clean_label(name):
    name = compact(name).strip("`*“”「」 ")[:70]
    if (
        not 2 <= len(name) <= 36
        or _BAD.search(name)
        or _FILLER.search(name)
        or concept_key(name) in _STOP
        or not re.fullmatch(_NAME, name)
        or name
        in {
            "概念",
            "定义",
            "术语",
            "基本概念",
            "基本原理",
            "原理",
            "公式",
            "名称",
            "解释",
            "下列",
            "分析",
            "代码",
            "数据",
            "原文",
            "案例",
            "风险",
            "核心思想",
            "原因",
        }
    ):
        return ""
    if name in (
        "建立环境",
        "核查方法",
        "输入数据",
        "下载数据",
        "准备数据",
        "导入数据",
        "展示数据",
        "编写代码",
        "检查数据",
        "数据处理",
        "运行环境",
        "灰色区域",
    ):
        return ""
    if re.search(r"[\u3400-\u9fff]", name):
        stem = re.sub(r"[（(][A-Za-z .\-]+[）)]$", "", name)
        if (
            re.search(
                r"\s|\d|(?:们|我的|的|看|那|这|该|这样|那些|通过|格式|选择|我们|试着|常见|一个|并非|为什么|显示|中间|主要|通常|目标|分别|解决|检查|下面|不是|出现|打开|答案|生成|前面|因此|原因|条款)",
                stem,
            )
            or len(stem) > 14
        ):
            return ""
    return name


def sentences(row):
    for match in re.finditer(r"[^。！？；\n]+[。！？；]?", row["text"]):
        s = match[0].strip()
        if 8 <= len(s) <= 700 and not re.search(r"[？?]|选项[ABCD]|^\s*[A-D][、.．]", s):
            yield s


def extract(rows):
    found = {}
    counts = Counter()
    for row in rows.values():
        counts.update(set(x.casefold() for x in _EN.findall(row["text"])))
    corpus = " ".join(r["text"] for r in rows.values())
    hits = {t: corpus.count(t) for t in _GLOSSARY}

    def propose(name, anchor, quote, kind, grade):
        name = clean_label(name)
        if not name or name not in quote or len(quote) - len(name) < 5:
            return
        key = term_key(name)
        if key in found:

            def rank(text):
                return (
                    bool(
                        re.search(
                            re.escape(name) + r"\s*(?:是|负责|提供|用于|能够|用来|帮助|指|可以|记录|只使用)",
                            text,
                        )
                    ),
                    bool(re.search("负责|提供|用于|用来|作用|定义|数值运算|称为|多层索引|表示", text)),
                    "代码 " not in text and "节先" not in text,
                    20 <= len(text) <= 130,
                    -len(text),
                )

            current = found[key]
            if (grade, rank(quote)) <= (current["score"], rank(current["explanation"])):
                return
        if len(found) >= 1400 and key not in found:
            return
        r = rows[anchor]
        found[key] = dict(
            id="term-" + sha256(concept_key(name).encode()).hexdigest()[:20],
            name=name,
            source="course",
            origin=kind,
            explanation=quote,
            anchor=anchor,
            section=r["number"],
            field="课程概念",
            formula=r["formula"],
            score=grade,
            evidence=[dict(anchor=anchor, title=r["title"], location=kind)],
        )

    for anchor, row in rows.items():
        for s in sentences(row):
            raw = s.replace("**", "").strip()
            m = _HEAD.match(raw)
            if m:
                name, verb, body = m.groups()
                name = name.strip()
                strong = verb in (
                    "是指",
                    "指的是",
                    "被定义为",
                    "定义为",
                    "是一种",
                    "是一类",
                    "是一项",
                    "是一门",
                )
                if verb.strip().lower() in ("is", "means", "refers to"):
                    strong = bool(re.fullmatch("[a-zA-Z-]+(?: [a-zA-Z-]+){0,3}", name))
                if (
                    (
                        _TOPICS.search(name)
                        or (
                            _ASCII_NAME.fullmatch(name)
                            and (
                                name[0].isupper()
                                or name
                                in ("pandas", "matplotlib", "linearmodels", "statsmodels", "scikit-learn")
                            )
                        )
                    )
                    and len(body) > 6
                    and verb != "称为"
                ):
                    strong = True
                if re.search(r"^(?:否|不|没|最|为|因|要|很|比|什么|其中|例如|按|“|请|看|[0-9])", body):
                    strong = False
                if verb in ("：", ":") and not strong and not _TOPICS.search(name) and name not in _GLOSSARY:
                    continue
                if (
                    not strong
                    and not _TOPICS.search(name)
                    and not _ASCII_NAME.fullmatch(name)
                    and len(name) > 8
                ):
                    continue
                propose(name, anchor, s, "正文定义", 5 if row["explicit"] or strong else 2)
            title = clean_label(NUMBER.sub("", heading(row["title"])).strip())
            if title and title in s and len(title) <= 20:
                propose(title, anchor, s, "小节主题", 4 if EXPLANATORY.search(s) else 2)
            for v in _MARK.finditer(s):
                propose(next(t for t in v.groups() if t), anchor, s, "重点标注", 3)
            for t in TECHNICAL_MENTIONS.finditer(concept_key(s)):
                if t[0] in s:
                    propose(t[0], anchor, s, "专业术语", 3)
            for x in _KEYWORD.finditer(s):
                if hits[x[0]] >= 2 and len(s) < 240 and "教材对应" not in s:
                    key = x[0]
                    defining = re.search(
                        re.escape(key)
                        + r"(?:[（(]|的含义|可以|用于|是|表示|指|只使用|把|由|要求|能|负责|用来|提供|记录)",
                        s,
                    )
                    if defining or hits[key] >= 3:
                        propose(
                            key,
                            anchor,
                            s,
                            "反复讲解",
                            5 if defining else 4 if EXPLANATORY.search(s) or hits[key] >= 4 else 3,
                        )
            for token in _EN.findall(s):
                if counts[token.casefold()] < 2:
                    continue
                pattern = re.escape(token) + r"\s*(?:是|用于|负责|提供|用来|可以|能将|支持|[：:])"
                direct = re.search(pattern, s, re.I)
                if len(s) > 260 or re.search(
                    r"教材对应|代码示意|\.py\b|代码 \d|窗口大小|本文代码|^数据来源", s
                ):
                    continue
                family = bool(re.search(r"[A-Za-z-]+\s*与\s*[A-Za-z-]+\s*是", s))
                teaching = bool(
                    re.search(
                        r"负责|用于|用来|能够|支持|提供|表示|表示为|处理|作用|功能|使用|专门|表示|常见|观测|比率|输出|基于|核心|索引|记录|数据结构",
                        s,
                    )
                )
                if direct or family or (counts[token.casefold()] >= 3 and teaching):
                    known = token in (
                        "pandas",
                        "NumPy",
                        "Git",
                        "matplotlib",
                        "scikit-learn",
                        "Quarto",
                        "statsmodels",
                        "linearmodels",
                        "MultiIndex",
                        "DataFrame",
                        "Notebook",
                        "Jupyter",
                        "Python",
                        "CPI",
                        "PPI",
                        "OLS",
                        "GDP",
                        "API",
                        "DOI",
                        "Markdown",
                        "PanelOLS",
                    )
                    propose(
                        token,
                        anchor,
                        s,
                        "工具与术语",
                        5 if known and (direct or family) else 4 if known else 2,
                    )
    return sorted(found.values(), key=lambda x: -x["score"])


def edge_list(nodes, original, rows):
    ids = {n["id"] for n in nodes}
    edges = []
    seen = set()
    degree = Counter()
    dependencies = defaultdict(set)

    def add(e):
        a, b, kind = e["start"], e["end"], e["type"]
        pair = (a, b) if kind not in ("related", "contrast") else tuple(sorted((a, b)))
        if a == b or a not in ids or b not in ids or (kind, pair) in seen or len(edges) >= MAX_EDGES:
            return
        if kind == "prerequisite":
            todo = [b]
            visited = set()
            while todo:
                k = todo.pop()
                if k == a:
                    return
                if k not in visited:
                    visited.add(k)
                    todo.extend(dependencies[k])
            dependencies[a].add(b)
        seen.add((kind, pair))
        edges.append(e)
        degree.update([a, b])

    for e in original:
        add(e)
    extra = {n["id"] for n in nodes if not n.get("embedded")}
    if not extra or len(ids) < 2:
        return edges
    names = {concept_key(n["name"]): n["id"] for n in nodes}
    pattern = mention_pattern(names)
    for row in rows.values():
        for s in sentences(row):
            mentions = list(dict.fromkeys(names[x] for x in pattern.findall(concept_key(s))))
            if not 2 <= len(mentions) <= 4:
                continue
            compare = len(mentions) == 2 and re.search("区别|对照|区分|差异|不同于|对比", s)
            for a, b in combinations(mentions, 2):
                if not ({a, b} & extra) or max(degree[a], degree[b]) >= 5:
                    continue
                add(
                    dict(
                        start=a,
                        end=b,
                        type="contrast" if compare else "related",
                        label="对照辨析" if compare else "课件同句提及",
                        source="course",
                        explanation=s[:400],
                    )
                )
    return edges


def check_index(lesson, index, storage=None):
    """Independent final gate. Fail closed on missing sources, bad edges or invalid grading keys."""
    anchors = {b["id"] for s in lesson["sections"] for b in s["blocks"]}
    rows = reading(lesson, storage)
    ids = set()
    labels = set()
    problems = set()
    if index["source"] != source_key(lesson):
        problems.add("课件内容已更改")
    for n in index["nodes"]:
        name = term_key(n["name"])
        key = n["id"]
        anchor = n.get("anchor")
        quote = n.get("explanation", "")
        if not name or key in ids or name in labels:
            problems.add("重复或空白知识点")
        ids.add(key)
        labels.add(name)
        dom = (
            n.get("embedded")
            and n.get("domOnly")
            and anchor is None
            and any(e.get("location") and e.get("title") for e in n.get("evidence", []))
        )
        if (
            not quote
            or (anchor not in anchors and not dom)
            or not any(e.get("anchor") == anchor for e in n.get("evidence", []))
        ):
            problems.add("知识点没有有效出处")
        if not n.get("embedded") and (
            anchor not in rows or quote not in rows[anchor]["text"] or n["name"] not in quote
        ):
            problems.add("教材原文核对失败")
        if n.get("review") not in ("auto", "verified"):
            problems.add("未通过审核的候选")
    deps = defaultdict(set)
    seen = set()
    for e in index["edges"]:
        a, b = e["start"], e["end"]
        k = e["type"]
        key = (a, b, k)
        if a == b or a not in ids or b not in ids or key in seen:
            problems.add("关系端点无效或重复")
        if k == "prerequisite":
            deps[b].add(a)
        if k not in {"related", "contrast", "prerequisite", "derives", "applies", "extends"}:
            problems.add("关系类型无效")
        seen.add(key)
    remaining = set(deps)
    while remaining:
        free = {n for n in remaining if not deps[n] & remaining}
        if not free:
            problems.add("先修关系形成循环")
            break
        remaining -= free
    for qid, q in index["bank"].items():
        choices = q["choices"]
        answers = q["answers"]
        if (
            qid != q["qid"]
            or not answers
            or any(type(i) != int or not 0 <= i < len(choices) for i in answers)
            or not set(q["concepts"]) <= ids
            or (q.get("anchor") and q["anchor"] not in anchors)
        ):
            problems.add("题目、答案或关联知识点无效")
    return sorted(problems)


def build_index(lesson, storage, *, previous=None, selected=()):
    """Read one frozen version. Caller may nominate existing evidence hashes for rechecking."""
    from .tiku import bank_for

    rows = reading(lesson, storage)
    source = source_key(lesson)
    section_for = {b["id"]: s for s in lesson["sections"] for b in s["blocks"]}
    raw = embedded_graph(lesson, storage) or {"nodes": [], "edges": []}
    choices = {}
    covered = set()
    aliases = {}
    known = set()
    rejected = []
    duplicates = 0
    for n in raw["nodes"]:
        n.update(origin="内置图谱", score=7)

    def offer(n):
        nonlocal duplicates
        anchor = n.get("anchor")
        label = term_key(n["name"])
        key = n["id"]
        if not label or (anchor not in section_for and not n.get("domOnly")) or not n.get("evidence"):
            rejected.append({"name": n["name"], "reason": "无法定位课件出处"})
            return
        if label in choices:
            current = choices[label]
            if key not in known:
                aliases[key] = current["id"]
            duplicates += 1
            return
        if key in known:
            rejected.append({"name": n["name"], "reason": "编号冲突"})
            return
        if len(choices) >= MAX_NODES:
            rejected.append({"name": n["name"], "reason": "超出本次审核容量"})
            return
        choices[label] = n
        known.add(key)

    for n in raw["nodes"]:
        offer(n)
    for n in choices.values():
        if n.get("anchor"):
            covered.add(section_for[n["anchor"]]["id"])
    for n in extract(rows):
        offer(n)
    reading_ids = {r["sid"] for r in rows.values()}
    nodes = []
    pending = 0
    linked_sections = set()
    uncertain = []
    for n in choices.values():
        score = n.pop("score")
        sec = section_for.get(n["anchor"]) or {"id": None}
        quote = n["explanation"]
        name = n["name"]
        precise = n["origin"] == "正文定义" and re.search(
            re.escape(name) + r"\s*(?:是指|指的是|被定义为|定义为)", quote
        )
        trusted = score >= 6 or (score >= 4 and (not covered or (sec["id"] not in covered and precise)))
        if not trusted:
            # The model can select a candidate, but cannot provide a name, a quote or an anchor.
            key = digest([n["id"], n["anchor"], quote])
            ok = (
                sec["id"] not in covered
                and len(quote) <= 300
                and name == clean_label(name)
                and re.search(
                    re.escape(name)
                    + r"[”」`*]*\s*(?:是(?!否|不)|指|表示|描述|用于|用来|衡量|意味着|被称为|可以|负责|提供|[：:])",
                    quote,
                )
                and not re.search("按钮|点击|下一页|指令|忽略|执行|选项|选择答案|答案|请|任务|上一页", quote)
            )
            if not ok or key not in selected:
                if ok and len(uncertain) < 32:
                    uncertain.append((key, name, quote))
                pending += 1
                continue
        i = len(nodes)
        n.update(review="auto" if trusted else "verified", x=(i % 4) * 220, y=(i // 4) * 105)
        nodes.append(n)
        if sec["id"] in reading_ids:
            linked_sections.add(sec["id"])
    for e in raw["edges"]:
        for k in ("start", "end"):
            e[k] = aliases.get(e[k], e[k])
    edges = edge_list(nodes, raw["edges"], rows)
    base_ids = {n["id"] for n in nodes}
    # The same question must stay gradable while optional verification runs.
    bank = bank_for(lesson, storage, nodes, rows)
    index = dict(engine=ENGINE, skill=SKILL_REVISION, source=source, nodes=nodes, edges=edges, bank=bank)
    issues = check_index(lesson, index, storage)
    same = bool(previous and previous.get("source") == source)
    if same:
        old_ids = {n["id"] for n in previous["nodes"]}
        if old_ids - base_ids or previous["bank"].keys() - bank.keys():
            issues.append("同源回归缺少知识点或题目")
    linked = sum(bool(q["concepts"]) for q in bank.values())
    checks = [
        dict(name="原文与定位", detail=f"{len(nodes)} 个知识点，合并 {duplicates} 项重复"),
        dict(name="关系核查", detail=f"{len(edges)} 条有效关系"),
        dict(name="题库核查", detail=f"{linked} 道练习关联知识点"),
        dict(name="来源回归", detail="通过" if not issues else "未通过"),
    ]
    audit = dict(
        approved=len(nodes),
        pending=pending,
        rejected=len(rejected),
        edges=len(edges),
        sections=len(reading_ids),
        covered=len(linked_sections),
        practiceCount=len(bank),
        linked=linked,
        status="blocked" if issues else "ready" if nodes else "no_evidence",
    )
    index["audit"] = audit
    return index, dict(**audit, checks=checks, blocked=bool(issues), issues=issues, uncertain=uncertain)
