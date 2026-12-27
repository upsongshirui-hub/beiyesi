"""模型提供方的**唯一构造入口**（收敛 8 处直接 new）。

## 为什么要有这个文件

全仓原有 **8 处**直接构造模型提供方：

| 文件 | 处数 | 用途 |
|---|---|---|
| `lesson_pipeline.py` | 2 | 任务书/审核（文本设计）与资源草稿（实现） |
| `narration.py` | 1 | 讲解词 |
| `qmd.py` | 4 | 结构化转换主/分块、资源生成主/分块 |
| `video_api.py` | 1 | 视频方向的内容规划 |

用户定调：**"模型就是 dsh，dsh 加百炼"**（并明确"从 dsh 使用百炼 cli"）。
要把模型调用改成经 DSH → 百炼 CLI，**必须先只有一处可改** ——
否则 8 处改 7 处，漏掉的那一处会**静默继续直连**，这种漏最难发现（本项目已经吃过一次：
`call_tool` 不看 `transport()` 开关，导致我一度误判"DSH 通道可用"）。

## 三种实现由 `JINKE_MODEL_TRANSPORT` 决定

| 值 | 含义 | 状态 |
|---|---|---|
| `api`（默认） | 直连百炼的 OpenAI 兼容端点（**与重构前行为完全一致**） | ✅ 可用 |
| `bl` | 经百炼 CLI（`bl text chat`） | 显式兼容路径 |
| `dsh` | 经 DSH SDK，由 DSH 使用已有 DeepSeek 配置 | 已实现，需运行时/凭据检查 |

通道不会静默回退；就绪状态只说明本地配置，不冒充真实模型调用成功。
详见 `docs/DSH接入说明.md`。
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
from typing import Any

from .core import AppError

try:  # `ProviderError` 与提供方同模块（qmd.py）；惰性导入避免循环
    from .qmd import ProviderError
except Exception:  # noqa: BLE001 - 单测单独导入本模块时也不必炸
    class ProviderError(Exception):
        def __init__(self, message: str, code: str = "MODEL_PROVIDER_ERROR",
                     retryable: bool = False, **extra: Any) -> None:
            super().__init__(message)
            self.code = code
            self.retryable = retryable
            self.extra = extra

TRANSPORTS = ("api", "bl", "dsh")


def _providers():
    """惰性导入：`OpenAIProvider`/`DeepSeekProvider` 定义在 `qmd.py` 里，
    而 `qmd.py` 又要 import 本模块 —— 顶层导入会形成循环。函数内导入即解决。"""
    from .qmd import DeepSeekProvider, OpenAIProvider
    return OpenAIProvider, DeepSeekProvider


def model_transport() -> str:
    """当前模型调用走哪条路。默认 `api`（与历史行为一致）。"""
    value = (os.getenv("JINKE_MODEL_TRANSPORT") or "api").strip().lower()
    if value not in TRANSPORTS:
        raise AppError(503, "MODEL_TRANSPORT_INVALID", "未知模型执行通道", {"available": list(TRANSPORTS)})
    return value


def _unsupported(transport: str, role: str) -> AppError:
    return AppError(
        503, "MODEL_TRANSPORT_NOT_WIRED",
        f"模型通道 {transport}（{role}）尚未接通，平台不会静默回退到直连。",
        {"transport": transport, "available": ["api"],
         "how": "见 docs/DSH接入说明.md：先满足前置条件（百炼 Workspace 专属 Endpoint / 可用的 dsh），"
                "再在此文件实现对应提供方。"})


def text_provider(settings: Any, *, api_key: str | None = None):
    """文本设计侧提供方（原 `OpenAIProvider` / 旧称 GPT 侧）。

    凭据由**调用方**决定：有的调用点走凭据链（`credential_keys["qmd.design"]`），
    有的直接用 `settings.openai_api_key`。保持原样传入，重构不改凭据解析行为。
    """
    transport = model_transport()
    if transport == "dsh":
        from .dsh_runtime import DshProvider
        return DshProvider()
    if transport == "bl":
        # **不传 model**：实测传 --model 会走 Workspace 专属 Endpoint 并 403；
        # CLI 已登录时用它的默认模型是通的。
        return bl_provider()
    if transport != "api":
        raise _unsupported(transport, "文本设计")
    OpenAIProvider, _ = _providers()
    return OpenAIProvider(api_key=api_key if api_key is not None else settings.openai_api_key,
                          model=getattr(settings, "gpt_model", ""),
                          base_url=settings.openai_base_url)


def draft_provider(settings: Any, *, api_key: str | None = None):
    """资源实现侧提供方（原 `DeepSeekProvider`）。

    允许 `model`/`base_url`/`api_key` 由调用方覆盖（分块调用会复用主提供方的这三个值）。
    """
    transport = model_transport()
    if transport == "dsh":
        from .dsh_runtime import DshProvider
        return DshProvider()
    if transport == "bl":
        return bl_provider()
    if transport != "api":
        raise _unsupported(transport, "资源实现")
    _, DeepSeekProvider = _providers()
    return DeepSeekProvider(api_key=api_key if api_key is not None else settings.deepseek_api_key,
                            model=getattr(settings, "deepseek_model", ""),
                            base_url=settings.deepseek_base_url)


def clone(source: Any) -> Any:
    """按已有提供方的三个值复刻一份（分块并发用；避免每处各写一遍构造参数）。"""
    from .dsh_runtime import DshProvider
    if isinstance(source, DshProvider):
        return DshProvider(status=dict(source.status))
    if isinstance(source, BlProvider):
        return BlProvider(model=source.model, executable=source.executable)
    transport = model_transport()
    if transport != "api":
        raise _unsupported(transport, "分块复刻")
    return type(source)(api_key=source.api_key, model=source.model, base_url=source.base_url)


def transport_status() -> dict[str, Any]:
    """给状态接口/运维看的：当前通道与未接通的原因（不泄露凭据）。"""
    transport = model_transport()
    status: dict[str, Any] = {"model_transport": transport, "implemented": list(TRANSPORTS),
                             "network_verified": False}
    if transport == "dsh":
        from .dsh_runtime import inspect_runtime
        status.update(inspect_runtime())
        status["ready"] = bool(status.get("installed") and status.get("configured") and status.get("configuration_readable"))
        status["note"] = "制作任务由教学智能体执行，使用教学智能体已配置的 DeepSeek；真实能力需要运行验证"
    elif transport == "bl":
        status.update(ready=bool(shutil.which("bl")), note="平台直接调用百炼 CLI，不经过教学智能体")
    else:
        status.update(ready=True, note="平台直接调用所配置的模型 API，不经过教学智能体")
    return status


# ---------------------------------------------------------------------------
# `bl` 通道：用百炼 CLI 跑模型（用户定调"从 dsh 使用百炼 cli"）
# ---------------------------------------------------------------------------

BL_TIMEOUT_SECONDS = float(os.getenv("JINKE_BL_TIMEOUT_SECONDS", "600"))


def _outer_call_budget_seconds() -> float:
    """上层 _provider_call 的单次预算；内层传输必须早于它结束（问题清单 P0-06）。

    历史缺陷：外层 300s×3 次重试 < DSH 内层 600s，内层看门狗永不触发，
    外层 kill 后重试 = 重复付费。
    """
    return max(1.0, float(os.getenv("MODEL_REQUEST_TIMEOUT_SECONDS",
                                     os.getenv("MODEL_READ_TIMEOUT_SECONDS", "900"))))


def effective_bl_timeout() -> float:
    return max(1.0, min(BL_TIMEOUT_SECONDS, _outer_call_budget_seconds() - 30.0))


def _extract_text(envelope: Any) -> str:
    """从 `bl text chat --output json` 的信封里取出模型正文。

    实测两种形状都要认（`--api responses` 与 `--api chat`）：
      · responses: {"output": [{"content": [{"text": "..."}]}]}
      · chat:      {"choices": [{"message": {"content": "..."}}]}
    认不出来就返回空 —— **不猜**，否则会把整段信封当正文喂回管线。
    """
    if not isinstance(envelope, dict):
        return ""
    output = envelope.get("output")
    if isinstance(output, list):
        for item in output:
            if isinstance(item, dict) and isinstance(item.get("content"), list):
                for part in item["content"]:
                    if isinstance(part, dict) and isinstance(part.get("text"), str) and part["text"].strip():
                        return part["text"]
    choices = envelope.get("choices")
    if isinstance(choices, list) and choices and isinstance(choices[0], dict):
        message = choices[0].get("message") or {}
        if isinstance(message.get("content"), str):
            return message["content"]
        if isinstance(choices[0].get("text"), str):
            return choices[0]["text"]
    return ""


def _loads_json_loose(text: str) -> dict[str, Any]:
    """把模型正文解析成 JSON 对象：允许 ```json 围栏、允许前后夹说明文字。"""
    value = (text or "").strip()
    if value.startswith("```"):
        value = re.sub(r"^```[a-zA-Z]*\s*", "", value)
        value = re.sub(r"\s*```$", "", value)
    try:
        parsed = json.loads(value)
        if isinstance(parsed, dict):
            return parsed
    except ValueError:
        pass
    start, end = value.find("{"), value.rfind("}")
    if start >= 0 and end > start:
        try:
            parsed = json.loads(value[start:end + 1])
            if isinstance(parsed, dict):
                return parsed
        except ValueError:
            pass
    return {}


def _bl_child_env() -> dict[str, str]:
    """Build subprocess env for `bl` CLI without letting TTS's DASHSCOPE_API_KEY clash with bl config."""
    from pathlib import Path
    env = dict(os.environ)
    candidates = [
        env.get("BAILIAN_CONFIG_DIR"),
        env.get("JINKE_BL_CONFIG_HOME"),
        str(Path.home() / ".bailian"),
    ]
    for raw in candidates:
        if not raw:
            continue
        cfg = Path(raw) / "config.json"
        if not cfg.is_file():
            continue
        try:
            data = json.loads(cfg.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and data.get("api_key"):
            env.pop("DASHSCOPE_API_KEY", None)
            env.pop("DASHSCOPE_BASE_URL", None)
            break
    return env


class BlProvider:
    """走百炼 CLI（`bl text chat`）的模型提供方 —— 与 `OpenAIProvider` 同接口。

    为什么用 CLI 而不是 httpx：用户定调"从 dsh 使用百炼 cli"。

    **必须用 CLI 自己的登录态**：实测传 `--api-key <裸key>` + `--model deepseek-v4-pro`
    会走 Workspace 专属 Endpoint 并 403（`access_denied`）；而 `bl text chat --messages-file - ...`
    （CLI 已登录、用默认模型，且不让环境变量里的配音 `DASHSCOPE_API_KEY` 覆盖 CLI 配置文件）是通的。
    通过 stdin 传入 messages 也可避开 Windows `cmd.exe` 命令行长度与引号转义限制。
    """

    def __init__(self, model: str = "", executable: str = "bl"):
        self.api_key = "bl-cli"          # 占位：调用点的 `if not provider.api_key` 检查要能过
        self.model = model or ""
        self.base_url = "bl://cli"
        self.executable = executable
        self.last_usage: dict[str, Any] = {}

    async def generate_json(self, *, system: str, user: str, schema: dict[str, Any], task: str) -> dict[str, Any]:
        self.last_usage = {}
        instruction = ("只输出一个 JSON 对象，不要解释、不要 Markdown 围栏。"
                       "它必须符合这个 JSON Schema：\n" + json.dumps(schema, ensure_ascii=False))
        messages = [
            {"role": "system", "content": f"{system}\n\n{instruction}"},
            {"role": "user", "content": user},
        ]
        payload_bytes = json.dumps(messages, ensure_ascii=False).encode("utf-8")
        arguments = [self.executable, "text", "chat", "--messages-file", "-",
                     "--enable-search", "false", "--no-stream", "--output", "json"]
        if self.model:
            arguments += ["--model", self.model]
        # Windows 上 `bl` 是 bl.cmd / bl.ps1（不是 exe），不带 shell 的 spawn 找不到；
        # shutil.which 会按 PATHEXT 解析出可执行的那个。
        executable = shutil.which(self.executable) or self.executable
        arguments[0] = executable
        try:
            process = await asyncio.create_subprocess_exec(
                *arguments,
                env=_bl_child_env(),
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(process.communicate(payload_bytes), timeout=effective_bl_timeout())
        except asyncio.TimeoutError as exc:
            raise ProviderError(f"百炼 CLI 超时（{effective_bl_timeout():.0f}s）", "MODEL_TIMEOUT", True) from exc
        except FileNotFoundError as exc:
            raise ProviderError(f"找不到百炼 CLI：{self.executable}", "MODEL_NOT_CONFIGURED") from exc
        text = (stdout or b"").decode("utf-8", "replace")
        if process.returncode != 0:
            detail = (stderr or b"").decode("utf-8", "replace")[:300] or text[:300]
            raise ProviderError(f"百炼 CLI 退出码 {process.returncode}：{detail}", "MODEL_PROVIDER_ERROR",
                                process.returncode in {429, 503})
        try:
            envelope = json.loads(text)
        except ValueError as exc:
            raise ProviderError("百炼 CLI 的输出不是 JSON", "MODEL_RESPONSE_FAILED", True,
                                reason="invalid_cli_json") from exc
        if isinstance(envelope, dict) and envelope.get("error"):
            raise ProviderError(f"百炼 CLI 报错：{str(envelope['error'])[:300]}", "MODEL_PROVIDER_ERROR")
        body = _extract_text(envelope)
        usage = envelope.get("usage") if isinstance(envelope, dict) else None
        if isinstance(usage, dict):
            self.last_usage = usage
        if not body.strip():
            raise ProviderError("百炼 CLI 没有返回正文", "MODEL_RESPONSE_FAILED", True, reason="empty_body")
        parsed = _loads_json_loose(body)
        if not parsed:
            raise ProviderError("模型没有按 JSON 返回结果", "MODEL_RESPONSE_FAILED", True, reason="not_json")
        return parsed


def bl_provider(model: str = "") -> BlProvider:
    return BlProvider(model=model)
