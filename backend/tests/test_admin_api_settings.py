"""Admin unified API settings and model_config readiness verification."""
import json
import os
from pathlib import Path

from app import model_config
from app.models import AuditLog
import pytest
from sqlalchemy import select
from test_m1 import ORIGIN, PREFIX, error, ok, setup, student, teacher  # noqa: F401


@pytest.fixture
def isolated_env(monkeypatch, tmp_path: Path) -> Path:
    env_file = tmp_path / "test_model.env"
    snapshot = dict(os.environ)
    monkeypatch.setenv("JINKE_MODEL_ENV_FILE", str(env_file))
    for key in (
        "JINKE_MODEL_TRANSPORT",
        "OPENAI_BASE_URL",
        "GPT_MODEL",
        "OPENAI_API_KEY",
        "DEEPSEEK_BASE_URL",
        "DEEPSEEK_MODEL",
        "DEEPSEEK_API_KEY",
        "MODEL_REQUEST_TIMEOUT_SECONDS",
        "AI_ZHUJIAO_LLM_PROVIDERS",
        "AI_ZHUJIAO_LLM_BASE_URL",
        "AI_ZHUJIAO_LLM_MODEL",
        "AI_ZHUJIAO_LLM_API_KEY",
        "AI_ZHUJIAO_QWEN_MODEL",
        "AI_ZHUJIAO_GLM_MODEL",
        "AI_ZHUJIAO_KIMI_MODEL",
        "AI_ZHUJIAO_REVIEW",
        "AI_ZHUJIAO_LLM_TIMEOUT",
        "AI_ZHUJIAO_ALIYUN_VOICE_MALE",
        "AI_ZHUJIAO_EDGE_TTS",
        "AI_ZHUJIAO_EDGE_VOICE_FEMALE",
        "AI_ZHUJIAO_EDGE_VOICE_MALE",
        "DASHSCOPE_API_KEY",
        "DASHSCOPE_WS_URL",
        "ZHIPU_API_KEY",
        "MOONSHOT_API_KEY",
        "ARK_API_KEY",
        "ARK_MODEL",
        "TTS_MODEL",
        "TTS_VOICE",
        "XFYUN_APP_ID",
        "XFYUN_API_KEY",
        "XFYUN_API_SECRET",
        "TENCENTCLOUD_SECRET_ID",
        "TENCENTCLOUD_SECRET_KEY",
        "TENCENTCLOUD_REGION",
        "JINKE_OCR_MODEL",
        "JINKE_MEDIA_TRANSPORT",
        "VIDEO_MODEL",
        "VIDEO_SIZE",
        "JINKE_WEB_SEARCH",
    ):
        os.environ.pop(key, None)
    try:
        yield env_file
    finally:
        for key in list(os.environ.keys()):
            if key not in snapshot:
                os.environ.pop(key, None)
        for key, value in snapshot.items():
            os.environ[key] = value


def test_dsh_transport_does_not_false_alarm_incomplete(setup, monkeypatch, isolated_env):
    app, _, admin, factory = setup
    monkeypatch.setenv("JINKE_MODEL_TRANSPORT", "dsh")
    monkeypatch.setattr(
        model_config,
        "transport_status",
        lambda: {
            "model_transport": "dsh",
            "ready": True,
            "provider": "deepseek",
            "model": "deepseek-chat",
        },
    )

    cfg = ok(admin.get("/model-config"))
    assert cfg["transport"] == "dsh"
    assert cfg["model_ready"] is True
    assert cfg["status_level"] == "ok"
    assert "DSH" in cfg["status_message"]

    # Non-admin can read /model-config (editable=False), cannot access /admin/api-settings
    instructor, _ = teacher(admin, factory, "api_t1")
    t_cfg = ok(instructor.get("/model-config"))
    assert t_cfg["editable"] is False
    error(instructor.get("/admin/api-settings"), 403, "ROLE_FORBIDDEN")

    # Saving transport=dsh via /model-config works even without OpenAI model/base_url
    saved = ok(admin.put("/model-config", {"transport": "dsh", "base_url": "", "model": ""}))
    assert saved["saved"] is True and saved["model_ready"] is True and saved["status_level"] == "ok"


def test_admin_api_settings_all_domains_masking_and_injection_guard(setup, isolated_env):
    app, _, admin, _ = setup
    env_file = isolated_env

    initial = ok(admin.get("/admin/api-settings"))
    assert set(initial.keys()) >= {"summary", "core_llm", "tutor_llm", "tts", "vision_media"}

    # 1. Update core_llm with secrets -> persisted to temp .env, masked in response, applied to Settings
    updated_core = ok(
        admin.put(
            "/admin/api-settings",
            {
                "section": "core_llm",
                "values": {
                    "transport": "api",
                    "openai_base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1/",
                    "gpt_model": "qwen-plus",
                    "openai_api_key": "sk-test-openai-secret-1234",
                    "deepseek_base_url": "https://api.deepseek.com/v1",
                    "deepseek_model": "deepseek-chat",
                    "deepseek_api_key": "sk-test-deepseek-secret-5678",
                    "request_timeout_seconds": 600,
                },
            },
        )
    )
    assert updated_core["saved"] is True
    assert updated_core["core_llm"]["ready"] is True
    assert updated_core["core_llm"]["status_level"] == "ok"
    assert updated_core["core_llm"]["openai_api_key"]["set"] is True
    assert updated_core["core_llm"]["openai_api_key"]["hint"] == "sk-t…1234"
    # Plaintext secrets never returned
    raw_json = json.dumps(updated_core, ensure_ascii=False)
    assert "sk-test-openai-secret-1234" not in raw_json
    assert "sk-test-deepseek-secret-5678" not in raw_json
    assert env_file.is_file() and "OPENAI_API_KEY=sk-test-openai-secret-1234" in env_file.read_text(encoding="utf-8")
    assert app.state.settings.gpt_model == "qwen-plus"

    # 2. Update tutor_llm & clear openai key verification
    updated_tutor = ok(
        admin.put(
            "/admin/api-settings",
            {
                "section": "tutor_llm",
                "values": {
                    "providers_order": "qwen,deepseek,glm",
                    "qwen_model": "qwen-max",
                    "dashscope_api_key": "sk-dashscope-secret-9999",
                    "zhipu_api_key": "zhipu-key-secret-0000",
                    "glm_model": "glm-4-plus",
                    "review_enabled": False,
                    "llm_timeout": 55,
                },
            },
        )
    )
    assert updated_tutor["tutor_llm"]["ready"] is True
    assert "通义千问" in updated_tutor["tutor_llm"]["active_providers"]
    assert app.state.ai_zhujiao_settings.review is False

    # 3. Update tts & vision_media
    ok(
        admin.put(
            "/admin/api-settings",
            {
                "section": "tts",
                "values": {
                    "tts_model": "cosyvoice-v2",
                    "tts_voice": "longwan_v2",
                    "edge_tts_enabled": False,
                },
            },
        )
    )
    vision = ok(
        admin.put(
            "/admin/api-settings",
            {
                "section": "vision_media",
                "values": {
                    "ocr_model": "qwen2.5-vl-72b-instruct",
                    "media_transport": "api",
                    "video_model": "wanx2.1-t2v-plus",
                    "video_size": "1920*1080",
                    "web_search_enabled": False,
                },
            },
        )
    )
    assert vision["vision_media"]["ocr_model"] == "qwen2.5-vl-72b-instruct"
    assert vision["vision_media"]["web_search_enabled"] is False
    assert app.state.settings.tts_voice == "longwan_v2"
    assert app.state.settings.video_size == "1920*1080"

    # 4. Reject .env newline injection & invalid clear keys
    error(
        admin.put(
            "/admin/api-settings",
            {
                "section": "vision_media",
                "values": {"ocr_model": "bad\nFAKE_KEY=1", "media_transport": "auto"},
            },
        ),
        422,
        "INVALID_ENV_VALUE",
    )
    error(
        admin.put(
            "/admin/api-settings",
            {
                "section": "vision_media",
                "values": {"ocr_model": "qwen3-vl-32b-instruct"},
                "clear_keys": ["OPENAI_API_KEY"],
            },
        ),
        422,
        "INVALID_CLEAR_KEY",
    )

    # 5. Clear secret explicitly
    cleared = ok(
        admin.put(
            "/admin/api-settings",
            {
                "section": "core_llm",
                "values": {
                    "transport": "api",
                    "openai_base_url": "https://api.openai.com/v1",
                    "gpt_model": "gpt-4o-mini",
                    "deepseek_base_url": "https://api.deepseek.com/v1",
                    "deepseek_model": "deepseek-chat",
                    "request_timeout_seconds": 900,
                },
                "clear_keys": ["OPENAI_API_KEY"],
            },
        )
    )
    assert cleared["core_llm"]["openai_api_key"]["set"] is False
    assert cleared["core_llm"]["ready"] is False
    assert cleared["core_llm"]["status_level"] == "warning"

    # 6. Audit logs recorded platform_api.updated without any plaintext secrets
    with app.state.session_factory() as db:
        logs = list(db.scalars(select(AuditLog).where(AuditLog.action == "platform_api.updated")))
        assert len(logs) >= 4
        dumped = json.dumps([l.details_json for l in logs], ensure_ascii=False)
        assert "sk-test-" not in dumped and "sk-dashscope" not in dumped

    # 7. Test endpoint returns 422 for incomplete target & skipped for DSH
    error(admin.write("/admin/api-settings/test", {"target": "core_openai"}), 422, "MODEL_CONFIG_INCOMPLETE")
    ok(admin.put("/model-config", {"transport": "dsh", "base_url": "", "model": ""}))
    skipped = ok(admin.write("/admin/api-settings/test", {"target": "core_openai"}))
    assert skipped["skipped"] is True and skipped["ok"] is False
