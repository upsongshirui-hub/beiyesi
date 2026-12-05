"""Regression tests for minute-precision timestamps and Python editor layout safeguards."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from app.word_preview_runtime import inject_preview_runtime
from test_student_course_access import published  # noqa: F401
from test_m1 import ok, setup, student, teacher  # noqa: F401


ROOT = Path(__file__).resolve().parents[2]
BROWSER_CHECK = ROOT / "tools" / "dsh" / "word_authoring" / "browser_check.py"


def test_student_course_and_teacher_source_expose_timestamps(published):  # noqa: F811
    _, pupil, scene, _ = published
    dashboard = ok(pupil.get("/student/dashboard"))
    course = dashboard["courses"][0]
    assert isinstance(course.get("publishedAt"), str) and "T" in course["publishedAt"]

    content = ok(pupil.get(f"/courses/{course['id']}/content?scene={scene}"))
    assert isinstance(content["course"].get("publishedAt"), str) and content["course"]["publishedAt"] == course["publishedAt"]


def test_word_preview_runtime_includes_code_editor_normalizer():
    html = inject_preview_runtime(
        "<!doctype html><html><head><title>x</title></head><body><textarea></textarea></body></html>",
        "http://127.0.0.1:8000/api/v1/word-course-assets/" + ("a" * 43) + "/",
    )
    assert "installCodeEditorNormalizer" in html
    assert "jinkeEditorNormalized" in html


def test_browser_check_catches_black_void_and_passes_fixed_editor(tmp_path):
    ws = tmp_path / "ws"
    site = ws / "output" / "site"
    site.mkdir(parents=True)
    long_code = "\n".join(f"print('line {i}')" for i in range(1, 35))
    gutter = "\n".join(str(i) for i in range(1, 35))

    # 1. Broken layout matching Figure 2: tall gutter forces dark flex shell tall while textarea is fixed short.
    (site / "broken.html").write_text(
        f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><style>
.wrap {{ display: flex; background: #0f172a; color: #e2e8f0; align-items: flex-start; }}
.gutter {{ width: 38px; padding: 12px 6px; font-family: monospace; font-size: 13px; line-height: 22px; white-space: pre; }}
textarea {{ flex: 1; height: 220px; background: #0f172a; color: #e2e8f0; border: 0; font-family: monospace; font-size: 13px; line-height: 22px; padding: 12px; }}
</style></head><body>
<div class="wrap"><div class="gutter">{gutter}</div><textarea>{long_code}</textarea></div>
</body></html>""",
        encoding="utf-8",
    )
    broken_proc = subprocess.run(
        [sys.executable, str(BROWSER_CHECK), str(ws), json.dumps({"entry": "broken.html"})],
        capture_output=True, text=True, check=False,
    )
    assert broken_proc.returncode == 0, broken_proc.stderr
    broken_report = json.loads(broken_proc.stdout.strip().splitlines()[-1])
    assert broken_report["passed"] is False
    assert any(item["code"] == "black_void" for item in broken_report["editor_layout_issues"])

    # 2. Fixed bounded scrolling layout.
    (site / "fixed.html").write_text(
        f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><style>
.wrap {{ display: flex; height: 340px; background: #0f172a; color: #e2e8f0; align-items: stretch; overflow: hidden; }}
.gutter {{ width: 38px; height: 100%; overflow: hidden; padding: 12px 6px; font-family: monospace; font-size: 13px; line-height: 22px; white-space: pre; box-sizing: border-box; }}
textarea {{ flex: 1; height: 100%; overflow-y: auto; background: #0f172a; color: #e2e8f0; border: 0; font-family: monospace; font-size: 13px; line-height: 22px; padding: 12px; box-sizing: border-box; }}
</style></head><body>
<div class="wrap"><div class="gutter">{gutter}</div><textarea>{long_code}</textarea></div>
</body></html>""",
        encoding="utf-8",
    )
    fixed_proc = subprocess.run(
        [sys.executable, str(BROWSER_CHECK), str(ws), json.dumps({"entry": "fixed.html"})],
        capture_output=True, text=True, check=False,
    )
    assert fixed_proc.returncode == 0, fixed_proc.stderr
    fixed_report = json.loads(fixed_proc.stdout.strip().splitlines()[-1])
    assert fixed_report["editor_layout_issues"] == []
    assert fixed_report["passed"] is True
