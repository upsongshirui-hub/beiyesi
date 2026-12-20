"""Actual fresh-browser checks against the job's site; external requests blocked."""
import functools
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
import json
from pathlib import Path
import sys
import threading
import time
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright
from runtime_options import browser_options
from activity_audit import AUDIT_VERSION, audit_page

workspace = Path(sys.argv[1]).resolve()
request = json.loads(sys.argv[2])
site = (workspace / "output" / "site").resolve()
entry = request.get("entry", "index.html")
if not (site / entry).resolve().is_relative_to(site):
    raise ValueError("entry must be inside site")
destination = workspace / "output" / "analysis" / "browser_checks" / str(time.time_ns())
destination.mkdir(parents=True)
class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass
server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Handler, directory=str(site)))
threading.Thread(target=server.serve_forever, daemon=True).start()
origin = f"http://127.0.0.1:{server.server_port}"
record = {"url": origin + "/" + entry, "browser": "Chromium family", "network_mode": "offline-local-http", "steps": [], "console_errors": [], "page_errors": [], "blocked_external": [], "failed_requests": [], "http_errors": [], "screenshots": []}
try:
    with sync_playwright() as p:
        options = browser_options()
        browser = p.chromium.launch(**options, headless=True)
        record["browser_selection"] = options or {"channel": "chromium"}
        record["browser_version"] = browser.version
        def route_handler(route):
            url = route.request.url
            if url.startswith(origin + "/") or url.startswith(("data:", "blob:", "about:")):
                route.continue_()
            else:
                record["blocked_external"].append(url)
                route.abort()
        def isolated_context(**options):
            created = browser.new_context(**options)
            created.route("**/*", route_handler)
            return created
        context = isolated_context(viewport={"width": request.get("width", 1440), "height": request.get("height", 1000)})
        page = context.new_page()
        page.on("pageerror", lambda error: record["page_errors"].append(str(error)))
        page.on("console", lambda msg: record["console_errors"].append(msg.text) if msg.type == "error" else None)
        page.on("requestfailed", lambda req: record["failed_requests"].append({"url": req.url, "failure": req.failure}))
        page.on("response", lambda response: record["http_errors"].append({"url": response.url, "status": response.status}) if response.status >= 400 else None)
        page.goto(record["url"], wait_until="networkidle", timeout=45000)
        for i, step in enumerate(request.get("steps", [])):
            action = step["action"]
            row = {"index": i, "action": action, "selector": step.get("selector")}
            try:
                if action == "click":
                    page.locator(step["selector"]).click(timeout=15000)
                elif action == "fill":
                    page.locator(step["selector"]).fill(step.get("value", ""), timeout=15000)
                elif action == "wait_for":
                    page.locator(step["selector"]).wait_for(state="visible", timeout=min(60000, step.get("timeout_ms", 15000)))
                elif action == "evaluate":
                    row["result"] = page.evaluate(step["value"])
                    if step.get("expect") is not None and row["result"] != step["expect"]:
                        raise AssertionError("evaluation did not match expected value")
                elif action == "wait":
                    page.wait_for_timeout(min(30000, max(0, int(step.get("milliseconds", 500)))))
                elif action == "screenshot":
                    target = destination / f"step-{i}.png"
                    page.screenshot(path=str(target), full_page=True)
                    record["screenshots"].append(str(target.relative_to(workspace)).replace("\\", "/"))
                else:
                    raise ValueError("unsupported browser action")
                row["status"] = "passed"
            except Exception as error:
                row.update(status="failed", error=str(error))
            record["steps"].append(row)
        target = destination / "final.png"
        page.screenshot(path=str(target), full_page=True)
        record["screenshots"].append(str(target.relative_to(workspace)).replace("\\", "/"))
        record["title"] = page.title()
        record["body_text"] = page.locator("body").inner_text()[:16000]
        record["dom_checks"] = page.evaluate("""() => ({title:document.title,math:document.querySelectorAll('math,mjx-container,.katex').length,canvas:document.querySelectorAll('canvas').length,buttons:document.querySelectorAll('button').length,images:[...document.images].map(x=>{const s=x.getAttribute('src')||'';return {src:s.startsWith('data:')?s.slice(0,64)+'...('+s.length+' chars)':s.slice(0,200),loaded:x.complete&&x.naturalWidth>0};})})""")
        broken_images = [x for x in record["dom_checks"]["images"] if not x["loaded"]]
        record["broken_images"] = broken_images
        record["editor_layout_issues"] = page.evaluate("""() => {
          const issues = [];
          for (const ta of document.querySelectorAll('textarea')) {
            const r = ta.getBoundingClientRect();
            if (r.width <= 120 || r.height <= 40) continue;
            const style = getComputedStyle(ta);
            const parent = ta.parentElement;
            const pr = parent ? parent.getBoundingClientRect() : null;
            const pStyle = parent ? getComputedStyle(parent) : null;
            const hasGutterSibling = parent && [...parent.children].some(ch => ch !== ta && /^(\s*\d+\s*){3,}$/.test((ch.textContent || '').trim()));
            const isCodeStyle = /mono|consolas|courier|fira|jetbrains/i.test(style.fontFamily) || Boolean(hasGutterSibling) || Boolean(ta.closest('[class*="code"],[class*="editor"],[class*="python"],[class*="py-"],[data-notebook],[data-python-notebook]'));
            if (!isCodeStyle) continue;
            const isHorizontalShell = parent && pr && pStyle && !pStyle.flexDirection.startsWith('column') && (hasGutterSibling || (parent.children.length <= 2 && (pStyle.display.includes('flex') || pStyle.display.includes('grid'))));
            if (isHorizontalShell && (pr.height - r.height > 48)) {
              issues.push({code: 'black_void', wrapper_height: Math.round(pr.height), textarea_height: Math.round(r.height), gap: Math.round(pr.height - r.height), id: ta.id || ta.name || ''});
            }
            if (r.height > 520 && !ta.closest('[class*="expanded"],[class*="fullscreen"]')) {
              issues.push({code: 'oversized_editor', textarea_height: Math.round(r.height), id: ta.id || ta.name || ''});
            }
          }
          return issues;
        }""")
        broken_images = [x for x in record["dom_checks"]["images"] if not x["loaded"]]
        record["broken_images"] = broken_images
        # Fresh pages so the automatic activity walk-through never disturbs the requested steps.
        if request.get("skip_activity_audit") is True:
            record["activity_audit"] = {"version": AUDIT_VERSION, "passed": True, "skipped_for_reuse": True}
        else:
            try:
                record["activity_audit"] = audit_page(context, record["url"], isolated_context)
            except Exception as error:
                record["activity_audit"] = {"version": AUDIT_VERSION, "passed": False, "activities": [], "warnings": [],
                                            "errors": [{"activity": "page", "code": "audit_exception", "message": str(error)[:300]}]}
        record["passed"] = not any(record[key] for key in ["page_errors", "console_errors", "blocked_external", "failed_requests", "http_errors", "broken_images", "editor_layout_issues"]) and all(x["status"] == "passed" for x in record["steps"]) and record["activity_audit"]["passed"]
        context.close()
        browser.close()
except Exception as error:
    record.update(passed=False, error=str(error))
finally:
    server.shutdown()
    server.server_close()
    report = destination / "report.json"
    report.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({**record, "report": str(report.relative_to(workspace)).replace("\\", "/")}, ensure_ascii=False))
