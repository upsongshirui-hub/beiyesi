"""分类交互（`classification-lab-v1`）—— 用户要求"类似 svm 等逻辑回归或分类算法，拉动数据条或者改数据"。

后端刻意**不引入 scikit-learn**（与其它执行器同一约定：可复现、无第三方数值栈依赖），
三种算法（逻辑回归 / 感知机 / k 近邻）都是手写实现。这里验证：
* 三种算法都能跑、输出契约里的量（准确率 / 决策边界 / 判定网格 / 混淆矩阵）；
* 线性可分的数据上，逻辑回归与感知机能到 100%；
* 参数校验该拦的都拦（点数、单类、越界、非法算法），默认参数必须通过。
"""
import copy

import pytest

from app.lesson_pipeline import (_default_params, classification, validate_interaction_params)
from app.lesson_pipeline import RICH_TEMPLATES, REGISTRY, EXECUTORS


def test_registered_but_gated_until_the_renderer_exists():
    """后端已就绪，但**故意**还没进 RICH_TEMPLATES。

    原因：学生端渲染器按模板白名单分派，未知模板静默不渲染 —— 现在放它进规划，
    学生页面会**什么都看不到**，比没有更糟。打开条件是先在 lesson-interactions.js
    里做好 compute + render + 拖拽，再把模板加进 RICH_TEMPLATES。
    这条测试是那道门的锁：谁要打开，就得同时把它从"仅后端"变成"两端齐备"。
    """
    assert "classification-lab-v1" in REGISTRY, "契约必须已注册（供建模与校验）"
    assert "classification-lab-v1" in EXECUTORS, "执行器必须已就绪"
    assert "classification-lab-v1" not in RICH_TEMPLATES, (
        "渲染器还没做之前不能进规划白名单 —— 否则学生端会静默看不到这个活动")

SEPARABLE = [{"x": .1, "y": .1, "label": 0}, {"x": .2, "y": .3, "label": 0},
             {"x": .3, "y": .2, "label": 0}, {"x": .8, "y": .8, "label": 1},
             {"x": .9, "y": .7, "label": 1}, {"x": .7, "y": .9, "label": 1}]


def _params(**overrides):
    params = {"points": copy.deepcopy(SEPARABLE), "algorithm": "logistic",
              "k": 3, "learning_rate": .5, "epochs": 400}
    params.update(overrides)
    return params


@pytest.mark.parametrize("algorithm", ["logistic", "perceptron", "knn"])
def test_every_algorithm_runs_and_returns_the_contract(algorithm):
    result = classification(_params(algorithm=algorithm))
    assert result["algorithm"] == algorithm
    assert 0 <= result["accuracy"] <= 1 and len(result["predictions"]) == len(SEPARABLE)
    assert set(result["confusion"]) == {"tp", "fp", "tn", "fn"}
    if algorithm == "knn":
        assert result["grid"], "k 近邻要给判定网格（前端据此画区域）"
        assert result["boundary"] is None, "kNN 的边界不是一条直线，不该硬凑"
    else:
        assert result["boundary"], "线性模型要给画图用的决策线"
        assert result["weights"]["scale"] > 0


def test_linearly_separable_data_is_learned_perfectly():
    for algorithm in ("logistic", "perceptron"):
        result = classification(_params(algorithm=algorithm))
        assert result["accuracy"] == 1.0, f"{algorithm} 在可分数据上应当全对：{result['confusion']}"


def test_moving_one_point_changes_the_result():
    """用户要的"拖动数据点 → 即时重算"：动一个点，模型结果必须真的变。

    判据用**决策边界/权重**而不是预测序列 —— 分开的数据上预测本来就不变（都对），
    但边界会动，这正是学生要看到的反馈。
    """
    before = classification(_params())
    moved = _params()
    moved["points"][3] = {"x": .35, "y": .4, "label": 1}      # 把一个正类点拖到负类中间
    after = classification(moved)
    changed = (after["predictions"] != before["predictions"]
               or after["weights"]["w1"] != before["weights"]["w1"]
               or after["weights"]["w2"] != before["weights"]["w2"]
               or after["weights"]["b"] != before["weights"]["b"])
    assert changed, "拖动数据点后模型必须变化，否则学生看不到反馈"


def test_defaults_are_valid():
    params = _default_params("classification-lab-v1")
    assert validate_interaction_params("classification-lab-v1", params) == []
    classification(params)


def test_the_validator_rejects_bad_input():
    assert any("6-120" in e for e in validate_interaction_params(
        "classification-lab-v1", _params(points=SEPARABLE[:5])))
    assert any("both classes" in e for e in validate_interaction_params(
        "classification-lab-v1", _params(points=[{"x": .1, "y": .1, "label": 0}] * 6)))
    assert any("algorithm" in e for e in validate_interaction_params(
        "classification-lab-v1", _params(algorithm="svm")))
    assert any("k must be" in e for e in validate_interaction_params(
        "classification-lab-v1", _params(k=99)))
    assert any("learning_rate" in e for e in validate_interaction_params(
        "classification-lab-v1", _params(learning_rate=99)))
    assert any("epochs" in e for e in validate_interaction_params(
        "classification-lab-v1", _params(epochs=99999)))
    # 标签必须是 0/1：布尔 True 不算 1（Python 里 True == 1，必须显式排除）
    assert any("label 0 or 1" in e for e in validate_interaction_params(
        "classification-lab-v1", _params(points=[{"x": .1, "y": .1, "label": True}] * 6)))
    # 未知字段要被拒绝（与其它模板一致的严格性）：不关心具体措辞，只要**报了错**
    assert validate_interaction_params("classification-lab-v1", _params(svm_kernel="rbf"))
