"""多家 TTS 语音合成，学生可在前端自由切换。

- browser  浏览器内置语音（前端直接合成，后端只登记可用）
- edge     微软 Edge 在线神经语音，免密钥（需服务器能访问微软）
- aliyun   阿里云百炼 CosyVoice，与平台“智慧讲解”共用（DASHSCOPE_API_KEY）
- xunfei   讯飞在线语音合成 WebSocket（XFYUN_APP_ID / API_KEY / API_SECRET）
- tencent  腾讯云语音合成 TextToVoice（TENCENTCLOUD_SECRET_ID / SECRET_KEY）

所有服务端合成的音频都经由本平台同源返回，前端可以用音量驱动口型。
"""
from __future__ import annotations

import asyncio
import base64
from collections import OrderedDict
from datetime import datetime, timezone
import hashlib
import hmac
import importlib.util
import json
import logging
import threading
import time
from email.utils import formatdate
from urllib.parse import urlencode
from uuid import uuid4

import httpx

from .moxing import ZhujiaoFailure
from .peizhi import ZhujiaoSettings

logger = logging.getLogger('ai_zhujiao.tts')
MAX_TEXT = 600
PROVIDER_LABELS = {
    'browser': '浏览器语音',
    'edge': 'Edge 神经语音',
    'aliyun': '阿里云 CosyVoice',
    'xunfei': '讯飞语音',
    'tencent': '腾讯云语音',
}


def _has(module: str) -> bool:
    return importlib.util.find_spec(module) is not None


def available(settings: ZhujiaoSettings) -> dict[str, bool]:
    return {
        'browser': True,
        'edge': settings.edge_tts and _has('edge_tts'),
        'aliyun': bool(settings.aliyun_key) and _has('dashscope'),
        'xunfei': bool(settings.xunfei_app_id and settings.xunfei_api_key and settings.xunfei_api_secret) and _has('websockets'),
        'tencent': bool(settings.tencent_secret_id and settings.tencent_secret_key),
    }


def describe(settings: ZhujiaoSettings) -> list[dict]:
    flags = available(settings)
    return [{'id': key, 'label': label, 'available': flags[key], 'server': key != 'browser'}
            for key, label in PROVIDER_LABELS.items()]


def clean_text(text: str) -> str:
    """去掉 Markdown 与公式记号，避免语音念出符号。"""
    import re
    value = re.sub(r'```[\s\S]*?```', '（代码略）', text)
    value = re.sub(r'\$\$?([^$]+)\$\$?', r'\1', value)
    value = re.sub(r'\\[a-zA-Z]+', ' ', value)
    value = re.sub(r'[*#`>_{}\\]', '', value)
    return re.sub(r'\s+', ' ', value).strip()[:MAX_TEXT]


# 助教语音的**有界**缓存（P1-10）：同一句、同一音色、同一语速再播不再付费合成。
# 只缓存成功结果；上限同时限制条数与总字节，避免内存被长文本撑爆。
_TTS_CACHE: "OrderedDict[tuple, tuple[bytes, str]]" = OrderedDict()
_TTS_CACHE_BYTES = 0
_TTS_CACHE_LIMIT = 64
_TTS_CACHE_MAX_BYTES = 64 * 1024 * 1024
_TTS_CACHE_LOCK = threading.Lock()


def _cache_key(settings, provider: str, text: str, female: bool, rate: float) -> tuple:
    voice = getattr(settings, f"{provider}_voice_{'female' if female else 'male'}", "")
    return (provider, "female" if female else "male", round(rate, 2), str(voice), text)


def _cache_get(key: tuple):
    with _TTS_CACHE_LOCK:
        if key in _TTS_CACHE:
            _TTS_CACHE.move_to_end(key)
            return _TTS_CACHE[key]
    return None


def _cache_put(key: tuple, value: tuple[bytes, str]) -> None:
    global _TTS_CACHE_BYTES
    size = len(value[0])
    with _TTS_CACHE_LOCK:
        if key in _TTS_CACHE:
            _TTS_CACHE_BYTES -= len(_TTS_CACHE[key][0])
        _TTS_CACHE[key] = value
        _TTS_CACHE_BYTES += size
        while _TTS_CACHE and (len(_TTS_CACHE) > _TTS_CACHE_LIMIT or _TTS_CACHE_BYTES > _TTS_CACHE_MAX_BYTES):
            _, dropped = _TTS_CACHE.popitem(last=False)
            _TTS_CACHE_BYTES -= len(dropped[0])


async def synthesize(settings: ZhujiaoSettings, provider: str, text: str, character: str, rate: float,
                     transport=None, cosyvoice=None) -> tuple[bytes, str]:
    if provider not in PROVIDER_LABELS or provider == 'browser':
        raise ZhujiaoFailure('该语音由浏览器直接合成。', 422, False)
    if not available(settings).get(provider):
        raise ZhujiaoFailure(PROVIDER_LABELS[provider] + '尚未配置，请换一种语音或联系管理员。', 503, False)
    text = clean_text(text)
    if not text:
        raise ZhujiaoFailure('没有可以朗读的文字。', 422, False)
    rate = min(2.0, max(0.5, rate))
    female = character == 'female'
    cache_key = _cache_key(settings, provider, text, female, rate)
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached
    try:
        if provider == 'edge':
            audio = await _edge(settings, text, female, rate), 'audio/mpeg'
        elif provider == 'aliyun':
            audio = await _aliyun(settings, text, female, rate, cosyvoice), 'audio/mpeg'
        elif provider == 'xunfei':
            audio = await _xunfei(settings, text, female, rate), 'audio/mpeg'
        else:
            audio = await _tencent(settings, text, female, rate, transport), 'audio/mpeg'
        _cache_put(cache_key, audio)
        return audio
    except ZhujiaoFailure as failure:
        logger.warning('TTS %s 失败：%s', provider, failure.message)
        raise
    except (httpx.TimeoutException, TimeoutError):
        logger.warning('TTS %s 超时', provider)
        raise ZhujiaoFailure('语音合成超时，请稍后重试。', 504) from None
    except Exception as error:
        # 详细原因只写服务端日志；返回给学生的信息不含签名、密钥或内部地址。
        logger.warning('TTS %s 异常：%s', provider, type(error).__name__ + ': ' + str(error)[:200])
        raise ZhujiaoFailure(PROVIDER_LABELS[provider] + '暂时不可用，请换一种语音。', 502) from None


async def _edge(settings: ZhujiaoSettings, text: str, female: bool, rate: float) -> bytes:
    import edge_tts
    voice = settings.edge_voice_female if female else settings.edge_voice_male
    percent = round((rate - 1) * 100)
    communicate = edge_tts.Communicate(text, voice, rate=f'{percent:+d}%', connect_timeout=8, receive_timeout=30)
    chunks = []
    async for chunk in communicate.stream():
        if chunk['type'] == 'audio':
            chunks.append(chunk['data'])
    if not chunks:
        raise ZhujiaoFailure('Edge 语音没有返回音频。', 502)
    return b''.join(chunks)


async def _aliyun(settings: ZhujiaoSettings, text: str, female: bool, rate: float, provider=None) -> bytes:
    """复用平台智慧讲解的 CosyVoice 适配器：同一密钥、同一模型与接入地址。"""
    from app.narration_tts import CosyVoiceProvider, TTSError, VoiceSettings
    provider = provider or CosyVoiceProvider(api_key=settings.aliyun_key)
    voice = VoiceSettings(settings.aliyun_voice_female if female else settings.aliyun_voice_male,
                          speech_rate=round(min(2.0, max(0.5, rate)), 2))
    try:
        async with asyncio.timeout(30):
            return await provider.synthesize(text, voice)
    except TTSError as error:
        logger.warning('CosyVoice 失败：%s %s', error.code, str(error)[:200])
        raise ZhujiaoFailure('阿里云语音暂时不可用，请换一种语音。', 502) from None


def xunfei_url(settings: ZhujiaoSettings, now: float | None = None) -> str:
    host, path = 'tts-api.xfyun.cn', '/v2/tts'
    date = formatdate(timeval=now, usegmt=True)
    origin = f'host: {host}\ndate: {date}\nGET {path} HTTP/1.1'
    signature = base64.b64encode(hmac.new(settings.xunfei_api_secret.encode(), origin.encode(),
                                          hashlib.sha256).digest()).decode()
    authorization = (f'api_key="{settings.xunfei_api_key}", algorithm="hmac-sha256", '
                     f'headers="host date request-line", signature="{signature}"')
    query = urlencode({'authorization': base64.b64encode(authorization.encode()).decode(), 'date': date, 'host': host})
    return f'wss://{host}{path}?{query}'


async def _xunfei(settings: ZhujiaoSettings, text: str, female: bool, rate: float) -> bytes:
    import websockets
    message = {
        'common': {'app_id': settings.xunfei_app_id},
        'business': {'aue': 'lame', 'sfl': 1, 'auf': 'audio/L16;rate=16000', 'tte': 'UTF8',
                     'vcn': settings.xunfei_voice_female if female else settings.xunfei_voice_male,
                     'speed': int(min(100, max(0, 50 * rate)))},
        'data': {'status': 2, 'text': base64.b64encode(text.encode('utf-8')).decode()},
    }
    chunks = []
    async with asyncio.timeout(30):
        async with websockets.connect(xunfei_url(settings), open_timeout=8, max_size=4_000_000) as socket:
            await socket.send(json.dumps(message))
            while True:
                reply = json.loads(await socket.recv())
                if reply.get('code') != 0:
                    raise ZhujiaoFailure('讯飞语音暂时不可用，请换一种语音。', 502)
                data = reply.get('data') or {}
                if data.get('audio'):
                    chunks.append(base64.b64decode(data['audio']))
                if data.get('status') == 2:
                    break
    return b''.join(chunks)


def tencent_headers(settings: ZhujiaoSettings, payload: str, timestamp: int | None = None) -> dict:
    """腾讯云 API 3.0 TC3-HMAC-SHA256 签名。"""
    service, host, action, version = 'tts', 'tts.tencentcloudapi.com', 'TextToVoice', '2019-08-23'
    timestamp = timestamp or int(time.time())
    date = datetime.fromtimestamp(timestamp, timezone.utc).strftime('%Y-%m-%d')
    canonical = '\n'.join(['POST', '/', '', f'content-type:application/json; charset=utf-8\nhost:{host}\n',
                           'content-type;host', hashlib.sha256(payload.encode()).hexdigest()])
    scope = f'{date}/{service}/tc3_request'
    to_sign = '\n'.join(['TC3-HMAC-SHA256', str(timestamp), scope, hashlib.sha256(canonical.encode()).hexdigest()])

    def sign(key: bytes, message: str) -> bytes:
        return hmac.new(key, message.encode(), hashlib.sha256).digest()
    secret = sign(sign(sign(('TC3' + settings.tencent_secret_key).encode(), date), service), 'tc3_request')
    signature = hmac.new(secret, to_sign.encode(), hashlib.sha256).hexdigest()
    return {
        'Authorization': (f'TC3-HMAC-SHA256 Credential={settings.tencent_secret_id}/{scope}, '
                          f'SignedHeaders=content-type;host, Signature={signature}'),
        'Content-Type': 'application/json; charset=utf-8', 'Host': host, 'X-TC-Action': action,
        'X-TC-Timestamp': str(timestamp), 'X-TC-Version': version, 'X-TC-Region': settings.tencent_region,
    }


async def _tencent(settings: ZhujiaoSettings, text: str, female: bool, rate: float, transport) -> bytes:
    voice = settings.tencent_voice_female if female else settings.tencent_voice_male
    # Speed 取值 -2 到 6，0 为正常语速；1 约 1.2 倍。
    speed = round(min(6, max(-2, (rate - 1) * 5)), 1)
    payload = json.dumps({'Text': text, 'SessionId': str(uuid4()), 'VoiceType': int(voice), 'Codec': 'mp3',
                          'Speed': speed, 'ModelType': 1}, ensure_ascii=False)
    async with httpx.AsyncClient(timeout=httpx.Timeout(30, connect=8), transport=transport, trust_env=False) as client:
        response = await client.post('https://tts.tencentcloudapi.com', content=payload.encode(),
                                     headers=tencent_headers(settings, payload))
    result = response.json().get('Response', {}) if response.status_code == 200 else {}
    if not result.get('Audio'):
        raise ZhujiaoFailure('腾讯云语音暂时不可用，请换一种语音。', 502)
    return base64.b64decode(result['Audio'])
