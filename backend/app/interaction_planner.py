# -*- coding: utf-8 -*-
"""交互课件制作决策器 v2：交互能力图谱 + 内容适配 + 组合与出新。

用户要求（2026-10-18）：交互要**多样**——代码运行、图表展示、图表运动等等；
平台要"学会各种各样的交互"，并**推陈出新**，按课件内容做出合适的交互。

v2 把"交互"从 6 个实验模板扩展成**能力图谱**：
  每种交互 = 模式（show/animate/operate/assess/explain）+ 依赖的数据/参数 + 渲染器状态；
  一节课件先按内容选**模式组合**，再选具体交互，最后做章节级"多样性/出新"约束。
仍然只做判断与配方：不调用模型、不生成内容、不碰视频链路。
"""
from __future__ import annotations

import re
from typing import Any, Iterable

# 学生端已有渲染器、可直接交付的模板（与 lesson_pipeline 启用集合一致，由测试守住）
AVAILABLE_TEMPLATES = ("forecast-lab-v1", "regression-lab-v1", "text-analysis-lab-v1", "sir-v1",
                       "network-structure-lab-v1", "network-models-lab-v1", "chart-v1", "quiz")
# 兼容旧名字
AVAILABLE = AVAILABLE_TEMPLATES

# ---------------------------------------------------------------------------
# 交互能力图谱
#   mode: show 静态呈现 / animate 运动演化 / operate 动手操作 / assess 测评 / explain 解释归因
#   renderer: available=学生端已能渲染；pending=待建（只做建议，不自动交付）
# ---------------------------------------------------------------------------
PATTERNS: dict[str, dict[str, Any]] = {
    "network-matrix": {"mode": "operate", "template": "network-structure-lab-v1", "renderer": "available",
                       "signals": ("network", "matrix"), "novelty": 4,
                       "label": "邻接矩阵与网络联动", "reason": "增删边或移除节点，观察度、密度和连通分量同步变化"},
    "network-models": {"mode": "operate", "template": "network-models-lab-v1", "renderer": "available",
                       "signals": ("network_models", "network"), "novelty": 4,
                       "label": "ER/WS/BA 模型实验", "reason": "固定随机种子并改变生成参数，比较网络结构与可验算指标"},
    # ---- 图表：展示 / 运动 / 联动 ----
    "chart-static": {"mode": "show", "template": "chart-v1", "renderer": "available",
                     "signals": ("numeric_series", "comparison"), "novelty": 1,
                     "label": "静态图表展示",
                     "reason": "教材数值适合先给出可读的柱/折线，建立数量直觉"},
    "chart-animate": {"mode": "animate", "template": None, "renderer": "pending",
                      "signals": ("time_series", "trend"), "novelty": 4,
                      "label": "图表运动（逐帧生长/柱状竞赛）",
                      "reason": "随时间变化的数据用运动呈现趋势，比静态图更能看出节奏与拐点"},
    "chart-slider": {"mode": "operate", "template": None, "renderer": "pending",
                     "signals": ("formula", "model_relation", "numeric_series"), "novelty": 5,
                     "label": "参数滑块 + 图表联动",
                     "reason": "公式/参数类内容让学生拖滑块看曲线怎么变形，是最直接的'手感'"},
    "chart-explore": {"mode": "operate", "template": None, "renderer": "pending",
                      "signals": ("numeric_series", "figure"), "novelty": 3,
                      "label": "图表探索（悬停读数/区间选择）",
                      "reason": "有多种数值的图表允许学生自己框选区间、读数，培养数据敏感度"},
    # ---- 可操作实验（已有执行器）----
    "forecast-lab": {"mode": "operate", "template": "forecast-lab-v1", "renderer": "available",
                     "signals": ("time_series", "numeric_series"), "novelty": 3,
                     "label": "时间序列预测实验",
                     "reason": "可编辑序列 + 调窗口/平滑系数，看拟合与预测怎么变"},
    "regression-lab": {"mode": "operate", "template": "regression-lab-v1", "renderer": "available",
                       "signals": ("scatter_data", "model_relation", "numeric_series"), "novelty": 3,
                       "label": "回归/相关实验",
                       "reason": "拖动数据点看斜率、残差与 R²，比读结论更能讲清回归"},
    "text-lab": {"mode": "operate", "template": "text-analysis-lab-v1", "renderer": "available",
                 "signals": ("text_corpus", "text_terms"), "novelty": 3,
                 "label": "文本分析实验",
                 "reason": "编辑语料与词典，看分词、词频与情感贡献"},
    "sir-lab": {"mode": "operate", "template": "sir-v1", "renderer": "available",
                "signals": ("propagation", "network"), "novelty": 3,
                "label": "传播模型实验",
                "reason": "调传播率/恢复率看峰值与阈值，解释级联现象"},
    # ---- 代码：运行 / 分步 / 改写 ----
    "code-run": {"mode": "operate", "template": "python-lab-v1", "renderer": "pending",
                 "signals": ("algorithm", "code", "computation"), "novelty": 5,
                 "label": "真代码运行（可改一行再跑）",
                 "reason": "算法章节让学生改参数/改一行代码立即看输出，是最有说服力的交互"},
    "code-step": {"mode": "animate", "template": None, "renderer": "pending",
                  "signals": ("algorithm", "process"), "novelty": 4,
                  "label": "代码/算法分步执行",
                  "reason": "逐步高亮执行到哪一行、变量怎么变，比整段跑完更易理解"},
    "code-fill": {"mode": "assess", "template": None, "renderer": "pending",
                  "signals": ("algorithm", "code"), "novelty": 3,
                  "label": "代码填空/改错",
                  "reason": "把关键一行挖空让学生补，检验是否真懂而不仅是看懂"},
    # ---- 图形与示意 ----
    "schematic-build": {"mode": "animate", "template": None, "renderer": "pending",
                        "signals": ("process", "formula"), "novelty": 4,
                        "label": "示意图逐步构建",
                        "reason": "复杂结构分步画出来（先骨架再标注），比一张成品图好讲"},
    "network-drag": {"mode": "operate", "template": None, "renderer": "pending",
                     "signals": ("network", "propagation"), "novelty": 5,
                     "label": "可拖拽关系网络",
                     "reason": "拖动节点/改边权，直接看到结构变化如何影响传播"},
    "timeline-play": {"mode": "animate", "template": None, "renderer": "pending",
                      "signals": ("time_series", "case"), "novelty": 3,
                      "label": "时间轴回放",
                      "reason": "按时间推进事件/指标，适合叙事型与历史型材料"},
    "derivation-step": {"mode": "explain", "template": None, "renderer": "pending",
                        "signals": ("formula",), "novelty": 3,
                        "label": "公式分步推导",
                        "reason": "一行一步推导并配旁注，避免公式一屏砸下来"},
    "shap-waterfall": {"mode": "explain", "template": None, "renderer": "pending",
                       "signals": ("model_interpretation", "model_relation"), "novelty": 5,
                       "label": "归因瀑布图/依赖图",
                       "reason": "模型解释类内容用归因瀑布/依赖图，把'为什么这个预测'讲实"},
    "heatmap-explore": {"mode": "show", "template": None, "renderer": "pending",
                        "signals": ("matrix", "comparison"), "novelty": 3,
                        "label": "热力图/矩阵探索",
                        "reason": "相关系数、载荷矩阵适合热力图，并可联动选中行列"},
    "term-card": {"mode": "show", "template": None, "renderer": "pending",
                  "signals": ("definition",), "novelty": 1,
                  "label": "术语卡/概念对照",
                  "reason": "首次出现的术语用卡片解释并链回教材原句"},
    # ---- 测评 ----
    "quiz-mcq": {"mode": "assess", "template": "quiz", "renderer": "available",
                 "signals": ("definition", "comparison", "case"), "novelty": 1,
                 "label": "随堂单选（带解析）",
                 "reason": "关键判断用带解析的单选，检验理解而不只是记忆"},
    "quiz-order": {"mode": "assess", "template": None, "renderer": "pending",
                   "signals": ("process", "algorithm"), "novelty": 3,
                   "label": "排序/拖拽匹配题",
                   "reason": "流程与步骤类内容用排序题，比选择题更贴近真实理解"},
    "quiz-case": {"mode": "assess", "template": None, "renderer": "pending",
                  "signals": ("case",), "novelty": 3,
                  "label": "情境决策题",
                  "reason": "给真实情境让学生选方案并说明理由，训练迁移"},
}

# 无特征可依时的兜底：至少让学生看到图、做一题
FALLBACK = ("chart-static", "quiz-mcq")

_MODES = {"show": "呈现", "animate": "运动", "operate": "操作", "assess": "测评", "explain": "解释"}

FEATURE_LABELS = {
    "time_series": "时间序列", "numeric_series": "数值序列", "scatter_data": "成对数值",
    "model_relation": "变量关系/拟合", "text_corpus": "文本语料", "text_terms": "词表/术语",
    "propagation": "传播/扩散", "network": "关系网络", "comparison": "对比",
    "definition": "概念定义", "case": "案例情境", "formula": "公式推导", "process": "流程步骤",
    "algorithm": "算法/步骤", "code": "代码", "computation": "计算过程", "trend": "趋势",
    "model_interpretation": "模型解释", "matrix": "矩阵/相关系数", "figure": "教材插图",
}

_NUM = re.compile(r"-?\d+(?:\.\d+)?%?")
_TIME_WORDS = ("年", "季度", "月", "周", "时间", "序列", "趋势", "同比", "环比", "预测")
_NETWORK_WORDS = ("网络", "传播", "传染", "扩散", "节点", "关系", "级联", "联保", "供应链")
_MODEL_WORDS = ("回归", "拟合", "分类", "聚类", "决策树", "随机森林", "XGBoost", "因子", "主成分")
_INTERPRET_WORDS = ("SHAP", "归因", "解释", "贡献", "重要性", "瀑布")
_TEXT_WORDS = ("文本", "语料", "情感", "分词", "词频", "主题模型", "叙事")
_TEXT_TERM_WORDS = ("分词", "词表", "词典", "词频", "术语", "向量表示", "TF-IDF")
_CASE_WORDS = ("案例", "情境", "举例", "例如", "故事", "情景", "场景")
_FORMULA_WORDS = ("公式", "定理", "推导", "证明", "定义")
_PROCESS_WORDS = ("步骤", "流程", "过程", "首先", "然后", "最后", "第一步")
_ALGORITHM_WORDS = ("算法", "迭代", "估计", "求解", "模型", "训练", "检验", "计算", "函数")
_CODE_WORDS = ("代码", "Python", "运行", "输出", "import", "print(")


def _block_text(block: dict[str, Any]) -> str:
    content = block.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, dict):
        return " ".join(str(content.get(key) or "") for key in ("text", "title", "label", "formula", "latex"))
    return ""


def profile_blocks(blocks: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """把一节的块折算成内容特征（确定性，零成本）。"""
    texts, numbers, kinds = [], 0, {}
    for block in blocks:
        text = _block_text(block)
        texts.append(text)
        numbers += len(_NUM.findall(text))
        kind = str(block.get("block_type") or "")
        kinds[kind] = kinds.get(kind, 0) + 1
    joined = " ".join(texts)
    features: set[str] = set()
    if numbers >= 3:
        features.add("numeric_series")
        if any(word in joined for word in _TIME_WORDS):
            features.add("time_series")
    if any(word in joined for word in ("趋势", "上升", "下降", "增长", "衰减", "变化")):
        features.add("trend")
    if any(word in joined for word in _NETWORK_WORDS):
        features.add("network")
        if any(word in joined for word in ("传播", "传染", "扩散", "级联")):
            features.add("propagation")
    if re.search(r"ER|WS|BA|随机图|随机网络|小世界|无标度|优先连接", joined):
        features.add("network_models")
    if any(word in joined for word in _MODEL_WORDS):
        features.add("model_relation")
    if any(word in joined for word in _INTERPRET_WORDS):
        features.add("model_interpretation")
    if any(word in joined for word in _TEXT_WORDS):
        features.add("text_corpus")
    if any(word in joined for word in _TEXT_TERM_WORDS):
        features.add("text_terms")
    if any(word in joined for word in _CASE_WORDS):
        features.add("case")
    if any(word in joined for word in _FORMULA_WORDS) or "formula" in kinds:
        features.add("formula")
    if any(word in joined for word in _PROCESS_WORDS):
        features.add("process")
    if any(word in joined for word in _ALGORITHM_WORDS):
        features.add("algorithm")
    if any(word in joined for word in _CODE_WORDS):
        features.add("code")
    if any(word in joined for word in ("计算", "估计", "求解", "统计量")):
        features.add("computation")
    if "table" in kinds or any(word in joined for word in ("对比", "比较", "差异", "相反")):
        features.add("comparison")
    if "figure" in kinds:
        features.add("figure")
    if "矩阵" in joined or "相关系数" in joined or "correlation" in joined.lower():
        features.add("matrix")
    if "table" in kinds:
        features.add("scatter_data") if numbers >= 6 else None
    if len(joined) >= 120 and any(word in joined for word in ("定义", "概念", "是指", "称为")):
        features.add("definition")
    return {"features": features, "chars": len(joined), "numbers": numbers, "kinds": kinds,
            "text": joined}


def _score(pattern: str, features: set[str]) -> int:
    if pattern == "network-models" and "network_models" not in features:
        return 0
    if pattern == "network-matrix" and "network" not in features:
        return 0
    info = PATTERNS[pattern]
    matches = sum(1 for signal in info["signals"] if signal in features)
    if not matches:
        return 0
    return matches * 2 + (1 if info["renderer"] == "available" else 0)


def recommend_section(features: set[str], *, max_operate: int = 1, max_total: int = 2,
                      used: set[str] | None = None) -> list[dict[str, Any]]:
    """给一节生成配方：先按内容挑"主交互"，再补一个呈现/测评；优先新交互与可用渲染器。"""
    used = used or set()
    ranked = []
    for pattern, info in PATTERNS.items():
        score = _score(pattern, features)
        if score <= 0:
            continue
        novelty = 0 if pattern in used else info["novelty"]
        # 内容匹配优先，其次"没出现过的交互"，最后可用渲染器（分数里已加 1）
        ranked.append((score, novelty, pattern))
    ranked.sort(key=lambda row: (-row[0], -row[1], row[2]))

    picks: list[str] = []
    operated = 0
    for score, novelty, pattern in ranked:
        info = PATTERNS[pattern]
        if info["mode"] == "operate":
            if operated >= max_operate:
                continue
            operated += 1
        picks.append(pattern)
        if len(picks) >= max_total:
            break
    if not picks:
        # 完全没有可判断的内容特征：不硬凑兜底，交给章节级覆盖告警（教师需要知道这节缺料）
        return []
    # 交付底线：配方里至少要有一个**学生端能渲染**的交互，否则补兜底
    if not any(PATTERNS[pattern]["renderer"] == "available" for pattern in picks):
        for pattern in FALLBACK:
            if pattern not in picks:
                picks.append(pattern)
                break
    recipes = []
    for pattern in picks:
        info = PATTERNS[pattern]
        recipes.append({
            "pattern": pattern, "mode": info["mode"], "mode_label": _MODES[info["mode"]],
            "template": info["template"], "label": info["label"], "reason": info["reason"],
            "renderer": info["renderer"], "available": info["renderer"] == "available",
            "score": _score(pattern, features), "novelty": info["novelty"],
        })
    return recipes


def pending_suggestions(features: set[str]) -> list[dict[str, Any]]:
    """内容更强、但渲染器还没上线的交互：只作路线图建议，不进入交付。"""
    rows = []
    for pattern, info in PATTERNS.items():
        if info["renderer"] != "pending":
            continue
        score = sum(1 for signal in info["signals"] if signal in features)
        if score >= 1:
            rows.append({"pattern": pattern, "label": info["label"], "mode": info["mode"],
                         "template": info["template"], "reason": info["reason"],
                         "renderer": info["renderer"], "available": False,
                         "novelty": info["novelty"]})
    rows.sort(key=lambda row: -row["novelty"])
    return rows[:4]


def plan_sections(sections: list[dict[str, Any]]) -> dict[str, Any]:
    """章节级配方：逐节推荐 + 模式组合 + 出新约束 + 覆盖告警。"""
    plans, used = [], set()
    previous_modes: set[str] = set()
    for section in sections:
        profile = profile_blocks(section.get("blocks") or [])
        recipes = recommend_section(profile["features"], used=used)
        modes = {row["mode"] for row in recipes}
        # 出新：与上一节模式完全相同时，补一个不同模式的可交付兜底
        if previous_modes and modes and modes == previous_modes:
            for pattern in ("chart-static", "quiz-mcq"):
                if pattern not in {row["pattern"] for row in recipes}:
                    info = PATTERNS[pattern]
                    recipes.append({"pattern": pattern, "mode": info["mode"],
                                    "mode_label": _MODES[info["mode"]], "template": info["template"],
                                    "label": info["label"],
                                    "reason": info["reason"] + "（与上一节模式重复，补一个不同模式）",
                                    "renderer": info["renderer"],
                                    "available": info["renderer"] == "available",
                                    "score": 0, "novelty": info["novelty"]})
                    modes.add(info["mode"])
                    break
        for recipe in recipes:
            used.add(recipe["pattern"])
            recipe["reason"] = f"{recipe['reason']}（本节特征：{'、'.join(sorted(profile['features'])) or '无'}）"
        previous_modes = modes
        plans.append({"section_id": section.get("section_id"), "title": section.get("title"),
                      "features": sorted(profile["features"]),
                      "modes": sorted(modes), "recipes": recipes,
                      "pending": pending_suggestions(profile["features"]),
                      "covered": bool(recipes)})
    covered = [plan for plan in plans if plan["covered"]]
    all_modes = {mode for plan in covered for mode in plan["modes"]}
    template_usage: dict[str, int] = {}
    for plan in plans:
        for row in plan["recipes"]:
            if row["template"]:
                template_usage[row["template"]] = template_usage.get(row["template"], 0) + 1
    return {"plans": plans, "covered_sections": len(covered), "total_sections": len(plans),
            "distinct_patterns": len({row["pattern"] for plan in covered for row in plan["recipes"]}),
            "modes_used": sorted(all_modes), "template_usage": template_usage,
            "warnings": [f"第 {plan['section_id']} 节没有可交付互动，建议至少补图表或测验"
                         for plan in plans if not plan["covered"]]}


def interaction_vocabulary_prompt() -> str:
    """注入设计阶段的"交互语汇"：教模型按内容选模式与交互，并允许组合出新。"""
    lines = ["交互设计语汇（按内容选交互，不按模板凑数量；允许组合出新，但必须能落到已有能力）："]
    by_mode: dict[str, list[str]] = {}
    for pattern, info in PATTERNS.items():
        status = "可交付" if info["renderer"] == "available" else "待渲染器"
        by_mode.setdefault(info["mode"], []).append(f"{info['label']}（{pattern}，{status}）")
    for mode, items in by_mode.items():
        lines.append(f"- {mode}（{_MODES[mode]}）类：{'；'.join(items)}")
    lines += [
        "- 每节至少一个'操作'或'运动'类交互；图表只是呈现，不能冒充可计算实验。",
        "- 数据随时间变化→优先图表运动/时间轴；有公式与参数→滑块联动或分步推导；有算法与代码→真代码运行或分步执行；有网络与传播→可拖拽图或传播模型。",
        "- 同一章不要连续三节用同一种交互；同一节最多一个主实验，可配一个呈现或测评。",
        "- 教材没有的数字不能编；复杂结构先分步构建再给成品图。",
    ]
    return "\n".join(lines)


# 兼容旧调用名
planner_prompt_block = interaction_vocabulary_prompt
