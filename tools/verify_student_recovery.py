"""Read-only browser checks for the running student entry and its assets."""
import json
import os
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    folder = ROOT / "artifacts" / datetime.now().strftime("student-recovery-%Y%m%d-%H%M%S")
    folder.mkdir(parents=True)
    temporary = folder / "browser-temp"
    temporary.mkdir()
    os.environ["TEMP"] = os.environ["TMP"] = str(temporary)
    from playwright.sync_api import sync_playwright

    report = {"pages": [], "errors": [], "failed_requests": [], "bad_responses": []}
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            page.on("pageerror", lambda error: report["errors"].append(str(error)))
            page.on("requestfailed", lambda request: report["failed_requests"].append({"url": request.url, "error": request.failure}))
            page.on("response", lambda response: report["bad_responses"].append({"url": response.url, "status": response.status})
                    if response.status >= 400 and not (response.status == 401 and response.url.endswith("/api/v1/auth/me")) else None)
            for path in ("/student/", "/login?portal=student"):
                response = page.goto("http://127.0.0.1:8000" + path)
                page.wait_for_load_state("networkidle")
                page.locator('input[name="login_name"]').wait_for(timeout=30000)
                assert response.status == 200
                assert page.locator('input[name="password"]').is_visible()
                report["pages"].append({"path": path, "final_url": page.url, "login_form": True})
                page.screenshot(path=str(folder / ("student-entry.png" if path == "/student/" else "student-login.png")), full_page=True)
            assert not report["errors"], report["errors"]
            assert not report["failed_requests"], report["failed_requests"]
            assert not report["bad_responses"], report["bad_responses"]
            report["status"] = "passed"
        except Exception as error:
            report.update(status="failed", error=str(error))
            page.screenshot(path=str(folder / "failure.png"), full_page=True)
            raise
        finally:
            browser.close()
            (folder / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            print(json.dumps({"report": str(folder / "report.json"), **report}, ensure_ascii=False))


if __name__ == "__main__":
    main()
