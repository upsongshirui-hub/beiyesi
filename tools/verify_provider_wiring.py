"""供应商接线冒烟测试：换密钥 / 换模型之后跑一次（T7.2 + T7.4-S8）。

它走的**就是应用自己的路径**：
  Settings → 凭据解析链（①能力级 → ②机构级 → ③平台级）→ OpenAIProvider / DeepSeekProvider
  → 各自的传输（`/responses` 与 `/chat/completions`）→ 严格 JSON

所以它能一次回答三个问题：密钥是否真的供上了、模型是否可用、两条通路是否都能出 JSON。
每次只发一个极小请求。

用法：
    .venv\\Scripts\\python.exe tools\\verify_provider_wiring.py
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"}, "note": {"type": "string"}},
          "required": ["ok", "note"], "additionalProperties": False}


def load_env(path: Path) -> int:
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
    from app.credentials import credential_record, resolve_credential
    from app.qmd import DeepSeekProvider, OpenAIProvider

    added = load_env(ROOT / "backend" / ".env")
    settings = Settings()
    report = {"env_from_dotenv": added,
              "openai_base_url": settings.openai_base_url, "gpt_model": settings.gpt_model,
              "deepseek_base_url": settings.deepseek_base_url, "deepseek_model": settings.deepseek_model,
              "credentials_path": settings.credentials_path}
    print(json.dumps(report, ensure_ascii=False, indent=2))

    cases = [("qmd.design", "openai_api_key", "OpenAIProvider"),
             ("lesson.draft", "deepseek_api_key", "DeepSeekProvider")]
    results = []
    for capability_id, setting_name, adapter in cases:
        # 与 run_lesson_pipeline 完全同构：链优先，平台设置作为最后的候选
        resolution = resolve_credential(
            capability_id, settings=settings, actor_role="teacher", required=False,
            candidates=[("platform", "settings", getattr(settings, setting_name, "") or "")])
        record = credential_record(resolution)
        key = (resolution or {}).get("api_key") or getattr(settings, setting_name, "") or ""
        entry = {"capability_id": capability_id, "adapter": adapter, "credential": record,
                 "has_key": bool(key.strip())}
        if not key.strip():
            entry["error"] = "凭据链与平台设置都没有供上密钥"
            results.append(entry)
            continue
        if adapter == "OpenAIProvider":
            provider = OpenAIProvider(api_key=key, model=settings.gpt_model, base_url=settings.openai_base_url)
        else:
            provider = DeepSeekProvider(api_key=key, model=settings.deepseek_model, base_url=settings.deepseek_base_url)
        entry["model"] = provider.model
        try:
            result = asyncio.run(provider.generate_json(
                system="你是契约校验器，只返回 JSON。", user='{"task":"smoke"}', schema=SCHEMA, task="interaction_smoke"))
            entry["result"] = result
            # 判定只看**能否解析出 JSON 对象**——这才是接线是否通的证据。
            # 顺带如实记录模型有没有照 schema 写字：实测表明"严格 schema 只能当尽力而为"
            # （qwen3.8-max 甚至会把 JSON 包进代码围栏），所以它是信息项，不是通过条件。
            entry["ok"] = isinstance(result, dict)
            entry["honored_schema_keys"] = sorted(set(result) & set(SCHEMA["properties"]))
            entry["usage"] = provider.last_usage
        except Exception as exc:  # noqa: BLE001 —— 把真实失败原因原样报出来
            entry["ok"] = False
            entry["error"] = f"{type(exc).__name__}: {str(exc)[:300]}"
        results.append(entry)

    print("=== 结果 ===")
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0 if all(item.get("ok") for item in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
