"""Test an extracted package with isolated accounts/data; no paid model requests."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time
import urllib.request

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--port", type=int, default=8018)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--windows-entry", action="store_true")
    parser.add_argument("--prepare-timeout", type=int, default=900,
                        help="Seconds allowed for first-install dependencies (default: 900)")
    args = parser.parse_args()
    if args.prepare_timeout < 1:
        parser.error("--prepare-timeout must be positive")
    root = args.root.resolve()
    check = root.parent / ("check-" + secrets.token_hex(4))
    check.mkdir()
    temporary = check / "tmp"
    temporary.mkdir()
    os.environ["TEMP"] = os.environ["TMP"] = str(temporary)
    env = dict(os.environ, PYTHONUTF8="1", PYTHONPATH=str(root / "backend"),
        DATABASE_URL="sqlite:///" + (check / "accounts.db").as_posix(),
        QMD_STORAGE_DIR=str(check / "materials"), MEDIA_STORAGE_DIR=str(check / "media"),
        NARRATION_STORAGE_DIR=str(check / "narration"), OCR_QUEUE_DIR=str(check / "ocr"),
        JINKE_DSH_CONFIG_HOME=str(check / "dsh-config"),
        ALLOWED_ORIGINS=f"http://127.0.0.1:{args.port}", COOKIE_SECURE="false",
        DEEPSEEK_API_KEY="", DASHSCOPE_API_KEY="")
    command = [args.python, "-B", str(root / "tools/serve_platform.py"), "--host", args.host, "--port", str(args.port)]
    preparation = [*command, "--prepare-only"]
    if args.windows_entry:
        preparation = ["powershell.exe", "-NoLogo", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(root / "run_server.ps1"),
                       "-PrepareOnly", "-Port", str(args.port), "-BindAddress", args.host, "-PythonExecutable", str(Path(args.python).resolve())]
    subprocess.run(preparation, cwd=root, env=env, check=True, timeout=args.prepare_timeout)
    password = "Deploy" + secrets.token_hex(12)
    provision = """
import sys
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.config import Settings
from app.models import UserAccount,TenantMember
from app.security import hash_password
s=Settings()
with Session(create_engine(s.database_url)) as db:
    for role in ('teacher','student'):
        user=UserAccount(tenant_id=s.tenant_id,login_name='deploy-'+role,password_hash=hash_password(__import__('os').environ['DEPLOY_TEST_PASSWORD']),status='active',must_set_password=False)
        db.add(user); db.flush()
        db.add(TenantMember(tenant_id=s.tenant_id,user_id=user.id,role=role,display_name='部署验收'+role,status='active'))
    db.commit()
"""
    subprocess.run([args.python, "-c", provision], cwd=root,
                   env={**env, "DEPLOY_TEST_PASSWORD": password}, check=True, timeout=30)
    report = {"extracted_root": str(root), "python": args.python, "bind_address": args.host,
              "windows_server_entry_prepared": args.windows_entry, "roles": {}, "paid_calls": 0}
    base = f"http://127.0.0.1:{args.port}"
    with (check / "server.log").open("w", encoding="utf-8") as log:
        server = subprocess.Popen(command, cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + 60
            while True:
                try:
                    with urllib.request.urlopen(base + "/api/v1/health", timeout=2) as response:
                        assert json.load(response)["status"] == "ok"
                    break
                except OSError:
                    if server.poll() is not None or time.monotonic() >= deadline:
                        raise RuntimeError("解压目录未就绪，见隔离 server.log")
                    time.sleep(.2)
            manifest = json.loads((root / "student/qianduan/dist/.vite/manifest.json").read_text(encoding="utf-8"))
            assets = set()
            for entry in manifest.values():
                assets.update(entry.get("css", [])); assets.update(entry.get("assets", []))
                if entry.get("file"): assets.add(entry["file"])
            for asset in sorted(assets):
                with urllib.request.urlopen(base + "/student/" + asset, timeout=10) as response:
                    assert response.status == 200
                    response.read(32)
            report["student_assets_checked"] = len(assets)
            with urllib.request.urlopen(base + "/portal-assets/vendor/pyodide/v0.27.7/full/pyodide.js") as response:
                assert response.status == 200
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                edge = Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe"
                browser = p.chromium.launch(headless=True, **({"executable_path": str(edge)} if edge.is_file() else {}))
                for role in ("teacher", "student"):
                    context = browser.new_context(viewport={"width": 1440, "height": 900})
                    page = context.new_page()
                    errors = []; missing = []
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    page.on("response", lambda response: missing.append(response.url) if response.status >= 500 or response.status == 404 else None)
                    page.goto(base + "/login?portal=" + role)
                    page.wait_for_load_state("networkidle")
                    response = context.request.post(base + "/api/v1/auth/login", headers={"Origin": base},
                        data={"login_name": "deploy-" + role, "password": password, "requested_portal": role})
                    assert response.status == 200, f"{role} login: {response.status}"
                    page.goto(base + "/" + role + "/")
                    page.wait_for_load_state("networkidle")
                    assert "/" + role + "/" in page.url
                    assert len(page.locator("body").inner_text()) > 100
                    assert not errors, errors
                    assert not missing, missing
                    page.screenshot(path=str(check / (role + ".png")), full_page=True)
                    report["roles"][role] = {"login": 200, "page_loaded": True, "missing_resources": 0, "page_errors": 0}
                    context.close()
                browser.close()
        finally:
            server.terminate()
            try: server.wait(timeout=30)
            except subprocess.TimeoutExpired: server.kill(); server.wait()
    (check / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))
    print(check / "report.json")

if __name__ == "__main__":
    main()
