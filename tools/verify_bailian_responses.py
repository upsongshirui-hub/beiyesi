"""S8：百炼 Responses 接口 + 严格 JSON Schema 实测（§8.1 T7.4-S8）。

要回答的是那个决定"**只改三样**（base_url / api_key / model）能不能成立"的问题。
判定基准不是泛泛的"能不能调通"，而是**现有 `app.qmd.OpenAIProvider` 确切依赖的那几件事**：

  1. `POST {base_url}/responses`，载荷含
     `text.format = {type: json_schema, name, strict: true, schema}`、`stream: true`、
     `reasoning: {effort}`
  2. 流式时必须出现 `type == "response.completed"` 事件，且其 `response` 里有 `status`/`usage`/输出；
     失败事件名是 `error` / `response.error` / `response.failed` / `response.incomplete`
  3. 非流式或收尾体里，文本取 `output_text`，否则遍历 `output[].content[]` 取
     `type ∈ {output_text, text}` 的 `text`
  4. 文本必须是**符合该 schema 的 JSON 对象**

脚本把真实响应原样报告——**失败时把服务端错误体整段打出来**，因为那才是最有用的结论。

用法：
    .venv\\Scripts\\python.exe tools\\verify_bailian_responses.py [model ...]
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"

SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["pass", "revise"]},
        "reasons": {"type": "array", "items": {"type": "string"}},
        "score": {"type": "integer"},
    },
    "required": ["verdict", "reasons", "score"],
    "additionalProperties": False,
}

SYSTEM = "你是契约校验器。只返回 JSON，不要解释。"
USER = json.dumps({"task": "judge", "expect": "verdict=pass 且 reasons 至少 1 条、score 为整数"}, ensure_ascii=False)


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


def check_schema(value) -> tuple[bool, str]:
    if not isinstance(value, dict):
        return False, f"不是对象：{type(value).__name__}"
    for field in SCHEMA["required"]:
        if field not in value:
            return False, f"缺字段 {field}"
    if value.get("verdict") not in {"pass", "revise"}:
        return False, f"verdict 越界：{value.get('verdict')!r}"
    if not isinstance(value.get("score"), int):
        return False, f"score 不是整数：{value.get('score')!r}"
    if not isinstance(value.get("reasons"), list) or not value["reasons"]:
        return False, "reasons 不是非空数组"
    extra = set(value) - set(SCHEMA["properties"])
    if extra:
        return False, f"出现 schema 外的字段：{sorted(extra)}"
    return True, "ok"


def extract_text(body: dict) -> tuple[str | None, str]:
    """照抄 OpenAIProvider 的取文本顺序，看百炼给的是哪一路。"""
    text = body.get("output_text")
    if text:
        return text, "output_text"
    for item in body.get("output", []) or []:
        for content in (item or {}).get("content", []) or []:
            if content.get("type") in {"output_text", "text"}:
                return content.get("text"), f"output[].content[].{content.get('type')}"
    return None, "未找到文本字段"


def probe(model: str, api_key: str, *, stream: bool) -> dict:
    import httpx

    payload = {"model": model,
               "input": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": USER}],
               "text": {"format": {"type": "json_schema", "name": "s8_probe", "strict": True, "schema": SCHEMA}},
               "reasoning": {"effort": "low"}}
    report: dict = {"model": model, "stream": stream}
    events: list[str] = []
    body: dict | None = None
    with httpx.Client(timeout=httpx.Timeout(120.0, connect=20.0)) as client:
        if stream:
            payload["stream"] = True
            with client.stream("POST", BASE_URL + "/responses",
                               headers={"Authorization": f"Bearer {api_key}"}, json=payload) as response:
                report["status"] = response.status_code
                report["content_type"] = response.headers.get("content-type", "")
                if response.status_code >= 400:
                    report["error_body"] = response.read().decode("utf-8", "replace")[:1200]
                    return report
                if "text/event-stream" not in report["content_type"]:
                    body = response.json()
                    report["mode"] = "非流式响应"
                else:
                    for line in response.iter_lines():
                        if not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if not data or data == "[DONE]":
                            continue
                        try:
                            event = json.loads(data)
                        except ValueError:
                            continue
                        kind = event.get("type") if isinstance(event, dict) else None
                        if kind and kind not in events:
                            events.append(kind)
                        if kind == "response.completed":
                            body = event.get("response", {})
                            break
                        if kind in {"error", "response.error", "response.failed", "response.incomplete"}:
                            report["failure_event"] = kind
                            report["failure_payload"] = json.dumps(event, ensure_ascii=False)[:1200]
                            return report
                    report["mode"] = "流式 (SSE)"
        else:
            response = client.post(BASE_URL + "/responses",
                                   headers={"Authorization": f"Bearer {api_key}"}, json=payload)
            report["status"] = response.status_code
            report["content_type"] = response.headers.get("content-type", "")
            if response.status_code >= 400:
                report["error_body"] = response.text[:1200]
                return report
            body = response.json()
            report["mode"] = "非流式响应"
    report["stream_events"] = events
    report["has_response_completed"] = "response.completed" in events
    if not isinstance(body, dict):
        report["error"] = "没有拿到响应体"
        return report
    report["reported_status"] = body.get("status")
    report["usage"] = body.get("usage")
    text, source = extract_text(body)
    report["text_source"] = source
    report["text"] = (text or "")[:400]
    try:
        parsed = json.loads(text or "")
    except (TypeError, ValueError) as exc:
        report["json_error"] = str(exc)[:200]
        return report
    conforms, why = check_schema(parsed)
    report["schema_conforms"] = conforms
    report["schema_note"] = why
    return report


def probe_chat(model: str, api_key: str) -> dict:
    """照抄 `app.qmd.DeepSeekProvider` 的载荷（起草阶段走这条）。

    **刻意带上 `max_tokens`**：应用在 `interaction_*` 任务上会设它，而 §4.6.1 明确警告
    "开启结构化输出时不要设 max_tokens（会截断成非法 JSON）"——这条必须实测，不能想当然。
    """
    import httpx

    payload = {"model": model, "temperature": 0.1,
               "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": USER}],
               "response_format": {"type": "json_object"}, "max_tokens": 1024}
    report: dict = {"model": model, "transport": "chat/completions"}
    with httpx.Client(timeout=httpx.Timeout(120.0, connect=20.0)) as client:
        response = client.post(BASE_URL + "/chat/completions",
                               headers={"Authorization": f"Bearer {api_key}"}, json=payload)
    report["status"] = response.status_code
    if response.status_code >= 400:
        report["error_body"] = response.text[:1200]
        return report
    body = response.json()
    report["usage"] = body.get("usage")
    try:
        choice = body["choices"][0]
        report["finish_reason"] = choice.get("finish_reason")
        text = choice["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        report["shape_error"] = f"{type(exc).__name__}: {exc}"
        return report
    report["text_source"] = "choices[0].message.content"
    report["text"] = (text or "")[:400]
    try:
        parsed = json.loads(text or "")
    except (TypeError, ValueError) as exc:
        report["json_error"] = str(exc)[:200]
        return report
    conforms, why = check_schema(parsed)
    report["schema_conforms"] = conforms
    report["schema_note"] = why
    # 应用的硬要求：interaction_* 任务的 finish_reason 必须属于 {None, "stop"}
    report["finish_reason_ok"] = report["finish_reason"] in {None, "stop"}
    return report


def main() -> int:
    models = sys.argv[1:] or ["qwen-plus", "qwen3-max"]
    added = load_env(ROOT / "backend" / ".env")
    api_key = (os.getenv("DASHSCOPE_API_KEY") or "").strip()
    print(json.dumps({"env_from_dotenv": added, "base_url": BASE_URL, "has_key": bool(api_key)}, ensure_ascii=False))
    if not api_key:
        print("未配置 DASHSCOPE_API_KEY")
        return 2

    verdicts = []
    for model in models:
        probes = []
        for label, call in (("responses(流式)", lambda m=model: probe(m, api_key, stream=True)),
                            ("chat/completions", lambda m=model: probe_chat(m, api_key))):
            try:
                report = call()
            except Exception as exc:  # noqa: BLE001 —— 把真实异常原样报出来
                report = {"model": model, "exception": f"{type(exc).__name__}: {str(exc)[:300]}"}
            report["probe"] = label
            print(json.dumps(report, ensure_ascii=False, indent=2))
            ok = report.get("status") == 200
            if label.startswith("responses"):
                ok = ok and bool(report.get("has_response_completed"))
            else:
                ok = ok and report.get("finish_reason_ok") is True
            ok = ok and report.get("schema_conforms") is True
            probes.append({"probe": label, "ok": ok, "status": report.get("status"),
                           "schema_conforms": report.get("schema_conforms"),
                           "note": report.get("error_body") or report.get("shape_error") or report.get("json_error")})
        verdicts.append({"model": model, "probes": probes,
                         "usable": all(item["ok"] for item in probes)})
    print("=== 汇总 ===")
    print(json.dumps(verdicts, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
