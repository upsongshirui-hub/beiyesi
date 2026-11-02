# -*- coding: utf-8 -*-
"""用真实浏览器验证 UI 修复（2026-10-18 批次）。

前置：`SMOKE_SMS_MODE=development .venv\\Scripts\\python.exe tools\\smoke_launcher.py`
（端口 8010、隔离数据目录，允许本机回环地址用开发验证码注册测试教师）。

检查项：
  1. 4 个入口可打开，无控制台错误 / 页面异常
  2. 主题令牌：--faint 达 AA 色值；导航分组字号不低于 10px
  3. 上传页：只有引导条、没有重复步骤条；底部操作条不再盖住右侧表单
  4. 讲解页：空态撑满至少 44vh，不再整页留白
  5. 未知页面：显示"页面不存在"，不再加载旧设计原型 iframe
  6. 命令面板：Ctrl+K 聚焦输入框、Tab 焦点不逃出面板、Esc 关闭
  7. 登录页：两侧演示卡 aria-hidden；点演示卡不切换身份
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = ROOT / "artifacts" / "ui-verify"
BASE = "http://127.0.0.1:8010"

# Playwright 会把临时文件建在系统 TEMP；本机沙箱对那里受限，统一改到工作区。
import os
PW_TEMP = ROOT / "artifacts" / "pw-temp"
PW_TEMP.mkdir(parents=True, exist_ok=True)
os.environ["TEMP"] = os.environ["TMP"] = str(PW_TEMP)


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    report: dict = {"base": BASE, "checks": {}, "console_errors": [], "page_errors": [], "screenshots": []}

    def check(name: str, ok: bool, detail=None):
        report["checks"][name] = {"ok": bool(ok), "detail": detail}
        print(("PASS " if ok else "FAIL ") + name + ("" if detail is None else f"  -> {detail}"))

    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="msedge")
        except Exception:
            browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN")
        page = context.new_page()
        page.on("console", lambda msg: report["console_errors"].append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda exc: report["page_errors"].append(str(exc)))

        # ---------- 注册测试教师并登录 ----------
        page.goto(BASE + "/login?portal=teacher", wait_until="networkidle")
        page.click("#toggle")
        phone = "199" + str(int(time.time()))[-8:]
        page.fill("#account", phone)
        page.fill("#login-password", "Jinke2026ui")
        try:
            page.fill('input[name="display_name"]', "UI 验证老师")
        except Exception:
            pass
        page.click("#send-code")
        page.wait_for_selector("#development-code", timeout=8000)
        code = re.search(r"(\d{6})", page.inner_text("#development-code") or "")
        assert code, "没有拿到开发验证码"
        page.fill("#sms-code", code.group(1))
        page.click("#submit")
        page.wait_for_url(re.compile(r"/teacher/"), timeout=15000)
        page.wait_for_load_state("networkidle")
        check("教师登录并进入教师空间", True, page.url)

        # ---------- 主题令牌与字号 ----------
        faint = page.evaluate("() => getComputedStyle(document.documentElement).getPropertyValue('--faint').trim()")
        check("--faint 已提升到 AA 色值", faint.lower() == "#66756a", faint)
        nav_font = page.evaluate("() => {const el=document.querySelector('.nav-label'); return el?getComputedStyle(el).fontSize:null;}")
        check("导航分组字号 >= 10px", nav_font in ("10px", "11px", "12px"), nav_font)

        page.goto(BASE + "/teacher/#dashboard", wait_until="networkidle")
        page.wait_for_timeout(600)
        shot = SHOTS / "01-teacher-dashboard.png"
        page.screenshot(path=str(shot), full_page=False)
        report["screenshots"].append(str(shot.relative_to(ROOT)))

        # ---------- 上传页：步骤条去重 + 底部操作条不遮挡 ----------
        page.goto(BASE + "/teacher/#upload", wait_until="networkidle")
        page.wait_for_selector(".actions-bottom", timeout=8000)
        page.wait_for_timeout(400)
        onboarding = page.locator(".jinke-onboarding").count()
        steppers = page.locator(".course-stepper").count()
        check("上传页只有引导条、无重复步骤条", onboarding == 1 and steppers == 0,
              {"onboarding": onboarding, "course_stepper": steppers})
        page.evaluate("() => window.scrollTo(0, document.body.scrollHeight)")
        page.wait_for_timeout(300)
        overlap = page.evaluate("""() => {
          const bar = document.querySelector('.actions-bottom').getBoundingClientRect();
          const form = document.querySelector('.import-form');
          if (!form) return -1;
          const f = form.getBoundingClientRect();
          const x = Math.max(0, Math.min(bar.right, f.right) - Math.max(bar.left, f.left));
          const y = Math.max(0, Math.min(bar.bottom, f.bottom) - Math.max(bar.top, f.top));
          return Math.round(x * y);
        }""")
        check("底部操作条不再盖住右侧设定表单", overlap == 0, {"overlap_px2": overlap})
        shot = SHOTS / "02-upload.png"
        page.screenshot(path=str(shot), full_page=False)
        report["screenshots"].append(str(shot.relative_to(ROOT)))

        # ---------- 讲解页空态高度 ----------
        page.goto(BASE + "/teacher/#studio", wait_until="networkidle")
        page.wait_for_timeout(900)
        h = page.evaluate("""() => {
          const el = document.querySelector('#studio-pane-narration .empty-state');
          return el ? Math.round(el.getBoundingClientRect().height) : null;
        }""")
        viewport_h = 900
        check("讲解空态撑满可视区（>=44vh）", bool(h) and h >= viewport_h * 0.44, h)
        shot = SHOTS / "03-studio-empty.png"
        page.screenshot(path=str(shot), full_page=False)
        report["screenshots"].append(str(shot.relative_to(ROOT)))

        # ---------- 未知页面：不再加载旧原型 ----------
        page.goto(BASE + "/teacher/#not-a-real-page", wait_until="networkidle")
        page.wait_for_timeout(400)
        text = page.inner_text("#page-content")
        frames = page.locator("iframe#course-preview").count()
        check("未知页面显示提示且无旧原型 iframe", ("这个页面不存在" in text) and frames == 0,
              {"iframe": frames})

        # ---------- 命令面板焦点 ----------
        page.goto(BASE + "/teacher/#dashboard", wait_until="networkidle")
        page.wait_for_timeout(400)
        page.keyboard.press("Control+k")
        page.wait_for_timeout(300)
        focused = page.evaluate("() => document.activeElement && (document.activeElement.id || document.activeElement.tagName)")
        check("Ctrl+K 打开后焦点在输入框", focused == "cmdk-input", focused)
        escaped = False
        for _ in range(4):
            page.keyboard.press("Tab")
            inside = page.evaluate("() => !!document.activeElement.closest('#jinke-cmdk')")
            escaped = escaped or not inside
        check("Tab 焦点不逃出命令面板", not escaped)
        page.keyboard.press("Escape")
        page.wait_for_timeout(200)
        hidden = page.evaluate("() => document.getElementById('jinke-cmdk').hidden")
        check("Esc 关闭命令面板", hidden is True)

        # ---------- 登录页装饰与误触 ----------
        fresh = browser.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN").new_page()
        fresh.goto(BASE + "/login", wait_until="networkidle")
        hidden_stages = fresh.evaluate("() => [...document.querySelectorAll('aside.auth-stage')].every(el => el.getAttribute('aria-hidden') === 'true')")
        check("登录页两侧演示卡对读屏隐藏", hidden_stages)
        before = fresh.evaluate("() => (document.querySelector('#role-tabs [data-role].active')||{}).getAttribute && document.querySelector('#role-tabs [data-role].active').getAttribute('data-role')")
        fresh.click(".auth-float", force=True)
        fresh.wait_for_timeout(300)
        after = fresh.evaluate("() => document.querySelector('#role-tabs [data-role].active').getAttribute('data-role')")
        check("点演示卡不切换登录身份", before == after, {"before": before, "after": after})
        shot = SHOTS / "04-login.png"
        fresh.screenshot(path=str(shot), full_page=False)
        report["screenshots"].append(str(shot.relative_to(ROOT)))

        browser.close()

    check("无控制台错误", not report["console_errors"], report["console_errors"][:5])
    check("无页面异常", not report["page_errors"], report["page_errors"][:5])
    failed = [name for name, item in report["checks"].items() if not item["ok"]]
    report["ok"] = not failed
    (SHOTS / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n结果：", "全部通过" if not failed else f"失败 {len(failed)} 项：{failed}")
    print("报告：", SHOTS / "report.json")
    return 0 if not failed else 2


if __name__ == "__main__":
    raise SystemExit(main())
