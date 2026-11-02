"""评测集与回放（§7 P1 / T7.3）。

两件事要守住：
1. **当前行为必须与提交的基线一致**——不一致说明行为漂移了（或语料/能力版本变了），
   CI 就该失败并让人来看，而不是让基线变成一份随手改的数字；
2. **对比必须解释差异来源**——§7 P1 的验收就是"一致**或可解释的差异**"。
"""
import json

from app.evaluation import (BASELINE_PATH, compare, corpus_digest, corpus_status, load_baseline,
                            replay, replay_status)


def test_the_corpus_is_present_and_non_trivial():
    status = corpus_status()
    assert all(info["present"] and info["bytes"] > 0 for info in status.values()), status
    report = replay()
    docx = report["fixtures"]["textbook-chapter.docx"]
    # 指标不能是"一堆零"：那会让基线看起来通过、其实什么都没测。
    assert docx["source"]["blocks"] >= 5
    assert docx["qmd"]["headings"] >= 2
    assert docx["qmd"]["formulas_with_latex"] >= 1, "T1.3 的 OMML→LaTeX 必须在评测里被盯住"
    assert docx["qmd"]["tables"] >= 1
    assert docx["resources"]["items"] >= 1
    assert docx["narration"]["sections"] >= 1
    assert docx["narration"]["estimated_seconds"] > 0, "时长预估不能是 0（曾经因为键名写错而静默为 0）"
    pdf = report["fixtures"]["mixed-scan.pdf"]
    assert pdf["ocr_required_pages"] == [2], "扫描页必须被识别出来（T1.4 的部分成功）"


def test_the_current_behaviour_matches_the_committed_baseline():
    baseline = load_baseline()
    assert baseline is not None, f"基线缺失：{BASELINE_PATH}"
    current = replay()
    result = compare(baseline, current)
    assert result["identical"], (
        "回放与基线不一致：" + json.dumps(result["differences"][:10], ensure_ascii=False) +
        "；解释：" + "；".join(result["explanations"]) +
        "。若确实是预期变化，请显式运行 tools/replay_evaluation.py --update 并说明原因。")


def test_the_baseline_records_capability_versions_so_changes_are_explainable():
    baseline = load_baseline()
    current = replay()
    assert baseline["capabilities"] == current["capabilities"]
    assert "math.omml_latex" in current["capabilities"], "T7.1 的能力版本要进报告"
    assert current["corpus_digest"] == corpus_digest()


def test_a_code_only_change_is_explained_as_drift_not_as_expected():
    baseline = replay()
    current = json.loads(json.dumps(baseline))          # 深拷贝
    current["fixtures"]["textbook-chapter.docx"]["qmd"]["headings"] = 99
    result = compare(baseline, current)
    assert not result["identical"]
    assert result["differences"][0]["path"].endswith("qmd.headings")
    assert any("代码行为漂移" in note for note in result["explanations"])


def test_a_capability_version_change_is_explained_as_expected():
    baseline = replay()
    current = json.loads(json.dumps(baseline))
    current["capabilities"]["math.omml_latex"] = "2"
    result = compare(baseline, current)
    assert result["changed_capabilities"] == {"math.omml_latex": {"baseline": "1", "current": "2"}}
    assert any("能力版本变了" in note for note in result["explanations"])


def test_a_corpus_change_is_explained_as_a_corpus_update():
    baseline = replay()
    current = json.loads(json.dumps(baseline))
    current["corpus_digest"] = "0" * 64
    result = compare(baseline, current)
    assert any("语料本身变了" in note for note in result["explanations"])


def test_status_is_honest_about_what_replay_cannot_judge():
    status = replay_status()
    assert status["baseline_present"] is True
    assert "不判好坏" in status["note"], "要写明缺少人定的评分标准这件事"
    assert status["corpus"]
