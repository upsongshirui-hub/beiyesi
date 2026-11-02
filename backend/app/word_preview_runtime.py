"""Serve runnable generated HTML without removing its opaque-origin sandbox."""
from __future__ import annotations

import json
import hashlib
from pathlib import Path
import re
from urllib.parse import urlsplit

from fastapi.responses import HTMLResponse, Response


_RUNTIME = Path(__file__).resolve().parents[2] / "web" / "word-preview-runtime.js"
_HEAD = re.compile(r"<head\b[^>]*>", re.IGNORECASE)
_DOCTYPE = re.compile(r"\A(?:\ufeff)?\s*<!doctype\b[^>]*>", re.IGNORECASE)
# This completed lesson's generated runner leaves a resolved readiness promise
# behind after terminate(). Restrict the response repair to that exact version;
# generated artifacts, independent audit hashes, and other scripts stay intact.
_LEGACY_RUNNER_SHA256 = "68ccfef43cd7c5bebfea8ac408f41f178752695e447e87b6869e06211f56274c"


def inject_preview_runtime(html: str, asset_prefix: str) -> str:
    """Adapt only Workers inside this preview's server-validated asset prefix.

    This changes the HTTP response, never the generated artifact or its checksum.
    ``asset_prefix`` must be the absolute HTTP(S) URL of a scoped public directory.
    The existing response CSP and iframe sandbox must remain in force.
    """
    parsed = urlsplit(asset_prefix)
    if (parsed.scheme not in {"http", "https"} or not parsed.netloc
            or parsed.username or parsed.password or parsed.query or parsed.fragment
            or not parsed.path.endswith("/") or parsed.path == "/"):
        raise ValueError("A scoped absolute preview asset prefix is required")
    runtime = _RUNTIME.read_text(encoding="utf-8")
    config = json.dumps(asset_prefix, ensure_ascii=True).replace("<", "\\u003c")
    runtime = runtime.replace("__JINKE_PREVIEW_ASSET_PREFIX__", config)
    script = '<script data-jinke-preview-runtime="1">' + runtime + "</script>"
    head = _HEAD.search(html)
    if head:
        return html[:head.end()] + script + html[head.end():]
    doctype = _DOCTYPE.match(html)
    offset = doctype.end() if doctype else 0
    return html[:offset] + script + html[offset:]


def render_preview_html(path: Path, *, asset_prefix: str, headers: dict[str, str]) -> HTMLResponse:
    """Return an inline runnable preview with the caller's unchanged safety headers."""
    html = path.read_text(encoding="utf-8-sig")
    return HTMLResponse(inject_preview_runtime(html, asset_prefix), headers=headers)


def adapt_preview_script(raw: bytes) -> bytes:
    """Repair the verified legacy runner's stop lifecycle in the response only."""
    if hashlib.sha256(raw).hexdigest() != _LEGACY_RUNNER_SHA256:
        return raw
    source = raw.decode("utf-8")
    newline = "\r\n" if "\r\n" in source else "\n"
    normalized = source.replace("\r\n", "\n")
    pending = """  function teardownWorker() {
    var pendingReady = ready;
    ready = null;
    if (pendingReady) {
      window.clearTimeout(pendingReady.timer);
      if (!pendingReady.settled) {
        pendingReady.settled = true;
        var cancelled = new Error('预览中的 Python 运行已停止。');
        cancelled.jinkePreviewCancelled = true;
        pendingReady.reject(cancelled);
      }
    }
"""
    normalized = normalized.replace("  function teardownWorker() {\n", pending, 1)
    normalized = normalized.replace("    } catch (err) {\n      var why =", "    } catch (err) {\n      if (err && err.jinkePreviewCancelled) return;\n      var why =", 1)
    old = """    if (job) {
      setStatus(job.labId, '已停止：Worker 已终止，计算不再继续；再次运行会新建解释器。', 'warn');
      setBusyUi(job.labId, false);
      job.resolve();
    }
    state[labId].status = 'idle';"""
    new = """    if (job) job.resolve();
    setStatus(labId, '已停止：Worker 已终止，计算不再继续；再次运行会新建解释器。', 'warn');
    setBusyUi(labId, false);
    state[labId].status = 'idle';"""
    normalized = normalized.replace(old, new, 1)
    return normalized.replace("\n", newline).encode("utf-8")


def render_preview_script(path: Path, *, headers: dict[str, str]) -> Response:
    return Response(adapt_preview_script(path.read_bytes()), media_type="application/javascript", headers=headers)
