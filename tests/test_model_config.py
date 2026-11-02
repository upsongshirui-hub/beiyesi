"""平台模型服务配置测试：.env 更新、Key 掩码、校验与视图。"""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "backend"))

from app.core import AppError  # noqa: E402
from app import model_config  # noqa: E402


def test_update_env_file_preserves_comments_and_other_keys(tmp_path):
    env = tmp_path / ".env"
    env.write_text("# 注释保留\nDATABASE_URL=sqlite:///./x.db\n\nOPENAI_BASE_URL=https://old/v1\n", encoding="utf-8")
    model_config.update_env_file(env, {"OPENAI_BASE_URL": "https://new/v1", "GPT_MODEL": "qwen-plus"})
    text = env.read_text(encoding="utf-8")
    assert "# 注释保留" in text
    assert "DATABASE_URL=sqlite:///./x.db" in text
    assert "OPENAI_BASE_URL=https://new/v1" in text
    assert "GPT_MODEL=qwen-plus" in text
    assert text.count("OPENAI_BASE_URL=") == 1


def test_update_env_file_appends_missing_keys(tmp_path):
    env = tmp_path / ".env"
    env.write_text("A=1\n", encoding="utf-8")
    model_config.update_env_file(env, {"B": "2"})
    assert env.read_text(encoding="utf-8").splitlines() == ["A=1", "B=2"]


def test_read_env_quotes_and_comments(tmp_path):
    env = tmp_path / ".env"
    env.write_text('GPT_MODEL="qwen-plus"\n# x=1\nOPENAI_BASE_URL=\'https://a/v1\'\n', encoding="utf-8")
    values = model_config._read_env(env)
    assert values == {"GPT_MODEL": "qwen-plus", "OPENAI_BASE_URL": "https://a/v1"}


def test_mask_key_never_returns_plaintext():
    assert model_config._mask_key("")["set"] is False
    masked = model_config._mask_key("sk-1234567890abcdef")
    assert masked["set"] is True
    assert "1234567890" not in masked["hint"]
    assert masked["hint"].startswith("sk-1")
    assert model_config._mask_key("short")["hint"] == "已设置"


def test_validate_rejects_bad_input():
    with pytest.raises(AppError) as exc:
        model_config._validate(model_config.ModelConfigInput(base_url="ftp://x", model="m"))
    assert exc.value.code == "MODEL_BASE_URL_INVALID"
    with pytest.raises(AppError):
        model_config._validate(model_config.ModelConfigInput(base_url="https://x", model=" "))
    with pytest.raises(AppError):
        model_config._validate(model_config.ModelConfigInput(base_url="https://x", model="m", api_key="short"))


def test_validate_accepts_good_input():
    model_config._validate(model_config.ModelConfigInput(
        transport="api", base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        model="qwen-plus", api_key="sk-1234567890abcdef"))


def _fake_request(settings):
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(settings=settings)))


def test_view_masks_key_and_reports_ready(monkeypatch):
    settings = SimpleNamespace(openai_base_url="https://a/v1", gpt_model="qwen-plus",
                               openai_api_key="sk-1234567890abcdef", deepseek_base_url="", deepseek_model="",
                               deepseek_api_key=None)
    monkeypatch.setenv("JINKE_MODEL_TRANSPORT", "api")
    view = model_config._view(_fake_request(settings))
    assert view["transport"] == "api"
    assert view["api"]["api_key"]["set"] is True
    assert "1234567890" not in view["api"]["api_key"]["hint"]
    assert view["model_ready"] is True


def test_save_applies_runtime_and_writes_env(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("DATABASE_URL=sqlite:///./x.db\n", encoding="utf-8")
    monkeypatch.setattr(model_config, "_env_file", lambda: env)
    settings = SimpleNamespace(openai_base_url="", gpt_model="", openai_api_key=None,
                               deepseek_base_url="", deepseek_model="", deepseek_api_key=None)
    request = _fake_request(settings)
    payload = model_config.ModelConfigInput(
        transport="api", base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        model="qwen-plus", api_key="sk-1234567890abcdef")
    result = model_config.save_model_config(payload, request, member=SimpleNamespace(role="admin"))
    assert result["saved"] is True and result["editable"] is True
    assert settings.gpt_model == "qwen-plus"
    assert settings.openai_api_key == "sk-1234567890abcdef"
    text = env.read_text(encoding="utf-8")
    assert "JINKE_MODEL_TRANSPORT=api" in text
    assert "GPT_MODEL=qwen-plus" in text
    assert "OPENAI_API_KEY=sk-1234567890abcdef" in text
    assert "DATABASE_URL=sqlite:///./x.db" in text
