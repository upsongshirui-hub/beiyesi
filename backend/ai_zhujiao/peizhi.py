"""AI 助教配置：全部来自环境变量（backend/.env 由启动器载入），密钥只在后端使用。

大模型统一走 OpenAI 兼容协议 ``/chat/completions``，按 ``AI_ZHUJIAO_LLM_PROVIDERS``
顺序依次尝试，未配置密钥的提供方自动跳过；前一个不可用时自动切到下一个。
"""
from __future__ import annotations

from dataclasses import dataclass, field
import os


def _env(name: str, default: str = '') -> str:
    return (os.getenv(name) or default).strip()


def _flag(name: str, default: bool) -> bool:
    value = _env(name)
    return default if not value else value.lower() in {'1', 'true', 'yes', 'on'}


@dataclass(frozen=True)
class LlmProvider:
    name: str
    label: str
    base_url: str
    api_key: str
    model: str
    needs_key: bool = True
    # T7.2：本次这个 key 是从哪一级来的（不带密钥本身），供状态接口与排查使用。
    credential_level: str = ''
    credential_source: str = ''

    @property
    def ready(self) -> bool:
        return bool(self.base_url and self.model and (self.api_key or not self.needs_key))


# 名称: (显示名, 默认地址, 密钥环境变量, 默认模型, 是否需要密钥)
LLM_PRESETS = {
    'custom': ('自定义兼容接口', '', 'AI_ZHUJIAO_LLM_API_KEY', '', False),
    'deepseek': ('DeepSeek', 'https://api.deepseek.com/v1', 'DEEPSEEK_API_KEY', 'deepseek-chat', True),
    'qwen': ('通义千问', 'https://dashscope.aliyuncs.com/compatible-mode/v1', 'DASHSCOPE_API_KEY', 'qwen-plus', True),
    'glm': ('智谱 GLM', 'https://open.bigmodel.cn/api/paas/v4', 'ZHIPU_API_KEY', 'glm-4-flash', True),
    'kimi': ('Kimi', 'https://api.moonshot.cn/v1', 'MOONSHOT_API_KEY', 'moonshot-v1-8k', True),
    'doubao': ('豆包', 'https://ark.cn-beijing.volces.com/api/v3', 'ARK_API_KEY', '', True),
    'openai': ('OpenAI', 'https://api.openai.com/v1', 'OPENAI_API_KEY', 'gpt-4o-mini', True),
    'ollama': ('本地 Ollama', 'http://127.0.0.1:11434/v1', '', 'qwen2.5:7b', False),
}


def llm_provider(name: str, platform=None) -> LlmProvider | None:
    preset = LLM_PRESETS.get(name)
    if not preset:
        return None
    label, base_url, key_env, model, needs_key = preset
    prefix = 'AI_ZHUJIAO_' + name.upper() + '_'
    if name == 'custom':
        base_url, model = _env('AI_ZHUJIAO_LLM_BASE_URL'), _env('AI_ZHUJIAO_LLM_MODEL')
    # 与平台现有配置保持一致：DeepSeek / OpenAI 默认沿用 app.config.Settings。
    if platform is not None and name == 'deepseek':
        base_url = platform.deepseek_base_url or base_url
        model = platform.deepseek_model or model
    if platform is not None and name == 'openai':
        base_url = platform.openai_base_url or base_url
    key = _env(key_env) if key_env else ''
    if platform is not None and name == 'deepseek':
        key = key or (platform.deepseek_api_key or '').strip()
    if platform is not None and name == 'openai':
        key = key or (platform.openai_api_key or '').strip()
    if name == 'doubao':
        model = _env('ARK_MODEL', model)
    # T7.2 凭据解析链（§2.7）：① 能力级覆盖（AI_ZHUJIAO_<NAME>_API_KEY，或运营方
    # 覆盖表指向的环境变量）→ ② 机构级 → ③ 平台级（预置环境变量 / Settings）。
    # 助教是**学生侧**能力：链上不存在教师个人作用域，所以教师离职不会让全班助教不可用。
    from app.credentials import resolve_credential
    capability_id = 'ai.tutor.custom' if name == 'custom' else f'ai.tutor.{name}'
    # **required=False 是刻意的**：这里的"没有 key"是**正常状态**——助教按
    # llm_order 依次尝试，靠 provider.ready 跳过未配置的那些。把这里改成抛异常，
    # 会让"某个供应商没配 key"从"跳过"变成"整条链断掉"（这是我改动时踩过的坑，
    # 被测试当场抓住）。需要"没有 key 就报错"的是调用方，不是能力发现。
    resolution = resolve_credential(
        capability_id, settings=platform, actor_role='student', required=False,
        candidates=[('capability', f'env:{prefix}API_KEY', _env(prefix + 'API_KEY')),
                    ('platform', f'env:{key_env}' if key_env else 'settings', key)])
    return LlmProvider(name=name, label=label,
                       base_url=_env(prefix + 'BASE_URL', base_url).rstrip('/'),
                       api_key=(resolution or {}).get('api_key', ''),
                       model=_env(prefix + 'MODEL', model), needs_key=needs_key,
                       credential_level=(resolution or {}).get('level', ''),
                       credential_source=(resolution or {}).get('source', ''))


@dataclass
class ZhujiaoSettings:
    llm_order: list[str] = field(default_factory=lambda: [
        part.strip().lower() for part in
        _env('AI_ZHUJIAO_LLM_PROVIDERS', 'custom,deepseek,qwen,glm,kimi,doubao,openai').split(',')
        if part.strip()])
    llm_timeout: float = field(default_factory=lambda: float(_env('AI_ZHUJIAO_LLM_TIMEOUT', '40')))
    # 一次提问（含审查、切换备用模型）的总时长上限；前端最多等 100 秒，这里必须更短。
    answer_timeout: float = field(default_factory=lambda: float(_env('AI_ZHUJIAO_ANSWER_TIMEOUT', '80')))
    json_mode: bool = field(default_factory=lambda: _flag('AI_ZHUJIAO_LLM_JSON_MODE', True))
    # 二次审查会多一次模型调用，换来更稳的课件边界；可按成本关闭（知识拓展始终审查）。
    review: bool = field(default_factory=lambda: _flag('AI_ZHUJIAO_REVIEW', True))
    ask_per_minute: int = field(default_factory=lambda: int(_env('AI_ZHUJIAO_ASK_PER_MINUTE', '8')))
    tts_per_minute: int = field(default_factory=lambda: int(_env('AI_ZHUJIAO_TTS_PER_MINUTE', '90')))
    edge_tts: bool = field(default_factory=lambda: _flag('AI_ZHUJIAO_EDGE_TTS', True))
    edge_voice_male: str = field(default_factory=lambda: _env('AI_ZHUJIAO_EDGE_VOICE_MALE', 'zh-CN-YunxiNeural'))
    edge_voice_female: str = field(default_factory=lambda: _env('AI_ZHUJIAO_EDGE_VOICE_FEMALE', 'zh-CN-XiaoxiaoNeural'))
    # 阿里云语音与平台“智慧讲解”共用 CosyVoice（DASHSCOPE_API_KEY、TTS_MODEL、DASHSCOPE_WS_URL）。
    # 音色也以讲解的 TTS_VOICE 为准（T5.5 / §2.7 D2）：两处各自硬编码时，改一处平台音色，
    # 讲解换了声音、助教还是老声音，同一门课会出现两种嗓音。
    # 注意：平台的 TTS_VOICE 是单一音色，这里只让**女声**档位跟随它（默认音色为女声）；
    # 学生要的男声档位仍需显式配置，不做性别猜测。
    aliyun_key: str = field(default_factory=lambda: _env('DASHSCOPE_API_KEY'))
    aliyun_voice_male: str = field(default_factory=lambda: _env('AI_ZHUJIAO_ALIYUN_VOICE_MALE', 'longcheng_v2'))
    aliyun_voice_female: str = field(default_factory=lambda: _env(
        'AI_ZHUJIAO_ALIYUN_VOICE_FEMALE', _env('TTS_VOICE', 'longxiaochun_v2')))
    xunfei_app_id: str = field(default_factory=lambda: _env('XFYUN_APP_ID'))
    xunfei_api_key: str = field(default_factory=lambda: _env('XFYUN_API_KEY'))
    xunfei_api_secret: str = field(default_factory=lambda: _env('XFYUN_API_SECRET'))
    xunfei_voice_male: str = field(default_factory=lambda: _env('AI_ZHUJIAO_XUNFEI_VOICE_MALE', 'aisjiuxu'))
    xunfei_voice_female: str = field(default_factory=lambda: _env('AI_ZHUJIAO_XUNFEI_VOICE_FEMALE', 'xiaoyan'))
    tencent_secret_id: str = field(default_factory=lambda: _env('TENCENTCLOUD_SECRET_ID'))
    tencent_secret_key: str = field(default_factory=lambda: _env('TENCENTCLOUD_SECRET_KEY'))
    tencent_region: str = field(default_factory=lambda: _env('TENCENTCLOUD_REGION', 'ap-guangzhou'))
    tencent_voice_male: str = field(default_factory=lambda: _env('AI_ZHUJIAO_TENCENT_VOICE_MALE', '101004'))
    tencent_voice_female: str = field(default_factory=lambda: _env('AI_ZHUJIAO_TENCENT_VOICE_FEMALE', '101001'))

    def llm_providers(self, platform=None) -> list[LlmProvider]:
        result = []
        for name in dict.fromkeys(self.llm_order):
            provider = llm_provider(name, platform)
            if provider and provider.ready:
                result.append(provider)
        return result
