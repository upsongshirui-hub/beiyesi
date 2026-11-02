"""平台工具调度：DSH SDK 主路径，以及显式 direct MCP 兼容路径。

每次请求隔离会话，通过 stdin 传参，并在超时或取消时清理所属进程。
DSH 模式使用自己的 DeepSeek 配置，由注册工具调用已登录的百炼 CLI。
"""
from __future__ import annotations

import json
import os
import queue
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from .core import AppError

REPO_ROOT = Path(__file__).resolve().parents[2]
PROTOCOL_VERSION = "2024-11-05"


def _env_for(server_path: Path) -> dict[str, str]:
    from .env_compat import mirror_env
    env = mirror_env(os.environ)
    # 工具服务靠这两个变量找根目录与 .env（**密钥不进任何配置文件**）
    env["JINKE_ROOT"] = str(REPO_ROOT)
    env["JINKE_ENV_FILE"] = str(REPO_ROOT / "backend" / ".env")
    return env


def call_tool(server_path: str | Path, tool: str, arguments: dict[str, Any], *,
              timeout: int = 300, stderr_tail: int = 800) -> dict[str, Any]:
    if transport() == "dsh":
        from .dsh_runtime import call_tool as call_dsh
        from .qmd import ProviderError
        try:
            return call_dsh(server_path, tool, arguments, timeout=timeout)
        except ProviderError as exc:
            raise AppError(503, exc.code, str(exc)) from exc
    return _call_direct(server_path, tool, arguments, timeout=timeout, stderr_tail=stderr_tail)


def _call_direct(server_path: str | Path, tool: str, arguments: dict[str, Any], *,
              timeout: int = 300, stderr_tail: int = 800) -> dict[str, Any]:
    """调用一个 MCP 工具，返回它结构化结果里的 JSON 对象。

    工具把结果同时放在 `structuredContent` 与 `content[0].text` 里；优先用前者，
    没有就解析后者（两条都试，避免因 MCP 版本差异而拿不到结果）。
    """
    server = Path(server_path)
    if not server.is_file():
        raise AppError(503, "MCP_SERVER_MISSING", "工具服务不存在", {"server": str(server)})
    ensure_runtime()

    started = time.time()
    child = subprocess.Popen(
        ["node", str(server)], cwd=str(REPO_ROOT), env=_env_for(server),
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", bufsize=1)

    errors: list[str] = []

    def drain_stderr() -> None:
        try:
            for line in child.stderr:            # type: ignore[union-attr]
                if line.strip():
                    errors.append(line.rstrip())
        except Exception:                        # noqa: BLE001 - 读 stderr 失败不影响主流程
            pass

    threading.Thread(target=drain_stderr, daemon=True).start()

    def send(payload: dict[str, Any]) -> None:
        assert child.stdin is not None
        child.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
        child.stdin.flush()

    # ⚠️ **不能用 select**：Windows 上 select 只支持套接字，对管道会抛
    # `WinError 10038 在一个非套接字上尝试了一个操作`（实测踩过）。改用读取线程 + 队列。
    frames: "queue.Queue[str]" = queue.Queue()

    def drain_stdout() -> None:
        try:
            for line in child.stdout:            # type: ignore[union-attr]
                frames.put(line)
        except Exception:                        # noqa: BLE001
            pass

    threading.Thread(target=drain_stdout, daemon=True).start()

    def read_frame(deadline: float, want_id: int | None) -> dict[str, Any] | None:
        """读一帧。want_id 为 None 时返回第一个响应帧；超时返回 None。"""
        while time.time() < deadline:
            try:
                line = frames.get(timeout=0.5)
            except queue.Empty:
                if child.poll() is not None and frames.empty():
                    return None
                continue
            line = (line or "").strip()
            if not line:
                continue
            try:
                frame = json.loads(line)
            except ValueError:
                continue                          # 服务可能往 stdout 打了非 JSON 的日志
            if want_id is None or frame.get("id") == want_id:
                return frame
        return None

    deadline = time.time() + timeout
    try:
        send({"jsonrpc": "2.0", "id": 1, "method": "initialize",
              "params": {"protocolVersion": PROTOCOL_VERSION, "capabilities": {},
                         "clientInfo": {"name": "jinke-platform", "version": "0.1.0"}}})
        initialized = read_frame(deadline, 1)
        if initialized is None:
            raise AppError(503, "MCP_INIT_FAILED", "工具服务没有响应初始化",
                           {"server": server.name, "stderr_tail": "\n".join(errors[-6:])[:stderr_tail],
                            "exit_code": child.poll()})
        if initialized.get("error"):
            raise AppError(503, "MCP_INIT_FAILED", "工具服务初始化报错",
                           {"server": server.name, "error": initialized["error"]})
        send({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})
        send({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
              "params": {"name": tool, "arguments": arguments}})
        frame = read_frame(deadline, 2)
        if frame is None:
            raise AppError(504, "MCP_CALL_TIMEOUT", "工具调用超时",
                           {"tool": tool, "timeout": timeout,
                            "stderr_tail": "\n".join(errors[-6:])[:stderr_tail]})
        if frame.get("error"):
            raise AppError(503, "MCP_CALL_FAILED", "工具调用报错",
                           {"tool": tool, "error": frame["error"]})
        result = frame.get("result") or {}
        if result.get("isError"):
            detail = ""
            for item in result.get("content") or []:
                if isinstance(item, dict) and item.get("type") == "text":
                    detail = str(item.get("text") or "")[:400]
                    break
            raise AppError(503, "MCP_TOOL_ERROR", "工具返回了错误", {"tool": tool, "detail": detail})
        structured = result.get("structuredContent")
        if isinstance(structured, dict):
            return structured
        for item in result.get("content") or []:
            if isinstance(item, dict) and item.get("type") == "text":
                try:
                    parsed = json.loads(str(item.get("text") or ""))
                except ValueError:
                    continue
                if isinstance(parsed, dict):
                    return parsed
        raise AppError(503, "MCP_EMPTY_RESULT", "工具没有返回可解析的结果",
                       {"tool": tool, "keys": sorted(result)})
    finally:
        try:
            if child.stdin:
                child.stdin.close()
        except OSError:
            pass
        try:
            child.terminate()
            child.wait(timeout=5)
        except Exception:                        # noqa: BLE001
            try:
                child.kill()
            except Exception:                    # noqa: BLE001
                pass


def transport() -> str:
    """当前工具调用走哪条路：`direct`（平台直连 MCP，默认）或 `dsh`（经 DSH 的桥）。"""
    default = "dsh" if os.getenv("JINKE_MODEL_TRANSPORT", "").strip().lower() == "dsh" else "direct"
    value = (os.getenv("JINKE_TOOL_TRANSPORT") or default).strip().lower()
    if value not in {"direct", "dsh"}:
        raise AppError(503, "TOOL_TRANSPORT_INVALID", "未知工具执行通道")
    return value


def runtime_status() -> dict[str, Any]:
    """工具运行时就绪情况。**不猜**：看工作区里到底有没有那份依赖。"""
    sdk = REPO_ROOT / "node_modules" / "@modelcontextprotocol" / "sdk"
    copy = REPO_ROOT / "artifacts" / "tools-runtime" / "node_modules" / "@modelcontextprotocol" / "sdk"
    link = REPO_ROOT / "node_modules"
    return {"transport": transport(), "sdk_resolvable": sdk.is_dir(),
            "workspace_copy": copy.is_dir(), "node_modules_link": link.exists(),
            "provision_command": "python tools/provision_tools_runtime.py",
            "note": "工具与 DSH 均使用工作区运行时依赖；ESM 从 node_modules 解析模块"}


def ensure_runtime() -> dict[str, Any]:
    """开工前确认依赖可解析；不可解析就**给出一条能照做的命令**，而不是抛一个看不懂的错。"""
    status = runtime_status()
    if not status["sdk_resolvable"]:
        raise AppError(503, "MCP_RUNTIME_NOT_READY", "工具运行时未准备",
                       {**status, "hint": "请在命令行运行：python tools/provision_tools_runtime.py"})
    return status
