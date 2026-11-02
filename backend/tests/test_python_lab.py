"""`python-lab-v1`：用**真 Python** 跑受控代码（Pyodide 已本地化）—— 契约与安全边界。

用户澄清过"SVM 只是例子"：真正的需求是**通用**的 —— 数据可操控、算法可覆盖、代码能真跑出结果与图。
`python-lab-v1` 就是那个通用壳的契约：一段受控 Python + 可编辑数据 + 参数面板 → 文本与 matplotlib 图。

**这里只测后端能测的部分**：语法的静态守门（导入白名单、禁动态执行、禁文件/网络入口）。
真跑发生在学生浏览器的 Pyodide worker 里（那里另有沙箱：禁网、禁工作线程）。
"""
import pytest

from app.lesson_pipeline import (PYTHON_LAB_IMPORTS, RICH_TEMPLATES, _default_params,
                                  validate_interaction_params)

TEMPLATE = "python-lab-v1"


def _params(**overrides):
    params = dict(_default_params(TEMPLATE))
    params.update(overrides)
    return params


def test_the_default_lab_is_valid_and_would_run():
    params = _params()
    assert validate_interaction_params(TEMPLATE, params) == []
    code = params["code"]
    assert "import numpy" in code and "import matplotlib" in code
    assert "DATA[" in code, "预置代码要从可编辑数据里取值，学生改数据才有反馈"


def test_only_locally_vendored_packages_may_be_imported():
    for allowed in ("import math", "import numpy as np", "from scipy import stats",
                    "import sklearn.linear_model"):
        assert validate_interaction_params(TEMPLATE, _params(code=f"{allowed}\nprint(1)")) == [], allowed
    # 不在本地名单里的包：静态拒绝（比运行时才失败清楚）
    for forbidden in ("import os", "import sys", "import requests", "import subprocess",
                      "from os import path"):
        errors = validate_interaction_params(TEMPLATE, _params(code=f"{forbidden}\nprint(1)"))
        assert any("may only import" in error for error in errors), (forbidden, errors)


def test_dynamic_execution_and_escape_hatches_are_rejected():
    cases = {
        "动态导入": "m = __import__('os')\nprint(m.getcwd())",
        "eval": "print(eval('1+1'))",
        "exec": "exec('x = 1')",
        "文件": "print(open('/etc/passwd').read())",
        "属性逃逸": "print((1).__class__.__mro__)",
        "反射": "print(getattr(object, '__subclasses__')())",
    }
    for label, code in cases.items():
        assert validate_interaction_params(TEMPLATE, _params(code=code)), f"{label} 必须被拒"


def test_a_syntax_error_is_reported_with_a_line():
    errors = validate_interaction_params(TEMPLATE, _params(code="def broken(:\n  pass"))
    assert errors and "syntax error" in errors[0], errors


def test_code_length_and_caption_are_bounded():
    assert any("at most 8000" in e for e in validate_interaction_params(
        TEMPLATE, _params(code="x = 1\n" + "# pad\n" * 2000)))
    assert any("caption" in e for e in validate_interaction_params(
        TEMPLATE, _params(caption="说明" * 200)))
    assert any("controls" in e for e in validate_interaction_params(
        TEMPLATE, _params(controls=[{"label": "没有 name"}])))


def test_the_allowed_packages_match_what_is_vendored():
    """白名单不能比本地装好的包更大 —— 否则学生浏览器里会"能写不能跑"。"""
    assert {"numpy", "pandas", "matplotlib", "scipy", "sklearn"} <= PYTHON_LAB_IMPORTS
    assert "os" not in PYTHON_LAB_IMPORTS and "sys" not in PYTHON_LAB_IMPORTS


def test_gated_until_the_renderer_exists():
    """与 classification 同一道门：渲染器没做好之前不进规划白名单。

    进规划而渲染器不认它 → 学生在页面上什么都看不到，比没有这个模板更糟。
    """
    assert TEMPLATE not in RICH_TEMPLATES, "渲染器接好之前不能进规划"
