"""Derive a concept graph from the current published course."""
from hashlib import sha256
from itertools import combinations
import json
import re
from unicodedata import normalize


def concept_key(name: str) -> str:
    return " ".join(normalize("NFKC", name).casefold().split())


NUMBER = re.compile(r"^\d+(?:\.\d+)*[.、]?\s+")
LIST_MARKER = re.compile(r"^\s*(?:[-*•]\s+|[（(]\d+[）)]\s*|\d+[.、]\s*)")
EXERCISE = re.compile(r"^(?:第[一二三四五六七八九十\d]+[章节]\s*)?(?:(?:章[末后]|节[末后]|课后|随堂)\s*)?(?:练习题?|习题|测验|自测|测试题?|思考题|参考答案|习题解答|答案与解析)(?:$|\s|[：:（(第])")
SENTENCE = re.compile(r"[^。！？；\n]+[。！？；]?")
DEFINITION = re.compile(
    r"^(?:所谓\s*)?(?P<name>[\u3400-\u9fffA-Za-z][\u3400-\u9fffA-Za-z0-9·\- ]{1,25}?"
    r"(?:\s*[（(][A-Za-z][A-Za-z0-9 -]{1,11}[）)])?)"
    r"(?P<verb>是指|指的是|定义为|又称|也称|用于|是(?:一种|一类))(?P<body>.+)"
)
TOPIC = re.compile(r"[\u3400-\u9fffA-Za-z0-9·\-]{2,22}?(?:自回归|因果检验|回归模型|平稳性|协整检验|脉冲响应|方差分解)(?:\s*[（(][A-Z][A-Z0-9-]{1,9}[）)])?")
PREFIX = re.compile(r"^(?:(?:在本节|在此|这里|下面|首先|例如|此处|本节|本章|我们|本题|通常|使用|采用|讨论|介绍|根据|所谓|进行)\s*)+")
ABBREVIATION = re.compile(r"\s*[（(][A-Za-z][A-Za-z0-9 -]{1,11}[）)]$")
TECHNICAL_ENDING = re.compile(
    r"(?:模型|序列|检验|函数|效应|系数|估计(?:量|法)?|指数|指标|弹性|分布|概率|需求|供给|"
    r"假设|条件|定理|原理|法则|规律|方程|参数|变量|算法|均衡|协整|回归|相关性|平稳性|价格|成本|收益|乘数)$"
)
PROSE_LABEL = re.compile(
    r"^(?:但|而|因此|所以|不过|回到|案例|例题|场景|小结|问题|任务|给学生|我们|请|接下来|输出)"
    r"|(?:的动机|被忽视|事实是|价值因此|有趣的|的反应|的答案|包括|如下|的建议|的一步|怎么|为何|之所以)"
)
TECHNICAL_TERMS = {
    "多元时间序列": ("多变量时间序列", "multivariate time series"),
    "单变量时间序列": ("单元时间序列", "univariate time series"),
    "向量自回归（VAR）": ("向量自回归", "VAR", "vector autoregression"),
    "向量误差修正模型（VECM）": ("向量误差修正模型", "VECM", "vector error correction model"),
    "格兰杰因果检验": ("格兰杰因果检验", "格兰杰因果关系", "Granger causality"),
    "协整": ("协整", "cointegration"),
    "协整检验": ("协整检验",),
    "伪回归": ("伪回归", "虚假回归", "spurious regression"),
    "脉冲响应函数": ("脉冲响应函数", "脉冲响应", "IRF", "impulse response"),
    "预测误差方差分解": ("预测误差方差分解", "方差分解", "FEVD"),
    "滞后阶数": ("滞后阶数", "滞后期数", "lag order"),
    "弱平稳性": ("弱平稳性", "弱平稳", "weak stationarity"),
    "单位根检验": ("单位根检验", "ADF 检验", "ADF检验", "unit root test"),
    "消费者价格指数（CPI）": ("消费者价格指数", "居民消费价格指数", "CPI"),
    "工业生产者出厂价格指数（PPI）": ("工业生产者出厂价格指数", "生产者价格指数", "PPI"),
}
LABELS = {"定义", "统计定义", "概念", "术语", "基本概念", "要点", "核心思想", "原理", "注意",
          "例子", "案例", "结论", "步骤", "方法", "材料", "分析", "提示", "形式化", "输出",
          "小结", "背景", "典型场景", "复习", "回顾", "应用", "拓展"}
EXPLANATORY = re.compile(r"是指|指的是|定义为|用于|用来|识别|衡量|描述|跟踪|刻画|判断|反映|比较|描写|被定义为|估计|表示|检验|通过")
TERM_MEANING = re.compile(r"^(?:是指|指的是|定义为|用于|用来|用|衡量|反映|表示|描述|刻画|说明|指|由|以|度量|比较|估计)")
BACKGROUND = re.compile(r"(?:\d{4}\s*年|曾获|获得诺贝尔|共同开创|最早提出)")
NON_READING = {"video", "experiment", "quiz", "exercise", "question", "heading", "code",
               "pylab", "figure", "image", "multiple_choice", "fill_blank"}


def mention_pattern(aliases):
    items = sorted(set(aliases), key=len, reverse=True)
    return re.compile("|".join(
        rf"(?<![a-z0-9]){re.escape(item)}(?![a-z0-9])" if item.isascii() else re.escape(item)
        for item in items
    )) if items else None


TECHNICAL_NAMES = {concept_key(alias): name for name, aliases in TECHNICAL_TERMS.items() for alias in (name, *aliases)}
TECHNICAL_MENTIONS = mention_pattern(TECHNICAL_NAMES)


def heading(value: str) -> str:
    return re.sub(r"^\s*#{1,6}\s+", "", value).strip()


def block_text(block: dict) -> str:
    text = (block.get("text") or "").strip()
    if text.startswith(("{", "[")):
        try:
            content = json.loads(text)
        except ValueError:
            return "" if re.match(r'^\{\s*"', text) else text
        if isinstance(content, dict):
            return structured_text(content)
        if isinstance(content, list):
            return ""
    return text


def structured_text(content) -> str:
    if isinstance(content, str):
        return block_text({"text": content})
    if not isinstance(content, dict):
        return ""
    for key in ("text", "caption", "alt"):
        value = content.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    inline = content.get("inline")
    if isinstance(inline, list):
        return "".join(part["text"] for part in inline if isinstance(part, dict)
                       and part.get("type") != "math" and isinstance(part.get("text"), str)).strip()
    return ""


def term_name(value: str) -> str:
    value = PREFIX.sub("", NUMBER.sub("", heading(value)).strip().strip("*“”" + chr(96)))
    if value in LABELS:
        return ""
    if PROSE_LABEL.search(value) or not re.fullmatch(r"[\w·\- /（()）]+", value):
        return ""
    if re.search(r"如何|什么|示例|练习|本节|本章|这个|它的|是否|可以|框架下", value):
        return ""
    return value if 2 <= len(value) <= 36 and not EXERCISE.match(value) else ""


def base_term(value: str) -> str:
    return concept_key(ABBREVIATION.sub("", value))


def term_key(value: str) -> str:
    normal = base_term(value)
    return base_term(TECHNICAL_NAMES.get(concept_key(value), TECHNICAL_NAMES.get(normal, value)))


def formula_text(block: dict) -> str:
    formula = (block.get("formula") or "").strip()
    expression = re.sub(r"\\text\{[^{}]*\}", "", formula)
    if formula.startswith('{"') or re.search(r"[\u3400-\u9fff。；]", expression):
        return ""
    return formula


def canonical_term(value):
    return TECHNICAL_NAMES.get(concept_key(value), TECHNICAL_NAMES.get(base_term(value), value))


def candidates(sentence, explicit, topics):
    sentence = LIST_MARKER.sub("", sentence).replace("**", "").strip()
    label, divider, meaning = sentence.replace("：", ":", 1).partition(":")
    if divider and len(meaning.strip(" 。")) >= 5 and (name := term_name(label)):
        canonical = canonical_term(name)
        known = concept_key(canonical) in TECHNICAL_NAMES
        if explicit or known or (TECHNICAL_ENDING.search(base_term(name)) and TERM_MEANING.match(meaning.strip())):
            yield canonical, 5
            return
    if divider and label.strip() in {"定义", "统计定义", "基本定义", "核心思想"} \
            and len(meaning.strip(" 。")) >= 10 and len(topics) == 1:
        yield topics[0], 4
    definition = DEFINITION.match(sentence)
    if definition and len(definition["body"].strip(" 。")) >= 5:
        if name := term_name(definition["name"]):
            if definition["verb"] != "用于" or explicit or \
                    TECHNICAL_ENDING.search(base_term(name)) or concept_key(name) in TECHNICAL_NAMES:
                yield canonical_term(name), 5
    normalized = concept_key(sentence)
    for matched in TECHNICAL_MENTIONS.finditer(normalized):
        name = TECHNICAL_NAMES[matched[0]]
        if len(sentence) >= len(matched[0]) + 10:
            yield name, 1 if BACKGROUND.search(sentence) else 3 if EXPLANATORY.search(sentence) else 2


def published_graph(lesson: dict, storage_dir=None) -> dict:
    from .neizhi_tupu import embedded_graph
    if graph := embedded_graph(lesson, storage_dir):
        return graph
    terms = {}
    passages = []
    formulas = []
    interactive = {block.get("block_id"): block for block in (lesson.get("interactive") or {}).get("blocks", [])
                   if isinstance(block, dict)}
    for section_index, section in enumerate(lesson.get("sections", [])):
        title = heading(section["title"])
        if EXERCISE.match(NUMBER.sub("", title)) or section.get("id") == "chapter_exercises":
            continue
        number = section.get("number", "")
        topics = list(dict.fromkeys(filter(None, (
            term_name(re.split(r"(?:以及|框架下的|进行|与|和|做)", topic)[-1])
            for topic in TOPIC.findall(title)
        ))))
        section_terms = {}
        for block in section.get("blocks", []):
            anchor = block["id"]
            original = interactive.get(anchor, {})
            text = block_text(block)
            if block.get("type") == "formula":
                if text and (formula := formula_text(block)):
                    formulas.append((section_index, text, formula))
                continue
            if block.get("type") in NON_READING or block.get("title") == "教材图示" \
                    or original.get("block_type") in NON_READING or EXERCISE.match(heading(block.get("title") or "")):
                continue
            original_text = structured_text(original.get("content"))
            if len(original_text) > len(text):
                text = original_text
            for sentence in (match.group().strip() for match in SENTENCE.finditer(text)):
                if len(sentence) >= 10:
                    passages.append(sentence)
                explicit = block.get("title") in {"术语", "概念定义"}
                for name, rank in candidates(sentence, explicit, topics):
                    key = term_key(name)
                    evidence = dict(title=title, location="教材术语" if explicit else "课程正文", anchor=anchor)
                    node = section_terms.setdefault(key, {"evidence": [], "rank": 0})
                    if rank > node["rank"]:
                        node.update(name=name, rank=rank, anchor=anchor, section=number,
                                    section_index=section_index, explanation=sentence.replace("**", "")[:700])
                        node["evidence"] = [evidence, *[other for other in node["evidence"] if other != evidence]][:8]
                    elif evidence not in node["evidence"] and len(node["evidence"]) < 8:
                        node["evidence"].append(evidence)
        inferred = [key for key in section_terms if section_terms[key]["rank"] < 5]
        accepted = set(sorted(inferred, key=lambda key: -section_terms[key]["rank"])[:12])
        for key, node in section_terms.items():
            if node["rank"] < 5 and key not in accepted:
                continue
            previous = terms.get(key)
            if previous is None:
                terms[key] = node
                continue
            first, second = (node, previous) if node["rank"] > previous["rank"] else (previous, node)
            evidence_by_section = {row["title"]: row for row in reversed(first["evidence"] + second["evidence"])}
            first["evidence"] = list(evidence_by_section.values())[::-1][:8]
            terms[key] = first

    for index, (key, node) in enumerate(terms.items()):
        node.pop("rank")
        section_index = node.pop("section_index")
        node.update(id="term-" + sha256(concept_key(node["name"]).encode()).hexdigest()[:20],
                    x=(index % 3) * 310, y=(index // 3) * 155, source="course")
        node["evidence"] = list({row["title"]: row for row in reversed(node["evidence"])}.values())[::-1]
        node["formula"] = next((formula for section, text, formula in formulas
                                if section == section_index and key in concept_key(text)), "")
    edges = []
    if len(terms) > 1:
        aliases = {alias: term_key(name) for alias, name in TECHNICAL_NAMES.items() if term_key(name) in terms}
        aliases.update((key, key) for key in terms)
        pattern = mention_pattern(aliases)
        evidence = {}
        for index, sentence in enumerate(passages):
            keys = list(dict.fromkeys(aliases[match] for match in pattern.findall(concept_key(sentence))))
            for first, second in combinations(keys, 2):
                pair = tuple(sorted((first, second)))
                priority = (not bool(EXPLANATORY.search(sentence)), len(keys), index)
                if pair not in evidence or priority < evidence[pair][0]:
                    evidence[pair] = (priority, sentence)
        degree = dict.fromkeys(terms, 0)
        for (first, second), (_, sentence) in sorted(evidence.items(), key=lambda pair: pair[1][0]):
            if max(degree[first], degree[second]) >= 4:
                continue
            degree[first] += 1
            degree[second] += 1
            edges.append(dict(start=terms[first]["id"], end=terms[second]["id"], source="course",
                              type="related", label="课件同句提及", explanation=sentence[:400]))
    return dict(nodes=list(terms.values()), edges=edges)
