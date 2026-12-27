"""End-to-end API, Alembic migration, scoring, isolation and analytics tests for Jupyter experiment labs."""
from __future__ import annotations

from copy import deepcopy
import os
from pathlib import Path
import subprocess
import sys

from sqlalchemy import inspect as sa_inspect
from sqlalchemy import create_engine

from app.course_publication import _import_lesson
from app.experiment_catalog import CHAPTER_EXPERIMENTS, course_has_experiment, resolve_experiment_spec
from app.models import TenantMember
from lesson_fixtures import lesson_document
from test_m1 import error, ok, setup, student, teacher


def _publish_chapter(app, teacher_member_id, scene, chapter_no, title, extra_scenes=(), version="v1"):
    doc = lesson_document(scene)
    doc["course"]["id"] = f"course_ch{chapter_no}"
    doc["course"]["title"] = f"第{chapter_no}章 · {title}"
    doc["course"]["subject"] = "经济数据挖掘与分析"
    doc["course"]["scenes"] = [scene, *extra_scenes]
    doc["course"]["revision"] = version
    doc["version"] = version
    doc["sections"][0]["title"] = "本章实验"
    with app.state.session_factory() as db:
        _import_lesson(db, db.get(TenantMember, teacher_member_id), doc)
        db.commit()
    return doc


def test_real_alembic_upgrade_creates_experiment_tables(tmp_path):
    db_file = tmp_path / "alembic_exp.db"
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_file.as_posix()}"}
    backend_dir = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(backend_dir),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    engine = create_engine(f"sqlite:///{db_file.as_posix()}")
    try:
        tables = set(sa_inspect(engine).get_table_names())
        assert "experiment_notebook_state" in tables
        assert "experiment_submission" in tables
    finally:
        engine.dispose()


def test_all_eight_chapters_resolve_with_runnable_cells_and_checkpoints():
    titles = (
        "数字经济时代的经济学研究新范式",
        "现代经济研究的工具链与可复现体系",
        "多源经济数据的采集、整合与特征构造",
        "高维回归、降维与可解释预测",
        "从信息不对称到神经网络",
        "经济时间序列与宏观动态预测",
        "文本挖掘：叙事经济学的量化",
        "经济网络分析与系统性风险",
    )
    assert set(CHAPTER_EXPERIMENTS.keys()) == set(range(1, 9))
    for no, title in enumerate(titles, 1):
        spec = resolve_experiment_spec(course_title=f"第{no}章 · {title}")
        assert spec["chapter_no"] == no
        req_cells = [c for c in spec["cells"] if c["cell_type"] == "code" and c["required"]]
        assert len(req_cells) >= 4
        assert len(spec["checkpoints"]) == 4
        assert course_has_experiment({"course": {"title": f"第{no}章 · {title}"}, "sections": []}) is True


def test_student_notebook_lifecycle_teacher_preview_isolation_and_analytics(setup):
    app, settings, admin, factory = setup
    instructor, teacher_info = teacher(admin, factory)
    stu1, m1 = student(admin, factory, number="202401", name="王小明")
    stu2, m2 = student(admin, factory, number="202402", name="陈思雨")
    cls1 = ok(instructor.write("/classrooms", {"name": "数经2401"}))
    cls2 = ok(instructor.write("/classrooms", {"name": "数经2402"}))
    for stu in (stu1, stu2):
        ok(stu.write("/classroom-join-requests", {"join_code": cls1["join_code"]}))
    ok(stu1.write("/classroom-join-requests", {"join_code": cls2["join_code"]}))

    scene1 = "banji:" + cls1["id"]
    scene2 = "banji:" + cls2["id"]
    _publish_chapter(app, teacher_info["member_id"], scene1, 4, "高维回归、降维与可解释预测", extra_scenes=(scene2, "gongkai"))
    _publish_chapter(app, teacher_info["member_id"], scene1, 8, "经济网络分析与系统性风险")

    # Main analytics detects experiments capability
    main_analytics = ok(instructor.get(f"/classrooms/{cls1['id']}/learning-analytics"))
    assert main_analytics["capabilities"]["experiments"] is True

    # Teacher preview loads chapter 4 starter notebook cleanly, cannot submit, writes 0 student rows
    preview = ok(instructor.get(
        "/experiments/workspace?course_id=course_ch4&scene=teacher-preview&version=v1"
    ))
    assert preview["mode"] == "teacher-preview"
    assert preview["can_submit"] is False
    assert preview["experiment"]["chapter_no"] == 4
    error(instructor.write("/experiments/progress", {
        "course_id": "course_ch4", "scene": scene1, "version": "v1", "action": "open", "cells": [],
    }), 403)
    error(stu1.write("/experiments/progress", {
        "course_id": "course_ch4", "scene": "teacher-preview", "version": "v1", "action": "open", "cells": [],
    }), 404)

    # Student 1 loads workspace for ch4, runs all 4 required cells, passes 4/4 checkpoints, and submits
    ws = ok(stu1.get(f"/experiments/workspace?course_id=course_ch4&scene={scene1}&version=v1"))
    assert ws["mode"] == "student"
    assert ws["can_submit"] is True
    assert ws["experiment"]["chapter_no"] == 4

    ok(stu1.write("/experiments/progress", {
        "course_id": "course_ch4", "scene": scene1, "version": "v1", "action": "open", "cells": ws["cells"],
    }))
    ran_cells = deepcopy(ws["cells"])
    for cell in ran_cells:
        if cell["cell_type"] == "code":
            cell["execution_count"] = 1
            cell["status"] = "ok"
            cell["stdout"] = "5折样本外RMSE=0.91"
            cell["plots_count"] = 1
    passed_cps = [{"id": cp["id"], "passed": True, "detail": "自动核验通过"} for cp in ws["experiment"]["checkpoints"]]
    prog = ok(stu1.write("/experiments/progress", {
        "course_id": "course_ch4", "scene": scene1, "version": "v1", "action": "run",
        "cells": ran_cells, "checkpoint_results": passed_cps,
        "run_delta": 4, "success_delta": 4, "error_delta": 0,
    }))
    assert prog["state"]["progress_percent"] == 100
    assert prog["state"]["quality_tier"] == "excellent"
    assert prog["state"]["quality_score"] >= 90

    # Submit idempotently
    sub_body = {
        "course_id": "course_ch4", "scene": scene1, "version": "v1",
        "cells": ran_cells, "checkpoint_results": passed_cps,
        "run_delta": 0, "success_delta": 0, "error_delta": 0,
        "student_note": "Lasso 稀疏筛选降低了样本外 RMSE。",
        "client_event_id": "exp-submit-0001",
    }
    sub1 = ok(stu1.write("/experiments/submit", sub_body, key="exp-submit-0001"))
    sub1_replay = ok(stu1.write("/experiments/submit", sub_body, key="exp-submit-0001"))
    assert sub1["submission_no"] == sub1_replay["submission_no"] == 1
    assert sub1["quality_tier"] == "excellent"

    # Activity in another classroom or public scene must NOT leak into cls1
    ok(stu1.write("/experiments/progress", {
        "course_id": "course_ch4", "scene": scene2, "version": "v1", "action": "run",
        "cells": ran_cells[:2], "checkpoint_results": [],
        "run_delta": 1, "success_delta": 0, "error_delta": 1,
    }))
    ok(stu1.write("/experiments/progress", {
        "course_id": "course_ch4", "scene": "gongkai", "version": "v1", "action": "open", "cells": [],
    }))

    # Teacher analytics aggregates cls1 accurately
    exp_analytics = ok(instructor.get(f"/classrooms/{cls1['id']}/learning-analytics/experiments"))
    assert exp_analytics["summary"]["members"] == 2
    assert exp_analytics["summary"]["total_experiments"] == 2
    assert exp_analytics["summary"]["participants"] == 1
    assert exp_analytics["summary"]["submitted_learners"] == 1
    assert exp_analytics["summary"]["avg_quality_score"] >= 90
    assert [ch["chapter_no"] for ch in exp_analytics["chapters"]] == [4, 8]
    ch4_row = exp_analytics["chapters"][0]
    assert ch4_row["submitted_count"] == 1
    assert ch4_row["avg_progress"] == 100
    assert ch4_row["checkpoints_summary"][0]["pass_rate"] == 100

    stu1_row = next(r for r in exp_analytics["items"] if r["member_id"] == m1)
    stu2_row = next(r for r in exp_analytics["items"] if r["member_id"] == m2)
    assert stu1_row["submitted_experiments"] == 1
    assert stu1_row["quality_tier"] == "excellent"
    assert stu2_row["started_experiments"] == 0
    assert stu2_row["avg_quality_score"] is None
    assert stu2_row["quality_tier"] == "not_started"

    # Teacher inspects student 1 code & outputs detail
    detail = ok(instructor.get(
        f"/classrooms/{cls1['id']}/learning-analytics/experiments/detail?member_id={m1}&course_id=course_ch4"
    ))
    assert detail["status"] == "submitted"
    assert detail["student_note"] == "Lasso 稀疏筛选降低了样本外 RMSE。"
    assert len(detail["submissions"]) == 1
    assert any(c["cell_type"] == "code" and "5折样本外RMSE" in c["stdout"] for c in detail["cells"])

    # Another teacher cannot read cls1 experiment analytics or detail
    other_teacher, _ = teacher(admin, factory, name="other_t")
    error(other_teacher.get(f"/classrooms/{cls1['id']}/learning-analytics/experiments"), 404)
    error(stu1.get(f"/classrooms/{cls1['id']}/learning-analytics/experiments"), 403)
