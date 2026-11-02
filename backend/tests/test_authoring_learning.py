import json
from copy import deepcopy

import pytest

from app.authoring_learning import match_reference_methods, distill_recipe
from app.authoring_cases import index_job_cases, planning_examples, search_cases, invalidate_resource_cases


def test_reference_catalog_covers_both_chapters_without_duplicate_methods():
    from app.authoring_learning import PATTERNS_FILE
    catalog = json.loads(PATTERNS_FILE.read_text(encoding="utf-8"))
    patterns = catalog["patterns"]
    assert len(patterns) == len({p["pattern_id"] for p in patterns}) == 47
    assert sum(p["pattern_id"].startswith("reference-ch4-") for p in patterns) == 18
    assert sum(p["source"]["document"] == "第七章网络平台" for p in patterns) == 28
    for pattern in patterns:
        assert len(pattern["source"]["sha256"]) == 64
        assert pattern["method"] and pattern["acceptance"] and pattern["avoid"]


@pytest.mark.parametrize(("text", "expected"), [
    ("多项式过拟合：训练集与测试集的样本外误差", "reference-ch4-prediction-split"),
    ("Lasso L1 系数路径与系数收缩", "reference-ch4-lasso-path"),
    ("PCA 主成分载荷、解释方差与碎石图", "reference-ch4-pca-loadings"),
    ("SHAP 预测归因、蜂群图与边际贡献", "reference-ch4-shap-explanation"),
    ("TF-IDF 逆文档频率矩阵", "reference-staged-matrix"),
])
def test_new_text_retrieves_specific_design_without_claiming_an_executor(text, expected):
    methods = match_reference_methods([{"block_id": "new-text", "content": text}])
    method = next(m for m in methods if m["pattern_id"] == expected)
    assert method["reference_status"] == "design_method_only"
    assert method["matched_source_block_ids"] == ["new-text"]
    assert method["available_templates"] == []


def test_later_planning_chunk_matches_its_full_text_with_independent_budget():
    from app.authoring_learning import match_planning_methods
    blocks = [{"block_id": f"early-{i}", "block_type": "heading", "content": text}
              for i, text in enumerate(["SIR 传播扩散", "分词词典文本", "Lasso L1系数路径", "随机森林决策树"])]
    blocks.append({"block_id": "last", "content": "PCA 主成分载荷解释方差碎石图"})
    # Prompt truncation may remove the text, but the source identity remains.
    methods = match_planning_methods(blocks, [{"block_id": "last", "text": ""}])
    assert methods[0]["pattern_id"] == "reference-ch4-pca-loadings"
    assert all(m["matched_source_block_ids"] == ["last"] for m in methods)
    assert match_planning_methods(blocks, []) == []


def test_reference_methods_follow_text_and_do_not_claim_missing_renderers():
    propagation = match_reference_methods([{"block_id": "s1", "content": "传播率与恢复率如何改变SIR传播的峰值？"}])
    assert propagation[0]["pattern_id"] == "reference-propagation"
    assert propagation[0]["matched_source_block_ids"] == ["s1"]
    assert len(propagation[0]["source"]["sha256"]) == 64
    text = match_reference_methods([{"block_id": "s2", "content": "修改词典，观察中文分词的歧义。"}])
    assert text[0]["pattern_id"] == "reference-text-process"
    matrix = match_reference_methods([{"block_id": "s3", "content": "TF-IDF矩阵与逆文档频率"}])
    assert matrix[0]["available_templates"] == []
    assert match_reference_methods([{"content": "天文观测仪器的历史"}]) == []
    assert match_reference_methods([{"content": "SIR传播"}], max_chars=10) == []
    sections = match_reference_methods([
        {"block_id": "heading", "block_type": "heading", "content": "SIR传播"},
        {"block_id": "subsection", "block_type": "heading", "content": "传播率的作用"},
        {"block_id": "mechanism", "content": "改变传播率影响传播峰值"}])
    assert "mechanism" in sections[0]["matched_source_block_ids"]


def test_verified_design_is_learned_then_transferred_and_withdrawn_after_edit(tmp_path):
    resource = {"id": "r1", "blueprint_item_id": "r1", "template_id": "regression-lab-v1",
        "title": "收入与支出的关系", "description": "拖动观测点查看解释。",
        "design": {"learning_question": "回归拟合如何受到异常点影响？",
            "inputs": ["拖动数据点"], "computation": "重新计算线性回归和残差",
            "outputs": ["斜率", "残差"], "feedback": "比较拟合变化，相关不表示因果",
            "test_cases": [{"expected_behavior": "移动异常点后斜率变化"}]}}
    job = {"job_id": "old", "source_document_id": "source", "owner_id": 1, "tenant_id": 2,
        "status": "succeeded", "quality_gate": {"passed": True},
        "result": {"resources": [resource], "generation_evidence": {
            "dry_run": False, "final_review_report": {"verdict": "pass", "issues": []},
            "delivery": {"content_review_passed": True},
            "execution_report": {"passed": True, "items": [{"item_id": "r1", "status": "passed"}]}}}}
    assert index_job_cases(tmp_path, job) == 1
    # New subject/title; transferable design is retrieved through body features.
    examples = planning_examples(tmp_path, owner_id=1, tenant_id=2, query="汽车性能",
        blocks=[{"content": "用线性回归拟合车重和油耗，观察残差。"}])
    assert len(examples) == 1
    assert examples[0]["design_recipe"]["student_actions"] == ["拖动数据点"]
    assert examples[0]["validation"]["teacher_confirmed"] is False
    assert not planning_examples(tmp_path, owner_id=3, tenant_id=2, query="收入")
    assert invalidate_resource_cases(tmp_path, owner_id=1, tenant_id=2, source_document_id="source", resource_id="r1") == 1
    assert search_cases(tmp_path, owner_id=1, tenant_id=2) == []
    revised = deepcopy(job); revised["job_id"] = "new-reviewed-job"
    assert index_job_cases(tmp_path, revised) == 1
    assert len(search_cases(tmp_path, owner_id=1, tenant_id=2)) == 1
    assert distill_recipe({"title": "unreviewed text"}) == {}
