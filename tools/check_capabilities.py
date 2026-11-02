"""问运行中的平台：模型能力到底算不算"已配置"（截图显示未配置，但代码里已接凭据链）。

    .venv\\Scripts\\python.exe tools\\check_capabilities.py
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

BASE = ""


def call(path: str, payload: dict | None = None, cookie: str | None = None):
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(BASE + "/api/v1" + path, data=data, method="POST" if data else "GET")
    request.add_header("Content-Type", "application/json")
    request.add_header("Origin", BASE)          # 平台有来源校验（缺它会 403 请求来源未校验）
    request.add_header("Referer", BASE + "/teacher")
    if cookie:
        request.add_header("Cookie", cookie)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
            return response.status, json.loads(response.read().decode()), response.headers.get_all("Set-Cookie") or []
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode() or "{}"), []


def main() -> int:
    global BASE
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default=os.getenv("JINKE_WALKTHROUGH_BASE_URL"))
    parser.add_argument("--login-name", default=os.getenv("JINKE_WALKTHROUGH_LOGIN"))
    args = parser.parse_args()
    password = os.getenv("JINKE_WALKTHROUGH_PASSWORD", "")
    if not args.base or not args.login_name or not password:
        parser.error("须指定 JINKE_WALKTHROUGH_BASE_URL、LOGIN、PASSWORD；不连接默认端口。")
    BASE = args.base.rstrip("/")
    status, identity, cookies = call("/auth/login", {"login_name": args.login_name, "password": password,
                                                     "requested_portal": "teacher"})
    print("login:", status, identity.get("role"), identity.get("message", ""))
    if status != 200:
        return 1
    cookie = "; ".join(item.split(";")[0] for item in cookies)
    status, capabilities, _ = call("/generation-capabilities", None, cookie)
    print("capabilities:", status)
    print(json.dumps(capabilities, ensure_ascii=False, indent=2)[:1200])
    return 0 if status == 200 else 1


if __name__ == "__main__":
    sys.exit(main())
