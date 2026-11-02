"""讲解与助教共用音色配置（T5.5 / §2.7 D2）。

关键点：两处**各自硬编码**同一个默认值时，看起来"一致"，但改一处就分叉了。
所以测试必须**改平台音色**再验证两边都跟着变——并且要验证助教的合成路径
**真的**把共用音色发给了 CosyVoice，而不只是两个配置项数值相等。
"""
import asyncio

from ai_zhujiao import yuyin
from ai_zhujiao.peizhi import ZhujiaoSettings
from app.config import Settings
from app.narration_tts import CosyVoiceProvider

from test_m1 import ok, setup, teacher  # noqa: F401  (pytest fixture)
from test_narration import course  # noqa: F401  (pytest fixture)


def _platform_voice(monkeypatch, value: str) -> str:
    monkeypatch.setenv("TTS_VOICE", value)
    monkeypatch.delenv("AI_ZHUJIAO_ALIYUN_VOICE_FEMALE", raising=False)
    return Settings().tts_voice


def test_the_platform_voice_drives_the_tutor_voice(monkeypatch):
    voice = _platform_voice(monkeypatch, "longyuan_v2_custom")
    assert voice == "longyuan_v2_custom"
    tutor = ZhujiaoSettings()
    assert tutor.aliyun_voice_female == voice, "平台音色一变，助教音色必须跟着变"
    # 讲解侧用的是同一个值：两边都来自 TTS_VOICE，而不是各写一份默认值。
    assert CosyVoiceProvider(api_key="x", default_voice=voice).default_voice == tutor.aliyun_voice_female


def test_an_explicit_tutor_voice_still_wins(monkeypatch):
    monkeypatch.setenv("TTS_VOICE", "longyuan_v2_custom")
    monkeypatch.setenv("AI_ZHUJIAO_ALIYUN_VOICE_FEMALE", "longxiaochun_v2")
    assert ZhujiaoSettings().aliyun_voice_female == "longxiaochun_v2", "显式配置优先于平台默认"


def test_the_tutor_really_sends_the_shared_voice_to_cosyvoice(monkeypatch):
    """配置相等还不够：助教的阿里云合成路径要真的用它。"""
    voice = _platform_voice(monkeypatch, "longyuan_v2_custom")
    seen = {}

    class Capture:
        async def synthesize(self, text, settings):
            seen["voice"] = settings.voice
            return b"audio"

    asyncio.run(yuyin._aliyun(ZhujiaoSettings(), "你好", True, 1.0, provider=Capture()))
    assert seen["voice"] == voice, "助教发给 CosyVoice 的必须是平台共用音色"


def test_a_student_picking_the_male_voice_still_gets_a_distinct_one(monkeypatch):
    """共用的是**女声档位**；学生要的男声是另一回事，不该被平台音色覆盖。"""
    _platform_voice(monkeypatch, "longyuan_v2_custom")
    tutor = ZhujiaoSettings()
    assert tutor.aliyun_voice_male != tutor.aliyun_voice_female
    seen = {}

    class Capture:
        async def synthesize(self, text, settings):
            seen["voice"] = settings.voice
            return b"audio"

    asyncio.run(yuyin._aliyun(tutor, "你好", False, 1.0, provider=Capture()))
    assert seen["voice"] == tutor.aliyun_voice_male


def test_the_narration_api_reports_which_voice_is_shared(course):
    app, _, _, instructor, source_id = course
    shared = ok(instructor.get(f"/source-documents/{source_id}/narration-sections"))["shared_voice"]
    assert shared["voice"], "必须告诉前端共用的音色是哪一个"
    assert shared["provider"] == "aliyun-cosyvoice"
    assert shared["tutor_voice"], "助教侧的音色也要读到，否则前端无法说清是否一致"
    # 这个标记不能撒谎：它必须等于两侧音色的实际比较结果。
    assert shared["shared_with_tutor"] == (shared["tutor_voice"] == shared["voice"])


def test_the_shared_flag_is_true_when_both_sides_use_the_platform_voice(course, monkeypatch):
    """用真实的 CosyVoice 提供方验证标记：两边同源时它必须是 True。"""
    app, _, _, instructor, source_id = course
    monkeypatch.setenv("TTS_VOICE", "longyuan_v2_custom")
    monkeypatch.delenv("AI_ZHUJIAO_ALIYUN_VOICE_FEMALE", raising=False)
    app.state.narration_tts = CosyVoiceProvider(api_key="x", default_voice=Settings().tts_voice)
    shared = ok(instructor.get(f"/source-documents/{source_id}/narration-sections"))["shared_voice"]
    assert shared["voice"] == "longyuan_v2_custom"
    assert shared["shared_with_tutor"] is True
