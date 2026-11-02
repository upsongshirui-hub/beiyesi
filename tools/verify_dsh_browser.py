"""Browser checks for a locally served live acceptance course. No model calls."""
from pathlib import Path
import json
import os
import time


def verify(base_url, folder: Path, cookies, published, source_id=None):
    # Windows profiles may deny temporary browser files in the system TEMP.
    temporary = folder / "browser-temp"
    temporary.mkdir(exist_ok=True)
    os.environ["TEMP"] = os.environ["TMP"] = str(temporary)
    from playwright.sync_api import sync_playwright
    result = {"labs": [], "charts": 0, "quiz_feedback": 0, "python_cells": [],
              "teacher_video_playback": False, "narration_playback": False, "student_page": False,
              "student_video_playback": False, "student_narration_playback": False}
    with sync_playwright() as p:
        edge = Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")
        browser = p.chromium.launch(headless=True, **({"executable_path": str(edge)} if edge.exists() else {}))
        try:
            context = browser.new_context(viewport={"width": 1440, "height": 1000})
            context.add_cookies([{"name": c.name, "value": c.value, "url": base_url} for c in cookies.jar])
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            result["teacher_pages"] = []
            for route in ("dashboard", "upload", "materials", "videos", "lessons", "analytics", "classes", "account"):
                page.goto(base_url + "/teacher/#" + route)
                page.wait_for_load_state("networkidle")
                page.locator('#page-content h1').wait_for()
                assert page.locator('#teaching-nav a').count() >= 9
                assert "暂时无法连接平台" not in page.locator('#page-content').inner_text()
                result["teacher_pages"].append(route)
            result["generation_capability"] = page.evaluate("async()=>{const r=await fetch('/api/v1/generation-capabilities');if(!r.ok)throw Error('Generation status '+r.status);return await r.json()}")
            assert result["generation_capability"]["qmd_generation_ready"]
            assert result["generation_capability"]["resource_generation_ready"]
            if source_id:
                page.goto(base_url + "/teacher/#materials")
                page.locator(f'[data-source-id="{source_id}"]').first.click()
                page.wait_for_url("**/#editor")
                if page.locator('[data-completion-action="editor"]').is_visible():
                    page.locator('[data-completion-action="editor"]').click()
                page.locator('.course-more > summary').click()
                page.locator('#video-open').click()
                page.locator('#video-section option').first.wait_for(state='attached')
                page.locator('#video-panel details').evaluate("e=>e.open=true")
                page.locator("#video-kind").wait_for()
                assert page.locator("#video-panel").count()==1
                assert page.locator("#video-kind").input_value()=="teaching"
                page.locator("#video-section option").filter(has_text="讲解已确认").first.wait_for(state="attached")
                ready=page.locator("#video-section option").filter(has_text="讲解已确认").first.get_attribute("value")
                page.locator("#video-section").select_option(ready)
                assert page.locator("#video-generate").is_enabled()
                with page.expect_response(lambda r:r.request.method=="POST" and r.url.endswith("/teaching-video-jobs")) as exported:
                    page.locator("#video-generate").click()
                response=exported.value
                assert response.status==202, response.text()
                assert response.json()["status"]=="succeeded", "Existing video must be reused without paid generation"
                video=page.locator("#video-panel video")
                video.wait_for()
                video.evaluate("e=>e.play()")
                page.wait_for_function("()=>{const v=document.querySelector('#video-panel video');return v&&v.readyState>=2&&v.currentTime>0}",timeout=30000)
                duration=video.evaluate("e=>e.duration")
                assert 60<=duration<=120
                assert video.evaluate("e=>!e.muted&&e.volume>0")
                video.evaluate("e=>e.pause()")
                assert "含语音讲解" in page.locator("#video-panel").inner_text()
                with page.expect_download() as download:
                    page.locator('#video-panel a[download]').click()
                assert download.value.failure() is None
                result["teacher_video_creation_ui"]={"ready_section":ready,"duration_seconds":duration,
                    "job_reused":True,"unmuted_playback":True,"mp4_download":True}
                page.screenshot(path=str(folder/"browser-teaching-video-ui.png"),full_page=True)
                page.locator('#video-panel [data-course-action="go-narration"]').click()
                page.locator('[data-nar-minutes]').wait_for()
                options=page.locator('[data-nar-minutes] option').evaluate_all("els=>els.map(e=>Number(e.value))")
                assert 1 in options and 2 in options
                result["narration_one_two_minutes_ui"]=True
            page.goto(base_url + "/__acceptance__/preview")
            page.wait_for_load_state("networkidle")
            labs = page.locator("[data-computed-lab]")
            assert labs.count() > 0, "No computed visualization experiments rendered"
            for index in range(labs.count()):
                lab = labs.nth(index)
                control = lab.locator("input[type=range]:enabled").first
                if not control.count():
                    continue
                output = lab.locator("[data-lab-chart]")
                before = output.inner_html()
                old = float(control.input_value())
                minimum = float(control.get_attribute("min") or "0")
                maximum = float(control.get_attribute("max") or "1")
                value = maximum if old != maximum else minimum
                control.evaluate('(e,v)=>{e.value=v;e.dispatchEvent(new Event("input",{bubbles:true}))}', str(value))
                assert output.inner_html() != before, f"Lab {index} did not respond to input"
                assert not lab.locator(".lab-error").inner_text().strip()
                lab.locator("[data-lab-reset]").click()
                assert output.inner_html() == before, f"Lab {index} reset did not restore its chart"
                result["labs"].append({"index": index, "parameter": True, "reset": True})
            charts = page.locator("[data-interactive-template=chart]")
            for index in range(charts.count()):
                chart = charts.nth(index)
                before = chart.locator("[data-chart-output]").inner_html()
                chart.locator("[data-chart-series=all]").click()
                if chart.locator("[data-chart-series]").count() > 2:
                    assert chart.locator("[data-chart-output]").inner_html() != before, f"Chart {index} did not switch series"
                assert chart.locator("[data-chart-output]").inner_html().strip(), f"Chart {index} is empty"
                result["charts"] += 1
            questions = page.locator(".lesson-quiz fieldset")
            for index in range(questions.count()):
                question = questions.nth(index)
                question.locator("input[type=radio]").first.check()
                question.locator("[data-lesson-answer]").click()
                assert question.locator(".lesson-feedback").inner_text().strip()
                result["quiz_feedback"] += 1
            notebooks = page.locator('[data-python-notebook][data-notebook-runnable="true"]')
            for index in range(notebooks.count()):
                notebook = notebooks.nth(index)
                notebook.locator("[data-notebook-run]").click()
                page.wait_for_function("(index)=>{const e=document.querySelectorAll('[data-python-notebook][data-notebook-runnable=true]')[index];return !e.querySelector('[data-notebook-run]').disabled}", arg=index, timeout=200000)
                assert "运行完成" in notebook.locator("[data-notebook-kernel]").inner_text(), notebook.locator("[data-notebook-output]").inner_text()
                assert not notebook.locator("[data-notebook-output]").evaluate("e=>e.classList.contains('error')"), notebook.locator("[data-notebook-output]").inner_text()
                result["python_cells"].append({"index": index, "completed": True,
                    "plots": notebook.locator("[data-notebook-plots] img").count()})
            video = page.locator("video").last
            if video.count():
                video.evaluate("e=>{e.muted=true;e.play()}")
                page.wait_for_function("()=>{const e=[...document.querySelectorAll('video')].at(-1);return e.readyState>=2&&e.currentTime>0}", timeout=30000)
                result["teacher_video_playback"] = True
                result["teacher_video_duration_seconds"]=video.evaluate("e=>e.duration")
                assert 60<=result["teacher_video_duration_seconds"]<=120
                video.evaluate("e=>e.pause()")
            open_narration = page.locator("[data-narration-open]").first
            if open_narration.count():
                open_narration.click()
                page.locator("[data-nar-big-play]").click()
                page.wait_for_function("()=>{const e=document.querySelector('[data-nar-time]');return e&& !e.textContent.startsWith('0:00')}", timeout=45000)
                result["narration_playback"] = True
                page.locator("[data-nar-toggle]").click()
            page.screenshot(path=str(folder / "browser-preview.png"), full_page=True)
            assert not errors, errors
            result["page_errors"] = errors
            if published:
                student = browser.new_context(viewport={"width": 1440, "height": 1000})
                login = student.request.post(base_url + "/api/v1/auth/login", data={
                    "login_name": "acceptance_student", "password": "Teacher123Safe", "requested_portal": "student"},
                    headers={"Origin": base_url})
                assert login.status == 200
                student_page = student.new_page()
                student_page.on("pageerror", lambda exc: errors.append(str(exc)))
                student_page.goto(base_url + published["student_url"])
                student_page.wait_for_load_state("networkidle")
                assert "时间序列预测" in student_page.inner_text("body")
                student_page.locator('a[href*="/ketang?"]').first.click()
                student_page.wait_for_load_state("networkidle")
                student_page.screenshot(path=str(folder / "browser-student.png"), full_page=True)
                (folder / "browser-student.html").write_text(student_page.content(), encoding="utf-8")
                frame = student_page.frame_locator(".published-classroom-frame")
                try:
                    frame.locator(".lesson-preview").wait_for(state="attached", timeout=30000)
                except Exception:
                    (folder / "browser-student-frames.json").write_text(json.dumps([
                        {"url": f.url, "html": f.content()} for f in student_page.frames], ensure_ascii=False), encoding="utf-8")
                    raise
                video = frame.locator("video").last
                if published.get("student_video"):
                    video.evaluate("e=>{e.muted=true;e.play()}")
                    deadline = time.monotonic() + 30
                    while not video.evaluate("e=>e.readyState>=2&&e.currentTime>0"):
                        assert time.monotonic() < deadline, "Student video failed to play"
                        student_page.wait_for_timeout(200)
                    video.evaluate("e=>e.pause()")
                    result["student_video_playback"] = True
                    result["student_video_duration_seconds"]=video.evaluate("e=>e.duration")
                    assert 60<=result["student_video_duration_seconds"]<=120
                if published.get("student_audio"):
                    frame.locator("[data-narration-open]").first.click()
                    frame.locator("[data-nar-big-play]").click()
                    deadline = time.monotonic() + 45
                    while frame.locator("[data-nar-time]").inner_text().startswith("0:00"):
                        assert time.monotonic() < deadline, "Student narration failed to play"
                        student_page.wait_for_timeout(200)
                    frame.locator("[data-nar-toggle]").click()
                    result["student_narration_playback"] = True
                student_page.screenshot(path=str(folder / "browser-student.png"), full_page=True)
                result["student_page"] = True
                assert not errors, errors
                student.close()
            return result
        finally:
            if 'page' in locals():
                page.screenshot(path=str(folder/"browser-last-state.png"),full_page=True)
                (folder/"browser-last-state.html").write_text(page.content(),encoding="utf-8")
                result["page_errors"]=errors
            (folder / "browser-check.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            browser.close()
