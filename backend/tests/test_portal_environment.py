"""Environment labels and cookies must keep isolated acceptance login distinct."""
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from app.config import Settings
from app.web import attach_web


def portal(settings):
    app = FastAPI()
    app.state.settings = settings
    attach_web(app)
    return TestClient(app)


@pytest.mark.parametrize("path", ["/login?portal=teacher", "/teacher/"])
def test_explicit_acceptance_banner_links_to_formal_teacher_portal(path):
    response = portal(Settings(portal_environment_label="真实模型验收环境",
                               primary_portal_url="http://127.0.0.1:8000/login?portal=teacher")).get(path)
    assert response.status_code == 200
    assert "真实模型验收环境" in response.text
    assert "账号和教材与正式平台分别保存" in response.text
    assert 'href="http://127.0.0.1:8000/login?portal=teacher"' in response.text
    assert "<!-- environment-banner -->" not in response.text


def test_formal_portal_does_not_guess_environment_from_port():
    client = portal(Settings(portal_environment_label="", primary_portal_url=""))
    response = client.get("http://127.0.0.1:8018/login?portal=teacher")
    assert response.status_code == 200
    assert "账号和教材与正式平台分别保存" not in response.text


@pytest.mark.parametrize("target", ["javascript:alert(1)", "http://user:secret@example.com/login", "http://["])
def test_banner_escapes_label_and_rejects_unsafe_return_urls(target):
    response = portal(Settings(portal_environment_label='<img src=x onerror="alert(1)">', primary_portal_url=target)).get('/login')
    assert '<img src=x' not in response.text
    assert '&lt;img src=x' in response.text
    assert '返回正式教师登录入口' not in response.text


def test_environment_cookie_and_labels_are_explicitly_configurable(monkeypatch):
    monkeypatch.setenv("SESSION_COOKIE", "jinke_live_session")
    monkeypatch.setenv("PORTAL_ENVIRONMENT_LABEL", "真实模型验收环境")
    monkeypatch.setenv("PRIMARY_PORTAL_URL", "http://127.0.0.1:8000/login?portal=teacher")
    settings = Settings()
    assert settings.session_cookie == "jinke_live_session"
    assert settings.portal_environment_label == "真实模型验收环境"
    assert settings.primary_portal_url.endswith("?portal=teacher")
