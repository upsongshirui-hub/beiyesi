# -*- coding: utf-8 -*-
"""课件质量评分卡（离线、确定性、可回归）。

背景：平台已经能生成课件，但「一份课件到底好不好」长期没有可比较的读数——
发布门禁只有 ``REVIEW_REQUIRED``（模型终审未过需教师确认），而模型终审是
**相对判断**（这一版和上一版比有没有变差），回答不了「换模型/换模板之后变好没有」。
本模块把「课件质量」拆成 6 个可计算维度，输入是一份**已经完成的资源生成 job**
（``backend/data/materials/job_<id>.json``），**不调用任何模型、不读网络**，输出
评分卡、阻断项和改进建议。

设计边界：

* 只做**参考评分**，不替代发布门禁。发布硬阻断仍由 ``REVIEW_REQUIRED`` 与
  ``content_review`` 负责；judge/评分卡的抖动不能误杀教师成果。
* 指标全部来自 job 的**已落盘证据**（``result.generation_evidence`` 与
  ``pipeline_usage`` / ``stage_evidence``），同一输入必然同一分数，可用于 A/B。
* 维度权重是**可版本化的**：改动阈值/权重必须改 ``SCORECARD_VERSION``，
  并同步本模块的维度说明与 ``backend/tests/test_courseware_scorecard.py``。

维度（满分 100）：

===========  =====  ============================================================
维度          权重   看什么
===========  =====  ============================================================
结构完整性    15     任务成功、revision 落盘、任务书/资源/正文块三者的数量关系
来源可溯      15    每个活动绑定真实正文块；测验有解析；无「静默降级」
互动多样性    20    模板族覆盖、rich 占比、非测验占比、单模板集中度
执行证据      15    受控执行是否通过、用例是否真跑、是否如实标注浏览器未验收
审核与修订    20    初审/终审结论、blocking 是否闭环、修订轮次、发布快检
稳定与成本    15    时长、阶段证据完整性、检查点身份、token/项、校验事件
===========  =====  ============================================================
"""
from __future__ import annotations

import json
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

SCORECARD_VERSION = "courseware-quality-v2"

# 必须与 backend/app/lesson_pipeline.py 的 generation_registry() 保持一致。
# 一致性由 backend/tests/test_courseware_scorecard.py 里的守卫测试守住；
# 不直接 import lesson_pipeline，是为了让本模块可以被任何离线脚本安全导入。
ENABLED_TEMPLATES = (
    "network-structure-lab-v1",
    "network-models-lab-v1",
    "forecast-lab-v1",
    "regression-lab-v1",
    "text-analysis-lab-v1",
    "sir-v1",
    "chart-v1",
    "quiz",
)
RICH_TEMPLATES = {
    "network-structure-lab-v1",
    "network-models-lab-v1",
    "forecast-lab-v1",
    "regression-lab-v1",
    "text-analysis-lab-v1",
    "sir-v1",
}
# 模板 → 交互族，用于计算互动多样性；与技能包的交互能力图谱对应。
TEMPLATE_FAMILIES = {
    "network-structure-lab-v1": "网络结构与矩阵",
    "network-models-lab-v1": "网络生成与比较",
    "forecast-lab-v1": "参数与预测实验",
    "regression-lab-v1": "拟合与诊断",
    "text-analysis-lab-v1": "文本与符号处理",
    "sir-v1": "机制与传播",
    "chart-v1": "辅助图表",
    "quiz": "随堂测验",
}

DIMENSIONS = (
    ("structure", "结构完整性", 15),
    ("traceability", "来源可溯", 15),
    ("diversity", "互动多样性", 20),
    ("execution", "执行证据", 15),
    ("review", "审核与修订", 20),
    ("stability", "稳定与成本", 15),
)

# 评分卡目标（与 docs 中 KPI 表一致；阈值改动需升 SCORECARD_VERSION）。
TARGETS = {
    "duration_minutes": 20.0,
    "tokens_per_item": 60000,
    "min_families_good": 3,
    "rich_ratio_good": 0.30,
    "non_quiz_ratio_good": 0.40,
    "binding_ratio_block": 0.80,
    "source_ratio_block": 0.80,
}


def load_job(path: str | Path) -> dict[str, Any]:
    """读取一份 job JSON（QmdStore 落盘的 ``job_<id>.json``）。"""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def iter_jobs(data_dir: str | Path, operation: str = "qmd_to_resources") -> Iterable[dict[str, Any]]:
    """按完成时间倒序迭代某目录下的资源生成 job。"""
    root = Path(data_dir)
    jobs: list[dict[str, Any]] = []
    for path in root.glob("job_*.json"):
        try:
            job = load_job(path)
        except (OSError, ValueError):
            continue
        if job.get("operation") != operation:
            continue
        jobs.append(job)
    jobs.sort(key=lambda item: str(item.get("completed_at") or item.get("created_at") or ""), reverse=True)
    return jobs


def latest_job(data_dir: str | Path, operation: str = "qmd_to_resources") -> dict[str, Any] | None:
    return next(iter(iter_jobs(data_dir, operation)), None)


def _iso(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None


def _duration_minutes(job: dict[str, Any]) -> float | None:
    start, end = _iso(job.get("created_at")), _iso(job.get("completed_at"))
    if not start or not end:
        return None
    return round(max((end - start).total_seconds(), 0.0) / 60.0, 1)


def _evidence(job: dict[str, Any]) -> dict[str, Any]:
    result = job.get("result") or {}
    return result.get("generation_evidence") or {}


def _blueprint(evidence: dict[str, Any]) -> dict[str, Any]:
    return evidence.get("design_blueprint") or evidence.get("initial_design_blueprint") or {}


def _items(evidence: dict[str, Any]) -> list[dict[str, Any]]:
    return [item for item in (_blueprint(evidence).get("items") or []) if isinstance(item, dict)]


def _gaps(evidence: dict[str, Any]) -> list[dict[str, Any]]:
    return [gap for gap in (_blueprint(evidence).get("capability_gaps") or []) if isinstance(gap, dict)]


def _interactive_resources(job: dict[str, Any]) -> list[dict[str, Any]]:
    resources = (job.get("result") or {}).get("resources") or []
    return [row for row in resources if isinstance(row, dict) and row.get("template_id")]


def _block_ids(job: dict[str, Any]) -> dict[str, str]:
    """返回 block_id → block_type。只认真实正文块，不把任务项引用反推成块。"""
    result = job.get("result") or {}
    blocks = result.get("blocks") or (result.get("qmd") or {}).get("blocks") or []
    mapping: dict[str, str] = {}
    for block in blocks:
        if isinstance(block, dict) and block.get("block_id"):
            mapping[str(block["block_id"])] = str(block.get("block_type") or "paragraph")
    return mapping


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return list(value)
    return [value]


def _has_text(item: dict[str, Any], key: str) -> bool:
    value = item.get(key)
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple)):
        return len(value) > 0 and all(str(part).strip() for part in value)
    return bool(value)


def _ratio(part: int, whole: int) -> float:
    return 0.0 if whole <= 0 else max(0.0, min(1.0, part / whole))


def _points(ratio: float, maximum: float) -> float:
    return round(ratio * maximum, 1)


def _check(check_id: str, label: str, maximum: float, earned: float, detail: str) -> dict[str, Any]:
    return {"id": check_id, "label": label, "max": maximum, "score": round(max(0.0, min(maximum, earned)), 1),
            "detail": detail}


def _quiz_contract_ratio(resources: list[dict[str, Any]]) -> tuple[float, int]:
    quizzes = [row for row in resources if row.get("template_id") == "quiz"]
    if not quizzes:
        return 1.0, 0
    good = 0
    questions: list[dict[str, Any]] = []
    for quiz in quizzes:
        rows = quiz.get("questions")
        if isinstance(rows, list):
            questions.extend(row for row in rows if isinstance(row, dict))
    if not questions:
        return 0.0, 1
    for question in questions:
        options = question.get("options")
        answer = str(question.get("answer") or "").strip()
        ok = (bool(str(question.get("question") or "").strip())
              and isinstance(options, list) and len(options) >= 2
              and bool(answer)
              and bool(str(question.get("explanation") or "").strip()))
        if ok and len(answer) == 1 and answer.isalpha():
            ok = 0 <= (ord(answer.upper()) - ord("A")) < len(options)
        elif ok:
            ok = answer in {str(option) for option in options}
        good += 1 if ok else 0
    return good / len(questions), len(quizzes)


def _execution_map(evidence: dict[str, Any]) -> dict[str, dict[str, Any]]:
    report = evidence.get("execution_report") or {}
    rows = report.get("items") or []
    return {str(row.get("item_id")): row for row in rows if isinstance(row, dict) and row.get("item_id")}


def _review_issue_stats(evidence: dict[str, Any]) -> tuple[int, int, float, list[dict[str, Any]]]:
    """返回 (blocking 数, 已闭环 blocking 数, 闭环比例, 未闭环 blocking 明细)。

    闭环证据可能落在**终审报告**里：初审（reviewing）只负责提 issues，修订后由
    final_review 的 ``resolved_issues`` 逐条给证据。所以两处 resolved 都要合并，
    否则「初审 2 条 blocking、终审已确认闭环」会被误判成没闭环。
    """
    reports = [evidence.get("review_report") or {}]
    reports.extend(row["report"] for row in evidence.get("review_history", [])
                   if isinstance(row, dict) and isinstance(row.get("report"), dict))
    reports.append(evidence.get("final_review_report") or {})
    blocking_by_id, resolved_ids = {}, set()
    for report in reports:
        for row in report.get("resolved_issues") or []:
            if isinstance(row, dict) and row.get("evidence"):
                resolved_ids.add(str(row.get("issue_id")))
        for row in report.get("issues") or []:
            if not isinstance(row, dict):
                continue
            issue_id = str(row.get("issue_id"))
            resolved_ids.discard(issue_id)  # A later review can reopen an issue.
            if row.get("severity") == "blocking":
                blocking_by_id[issue_id] = row
    blocking = list(blocking_by_id.values())
    closed = [row for row in blocking if str(row.get("issue_id")) in resolved_ids]
    open_rows = [row for row in blocking if str(row.get("issue_id")) not in resolved_ids]
    ratio = 1.0 if not blocking else len(closed) / len(blocking)
    return len(blocking), len(closed), ratio, open_rows


def _token_total(job: dict[str, Any]) -> int:
    usage = job.get("pipeline_usage") or []
    total = 0
    for row in usage:
        if isinstance(row, dict):
            total += int(row.get("total_tokens") or 0)
    return total


def _stage_evidence(job: dict[str, Any]) -> list[dict[str, Any]]:
    return [row for row in (job.get("stage_evidence") or []) if isinstance(row, dict)]


def _delivery(evidence: dict[str, Any]) -> dict[str, Any]:
    return evidence.get("delivery") or {}


def score_job(job: dict[str, Any]) -> dict[str, Any]:
    """对一份 job 打分。纯函数：同一 job 必然得到同一结果。"""
    evidence = _evidence(job)
    result = job.get("result") or {}
    items = _items(evidence)
    gaps = _gaps(evidence)
    resources = _interactive_resources(job)
    blocks = _block_ids(job)
    execution = _execution_map(evidence)
    preset = evidence.get("preset") or {}
    target = preset.get("resource_target") or {}
    delivery = _delivery(evidence)
    revision_report = evidence.get("revision_report") or {}
    final_report = evidence.get("final_review_report") or {}
    review_report = evidence.get("review_report") or {}

    item_ids = [str(item.get("item_id")) for item in items]
    duplicate_ids = sorted({item_id for item_id in item_ids if item_ids.count(item_id) > 1})
    resource_by_item: dict[str, dict[str, Any]] = {}
    for resource in resources:
        key = str(resource.get("blueprint_item_id") or resource.get("id") or "")
        resource_by_item.setdefault(key, resource)
    matched = [item for item in items if str(item.get("item_id")) in resource_by_item
               and resource_by_item[str(item.get("item_id"))].get("template_id") == item.get("template_id")]
    binding_ratio = _ratio(len(matched), len(items)) if items else 0.0

    # ---- 结构完整性 -------------------------------------------------------
    structure: list[dict[str, Any]] = []
    succeeded = str(job.get("status") or "") == "succeeded"
    structure.append(_check("job_succeeded", "生成任务成功结束", 4, 4 if succeeded else 0,
                            f"status={job.get('status')!r}"))
    has_revision = bool(result.get("revision_id") or result.get("head_revision_id"))
    structure.append(_check("revision_saved", "课件 revision 已落盘", 2, 2 if has_revision else 0,
                            f"revision_id={result.get('revision_id') or result.get('head_revision_id') or '缺失'}"))
    if items:
        planned_points = 3
        planned_detail = f"任务书 {len(items)} 项，资源 {len(resources)} 个"
    elif gaps:
        planned_points = 1
        planned_detail = f"任务书 0 项，但如实声明了 {len(gaps)} 项能力缺口"
    else:
        planned_points = 0
        planned_detail = "任务书与能力缺口都为空"
    structure.append(_check("planned_items", "任务书有可执行计划或诚实缺口", 3, planned_points, planned_detail))
    structure.append(_check("resource_binding", "每个计划项都有对应资源且模板一致", 3,
                            _points(binding_ratio, 3),
                            f"{len(matched)}/{len(items)} 项匹配；未匹配 {len(items) - len(matched)} 项"))
    if target and items:
        low, high = int(target.get("min") or 0), int(target.get("max") or 0)
        planned = len(items)
        if low <= planned <= high:
            preset_points, preset_detail = 2, f"规划 {planned} 项落在预设区间 {low}-{high}"
        elif low * 0.5 <= planned <= high * 1.5:
            preset_points, preset_detail = 1, f"规划 {planned} 项偏离预设区间 {low}-{high}，但有可解释空间"
        else:
            preset_points, preset_detail = 0, f"规划 {planned} 项远低于预设区间 {low}-{high}"
    else:
        preset_points, preset_detail = 1, "无预设记录（旧任务），按中性计 1 分"
    structure.append(_check("preset_target", "规划项数符合预设目标", 2, preset_points, preset_detail))
    blueprint_ok = all(_as_list(item.get("source_block_ids")) for item in items) if items else bool(gaps)
    structure.append(_check("blueprint_sources", "任务项均绑定正文来源", 1, 1 if blueprint_ok else 0,
                            "全部任务项/A 缺口均带 source_block_ids" if blueprint_ok else "存在未绑定正文的任务项"))
    structure_score = round(sum(row["score"] for row in structure), 1)

    # ---- 来源可溯 ---------------------------------------------------------
    known_blocks = set(blocks)
    item_sources_ok = [str(ref) in known_blocks for item in items for ref in _as_list(item.get("source_block_ids"))]
    if item_sources_ok and known_blocks:
        item_source_ratio = _ratio(sum(item_sources_ok), len(item_sources_ok))
        item_sources_detail = f"{sum(item_sources_ok)}/{len(item_sources_ok)} 个引用有效"
    else:
        # 旧 job / 裁剪过的证据可能没有正文块列表：当作「无法核对」按中性计，
        # 不能因为证据缺失就误判成来源造假。
        item_source_ratio = 1.0
        item_sources_detail = "无正文块记录，按中性计（未核对）"
    subset_ok = []
    for item in items:
        allowed = {str(ref) for ref in _as_list(item.get("source_block_ids"))}
        resource = resource_by_item.get(str(item.get("item_id")))
        refs = {str(ref) for ref in _as_list((resource or {}).get("source_block_ids"))}
        if not refs:
            refs = {str((resource or {}).get("source_block_id"))} if (resource or {}).get("source_block_id") else set()
        subset_ok.append(bool(refs) and refs <= allowed)
    subset_ratio = _ratio(sum(subset_ok), len(subset_ok)) if subset_ok else 1.0
    fields = ("learning_question", "computation", "intermediate_outputs", "outputs", "feedback")
    design_ok = [all(_has_text(item, key) for key in fields) and bool(item.get("test_cases")) for item in items]
    design_ratio = _ratio(sum(design_ok), len(design_ok)) if design_ok else 1.0
    quiz_ratio, quiz_count = _quiz_contract_ratio(resources)
    rich_count = sum(1 for item in items if item.get("kind") == "rich")
    if rich_count == 0:
        gap_ok = len(gaps) > 0
        gap_detail = (f"没有 rich 交互，但如实声明了 {len(gaps)} 项能力缺口（没有静默降级）"
                      if gap_ok else "没有 rich 交互，也没有声明任何能力缺口（可能被静默降级成普通资源）")
    else:
        gap_ok = True
        gap_detail = f"rich 交互 {rich_count} 项；能力缺口 {len(gaps)} 项"
    traceability = [
        _check("item_sources", "任务项来源块存在于正文", 4, _points(item_source_ratio, 4),
               item_sources_detail),
        _check("resource_sources", "资源来源不超出任务项绑定范围", 4, _points(subset_ratio, 4),
               f"{sum(subset_ok)}/{len(subset_ok) or 0} 个资源在范围内"),
        _check("design_contract", "任务项含问题/计算/中间量/输出/反馈/用例", 3, _points(design_ratio, 3),
               f"{sum(design_ok)}/{len(design_ok) or 0} 项字段完整"),
        _check("quiz_contract", "测验题含选项/答案/解析且答案可解析", 2, _points(quiz_ratio, 2),
               f"{quiz_count} 个测验资源" + ("；无测验，按不适用计满" if quiz_count == 0 else "")),
        _check("gap_honesty", "能力缺口如实披露，不静默降级", 2, 2 if gap_ok else 0, gap_detail),
    ]
    traceability_score = round(sum(row["score"] for row in traceability), 1)

    # ---- 互动多样性 -------------------------------------------------------
    templates = Counter(str(item.get("template_id")) for item in items)
    families = Counter(TEMPLATE_FAMILIES.get(template, template) for template in templates)
    family_count = len(families)
    non_quiz = sum(count for template, count in templates.items() if template != "quiz")
    total_items = len(items)
    rich_ratio = _ratio(rich_count, total_items)
    non_quiz_ratio = _ratio(non_quiz, total_items)
    max_share = _ratio(max(templates.values()), total_items) if templates else 1.0
    if family_count >= 3:
        family_points = 8
    elif family_count == 2:
        family_points = 5
    elif family_count == 1:
        family_points = 2
    else:
        family_points = 0
    rich_points = 6 if rich_ratio >= TARGETS["rich_ratio_good"] else (
        3 if rich_ratio >= 0.15 else (1 if rich_ratio > 0 else 0))
    non_quiz_points = 4 if non_quiz_ratio >= TARGETS["non_quiz_ratio_good"] else (
        2 if non_quiz_ratio >= 0.20 else (1 if non_quiz_ratio > 0 else 0))
    concentration_points = 2 if max_share <= 0.60 else (1 if max_share <= 0.80 else 0)
    diversity = [
        _check("template_families", "覆盖交互族数量", 8, family_points,
               f"{family_count} 族：" + ("、".join(f"{name}{count}项" for name, count in families.items()) or "无")),
        _check("rich_ratio", "rich（可计算实验）占比", 6, rich_points,
               f"{rich_count}/{total_items} = {rich_ratio:.0%}（目标 ≥{TARGETS['rich_ratio_good']:.0%}）"),
        _check("non_quiz_ratio", "非测验互动占比", 4, non_quiz_points,
               f"{non_quiz}/{total_items} = {non_quiz_ratio:.0%}（目标 ≥{TARGETS['non_quiz_ratio_good']:.0%}）"),
        _check("concentration", "单模板集中度", 2, concentration_points,
               f"最高单模板占比 {max_share:.0%}（目标 ≤60%）"),
    ]
    diversity_score = round(sum(row["score"] for row in diversity), 1)

    # ---- 执行证据 ---------------------------------------------------------
    exec_rows = [execution.get(str(item.get("item_id"))) for item in items]
    covered = sum(1 for row in exec_rows if row)
    clean = sum(1 for row in exec_rows if row and not (row.get("errors") or []))
    case_total = case_done = 0
    browser_field = 0
    browser_true = 0
    for row in exec_rows:
        if not row:
            continue
        cases = row.get("design_cases") or []
        for case in cases:
            if isinstance(case, dict):
                case_total += 1
                case_done += 1 if str(case.get("status")) == "executed" else 0
        if "browser_ui_tested" in row:
            browser_field += 1
            browser_true += 1 if row.get("browser_ui_tested") else 0
    report_passed = bool((evidence.get("execution_report") or {}).get("passed"))
    execution_checks = [
        _check("report_passed", "受控执行报告通过", 5, 5 if report_passed else 0,
               f"execution_report.passed={report_passed}"),
        _check("item_coverage", "每个任务项都有执行记录", 3, _points(_ratio(covered, len(items)) if items else 1.0, 3),
               f"{covered}/{len(items)} 项有执行记录"),
        _check("no_errors", "执行项无错误", 3, _points(_ratio(clean, covered) if covered else 1.0, 3),
               f"{clean}/{covered} 项无错误"),
        _check("design_cases", "设计用例实际执行", 2,
               _points(_ratio(case_done, case_total) if case_total else (1.0 if covered else 0.0), 2),
               f"{case_done}/{case_total} 个用例 executed"),
        _check("browser_flag", "如实标注浏览器控件未验收", 2,
               (1 if browser_field >= covered and covered else 0) + (1 if browser_true else 0),
               f"{browser_field}/{covered} 项带 browser_ui_tested 字段，{browser_true} 项为 true"),
    ]
    execution_score = round(sum(row["score"] for row in execution_checks), 1)

    # ---- 审核与修订 -------------------------------------------------------
    final_verdict = str(final_report.get("verdict") or "")
    review_verdict = str(review_report.get("verdict") or "")
    if final_verdict == "pass":
        final_points = 8
    elif final_verdict == "revise":
        final_points = 3
    else:
        final_points = 0
    review_points = 4 if review_verdict == "pass" else (2 if review_verdict == "revise" else 0)
    blocking_n, closed_n, closed_ratio, open_blocking = _review_issue_stats(evidence)
    rounds = len(revision_report.get("rounds") or [])
    max_rounds = int(revision_report.get("max_revision_rounds") or 2)
    rounds_points = 2 if rounds <= max_rounds else (1 if rounds <= max_rounds + 1 else 0)
    content_review = delivery.get("content_review_passed")
    content_points = 2 if content_review is True else (1 if content_review is None else 0)
    review_checks = [
        _check("final_verdict", "终审结论通过", 8, final_points, f"final_review.verdict={final_verdict or '缺失'}"),
        _check("review_verdict", "初审结论通过或至少要求修订", 4, review_points,
               f"review.verdict={review_verdict or '缺失'}"),
        _check("blocking_resolved", "blocking 问题都有证据闭环", 4, _points(closed_ratio, 4),
               f"blocking {blocking_n} 条，已闭环 {closed_n} 条"),
        _check("revision_rounds", "修订轮次在预算内", 2, rounds_points,
               f"{rounds} 轮（上限 {max_rounds}）"),
        _check("content_review", "发布前内容快检通过", 2, content_points,
               f"content_review_passed={content_review}"),
    ]
    review_score = round(sum(row["score"] for row in review_checks), 1)

    # ---- 稳定与成本 -------------------------------------------------------
    duration = _duration_minutes(job)
    if duration is None:
        duration_points, duration_detail = 1, "缺少完成时间，无法核对时长"
    elif duration <= TARGETS["duration_minutes"]:
        duration_points, duration_detail = 4, f"{duration} 分钟 ≤ {TARGETS['duration_minutes']:.0f}"
    elif duration <= TARGETS["duration_minutes"] * 1.5:
        duration_points, duration_detail = 2, f"{duration} 分钟，超过目标但未失控"
    else:
        duration_points, duration_detail = 0, f"{duration} 分钟，显著超出目标"
    stages = _stage_evidence(job)
    stage_points = 2 if len(stages) >= 6 else (1 if stages else 0)
    completed = bool(job.get("completed_at")) and (job.get("stage") == "complete" or final_verdict == "pass")
    identity_ok = bool(job.get("pipeline_version") and job.get("registry_version") and job.get("rules_sha256"))
    tokens = _token_total(job)
    per_item = tokens / total_items if total_items else tokens
    if tokens <= 0:
        cost_points, cost_detail = 1, "无 token 记录（旧任务）"
    elif per_item <= TARGETS["tokens_per_item"]:
        cost_points, cost_detail = 3, f"{per_item:,.0f} token/项 ≤ 目标"
    elif per_item <= TARGETS["tokens_per_item"] * 1.6:
        cost_points, cost_detail = 2, f"{per_item:,.0f} token/项，偏高"
    elif per_item <= TARGETS["tokens_per_item"] * 2.6:
        cost_points, cost_detail = 1, f"{per_item:,.0f} token/项，明显偏高"
    else:
        cost_points, cost_detail = 0, f"{per_item:,.0f} token/项，失控"
    rejected = [row for row in (job.get("pipeline_validation_events") or [])
                if isinstance(row, dict) and row.get("status") == "rejected"]
    stability_checks = [
        _check("duration", "生成时长在目标内", 4, duration_points, duration_detail),
        _check("stage_evidence", "阶段证据完整（可审计）", 2, stage_points, f"{len(stages)} 份阶段证据"),
        _check("completion", "任务终态完成", 2, 2 if completed else 0,
               f"stage={job.get('stage')!r} completed_at={bool(job.get('completed_at'))}"),
        _check("checkpoint_identity", "检查点身份可追溯", 2, 2 if identity_ok else 0,
               "pipeline/registry/rules 哈希齐全" if identity_ok else "缺少检查点身份字段"),
        _check("cost", "token/项在预算内", 3, cost_points, cost_detail),
        _check("validation_events", "契约校验无被拒事件", 2, 2 if not rejected else 0,
               f"被拒 {len(rejected)} 次"),
    ]
    stability_score = round(sum(row["score"] for row in stability_checks), 1)

    raw_dimensions = {
        "structure": structure, "traceability": traceability, "diversity": diversity,
        "execution": execution_checks, "review": review_checks, "stability": stability_checks,
    }
    scores = {
        "structure": structure_score, "traceability": traceability_score, "diversity": diversity_score,
        "execution": execution_score, "review": review_score, "stability": stability_score,
    }
    dimensions = [
        {"id": dimension_id, "title": title, "weight": weight, "score": scores[dimension_id],
         "max": weight, "checks": raw_dimensions[dimension_id]}
        for dimension_id, title, weight in DIMENSIONS
    ]
    total = round(sum(scores.values()), 1)

    # ---- 阻断项（硬条件） -------------------------------------------------
    blockers: list[dict[str, Any]] = []

    def block(code: str, message: str) -> None:
        blockers.append({"code": code, "message": message})

    if not succeeded:
        block("JOB_NOT_SUCCEEDED", f"任务未成功结束（status={job.get('status')!r}），不能作为可发布课件")
    if not resources and not items and not gaps:
        block("EMPTY_RESULT", "没有互动资源、计划项或能力缺口，任务等于空跑")
    unknown = sorted({str(row.get("template_id")) for row in resources
                      if str(row.get("template_id")) not in ENABLED_TEMPLATES})
    if unknown:
        block("UNKNOWN_TEMPLATE", f"资源使用了学生端未启用的模板 {unknown}，学生可能看不到内容")
    if items and binding_ratio < TARGETS["binding_ratio_block"]:
        block("RESOURCE_MISMATCH", f"仅 {binding_ratio:.0%} 的任务项有对应资源（目标 ≥{TARGETS['binding_ratio_block']:.0%}）")
    if duplicate_ids:
        block("DUPLICATE_ITEM_IDS", f"任务项 id 重复：{duplicate_ids}")
    broken_quiz = [row.get("id") for row in resources
                   if row.get("template_id") == "quiz" and not (row.get("questions") or [])]
    if broken_quiz:
        block("QUIZ_WITHOUT_QUESTIONS", f"测验资源没有题目：{broken_quiz}")
    if final_verdict == "reject":
        block("FINAL_REVIEW_REJECT", "模型终审明确未通过（reject），不能直接发布")
    if items and item_source_ratio < TARGETS["source_ratio_block"]:
        block("SOURCE_REFS_INVALID", f"仅 {item_source_ratio:.0%} 的来源引用能在正文块中找到")

    if blocked := bool(blockers):
        grade = "D"
    elif total >= 85:
        grade = "A"
    elif total >= 70:
        grade = "B"
    elif total >= 55:
        grade = "C"
    else:
        grade = "D"

    recommendations = _recommendations(
        items=items, resources=resources, gaps=gaps, templates=templates, families=families,
        rich_count=rich_count, rich_ratio=rich_ratio, non_quiz_ratio=non_quiz_ratio,
        max_share=max_share, final_verdict=final_verdict, review_verdict=review_verdict,
        open_blocking=open_blocking, browser_true=browser_true, covered=covered,
        duration=duration, per_item=per_item, tokens=tokens, total_items=total_items,
        binding_ratio=binding_ratio, item_source_ratio=item_source_ratio,
        content_review=content_review, delivery=delivery, blocking_n=blocking_n,
    )

    metrics = {
        "block_count": len(blocks),
        "item_count": total_items,
        "resource_count": len(resources),
        "rich_count": rich_count,
        "supporting_count": total_items - rich_count,
        "capability_gap_count": len(gaps),
        "templates": dict(sorted(templates.items())),
        "families": dict(sorted(families.items())),
        "rich_ratio": round(rich_ratio, 3),
        "non_quiz_ratio": round(non_quiz_ratio, 3),
        "max_template_share": round(max_share, 3),
        "binding_ratio": round(binding_ratio, 3),
        "item_source_ratio": round(item_source_ratio, 3),
        "quiz_count": quiz_count,
        "execution_coverage": round(_ratio(covered, total_items) if total_items else 0.0, 3),
        "review_verdict": review_verdict or None,
        "final_verdict": final_verdict or None,
        "blocking_issues": blocking_n,
        "open_blocking_issues": len(open_blocking),
        "revision_rounds": rounds,
        "browser_ui_tested_true": browser_true,
        "duration_minutes": duration,
        "token_total": tokens,
        "tokens_per_item": round(per_item, 1) if total_items else tokens,
        "stage_evidence_count": len(stages),
        "content_review_passed": content_review,
        "delivery_status": delivery.get("status"),
    }
    return {
        "scorecard_version": SCORECARD_VERSION,
        "job_id": job.get("job_id"),
        "chapter_title": ((_blueprint(evidence).get("chapter_title")) or ""),
        "verdict": "blocked" if blocked else grade,
        "grade": grade,
        "blocked": blocked,
        "total": total,
        "max": 100,
        "dimensions": dimensions,
        "blockers": blockers,
        "recommendations": recommendations,
        "metrics": metrics,
        "meta": {
            "status": job.get("status"),
            "pipeline_version": job.get("pipeline_version"),
            "registry_version": job.get("registry_version"),
            "preset": preset.get("id"),
            "created_at": job.get("created_at"),
            "completed_at": job.get("completed_at"),
            "rules_sha256": job.get("rules_sha256"),
        },
        "notes": [
            "评分卡是参考读数，不是发布门禁；发布硬阻断仍由 REVIEW_REQUIRED / content_review 负责。",
            "全部指标来自已落盘 job 证据，不调用模型；同一输入必然同一分数。",
            f"评分卡版本 {SCORECARD_VERSION}；阈值与权重变更需同步文档并升版本。",
        ],
    }


def _recommendations(*, items, resources, gaps, templates, families, rich_count, rich_ratio,
                     non_quiz_ratio, max_share, final_verdict, review_verdict, open_blocking,
                     browser_true, covered, duration, per_item, tokens, total_items,
                     binding_ratio, item_source_ratio, content_review, delivery, blocking_n) -> list[str]:
    rows: list[str] = []
    if not items and gaps:
        rows.append(f"本章只声明了 {len(gaps)} 项能力缺口、没有可交付互动：这是诚实结果，但教师端需要明确提示"
                    "「本章暂不支持可计算交互」，并给出图表/测验/留白的替代方案。")
    if rich_count == 0 and not gaps and items:
        rows.append("没有任何 rich（可计算实验），也没有声明能力缺口——这是最危险的「静默降级」。"
                    "请在规划的 capability_gaps 里如实记录，或补一个当前模板能承载的 rich 活动。")
    if items and rich_ratio < 0.30:
        rows.append(f"rich 占比 {rich_ratio:.0%}（目标 ≥30%）。若教材确实只支持支持性活动，"
                    "应在缺口里说明；若可支持但模型没选，应在规划提示词/预设里加「优先至少 1 个 rich」的约束。")
    if items and non_quiz_ratio < 0.40:
        rows.append(f"非测验互动占比 {non_quiz_ratio:.0%}（目标 ≥40%）；当前模板分布：{dict(templates)}。"
                    "同章只靠 quiz/chart 会退化成「带测验的电子书」。")
    if families and len(families) < 2:
        rows.append(f"整章只覆盖 {len(families)} 个交互族（{'、'.join(families)}），多样性不足。")
    if max_share > 0.60:
        rows.append(f"最高单模板占比 {max_share:.0%}：同一模板在一章内过度复用（现有约束只限制"
                    "「同一小节同一模板最多两个 rich」，没有跨小节/整章约束）。")
    if final_verdict and final_verdict != "pass":
        rows.append(f"模型终审结论为 {final_verdict}，发布前必须走 REVIEW_REQUIRED 逐项确认；"
                    f"未闭环 blocking {len(open_blocking)} 条。")
    elif review_verdict and review_verdict != "pass":
        rows.append(f"初审结论为 {review_verdict}（终审已通过）：说明修订机制在起作用，"
                    "但也提示首次生成质量不稳定，建议把反复出现的问题回写到交互规则。")
    if covered and browser_true == 0:
        rows.append("执行证据覆盖契约/算法，但 browser_ui_tested 全为 false：学生端控件与拖拽行为"
                    "尚未做浏览器验收，教师预览是当前唯一兜底。")
    if binding_ratio < 1.0 and items:
        rows.append(f"资源与任务书绑定率 {binding_ratio:.0%}：存在计划了但没生成的活动，"
                    "可能是起草阶段被裁剪，需要核对起草阶段的校验与容错。")
    if item_source_ratio < 1.0:
        rows.append(f"来源引用有效率 {item_source_ratio:.0%}：存在指向不存在正文块的引用，"
                    "应由契约校验在生成阶段拦截，而不是留到评分卡。")
    if duration is not None and duration > 20:
        rows.append(f"本次耗时 {duration} 分钟（目标 ≤20）：若主因是审核/修订轮次，应把高频 blocking"
                    "沉淀进规则或提示词；若是重试，则查 provider_retry 记录。")
    if tokens and total_items and per_item > 60000:
        rows.append(f"单章 {tokens:,} token（{per_item:,.0f}/项，目标 ≤60,000/项）：换模型/模板时"
                    "请把「质量分 + 成本」一起对比，不要只看质量。")
    if content_review is False:
        rows.append("发布前内容快检未通过：先处理 findings，再考虑发布。")
    if delivery.get("status") == "editable_with_suggestions":
        rows.append("交付状态为 editable_with_suggestions：存在建议级问题，教师确认前不能当作成品。")
    if not rows:
        rows.append("未发现明显短板；建议保持当前基线，并把本 job 加入黄金集用于回归对比。")
    return rows


def render_markdown(report: dict[str, Any]) -> str:
    """把评分卡渲染成 Markdown（教师/验收可读，也方便贴进报告）。"""
    lines: list[str] = []
    meta = report.get("meta") or {}
    metrics = report.get("metrics") or {}
    lines.append("# 课件质量评分卡")
    lines.append("")
    lines.append(f"> 评分卡版本 `{report.get('scorecard_version')}` · job `{report.get('job_id')}`"
                 f" · 章节《{report.get('chapter_title') or '未命名'}》")
    lines.append("")
    lines.append("| 项目 | 值 |")
    lines.append("|---|---|")
    lines.append(f"| 总分 | **{report.get('total')} / {report.get('max')}**（等级 {report.get('grade')}） |")
    lines.append(f"| 结论 | {'**BLOCKED（存在硬阻断）**' if report.get('blocked') else '可参考 / 可进入人工确认'} |")
    lines.append(f"| 任务状态 | {meta.get('status')} |")
    lines.append(f"| 流水线 | {meta.get('pipeline_version')} / {meta.get('registry_version')} |")
    lines.append(f"| 预设 | {meta.get('preset') or '-'} |")
    lines.append(f"| 完成时间 | {meta.get('completed_at') or '-'} |")
    lines.append(f"| 生成时长 | {metrics.get('duration_minutes')} 分钟 |")
    lines.append(f"| token | {metrics.get('token_total'):,}（{metrics.get('tokens_per_item'):,.0f}/项） |")
    lines.append("")
    lines.append("## 维度得分")
    lines.append("")
    lines.append("| 维度 | 得分 | 满分 |")
    lines.append("|---|---:|---:|")
    for dimension in report.get("dimensions") or []:
        lines.append(f"| {dimension['title']} | {dimension['score']} | {dimension['max']} |")
    lines.append("")
    if report.get("blockers"):
        lines.append("## 硬阻断项")
        lines.append("")
        for blocker in report["blockers"]:
            lines.append(f"- `{blocker['code']}` {blocker['message']}")
        lines.append("")
    lines.append("## 检查明细")
    lines.append("")
    for dimension in report.get("dimensions") or []:
        lines.append(f"### {dimension['title']}：{dimension['score']} / {dimension['max']}")
        lines.append("")
        lines.append("| 检查 | 得分 | 满分 | 说明 |")
        lines.append("|---|---:|---:|---|")
        for check in dimension["checks"]:
            lines.append(f"| {check['label']} | {check['score']} | {check['max']} | {check['detail']} |")
        lines.append("")
    lines.append("## 改进建议")
    lines.append("")
    for index, recommendation in enumerate(report.get("recommendations") or [], start=1):
        lines.append(f"{index}. {recommendation}")
    lines.append("")
    lines.append("## 指标附录")
    lines.append("")
    lines.append("| 指标 | 值 |")
    lines.append("|---|---|")
    for key, value in metrics.items():
        lines.append(f"| {key} | {json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else value} |")
    lines.append("")
    lines.append("## 说明")
    lines.append("")
    for note in report.get("notes") or []:
        lines.append(f"- {note}")
    lines.append("")
    return "\n".join(lines)
