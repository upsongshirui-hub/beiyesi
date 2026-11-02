import json

from fastapi.testclient import TestClient
import pytest

from app.models import TenantMember
from test_qmd_api import workflow


@pytest.mark.parametrize("gpt,deepseek,qmd_ready,resources_ready", [
    (None, None, False, False),
    ("  ", "deepseek-secret", False, False),
    ("gpt-secret", None, True, False),
    ("gpt-secret", "deepseek-secret", True, True),
])
def test_capabilities_reports_configuration_without_credentials(workflow, gpt, deepseek, qmd_ready, resources_ready):
    app, settings, factory = workflow
    settings.openai_api_key = gpt
    settings.deepseek_api_key = deepseek
    response = factory().get("/generation-capabilities")
    assert response.status_code == 200
    data = response.json()
    assert data["default_pipeline_version"] == "design-review-v1"
    assert data["qmd_generation_ready"] is qmd_ready
    assert data["resource_generation_ready"] is resources_ready
    assert data["network_verified"] is False
    assert data["providers"]["gpt"]["model"] == settings.gpt_model
    # 界面看的说法是**产品语言**（教师不需要知道环境变量名与厂商）；运维要的变量名单独给。
    assert ("正文整理服务" in data["missing_configuration"]) is (not qmd_ready)
    assert ("初稿生成服务" in data["missing_configuration"]) is (not bool(deepseek))
    assert "OPENAI_API_KEY" not in json.dumps(data["missing_configuration"], ensure_ascii=False)
    assert ("OPENAI_API_KEY" in data["operations"]["required_env"]) is (not qmd_ready)
    assert ("DEEPSEEK_API_KEY" in data["operations"]["required_env"]) is (not bool(deepseek))
    assert "gpt-secret" not in json.dumps(data)
    assert "deepseek-secret" not in json.dumps(data)


def test_capabilities_requires_teacher(workflow):
    app, _, factory = workflow
    with TestClient(app) as anonymous:
        assert anonymous.get("/api/v1/generation-capabilities").status_code == 401
    client = factory()
    with app.state.session_factory() as db:
        member = db.query(TenantMember).filter_by(display_name="teacher_a").one()
        member.role = "student"
        db.commit()
    assert client.get("/generation-capabilities").status_code == 403
