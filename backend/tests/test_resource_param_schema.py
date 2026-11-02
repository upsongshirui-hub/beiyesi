"""资源参数 schema 与流水线 REGISTRY 的散文必须一致（T3.3）。

散文 `REGISTRY[...]["params"]` 给模型看，`PARAM_SCHEMA` 给教师端渲染表单与范围校验用。
两份各写一份必然漂移，所以这里用测试钉住：散文里点名的参数名必须都在 schema 里。
"""
import re

from app.lesson_pipeline import PARAM_SCHEMA, REGISTRY

from test_m1 import ok, setup


SUPPORTED_KINDS = {"text", "integer", "number", "boolean", "select", "number_list",
                   "string_list", "word_map", "presets", "series", "questions", "edge_list"}


def test_every_registry_template_has_a_schema():
    assert set(PARAM_SCHEMA) == set(REGISTRY)


def test_schema_covers_every_parameter_the_prose_names():
    for template_id, entry in REGISTRY.items():
        # 先去掉落在一层花括号里的条目字段（如 options / explanation），
        # 它们属于列表项内部，不是资源顶层参数。
        prose = re.sub(r"\{[^{}]*\}", "", entry["params"])
        named: set[str] = set()
        for token in re.findall(r"([a-z_]+(?:/[a-z_]+)?)\s*:", prose):
            named.update(token.split("/"))
        missing = sorted(named - set(PARAM_SCHEMA[template_id]))
        assert not missing, f"{template_id} 的散文提到但 schema 缺少：{missing}"


def test_schema_only_uses_supported_controls_with_labels():
    for template_id, schema in PARAM_SCHEMA.items():
        assert schema, f"{template_id} 没有任何参数"
        for key, spec in schema.items():
            assert spec["kind"] in SUPPORTED_KINDS, (template_id, key, spec["kind"])
            assert spec.get("label"), (template_id, key)
            if spec["kind"] in {"presets", "series", "questions"}:
                assert spec.get("max_items"), (template_id, key)
            if spec["kind"] == "select":
                options = spec.get("options") or []
                assert options and all(len(option) == 2 for option in options), (template_id, key)


def test_capabilities_expose_the_schema_for_every_template(setup):
    app, settings, admin, factory = setup
    data = ok(admin.get("/generation-capabilities"))
    templates = data["interaction_templates"]
    assert set(templates) == set(REGISTRY)
    assert templates["forecast-lab-v1"]["param_schema"]["values"]["kind"] == "number_list"
    # quiz 的 questions 挂在资源对象顶层，而不是 params 之下。
    assert templates["quiz"]["param_schema"]["questions"]["scope"] == "resource"
    assert templates["quiz"]["purpose"]
