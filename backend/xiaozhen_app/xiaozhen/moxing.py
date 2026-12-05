"""大模型接入：OpenAI 兼容接口（DeepSeek / 通义 / Kimi / OpenAI / 本地 vLLM 等）。

配置（环境变量或项目根目录 .env）：
  XZ_LLM_BASE_URL   例如 https://api.deepseek.com/v1
  XZ_LLM_API_KEY
  XZ_LLM_MODEL      例如 deepseek-chat
未配置或调用失败时返回 None，由调用方使用离线规则兜底，小镇照常运转。
"""
from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path

import httpx


def _load_env():
    for p in (Path(__file__).resolve().parents[2] / ".env",):
        if p.exists():
            for line in p.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    if k.strip().startswith("XZ_"):
                        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_env()


class LLM:
    def __init__(self):
        xz_key = os.environ.get("XZ_LLM_API_KEY", "").strip()
        if xz_key:
            self.base = os.environ.get("XZ_LLM_BASE_URL", "").rstrip("/")
            self.key = xz_key
            self.model = os.environ.get("XZ_LLM_MODEL", "")
        else:
            self.base = os.environ.get("LLM_BASE_URL", "").rstrip("/")
            self.key = os.environ.get("LLM_API_KEY", "").strip()
            self.model = os.environ.get("LLM_MODEL", "")
        self.enabled = bool(self.base and self.key and self.model)
        self.sem = asyncio.Semaphore(int(os.environ.get("XZ_LLM_CONCURRENCY", "3")))
        self.fail_until = 0.0
        self.calls = 0
        self.errors = 0

    def status(self):
        return dict(enabled=self.enabled, model=self.model if self.enabled else "离线规则", calls=self.calls,
                    errors=self.errors, cooling=self.fail_until > time.time())

    async def chat(self, system: str, user: str, max_tokens=220, temperature=.85, json_mode=False) -> str | None:
        if not self.enabled or time.time() < self.fail_until:
            return None
        body = dict(model=self.model, messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                    max_tokens=max_tokens, temperature=temperature)
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        async with self.sem:
            try:
                async with httpx.AsyncClient(timeout=25) as cli:
                    r = await cli.post(f"{self.base}/chat/completions", json=body,
                                       headers={"Authorization": f"Bearer {self.key}"})
                    r.raise_for_status()
                    self.calls += 1
                    return r.json()["choices"][0]["message"]["content"].strip()
            except Exception:
                self.errors += 1
                self.fail_until = time.time() + 30          # 失败后冷却 30 秒，期间走离线兜底
                return None

    async def chat_json(self, system: str, user: str, max_tokens=500) -> dict | list | None:
        txt = await self.chat(system, user, max_tokens=max_tokens, temperature=.8, json_mode=True)
        if not txt:
            return None
        txt = txt.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        try:
            return json.loads(txt)
        except Exception:
            a, b = txt.find("{"), txt.rfind("}")
            if a >= 0 and b > a:
                try:
                    return json.loads(txt[a:b + 1])
                except Exception:
                    return None
            return None
