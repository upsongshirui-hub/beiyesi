"""全流程可视化走查：用真实浏览器依次点过教师端每个功能，逐步截图 + 收集错误。

用户要求："我需要一个全流程可视化检测，每一个功能都要测，要么你控制鼠标依次测试，反正我要看。
有错误或者优化有问题的还需要优化"。

用法（仅针对显式指定的隔离验收服务，先设置 JINKE_WALKTHROUGH_LOGIN/PASSWORD）：
    .venv\\Scripts\\python.exe tools\\visual_walkthrough.py --base http://127.0.0.1:8031
    .venv\\Scripts\\python.exe tools\\visual_walkthrough.py --base http://127.0.0.1:8031 --wait-generation

产出：
    artifacts/ui-walkthrough/NN-*.png     每步截图（用户直接看这些）
    artifacts/ui-walkthrough/report.json  每步结果 + 控制台/页面/网络错误
    artifacts/ui-walkthrough/report.txt   人读版小结

**不点"生成视频"**：那一步会真实计费，已单独用 tools/probe_video.py 验证过；这里只截面板。
生成课件那一步会真实计费（约十几分钟），是流程本身，保留。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

# GBK 控制台会因 emoji 崩掉 —— 统一成 UTF-8 并容错，否则报告还没打出来就异常退出。
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
OUT = REPO_ROOT / "artifacts" / "ui-walkthrough"
DOCX = REPO_ROOT / "backend" / "evaluation" / "textbook-chapter.docx"

# 运行前必须显式指定合成验收账号；没有默认账号或密码。
LOGIN_NAME = ""
PASSWORD = ""


def api(base: str, path: str, payload: dict | None = None, method: str = "GET",
        token: str | None = None) -> tuple[int, dict]:
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(base + "/api/v1" + path, data=data, method=method)
    request.add_header("Content-Type", "application/json")
    request.add_header("Origin", base)                     # 平台有来源校验（缺它会 403 ORIGIN_REJECTED）
    request.add_header("Referer", base + "/teacher")
    if token:
        request.add_header("Cookie", f"jinke_session={token}")
    try:
        with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310 - 本地平台
            body = response.read().decode("utf-8", "replace")
            try:
                return response.status, json.loads(body)
            except ValueError:
                return response.status, {"raw": body[:2000]}
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        try:
            return exc.code, json.loads(body)
        except ValueError:
            return exc.code, {"raw": body[:2000]}


def ensure_teacher(base: str) -> tuple[bool, str]:
    """只登录事先准备的合成验收账号，不隐式注册或创建账号。"""
    status, _ = api(base, "/auth/login",
                    {"login_name": LOGIN_NAME, "password": PASSWORD,
                     "requested_portal": "teacher"}, "POST")
    if status == 200:
        return True, "指定验收账号可登录"
    return False, f"指定验收账号登录失败：HTTP {status}；请先在隔离环境准备账号"


class Walk:
    def __init__(self, page, base: str):
        self.page = page
        self.base = base
        self.steps: list[dict] = []
        self.console: list[str] = []
        self.failed: list[str] = []
        self.index = 0

    def shot(self, name: str, note: str = "", ok: bool = True) -> None:
        self.index += 1
        path = OUT / f"{self.index:02d}-{name}.png"
        try:
            self.page.screenshot(path=str(path), full_page=True)
        except Exception as exc:  # noqa: BLE001
            note = f"{note}（截图失败：{exc}）"
        self.steps.append({"step": self.index, "name": name, "note": note, "ok": ok,
                           "url": self.page.url, "screenshot": path.name})
        print(f"  {self.index:02d}. {name} — {note}")

    def settle(self, timeout: int = 15000) -> None:
        try:
            self.page.wait_for_load_state("networkidle", timeout=timeout)
        except Exception:  # noqa: BLE001 - 流式/长轮询页面不会 idle，够用就行
            pass


def walk(page, base: str, *, wait_generation: bool) -> Walk:
    result = Walk(page, base)
    page.on("console", lambda message: result.console.append(f"{message.type}: {message.text}"[:300])
            if message.type in {"error", "warning"} else None)
    page.on("pageerror", lambda error: result.console.append(f"pageerror: {error}"[:300]))
    page.on("requestfailed", lambda request: result.failed.append(
        f"{request.method} {request.url} — {request.failure}")[:300])

    # ① 登录
    page.goto(f"{base}/login?portal=teacher", wait_until="domcontentloaded")
    result.settle()
    result.shot("login", "登录页")
    try:
        page.click('[data-role="teacher"]')
        page.fill("#account", LOGIN_NAME)   # 平台按 login_name 查（不是手机号）—— 填错会提示"账号尚未激活"
        page.fill("#login-password", PASSWORD)
        page.click("#submit")
        # 登录是 AJAX：**不管成功失败都先截一张**（截图就是诊断证据），再判断结果。
        page.wait_for_timeout(3500)
        message = ""
        try:
            message = page.inner_text("#message")[:200]
        except Exception:  # noqa: BLE001
            pass
        result.shot("after-login", f"提交登录后（页面提示：{message or '无'}）",
                    ok=("teacher" in page.url or "工作台" in page.inner_text("body")))
        if "teacher" not in page.url:
            page.goto(f"{base}/teacher", wait_until="domcontentloaded")
            page.wait_for_timeout(2500)
        result.settle()
        result.shot("dashboard", "教师工作台", ok="teacher" in page.url)
    except Exception as exc:  # noqa: BLE001
        result.shot("login-failed", f"登录失败：{str(exc)[:160]}", ok=False)
        return result

    # ② 素材管理（侧栏入口）
    try:
        page.locator('text=教案管理').first.click(timeout=8000)   # 用户澄清：教案管理就是素材管理
        result.settle()
        result.shot("materials", "教案管理（＝素材管理）页")
    except Exception as exc:  # noqa: BLE001
        result.shot("materials", f"找不到素材管理入口：{str(exc)[:120]}", ok=False)

    # ③ 教材导入：真上传一份教材
    try:
        page.locator('text=教材导入').first.click(timeout=8000)
        result.settle()
        result.shot("import", "教材导入页")
        page.set_input_files("#source-file-input", str(DOCX))
        page.click('[data-course-action="upload"]')
        page.wait_for_selector(".outline-tree, #ocr-panel, [data-outline-index]", timeout=180000)
        result.settle()
        result.shot("outline", "已解析，确认章节与教学结构")
    except Exception as exc:  # noqa: BLE001
        result.shot("upload-failed", f"上传/解析失败：{str(exc)[:160]}", ok=False)
        return result

    # ④ 勾选一个小节，确认目录
    try:
        boxes = page.locator("[data-outline-index]")
        if boxes.count():
            boxes.first.check()
        page.screenshot(path=str(OUT / "05a-outline-selected.png"), full_page=True)
        page.click('[data-course-action="confirm"]')
        page.wait_for_selector('[data-course-action="generate"], .generation-panel, .generation-stages',
                               timeout=120000)
        result.settle()
        result.shot("confirm", "目录已确认，进入生成")
    except Exception as exc:  # noqa: BLE001
        result.shot("confirm-failed", f"确认目录失败：{str(exc)[:160]}", ok=False)
        return result

    # ⑤ 生成课件（真实计费、约十几分钟）
    try:
        button = page.locator('[data-course-action="generate"]')
        if button.count():
            button.first.click()
        time.sleep(3)
        result.shot("generating", "正在生成（进度页）")
        if wait_generation:
            deadline = time.time() + 2400
            last = ""
            while time.time() < deadline:
                page.wait_for_timeout(5000)
                text = page.inner_text("#page-content")
                stage = next((line for line in text.splitlines() if "步骤" in line or "正在" in line), "")[:60]
                if stage != last:
                    last = stage
                    print(f"     … {stage}")
                if any(key in text for key in ("预览与发布", "生成完成", "已生成", "编辑草稿")):
                    break
            result.shot("generated", "生成流程结束（详见页面状态）")
    except Exception as exc:  # noqa: BLE001
        result.shot("generate-failed", f"生成步骤异常：{str(exc)[:160]}", ok=False)

    # ⑥ 课程编辑页：资源概览 / 折叠 / 工具栏（应已无插入按钮）
    try:
        page.goto(f"{base}/teacher#editor", wait_until="domcontentloaded")
        result.settle(20000)
        result.shot("editor", "课程编辑页")
        body = page.inner_text("#page-content")
        checks = {
            "工具栏的插入按钮已移除": "插入图" not in body and "插入代码" not in body,
            "交互资源概览存在": "交互资源" in body or "课程资源" in body,
            "看不到假模型名": "gpt-6-astra" not in body,
            "看不到 GPT 字样": "GPT" not in body,
        }
        result.steps.append({"step": result.index, "name": "editor-checks", "note": json.dumps(checks, ensure_ascii=False),
                             "ok": all(checks.values()), "url": page.url, "screenshot": ""})
        print(f"  编辑页断言：{json.dumps(checks, ensure_ascii=False)}")
    except Exception as exc:  # noqa: BLE001
        result.shot("editor-failed", f"打开编辑页失败：{str(exc)[:160]}", ok=False)

    # ⑦ 视频面板（只截面板，不点生成 —— 那一步真实计费，已单独验证）
    try:
        page.goto(f"{base}/teacher#editor", wait_until="domcontentloaded")
        result.settle(15000)
        panel = page.locator("#video-panel")
        if panel.count():
            panel.first.scroll_into_view_if_needed()
            page.wait_for_timeout(800)
            result.shot("video-panel", "视频面板（两种制作方式；不点生成以免计费）")
        else:
            result.shot("video-panel", "编辑页没有找到视频面板", ok=False)
    except Exception as exc:  # noqa: BLE001
        result.shot("video-failed", f"视频面板异常：{str(exc)[:160]}", ok=False)

    # ⑧ 智慧讲解
    try:
        page.goto(f"{base}/teacher#studio", wait_until="domcontentloaded")
        result.settle(20000)
        result.shot("narration", "讲解演示页")
    except Exception as exc:  # noqa: BLE001
        result.shot("narration-failed", f"讲解页异常：{str(exc)[:160]}", ok=False)

    # ⑨ 预览与发布（应直接是学生视角，不应有"交互测试"面板）
    try:
        page.goto(f"{base}/teacher#review", wait_until="domcontentloaded")
        result.settle(20000)
        result.shot("review", "预览与发布")
        body = page.inner_text("#page-content")
        checks = {"没有多余的交互测试面板": "交互测试" not in body,
                  "有学生视角入口": "学生" in body}
        result.steps.append({"step": result.index, "name": "review-checks",
                             "note": json.dumps(checks, ensure_ascii=False),
                             "ok": all(checks.values()), "url": page.url, "screenshot": ""})
        print(f"  预览页断言：{json.dumps(checks, ensure_ascii=False)}")
    except Exception as exc:  # noqa: BLE001
        result.shot("review-failed", f"预览页异常：{str(exc)[:160]}", ok=False)

    return result


def main() -> int:
    global LOGIN_NAME, PASSWORD
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default=os.getenv("JINKE_WALKTHROUGH_BASE_URL"))
    parser.add_argument("--login-name", default=os.getenv("JINKE_WALKTHROUGH_LOGIN"))
    parser.add_argument("--wait-generation", action="store_true",
                        help="等生成跑完（真实计费、十几分钟）；默认只截图进度页")
    args = parser.parse_args()
    PASSWORD = os.getenv("JINKE_WALKTHROUGH_PASSWORD", "")
    if not args.base or not args.login_name or not PASSWORD:
        parser.error("须指定 JINKE_WALKTHROUGH_BASE_URL、LOGIN、PASSWORD；不连接默认端口或自动创建账号。")
    LOGIN_NAME = args.login_name
    args.base = args.base.rstrip("/")
    # 在参数验证之后才创建浏览器临时目录，缺参时不产生运行副作用。
    pw_temp = REPO_ROOT / "artifacts" / "pw-temp"
    pw_temp.mkdir(parents=True, exist_ok=True)
    for key in ("TEMP", "TMP", "TMPDIR"):
        os.environ[key] = str(pw_temp)

    OUT.mkdir(parents=True, exist_ok=True)
    print(f"输出目录：{OUT}")
    ok, note = ensure_teacher(args.base)
    print(f"账号：{note}")
    if not ok:
        print("无法准备账号，停止。")
        return 1

    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        # 用系统已有的 Edge/Chrome：本机 Playwright 自带浏览器版本与 1.63 不匹配（1217 vs 1243），
        # 而 `playwright install` 在这个沙箱里下载不了（临时目录受限）。
        browser = None
        for channel in ("msedge", "chrome"):
            try:
                browser = playwright.chromium.launch(headless=True, channel=channel)
                print(f"浏览器：系统 {channel}")
                break
            except Exception as exc:  # noqa: BLE001
                print(f"  {channel} 启动失败：{str(exc)[:120]}")
        if browser is None:
            browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 960}, locale="zh-CN")
        page = context.new_page()
        result = walk(page, args.base, wait_generation=args.wait_generation)
        browser.close()

    report = {"base": args.base, "steps": result.steps,
              "console": result.console[-60:], "failed_requests": result.failed[-40:]}
    (OUT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["全流程走查小结", ""]
    bad = [step for step in result.steps if not step["ok"]]
    for step in result.steps:
        lines.append(f"{'✅' if step['ok'] else '❌'} {step['step']:02d}. {step['name']} — {step['note']}")
    lines += ["", f"控制台错误/警告 {len(result.console)} 条，失败请求 {len(result.failed)} 条",
              *[f"  console: {item}" for item in result.console[-12:]],
              *[f"  request: {item}" for item in result.failed[-12:]]]
    (OUT / "report.txt").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    print(f"\n截图目录：{OUT}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
