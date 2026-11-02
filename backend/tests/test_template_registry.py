"""受控模板集合的文档口径（T9.5 / §11.2 B6）。

README、runbook 与交互创作规则现在都写同一句话："当前流水线用 8 个模板，
旧的 `sma-v1` / `ses-v1` / `network-degree-v1` 新流水线不再生成"。
**这类声明最容易悄悄腐坏**，所以把它钉成机器可验证的：注册表与输出 schema
都不接受旧模板。
"""
from app.lesson_pipeline import REGISTRY, RICH_TEMPLATES, DesignItem

LEGACY = {"sma-v1", "ses-v1", "network-degree-v1"}
CURRENT = {"forecast-lab-v1", "regression-lab-v1", "text-analysis-lab-v1",
           "sir-v1", "chart-v1", "quiz", "network-structure-lab-v1", "network-models-lab-v1"}
# **已登记但尚未进入规划**的模板：后端契约 / 执行器 / 校验 / 测试齐备，
# 等学生端拖动渲染器做好再开放（渲染器按白名单分派，未知模板会静默不渲染，
# 那比没有这个模板更糟）。这道门的锁同时在 backend/tests/test_classification_lab.py。
PREPARED = {"classification-lab-v1", "python-lab-v1"}


def test_the_current_registry_matches_documented_templates():
    assert set(REGISTRY) == CURRENT | PREPARED, \
        "注册表 = 文档里的 8 个受控模板 + 已登记但未开放的模板"
    assert RICH_TEMPLATES == {"forecast-lab-v1", "regression-lab-v1",
                              "text-analysis-lab-v1", "sir-v1", "network-structure-lab-v1", "network-models-lab-v1"}, \
        "规划白名单仍只有这 6 个（新模板要先有渲染器）"


def test_the_legacy_templates_are_not_selectable_by_the_current_pipeline():
    assert not (set(REGISTRY) & LEGACY), "旧模板不能出现在当前注册表里"
    assert not (RICH_TEMPLATES & LEGACY)
    enum = set(DesignItem.model_json_schema()["properties"]["template_id"]["enum"])
    assert enum == CURRENT, "输出 schema 只接受文档里列出的 8 个模板"
    assert not (enum & LEGACY), "旧模板不能通过结构校验"
