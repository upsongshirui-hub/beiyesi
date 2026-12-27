"""Speech synthesis adapters for narration audio.

Only the server holds provider credentials. Audio is cached by a hash of the
spoken text and voice settings so an unchanged sentence is never paid for twice.
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import json
import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

SYNTH_TIMEOUT_SECONDS = 120


class TTSError(Exception):
    def __init__(self, message: str, code: str = "TTS_FAILED", retryable: bool = False):
        super().__init__(message)
        self.code, self.retryable = code, retryable


@dataclass(frozen=True)
class VoiceSettings:
    voice: str
    speech_rate: float = 1.0

    def as_dict(self) -> dict:
        return {"voice": self.voice, "speech_rate": self.speech_rate}


class SpeechProvider(Protocol):
    name: str
    model: str
    configured: bool

    async def synthesize(self, text: str, voice: VoiceSettings) -> bytes: ...


class DshSpeechProvider:
    """Use DSH to invoke Bailian CLI; reuse sentence audio through AudioCache."""
    name = "dsh-bailian"

    def __init__(self, model: str, default_voice: str):
        self.model, self.default_voice = model, default_voice

    @property
    def voices(self) -> list[dict]:
        return COSYVOICE_VOICES

    @property
    def configured(self) -> bool:
        from .dsh_runtime import inspect_runtime
        status = inspect_runtime()
        return bool(status.get("installed") and status.get("configured") and status.get("configuration_readable"))

    async def synthesize(self, text: str, voice: VoiceSettings) -> bytes:
        import base64
        from .dsh_runtime import ROOT, run
        from .qmd import ProviderError
        try:
            payload = await run({"operation": "tool", "server": str(ROOT / "tools/mcp/media_server.mjs"),
                "tool": "synthesize_audio", "arguments": {"text": text, "model": self.model,
                    "voice": voice.voice or self.default_voice, "rate": voice.speech_rate}}, timeout=300)
            return base64.b64decode(payload["result"]["audio_base64"], validate=True)
        except ProviderError as exc:
            raise TTSError(str(exc), exc.code, exc.retryable) from exc
        except (KeyError, ValueError) as exc:
            raise TTSError("教学智能体未返回有效配音文件") from exc

    async def synthesize_batch(self, items: list[dict[str, str]], voice: VoiceSettings,
                               work_dir: Path, output_dir: Path, *, concurrency: int = 5) -> dict:
        from .dsh_runtime import ROOT, run
        from .qmd import ProviderError
        work_dir = Path(work_dir)
        work_dir.mkdir(parents=True, exist_ok=True)
        batch_path = work_dir / "tts-batch.json"
        spec = {
            "model": self.model,
            "voice": voice.voice or self.default_voice,
            "rate": voice.speech_rate,
            "output_dir": str(Path(output_dir).resolve()),
            "concurrency": max(1, min(6, int(concurrency or 5))),
            "items": items,
        }
        batch_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
        try:
            payload = await run(
                {
                    "operation": "tool",
                    "server": str(ROOT / "tools/mcp/media_server.mjs"),
                    "tool": "synthesize_audio_batch",
                    "arguments": {"batch_path": str(batch_path.resolve())},
                },
                timeout=300,
            )
            result = payload.get("result")
            if not isinstance(result, dict):
                raise TTSError("教学智能体未返回有效批量配音结果")
            return result
        except ProviderError as exc:
            raise TTSError(str(exc), exc.code, exc.retryable) from exc


# Voices are suggestions shown to teachers; any provider voice id is accepted.
COSYVOICE_VOICES = [
    {"id": "longxiaochun_v2", "label": "龙小淳 · 知性女声"},
    {"id": "longwan_v2", "label": "龙婉 · 温柔女声"},
    {"id": "longcheng_v2", "label": "龙橙 · 阳光男声"},
    {"id": "longshu_v2", "label": "龙书 · 沉稳男声"},
]


class CosyVoiceProvider:
    """Alibaba Cloud Model Studio CosyVoice via the DashScope SDK."""

    name = "cosyvoice"

    def __init__(self, api_key: str | None = None, model: str | None = None, ws_url: str | None = None,
                 default_voice: str | None = None):
        self.api_key = api_key if api_key is not None else os.getenv("DASHSCOPE_API_KEY")
        self.model = model or os.getenv("TTS_MODEL", "cosyvoice-v2")
        self.ws_url = ws_url or os.getenv("DASHSCOPE_WS_URL", "")
        self.default_voice = default_voice or os.getenv("TTS_VOICE", "longxiaochun_v2")
        self.voices = COSYVOICE_VOICES

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def _call(self, text: str, voice: VoiceSettings) -> tuple[bytes, list[dict]]:
        try:
            import dashscope
            from dashscope.audio.tts_v2 import AudioFormat, ResultCallback, SpeechSynthesizer
        except ImportError as exc:  # pragma: no cover - dependency is declared
            raise TTSError("服务器缺少 dashscope 语音合成组件", "TTS_NOT_INSTALLED") from exc
        dashscope.api_key = self.api_key
        if self.ws_url:
            dashscope.base_websocket_api_url = self.ws_url

        class Collector(ResultCallback):
            # With a callback the SDK runs asynchronously: audio arrives via on_data and
            # call() returns None, so we gather everything here and wait for completion.
            # Each result event repeats the words recognised so far; keep the last list per sentence.
            def __init__(self):
                self.words: dict[int, list[dict]] = {}
                self.audio = bytearray()
                self.error = ""
                self.done = threading.Event()

            def on_data(self, data):
                self.audio.extend(data)

            def on_complete(self):
                self.done.set()

            def on_error(self, message):
                self.error = str(message)[:300]
                self.done.set()

            def on_close(self):
                self.done.set()

            def on_event(self, message):
                try:
                    sentence = (json.loads(message).get("payload", {}).get("output") or {}).get("sentence") or {}
                except ValueError:
                    return
                if sentence.get("words"):
                    self.words[int(sentence.get("index") or 0)] = sentence["words"]

        collector = Collector()
        # The SDK requires a new synthesizer for every call.
        synthesizer = SpeechSynthesizer(model=self.model, voice=voice.voice, format=AudioFormat.MP3_24000HZ_MONO_256KBPS,
                                        speech_rate=voice.speech_rate, callback=collector,
                                        additional_params={"word_timestamp_enabled": True})
        try:
            synthesizer.call(text)
        except Exception as exc:  # SDK raises plain exceptions for network/auth errors
            raise TTSError(f"语音合成失败：{str(exc)[:200]}", "TTS_PROVIDER_ERROR", True) from exc
        if not collector.done.wait(SYNTH_TIMEOUT_SECONDS):
            raise TTSError("语音合成超时", "TTS_TIMEOUT", True)
        if collector.error:
            raise TTSError(f"语音合成失败：{collector.error}", "TTS_PROVIDER_ERROR", True)
        if not collector.audio:
            raise TTSError("语音服务没有返回音频", "TTS_EMPTY_AUDIO", True)
        return bytes(collector.audio), merge_words(collector.words)

    async def synthesize_with_words(self, text: str, voice: VoiceSettings) -> tuple[bytes, list[dict]]:
        if not self.configured:
            raise TTSError("尚未配置语音服务（DASHSCOPE_API_KEY）", "TTS_NOT_CONFIGURED")
        return await asyncio.to_thread(self._call, text, voice)

    async def synthesize(self, text: str, voice: VoiceSettings) -> bytes:
        return (await self.synthesize_with_words(text, voice))[0]


def merge_words(by_sentence: dict[int, list[dict]]) -> list[dict]:
    """Join per-sentence word lists into one [{begin, end, begin_ms, end_ms}] list.

    Character offsets and times become cumulative when a later sentence restarts
    from zero, so they always index the whole spoken text.
    """
    merged: list[dict] = []
    char_offset = time_offset = 0
    for index in sorted(by_sentence):
        words = by_sentence[index]
        if merged and words:
            if int(words[0].get("begin_index", 0)) < merged[-1]["end"]:
                char_offset = merged[-1]["end"]
            if int(words[0].get("begin_time", 0)) + 1 < merged[-1]["end_ms"]:
                time_offset = merged[-1]["end_ms"]
        for word in words:
            try:
                merged.append({"begin": int(word["begin_index"]) + char_offset, "end": int(word["end_index"]) + char_offset,
                               "begin_ms": int(word["begin_time"]) + time_offset, "end_ms": int(word["end_time"]) + time_offset})
            except (KeyError, TypeError, ValueError):
                continue
    return merged


def word_timing(words: list[dict], length: int) -> list[list[float]]:
    """Keyframes [[ms, fraction_spoken], ...] for karaoke subtitles; empty when unknown."""
    if not words or length <= 0:
        return []
    frames = [[float(words[0]["begin_ms"]), round(min(1, words[0]["begin"] / length), 4)]]
    for word in words:
        frames.append([float(word["end_ms"]), round(min(1, word["end"] / length), 4)])
    return frames


def time_at(words: list[dict], position: int) -> int | None:
    """Milliseconds at which the character at ``position`` of the spoken text starts."""
    for word in words:
        if word["end"] > position:
            return int(word["begin_ms"])
    return None


def mp3_duration_ms(data: bytes) -> int:
    try:
        from mutagen.mp3 import MP3
        return max(1, round(MP3(io.BytesIO(data)).info.length * 1000))
    except Exception as exc:
        raise TTSError("音频无法解析时长", "TTS_INVALID_AUDIO") from exc


class AudioCache:
    def __init__(self, directory: Path):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def key(provider: SpeechProvider, voice: VoiceSettings, text: str) -> str:
        payload = json.dumps([provider.name, provider.model, voice.voice, round(voice.speech_rate, 2), text],
                             ensure_ascii=False, separators=(",", ":"))
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def path(self, digest: str) -> Path:
        if len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest):
            raise TTSError("音频编号无效", "AUDIO_NOT_FOUND")
        return self.directory / f"{digest}.mp3"

    def meta(self, digest: str) -> dict | None:
        try:
            return json.loads((self.directory / f"{digest}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def duration(self, digest: str) -> int | None:
        try:
            return int((self.meta(digest) or {})["duration_ms"])
        except (KeyError, TypeError, ValueError):
            return None

    def exists(self, digest: str) -> bool:
        return self.path(digest).is_file() and self.duration(digest) is not None

    async def ensure(self, provider: SpeechProvider, voice: VoiceSettings, text: str) -> tuple[str, int, bool, list[dict]]:
        """Return (hash, duration_ms, newly_synthesized, words).

        Audio cached before word timestamps existed is synthesized once more so
        karaoke subtitles follow the real voice.
        """
        digest = self.key(provider, voice, text)
        wants_words = hasattr(provider, "synthesize_with_words")
        meta = self.meta(digest) if self.exists(digest) else None
        if meta is not None and (not wants_words or "words" in meta):
            return digest, int(meta["duration_ms"]), False, meta.get("words") or []
        # A rate-limit rejection has not created a paid media task. Unknown
        # timeouts are deliberately not resubmitted: completion is uncertain.
        for attempt in range(3):
            try:
                if wants_words:
                    audio, words = await provider.synthesize_with_words(text, voice)
                else:
                    audio, words = await provider.synthesize(text, voice), []
                break
            except TTSError as exc:
                if exc.code not in {"MODEL_RATE_LIMITED", "TTS_RATE_LIMITED"} or attempt == 2:
                    raise
                await asyncio.sleep(2 ** attempt)
        duration = mp3_duration_ms(audio)
        target = self.path(digest)
        temporary = target.with_name(f"{target.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        temporary.write_bytes(audio)
        os.replace(temporary, target)
        meta_path = self.directory / f"{digest}.json"
        meta_tmp = meta_path.with_name(f"{meta_path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        meta_tmp.write_text(json.dumps({"duration_ms": duration, "chars": len(text), "words": words}), encoding="utf-8")
        os.replace(meta_tmp, meta_path)
        return digest, duration, True, words

    async def ensure_batch(self, provider: SpeechProvider, voice: VoiceSettings, texts: list[str],
                           work_dir: Path, *, concurrency: int = 5, on_done=None,
                           check_cancel=None) -> dict[str, tuple[str, int, bool, list[dict]]]:
        """Synthesize multiple unique texts with cache reuse and single-session DSH batching."""
        results: dict[str, tuple[str, int, bool, list[dict]]] = {}
        wants_words = hasattr(provider, "synthesize_with_words")
        missing: list[tuple[str, str]] = []
        for text in texts:
            if check_cancel:
                check_cancel()
            digest = self.key(provider, voice, text)
            meta = self.meta(digest) if self.exists(digest) else None
            if meta is not None and (not wants_words or "words" in meta):
                results[text] = (digest, int(meta["duration_ms"]), False, meta.get("words") or [])
                if on_done:
                    on_done(text, results[text])
            else:
                missing.append((text, digest))

        if not missing:
            return results

        if hasattr(provider, "synthesize_batch") and len(missing) >= 2:
            if check_cancel:
                check_cancel()
            batch_items = [{"id": digest, "text": text, "filename": f"{digest}.mp3"} for text, digest in missing]
            batch_res = await provider.synthesize_batch(
                batch_items, voice, work_dir, self.directory, concurrency=concurrency
            )
            failed_map = {
                str(item.get("id") or ""): (str(item.get("error") or "语音合成失败"), str(item.get("code") or "TTS_FAILED"))
                for item in (batch_res.get("failed") or []) if isinstance(item, dict)
            }
            if len(failed_map) >= len(missing) and not (batch_res.get("completed") or []):
                first_msg, first_code = next(iter(failed_map.values()), ("语音合成失败", "TTS_FAILED"))
                raise TTSError(first_msg, first_code)
            for text, digest in missing:
                if check_cancel:
                    check_cancel()
                target = self.path(digest)
                if digest in failed_map or not target.is_file():
                    # Retry isolated failed item once via standard ensure path.
                    item_res = await self.ensure(provider, voice, text)
                    results[text] = item_res
                    if on_done:
                        on_done(text, item_res)
                    continue
                audio_bytes = target.read_bytes()
                duration = mp3_duration_ms(audio_bytes)
                meta_path = self.directory / f"{digest}.json"
                meta_tmp = meta_path.with_name(f"{meta_path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
                meta_tmp.write_text(json.dumps({"duration_ms": duration, "chars": len(text), "words": []}), encoding="utf-8")
                os.replace(meta_tmp, meta_path)
                results[text] = (digest, duration, True, [])
                if on_done:
                    on_done(text, results[text])
            return results

        gate = asyncio.Semaphore(max(1, int(concurrency or 5)))

        async def run_one(text: str):
            if check_cancel:
                check_cancel()
            async with gate:
                if check_cancel:
                    check_cancel()
                res = await self.ensure(provider, voice, text)
                results[text] = res
                if on_done:
                    on_done(text, res)

        outcomes = await asyncio.gather(*(run_one(text) for text, _ in missing), return_exceptions=True)
        failure = next((r for r in outcomes if isinstance(r, BaseException)), None)
        if failure:
            raise failure
        return results
