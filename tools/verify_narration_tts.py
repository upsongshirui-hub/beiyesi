"""用真实百炼密钥跑一次配音，核实"后端 TTS 未完成"这条说法（T9.2）。

原先的验收总结把"后端 TTS 任务、句级时间轴、AI 配音音频资产"列为**未完成**，
而代码里 CosyVoice 合成、词级时间戳、音频哈希缓存、随课件发布都已实现。
两者谁对不能靠读代码断言——**必须真跑一次**，所以有了这个脚本。

用法（仓库根目录）：
    .venv\\Scripts\\python.exe tools\\verify_narration_tts.py

只合成一句很短的文本，费用可忽略；第二次调用命中哈希缓存，不重复计费。
退出码：0 = 合成与缓存复用都通过；2 = 未配置密钥；1 = 合成失败或结果可疑。
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

TEXT = "移动平均使用最近三期历史值。"


def load_env(path: Path) -> int:
    """把 .env 补进当前进程（已存在的环境变量优先，与启动脚本一致）。"""
    if not path.is_file():
        return 0
    added = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value
            added += 1
    return added


def main() -> int:
    from app.config import Settings
    from app.narration_tts import AudioCache, CosyVoiceProvider, VoiceSettings, mp3_duration_ms

    env_added = load_env(ROOT / "backend" / ".env")
    settings = Settings()
    report: dict = {"env_from_dotenv": env_added, "tts_model": settings.tts_model,
                    "tts_voice": settings.tts_voice, "ws_url_configured": bool(settings.dashscope_ws_url),
                    "has_dashscope_key": bool(settings.dashscope_api_key)}
    if not settings.dashscope_api_key:
        report["error"] = "未配置 DASHSCOPE_API_KEY，无法做真实合成验证"
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 2

    provider = CosyVoiceProvider(api_key=settings.dashscope_api_key, model=settings.tts_model,
                                 ws_url=settings.dashscope_ws_url, default_voice=settings.tts_voice)
    voice = VoiceSettings(provider.default_voice, speech_rate=1.0)
    with tempfile.TemporaryDirectory() as tmp:
        cache = AudioCache(Path(tmp))
        try:
            start = time.perf_counter()
            digest, duration, fresh, words = asyncio.run(cache.ensure(provider, voice, TEXT))
            first_ms = round((time.perf_counter() - start) * 1000)
        except Exception as exc:  # noqa: BLE001 —— 验证脚本要把真实失败原因原样报出来
            report["error"] = f"{type(exc).__name__}: {str(exc)[:300]}"
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 1
        audio = cache.path(digest).read_bytes()
        report.update({
            "text": TEXT,
            "chars": len(TEXT),
            "synth_latency_ms": first_ms,
            "audio_bytes": len(audio),
            "mp3_frame_header": audio[:3].hex(),
            "duration_ms": duration,
            "duration_via_parser_ms": mp3_duration_ms(audio),
            "word_timings": len(words),
            "first_word_timings": words[:3],
            "digest_prefix": digest[:16],
            "fresh_on_first_call": fresh,
        })
        start = time.perf_counter()
        again = asyncio.run(cache.ensure(provider, voice, TEXT))
        report.update({
            "second_call_latency_ms": round((time.perf_counter() - start) * 1000),
            "second_call_same_digest": again[0] == digest,
            "second_call_fresh": again[2],
            "cache_meta_chars": (cache.meta(digest) or {}).get("chars"),
        })

    passed = (report.get("fresh_on_first_call") is True
              and report.get("second_call_fresh") is False
              and report.get("second_call_same_digest") is True
              and report.get("audio_bytes", 0) > 1000
              and report.get("duration_ms", 0) > 0)
    report["verdict"] = "pass" if passed else "inspect"
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
