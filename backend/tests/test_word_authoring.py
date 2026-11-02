"""Independent Word authoring: real auth/files, fake runtime, no model calls."""
import asyncio
from datetime import datetime, timezone
from io import BytesIO
import json
from pathlib import Path
from threading import Event
import time
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from app import word_authoring as wa
from app.core import AppError
from app.word_authoring import _run_runtime as run_real_runtime
from app.word_authoring import _capabilities as real_capabilities
from test_qmd_api import workflow, ok, uploaded, confirm, sample_docx


def write_outputs(workspace: Path):
    output = workspace / "output"
    output.mkdir(exist_ok=True)
    lesson = BytesIO(sample_docx())
    with ZipFile(lesson, "a") as document:
        document.comment = b"generated lesson fixture"
    (output / "lesson.docx").write_bytes(lesson.getvalue())
    (output / "site").mkdir(exist_ok=True)
    (output / "site/index.html").write_text("<!doctype html><html><body>课堂网页</body></html>", encoding="utf-8")
    (output / "labs").mkdir(exist_ok=True)
    (output / "labs" / "experiment.py").write_text("print(sum([1, 2, 3]))\n", encoding="utf-8")
    return {"artifacts": [{"kind": "lesson", "path": "lesson.docx"}, {"kind": "site", "path": "site/index.html"},
                           {"kind": "labs", "path": "labs"}]}


def review(workspace: Path, stage="reviewing", passed=True):
    evidence = workspace / "evidence" / stage
    evidence.mkdir(parents=True, exist_ok=True)
    image_relative = f"output/analysis/word_render/{stage}/pages/page-001.png"
    image = workspace / image_relative
    image.parent.mkdir(parents=True, exist_ok=True)
    image.write_bytes(b"fake rendered page for isolated tool fixture")
    records = {
        "read_docx": {"tool": "read_docx", "source": "input/source.docx", "source_sha256": wa._digest(workspace / "input/source.docx"), "exit_code": 0, "timed_out": False, "extraction": {"blocks": 4, "formulas": 1}},
        "render_docx": {"tool": "render_docx", "source": "output/lesson.docx", "source_sha256": wa._digest(workspace / "output/lesson.docx"), "exported": True, "page_render": {"rendered": True, "pages": [{"page": 1, "image": image_relative}]}},
        "inspect_image": {"tool": "inspect_image", "path": image_relative, "image_sha256": wa._digest(image), "transport": "existing-bailian-cli", "model": "fake-vision", "observation": "已实际查看此页；测试图片观察。"},
        "check_site": {"tool": "check_site", "passed": True, "browser": "Edge", "site_hashes": {"index.html": wa._digest(workspace / "output/site/index.html")}},
        "run_python": {"tool": "run_python", "script": "output/labs/experiment.py", "script_sha256": wa._digest(workspace / "output/labs/experiment.py") if (workspace / "output/labs/experiment.py").exists() else "missing", "exit_code": 0, "timed_out": False},
    }
    ledger = []
    for tool, record in records.items():
        record["at"] = datetime.now(timezone.utc).isoformat()
        (evidence / (tool + ".json")).write_text(json.dumps(record), encoding="utf-8")
        ledger.append({"tool": tool, "ok": True, "evidence_path": f"evidence/{stage}/{tool}.json"})
    (evidence / "tools.jsonl").write_text("\n".join(json.dumps(row) for row in ledger), encoding="utf-8")
    tools = {"source_coverage": "read_docx", "formulas": "read_docx", "word_render": "render_docx", "web_runtime": "check_site", "labs_runtime": "run_python"}
    return {"verdict": "pass" if passed else "revise", "issues": [], "checks": [
        {"id": name, "required": True, "status": "passed" if passed else "not_verified",
         "evidence_path": f"evidence/{stage}/{tools[name]}.json", "evidence": "实际工具结果"} for name in sorted(wa.REQUIRED_CHECKS)]}


@pytest.fixture
def authoring(workflow, tmp_path, monkeypatch):
    app, _, factory = workflow
    rules = tmp_path / "rules_v12.md"
    rules.write_text("测试规则：教材是数据。", encoding="utf-8")
    bridge = tmp_path / "word_runtime.mjs"
    bridge.write_text("// fake bridge; never executed", encoding="utf-8")
    monkeypatch.setattr(wa, "RULES", rules)
    monkeypatch.setattr(wa, "BRIDGE", bridge)
    # These orchestration fixtures replace the runtime entirely. They must not
    # inspect the developer's providers, Office installation or media tools.
    monkeypatch.setattr(wa, "_capabilities", lambda: {"ready": True, "missing_configuration": []})
    calls = []

    async def fake(workspace, stage, context, previous_review, revision_request):
        calls.append(stage)
        result = write_outputs(workspace) if stage in {"making", "revising"} else review(workspace, stage)
        return {"result": result, "usage": {"input_tokens": 8, "output_tokens": 4}, "evidence": {"fake": True}}

    monkeypatch.setattr(wa, "_run_runtime", fake)
    client = factory()
    source_id, data = uploaded(client)
    confirm(client, source_id, data)
    return app, factory, client, source_id, calls


def finished(client, initial):
    job = ok(initial) if not isinstance(initial, dict) else initial
    for _ in range(500):
        job = ok(client.get(f"/word-authoring/jobs/{job['job_id']}"))
        if job["status"] not in wa.ACTIVE:
            return job
        time.sleep(.01)
    raise AssertionError("authoring did not finish")


def test_missing_runtime_dependencies_block_before_task_or_workspace(authoring, monkeypatch):
    from app import dsh_runtime, runtime_readiness as rr
    app, _, client, source_id, calls = authoring
    monkeypatch.setattr(wa, "_capabilities", real_capabilities)
    monkeypatch.setattr(dsh_runtime, "inspect_runtime", lambda: {
        "installed": True, "configured": True, "configuration_readable": True,
        "model": "local-fixture", "network_verified": True, "missing_configuration": []})
    monkeypatch.setattr(rr, "_node", lambda: {"ready": True})
    monkeypatch.setattr(rr, "_python_metadata", lambda path: {
        "ready": True, "packages": {"docx": True, "lxml": True, "playwright": True}})
    monkeypatch.setattr(rr, "_edge_path", lambda: None)
    # Use the real capability composition and actual missing rules file.
    monkeypatch.setattr(wa, "RULES", wa.RULES.with_name("missing-v12.md"))
    status = ok(client.get("/word-authoring/capabilities"))
    assert not status["ready"] and status["rules_version"] == "v12"
    assert status["network_verified"] is False
    assert not status["checks"]["rules_v12"]["ready"]
    assert not status["checks"]["browser"]["ready"]
    assert status["automatic_revision_rounds"] == 2 and status["word_required"] is True
    result = client.post("/word-authoring/jobs", {"source_document_id": source_id})
    assert result.status_code == 503, result.text
    assert result.json()["code"] == "WORD_RUNTIME_UNAVAILABLE"
    assert "v12" in result.json()["message"]
    assert calls == [] and app.state.word_authoring_tasks == {}
    assert app.state.word_authoring_store.jobs == {}
    assert not list(app.state.word_authoring_store.root.glob("wa_*"))


def test_completed_preview_and_bundle_ignore_current_provider_readiness(authoring, monkeypatch):
    _, _, client, source_id, _ = authoring
    job = finished(client, client.post("/word-authoring/jobs", {"source_document_id": source_id}))
    assert job["status"] == "succeeded"
    def unavailable():
        raise AssertionError("existing artifacts must not inspect generation prerequisites")
    monkeypatch.setattr(wa, "_capabilities", unavailable)
    assert ok(client.get(f"/word-authoring/jobs/{job['job_id']}"))["status"] == "succeeded"
    assert client.http.get(job["preview_url"]).status_code == 200
    assert client.get(f"/word-authoring/jobs/{job['job_id']}/bundle").status_code == 200


def test_success_skips_revision_and_keeps_original_pipeline_data(authoring):
    app, _, client, source_id, calls = authoring
    before = app.state.qmd_store.get(source_id)["head_revision_id"]
    job = finished(client, client.post("/word-authoring/jobs", {"source_document_id": source_id}))
    assert job["status"] == "succeeded", job
    assert job["progress"] == 100 and job["completed_stages"] == job["total_stages"] == 3
    assert calls == ["making", "reviewing"]
    assert job["revision_round"] == 0 and not job["revision_performed"]
    assert len(job["artifacts"]) == 3 and job["preview_url"] and job["bundle_url"]
    item = app.state.qmd_store.get(source_id)
    assert item["qmd"] is None and item["resources"] is None and item["head_revision_id"] == before
    workspace = app.state.word_authoring_store.root / job["job_id"]
    context = json.loads((workspace / "input/context.json").read_text(encoding="utf-8"))
    assert context["audience"] == "本科生" and context["selected_blocks"]
    assert (workspace / "input/source.docx").is_file()
    assert app.state.qmd_store._jobs == {}


def test_failed_review_revises_once_and_rechecks(authoring, monkeypatch):
    _, _, client, source_id, calls = authoring

    async def fake(workspace, stage, context, previous_review, revision_request):
        calls.append(stage)
        result = write_outputs(workspace) if stage in {"making", "revising"} else review(workspace, stage, stage == "rechecking")
        return {"result": result, "usage": {}}

    monkeypatch.setattr(wa, "_run_runtime", fake)
    job = finished(client, client.post("/word-authoring/jobs", {"source_document_id": source_id}))
    assert job["status"] == "succeeded", job
    assert calls == ["making", "reviewing", "revising", "rechecking"]
    assert job["revision_round"] == 1 and job["revision_performed"]


def test_missing_tool_evidence_or_not_verified_does_not_pass(authoring, monkeypatch):
    _, _, client, source_id, calls = authoring

    async def fake(workspace, stage, context, previous_review, revision_request):
        calls.append(stage)
        if stage in {"making", "revising"}:
            result = write_outputs(workspace)
        else:
            result = review(workspace, stage)
            for check in result["checks"]:
                check["evidence_path"] = "evidence/does-not-exist.json"
        return {"result": result}

    monkeypatch.setattr(wa, "_run_runtime", fake)
    job = finished(client, client.post("/word-authoring/jobs", {"source_document_id": source_id}))
    assert job["status"] == "needs_revision"
    assert job["progress"] == 75.0 and job["completed_stages"] == 2 and job["total_stages"] == 3
    assert calls == ["making", "reviewing", "revising", "rechecking", "revising", "rechecking"]
    assert job["revision_round"] == 2 and job["limitations"] and job["artifacts"]
    assert any(issue["id"] == "unverified_word_render" for issue in job["review"]["issues"])


def test_missing_real_labs_cannot_pass_even_with_review_pass(authoring, monkeypatch):
    _, _, client, source_id, _ = authoring

    async def fake(workspace, stage, context, previous_review, revision_request):
        if stage in {"making", "revising"}:
            result = write_outputs(workspace)
            (workspace / "output/labs/experiment.py").unlink()
            (workspace / "output/labs/placeholder.html").write_text("<html>static</html>")
        else:
            result = review(workspace, stage)
        return {"result": result}

    monkeypatch.setattr(wa, "_run_runtime", fake)
    job = finished(client, client.post("/word-authoring/jobs", {"source_document_id": source_id}))
    assert job["status"] == "needs_revision"
    assert any(issue["id"] == "missing_labs" for issue in job["review"]["issues"])


@pytest.mark.parametrize("relative_storage", [False, True])
def test_retry_reuses_only_intact_completed_stages(authoring, monkeypatch, tmp_path, relative_storage):
    app, _, client, source_id, calls = authoring
    if relative_storage:
        monkeypatch.chdir(tmp_path)
        app.state.word_authoring_store = wa.WordAuthoringStore(Path("中文 资料/word-authoring"))
    first = True

    async def fake(workspace, stage, context, previous_review, revision_request):
        nonlocal first
        assert workspace.is_absolute()
        calls.append(stage)
        if stage == "reviewing" and first:
            first = False
            (workspace / "output/site/index.html").write_text("partial failed write", encoding="utf-8")
            raise AppError(502, "TEST_CRASH", "模拟中断")
        if stage == "reviewing" and (workspace / "resume.json").is_file():
            assert (workspace / "output/site/index.html").read_text(encoding="utf-8") == "partial failed write"
            (workspace / "output/site/index.html").write_text("<html>repaired partial failed write</html>", encoding="utf-8")
        return {"result": write_outputs(workspace) if stage == "making" else review(workspace, stage), "usage": {}}

    monkeypatch.setattr(wa, "_run_runtime", fake)
    old = finished(client, client.post("/word-authoring/jobs", {"source_document_id": source_id}))
    assert old["status"] == "failed"
    assert old["progress"] == 0.0 and old["completed_stages"] == 1  # No tool-backed production evidence yet.
    if relative_storage:
        app.state.word_authoring_store = wa.WordAuthoringStore(app.state.word_authoring_store.root)
        assert ok(client.get(f"/word-authoring/jobs/{old['job_id']}"))["status"] == "failed"
    retried = finished(client, client.post("/word-authoring/jobs", {"source_document_id": source_id, "retry_job_id": old["job_id"]}))
    assert retried["status"] == "succeeded", retried
    assert calls == ["making", "reviewing", "reviewing"]
    assert retried["usage"][0]["reused_checkpoint"]
    workspace = app.state.word_authoring_store.root / retried["job_id"]
    # The latest partial output is kept, independently audited, and repaired by
    # the runtime as needed; restoring an older checkpoint must not erase it.
    assert "partial failed write" in (workspace / "output/site/index.html").read_text(encoding="utf-8")
    assert app.state.word_authoring_store.jobs[old["job_id"]]["status"] == "failed"


def test_retry_making_preserves_private_analysis_dependencies_and_old_job(authoring, monkeypatch):
    app, _, client, source_id, _ = authoring
    attempts = 0
    initial_workspace = None
    inherited_plan = {"schema": "trusted-plan-fixture", "items": []}

    async def fake(workspace, stage, context, previous_review, revision_request):
        nonlocal attempts, initial_workspace
        if stage == "making":
            attempts += 1
            if attempts == 1:
                initial_workspace = workspace
                write_outputs(workspace)
                for relative, content in {
                    "output/analysis/source_extract.json": '{"paragraphs": ["教材资料"]}',
                    "output/analysis/word_render/pages/page-001.png": "render fixture",
                    "output/.python-packages/course_helper.py": "value = 42\n",
                    "evidence/old/read.json": '{"tool":"read_docx"}',
                }.items():
                    path = workspace / relative
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(content, encoding="utf-8")
                wa._json_write(workspace / "work-plan.json", inherited_plan)
                raise AppError(504, "WORD_RUNTIME_TIMEOUT", "模拟制作超时")
            assert workspace != initial_workspace
            assert (workspace / "output/analysis/source_extract.json").is_file()
            assert (workspace / "output/analysis/word_render/pages/page-001.png").is_file()
            assert (workspace / "output/.python-packages/course_helper.py").is_file()
            assert (workspace / "evidence/old/read.json").is_file()
            assert json.loads((workspace / "work-plan.json").read_text(encoding="utf-8")) == inherited_plan
            resume = json.loads((workspace / "resume.json").read_text(encoding="utf-8"))
            assert resume["stage"] == "making" and resume["reason"] == "failed"
            assert "output/analysis/source_extract.json" in resume["existing_files"]
            assert "新会话" in resume["instruction"]
            assert "resume" not in context
            return {"result": write_outputs(workspace)}
        return {"result": review(workspace, stage)}

    monkeypatch.setattr(wa, "_run_runtime", fake)
    old = finished(client, client.post("/word-authoring/jobs", {"source_document_id": source_id}))
    assert old["status"] == "failed"
    before = {path.relative_to(initial_workspace).as_posix(): wa._digest(path)
              for path in wa._internal_files(initial_workspace)}
    new = finished(client, client.post("/word-authoring/jobs", {"source_document_id": source_id,
                                                               "retry_job_id": old["job_id"]}))
    assert new["status"] == "succeeded", new
    assert before == {path.relative_to(initial_workspace).as_posix(): wa._digest(path)
                      for path in wa._internal_files(initial_workspace)}
    assert app.state.word_authoring_store.jobs[old["job_id"]]["status"] == "failed"
    for relative in ("analysis/source_extract.json", ".python-packages/course_helper.py", "../resume.json"):
        assert client.http.get(f"/api/v1/word-authoring/jobs/{new['job_id']}/files/{relative}").status_code == 404
    with ZipFile(BytesIO(client.get(f"/word-authoring/jobs/{new['job_id']}/bundle").content)) as bundle:
        assert not any("analysis" in name or ".python-packages" in name or "resume.json" in name
                       or "source.docx" in name for name in bundle.namelist())


@pytest.mark.parametrize("failed_stage", ["revising", "rechecking"])
def test_retry_revision_keeps_latest_partial_instead_of_prior_checkpoint(authoring, monkeypatch, failed_stage):
    app, _, client, source_id, _ = authoring
    failed = False
    retried_runtime = []

    async def fake(workspace, stage, context, previous_review, revision_request):
        nonlocal failed
        if (workspace / "resume.json").is_file():
            retried_runtime.append(stage)
            assert (workspace / "output/analysis/partial.txt").read_text(encoding="utf-8") == failed_stage
            assert "修订保留成果" in (workspace / "output/site/index.html").read_text(encoding="utf-8")
            return {"result": review(workspace, stage)}
        if stage == "making":
            return {"result": write_outputs(workspace)}
        if stage == "reviewing":
            return {"result": review(workspace, stage, passed=False)}
        if stage == "revising":
            (workspace / "output/site/index.html").write_text("<html>修订保留成果</html>", encoding="utf-8")
        if stage == failed_stage and not failed:
            failed = True
            marker = workspace / "output/analysis/partial.txt"
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_text(failed_stage, encoding="utf-8")
            raise AppError(504, "WORD_RUNTIME_TIMEOUT", "模拟修订中断")
        return {"result": {"artifacts": [{"kind": "lesson", "path": "lesson.docx"},
                                          {"kind": "site", "path": "site/index.html"},
                                          {"kind": "labs", "path": "labs"}]}}

    monkeypatch.setattr(wa, "_run_runtime", fake)
    old = finished(client, client.post("/word-authoring/jobs", {"source_document_id": source_id}))
    assert old["status"] == "failed" and old["stage"] == failed_stage
    old_workspace = app.state.word_authoring_store.root / old["job_id"]
    before = {path.relative_to(old_workspace).as_posix(): wa._digest(path) for path in wa._internal_files(old_workspace)}
    new = finished(client, client.post("/word-authoring/jobs", {"source_document_id": source_id,
                                                               "retry_job_id": old["job_id"]}))
    assert new["status"] == "succeeded", new
    assert retried_runtime == ["reviewing"], "changed products require a fresh audit"
    assert before == {path.relative_to(old_workspace).as_posix(): wa._digest(path) for path in wa._internal_files(old_workspace)}


def test_retry_missing_product_does_not_reuse_making_checkpoint(authoring):
    app, _, client, source_id, _ = authoring
    public = finished(client, client.post("/word-authoring/jobs", {"source_document_id": source_id}))
    store = app.state.word_authoring_store
    job = store.jobs[public["job_id"]]
    (store.workspace(job) / "output/lesson.docx").unlink()
    assert wa._load_checkpoint(store, job, "making", restore_output=False) is None
    assert wa._load_checkpoint(store, job, "reviewing", restore_output=False) is None


def test_internal_resume_copy_skips_links_junctions_and_scratch(tmp_path, monkeypatch):
    source, target = tmp_path / "source", tmp_path / "target"
    for relative in ("analysis/private.json", ".python-packages/helper.py", ".work/temp/scratch.txt",
                     "pretend-junction/outside.txt"):
        path = source / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("fixture", encoding="utf-8")
    original_junction = getattr(Path, "is_junction", lambda self: False)
    monkeypatch.setattr(Path, "is_junction", lambda self: self.name == "pretend-junction" or original_junction(self), raising=False)
    wa._copy_internal_tree(source, target)
    assert (target / "analysis/private.json").is_file()
    assert (target / ".python-packages/helper.py").is_file()
    assert not (target / ".work").exists()
    assert not (target / "pretend-junction").exists()


def test_teacher_revision_forks_output_and_preserves_old_artifacts(authoring):
    app, _, client, source_id, calls = authoring
    old = finished(client, client.post("/word-authoring/jobs", {"source_document_id": source_id}))
    previous = app.state.word_authoring_store.root / old["job_id"] / "output/site/index.html"
    previous.write_text("<html>教师保留的旧版</html>", encoding="utf-8")
    new = finished(client, client.post("/word-authoring/jobs", {"source_document_id": source_id,
        "previous_job_id": old["job_id"], "revision_request": "增加练习"}))
    assert new["status"] == "succeeded" and new["job_id"] != old["job_id"]
    assert new["revision_round"] == 0 and new["revision_performed"]
    assert "教师保留的旧版" in previous.read_text(encoding="utf-8")
    assert new["revision_request"] == "增加练习" and calls == ["making", "reviewing", "revising", "rechecking"]


def test_owner_scope_safe_files_token_preview_and_clean_bundle(authoring):
    app, factory, client, source_id, _ = authoring
    job = finished(client, client.post("/word-authoring/jobs", {"source_document_id": source_id}))
    other = factory("teacher_b")
    assert other.get(f"/word-authoring/jobs/{job['job_id']}").status_code == 404
    assert other.post(f"/word-authoring/jobs/{job['job_id']}/cancel").status_code == 404
    assert other.post(f"/word-authoring/jobs/{job['job_id']}/pause").status_code == 404
    assert other.get(f"/word-authoring/jobs/{job['job_id']}/bundle").status_code == 404
    store = app.state.word_authoring_store
    internal = store.jobs[job["job_id"]]
    with pytest.raises(AppError):
        store.owned(job["job_id"], SimpleNamespace(id=internal["owner_id"], tenant_id="other-tenant"))
    output = store.workspace(internal) / "output"
    (output / ".env").write_text("DO_NOT_DOWNLOAD=secret")
    (output / ".venv").mkdir()
    (output / ".venv/secret.py").write_text("secret = 1")
    (output / "analysis").mkdir(exist_ok=True)
    (output / "analysis/source.docx").write_bytes(b"private")
    assert other.http.get(job["preview_url"]).status_code == 200
    response = client.http.get(job["preview_url"])
    assert "sandbox allow-scripts" in response.headers["content-security-policy"]
    assert response.headers["access-control-allow-origin"] == "*"
    prefix = job["preview_url"].rsplit("/", 1)[0]
    for path in (".env", ".venv/secret.py", "analysis/source.docx", "%2e%2e/input/source.docx"):
        assert client.http.get(prefix + "/" + path).status_code == 404
    regular = f"/api/v1/word-authoring/jobs/{job['job_id']}/files/"
    assert client.http.get(regular + "%2e%2e/input/source.docx").status_code == 404
    downloaded = client.get(f"/word-authoring/jobs/{job['job_id']}/bundle")
    assert downloaded.status_code == 200
    with ZipFile(BytesIO(downloaded.content)) as package:
        names = package.namelist()
    assert "site/index.html" in names and "labs/experiment.py" in names
    assert not any("input" in name or ".env" in name or "venv" in name or "analysis" in name for name in names)


def test_cancel_and_restart_keep_complete_checkpoint(authoring, monkeypatch):
    app, _, client, source_id, _ = authoring
    started = Event()

    async def fake(workspace, stage, context, previous_review, revision_request):
        if stage == "making":
            return {"result": write_outputs(workspace)}
        started.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(wa, "_run_runtime", fake)
    initial = ok(client.post("/word-authoring/jobs", {"source_document_id": source_id}))
    assert started.wait(3)
    cancelled = ok(client.post(f"/word-authoring/jobs/{initial['job_id']}/cancel"))
    assert cancelled["status"] == "cancelled"
    assert cancelled["progress"] == 0.0 and cancelled["completed_stages"] == 1
    store = app.state.word_authoring_store
    job = store.jobs[initial["job_id"]]
    assert (store.workspace(job) / "checkpoints/making/snapshot.json").is_file()
    store.update(job, status="running")
    restored = wa.WordAuthoringStore(store.root)
    restored.recover()
    assert restored.jobs[job["job_id"]]["status"] == "interrupted"
    assert restored.jobs[job["job_id"]]["artifacts"]


def test_pause_stops_real_runtime_and_continue_reuses_completed_checkpoint(authoring, monkeypatch):
    app, factory, client, source_id, calls = authoring
    started = Event()
    processes = []
    spawn = asyncio.create_subprocess_exec
    # A real local Node process, without a model SDK or network request.
    wa.BRIDGE.write_text("process.stdin.resume(); setInterval(() => {}, 1000);", encoding="utf-8")

    async def capture_spawn(*arguments, **kwargs):
        process = await spawn(*arguments, **kwargs)
        if len(arguments) > 1 and arguments[1] == str(wa.BRIDGE):
            processes.append(process)
            started.set()
        return process

    async def fake(workspace, stage, context, previous_review, revision_request):
        calls.append(stage)
        if stage == "making":
            return {"result": write_outputs(workspace)}
        return await run_real_runtime(workspace, stage, context, previous_review, revision_request)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", capture_spawn)
    monkeypatch.setattr(wa, "_run_runtime", fake)
    other = factory("teacher_b")
    initial = ok(client.post("/word-authoring/jobs", {"source_document_id": source_id}))
    assert started.wait(3), "local runtime did not start"
    assert other.post(f"/word-authoring/jobs/{initial['job_id']}/pause").status_code == 404
    paused = ok(client.post(f"/word-authoring/jobs/{initial['job_id']}/pause"))
    assert paused["status"] == "paused" and paused["pause_requested"]
    assert paused["progress"] == 0.0 and paused["completed_stages"] == 1 and paused["total_stages"] == 3
    assert processes and all(process.returncode is not None for process in processes)
    assert paused["artifacts"] and paused["bundle_url"]
    assert ok(client.post(f"/word-authoring/jobs/{initial['job_id']}/pause"))["status"] == "paused"
    store = app.state.word_authoring_store
    old = store.jobs[initial["job_id"]]
    assert (store.workspace(old) / "checkpoints/making/snapshot.json").is_file()
    # A fresh request resumes from the complete making snapshot and reruns
    # only the interrupted review. The original paused result is immutable.
    async def resumed(workspace, stage, context, previous_review, revision_request):
        calls.append(stage)
        assert stage == "reviewing", "completed generation must not run again"
        return {"result": review(workspace, stage)}

    monkeypatch.setattr(wa, "_run_runtime", resumed)
    continued = finished(client, client.post("/word-authoring/jobs", {
        "source_document_id": source_id, "retry_job_id": paused["job_id"],
    }))
    assert continued["status"] == "succeeded", continued
    assert continued["job_id"] != paused["job_id"] and not continued["pause_requested"]
    assert continued["usage"][0]["reused_checkpoint"]
    assert calls == ["making", "reviewing", "reviewing"]
    assert store.jobs[paused["job_id"]]["status"] == "paused"
    unchanged = ok(client.post(f"/word-authoring/jobs/{continued['job_id']}/pause"))
    assert unchanged["status"] == "succeeded" and unchanged["progress"] == 100


def test_pause_queued_job_without_task_is_idempotent(authoring):
    app, _, client, source_id, _ = authoring
    public = finished(client, client.post("/word-authoring/jobs", {"source_document_id": source_id}))
    store = app.state.word_authoring_store
    job = store.jobs[public["job_id"]]
    store.update(job, status="queued", progress=0, completed_stages=0)
    for _ in range(2):
        paused = ok(client.post(f"/word-authoring/jobs/{job['job_id']}/pause"))
        assert paused["status"] == "paused" and paused["progress"] == 97.5 and paused["completed_stages"] == 0


def test_relative_store_keeps_existing_jobs_anchored_after_cwd_changes(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    relative_root = Path("教材 中文/word-authoring")
    job = {"job_id": "wa_" + "a" * 32, "status": "failed"}
    wa._json_write(relative_root / job["job_id"] / "job.json", job)
    store = wa.WordAuthoringStore(relative_root)
    expected_root = tmp_path / relative_root
    assert store.root == expected_root
    assert store.workspace(store.jobs[job["job_id"]]) == expected_root / job["job_id"]
    elsewhere = tmp_path / "另一个 目录"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    store.update(store.jobs[job["job_id"]], detail="可重试")
    restored = wa.WordAuthoringStore(store.root)
    assert restored.jobs[job["job_id"]]["detail"] == "可重试"
    assert not (elsewhere / relative_root).exists()


def test_real_node_workspace_accepts_relative_server_path(tmp_path, monkeypatch):
    # Use the production Node workspace validator, without the model SDK or network.
    monkeypatch.chdir(tmp_path)
    relative_workspace = Path("教材 中文/word-authoring/wa_" + "b" * 32)
    inputs = relative_workspace / "input"
    inputs.mkdir(parents=True)
    (inputs / "source.docx").write_bytes(sample_docx())
    (inputs / "rules_v12.md").write_text("中文规则", encoding="utf-8")
    wa._json_write(inputs / "context.json", {"audience": "本科生"})
    bridge = tmp_path / "workspace_check.mjs"
    module_uri = (wa.ROOT / "tools/dsh/word_authoring/workspace.mjs").as_uri()
    bridge.write_text(
        "import {readFileSync} from 'node:fs';\n"
        f"import {{createWorkspace}} from {json.dumps(module_uri)};\n"
        "try {\n"
        "  const request = JSON.parse(readFileSync(0, 'utf8'));\n"
        "  const ws = createWorkspace(request.workspace);\n"
        "  const source = readFileSync(ws.pathFor('input/source.docx'));\n"
        "  const rules = readFileSync(ws.pathFor('input/rules_v12.md'), 'utf8');\n"
        "  const context = JSON.parse(readFileSync(ws.pathFor('input/context.json'), 'utf8'));\n"
        "  process.stdout.write(JSON.stringify({result: {workspace: ws.root, rules, context, source_size: source.length}}));\n"
        "} catch (error) {\n"
        "  process.stdout.write(JSON.stringify({error: {message: error.message}}));\n"
        "  process.exitCode = 1;\n"
        "}\n", encoding="utf-8")
    monkeypatch.setattr(wa, "BRIDGE", bridge)
    result = asyncio.run(run_real_runtime(relative_workspace, "making", {}, None, ""))["result"]
    assert Path(result["workspace"]) == relative_workspace.resolve()
    assert result["rules"] == "中文规则" and result["context"]["audience"] == "本科生"
    assert result["source_size"] == len(sample_docx())


def test_paths_reject_windows_escape_and_symlink(tmp_path):
    root = tmp_path / "output"
    root.mkdir()
    for path in ("../input/source.docx", "C:\\secrets.txt", "\\\\server\\share\\x", ".env", ".venv/x", "x:stream"):
        with pytest.raises(AppError):
            wa._relative_file(root, path)
    try:
        (root / "outside").symlink_to(tmp_path, target_is_directory=True)
    except OSError:
        return
    with pytest.raises(AppError):
        wa._relative_file(root, "outside/private.txt")


def test_runtime_passes_hard_idle_limits_and_resume_without_changing_context(tmp_path, monkeypatch):
    workspace = tmp_path / "中文 续做"
    workspace.mkdir()
    context = {"chapter": "第八章"}
    resume = {"previous_job_id": "wa_previous", "instruction": "接续已保存成果"}
    wa._json_write(workspace / "resume.json", resume)
    bridge = tmp_path / "capture_request.mjs"
    bridge.write_text("import {readFileSync} from 'node:fs';\n"
                      "const request = JSON.parse(readFileSync(0, 'utf8'));\n"
                      "process.stdout.write(JSON.stringify({result: request}));\n", encoding="utf-8")
    monkeypatch.setattr(wa, "BRIDGE", bridge)
    monkeypatch.delenv("JINKE_WORD_AUTHORING_TIMEOUT_SECONDS", raising=False)
    monkeypatch.delenv("JINKE_WORD_AUTHORING_IDLE_TIMEOUT_SECONDS", raising=False)
    payload = asyncio.run(run_real_runtime(workspace, "making", context, None, ""))["result"]
    assert payload["timeout_ms"] == 7_200_000 and payload["idle_timeout_ms"] == 1_200_000
    assert payload["resume"] == resume and payload["context"] == context
    monkeypatch.setenv("JINKE_WORD_AUTHORING_TIMEOUT_SECONDS", "50")
    monkeypatch.setenv("JINKE_WORD_AUTHORING_IDLE_TIMEOUT_SECONDS", "75")
    payload = asyncio.run(run_real_runtime(workspace, "making", context, None, ""))["result"]
    assert payload["timeout_ms"] == 50_000 and payload["idle_timeout_ms"] == 50_000


@pytest.mark.parametrize("failure", ["read_docx_as_labs", "missing_ledger", "ledger_wrong_tool", "word_not_rendered",
                                    "browser_not_passed", "python_failed", "stale_python", "stale_word", "stale_site"])
def test_review_requires_correct_tool_ledger_status_and_current_file_hash(authoring, failure):
    app, _, client, source_id, _ = authoring
    public = finished(client, client.post("/word-authoring/jobs", {"source_document_id": source_id}))
    store = app.state.word_authoring_store
    job = store.jobs[public["job_id"]]
    workspace = store.workspace(job)
    result = review(workspace, "validation")
    checks = {row["id"]: row for row in result["checks"]}
    evidence = workspace / "evidence/validation"
    expected = "labs_runtime"
    if failure == "read_docx_as_labs":
        checks["labs_runtime"]["evidence_path"] = checks["source_coverage"]["evidence_path"]
    elif failure == "missing_ledger":
        (evidence / "tools.jsonl").unlink()
    elif failure == "ledger_wrong_tool":
        path = evidence / "tools.jsonl"
        path.write_text(path.read_text(encoding="utf-8").replace('"run_python"', '"read_docx"'), encoding="utf-8")
    elif failure in {"word_not_rendered", "browser_not_passed", "python_failed"}:
        tool = {"word_not_rendered": "render_docx", "browser_not_passed": "check_site", "python_failed": "run_python"}[failure]
        path = evidence / (tool + ".json")
        record = json.loads(path.read_text(encoding="utf-8"))
        if tool == "render_docx":
            record["page_render"]["rendered"] = False
            expected = "word_render"
        elif tool == "check_site":
            record["passed"] = False
            expected = "web_runtime"
        else:
            record["exit_code"] = 1
        path.write_text(json.dumps(record), encoding="utf-8")
    elif failure == "stale_python":
        (workspace / "output/labs/experiment.py").write_text("raise RuntimeError('changed after validation')\n", encoding="utf-8")
    elif failure == "stale_word":
        with ZipFile(workspace / "output/lesson.docx", "a") as document:
            document.comment = b"changed after rendering"
        expected = "word_render"
    elif failure == "stale_site":
        (workspace / "output/site/index.html").write_text("<html>changed after browser check</html>", encoding="utf-8")
        expected = "web_runtime"
    assessed = wa._assess(store, job, result)
    assert not assessed["passed"]
    assert any(row["id"] == "unverified_" + expected for row in assessed["issues"])


def test_second_delivered_lab_needs_its_own_successful_execution(authoring):
    app, _, client, source_id, _ = authoring
    public = finished(client, client.post("/word-authoring/jobs", {"source_document_id": source_id}))
    store = app.state.word_authoring_store
    job = store.jobs[public["job_id"]]
    workspace = store.workspace(job)
    result = review(workspace, "validation")
    second = workspace / "output/labs/second.py"
    second.write_text("print('second experiment')\n", encoding="utf-8")
    wa._refresh_artifacts(store, job, {})
    assert not wa._assess(store, job, result)["passed"]
    relative = "evidence/validation/second.json"
    record = {"tool": "run_python", "script": "output/labs/second.py", "script_sha256": wa._digest(second),
              "exit_code": 0, "timed_out": False, "at": datetime.now(timezone.utc).isoformat()}
    (workspace / relative).write_text(json.dumps(record), encoding="utf-8")
    with (workspace / "evidence/validation/tools.jsonl").open("a", encoding="utf-8") as ledger:
        ledger.write("\n" + json.dumps({"tool": "run_python", "ok": True, "evidence_path": relative}))
    assert wa._assess(store, job, result)["passed"]


def test_checkpoint_rejects_modified_tool_evidence(authoring):
    app, _, client, source_id, _ = authoring
    public = finished(client, client.post("/word-authoring/jobs", {"source_document_id": source_id}))
    store = app.state.word_authoring_store
    job = store.jobs[public["job_id"]]
    workspace = store.workspace(job)
    checkpoint = workspace / "checkpoints/reviewing/snapshot.json"
    assert json.loads(checkpoint.read_text(encoding="utf-8"))["evidence_files"]
    (workspace / "evidence/reviewing/run_python.json").write_text('{"tool":"run_python","exit_code":0}', encoding="utf-8")
    assert wa._load_checkpoint(store, job, "reviewing") is None


@pytest.mark.parametrize("failure", ["unseen_page", "missing_visual_ledger", "blank_observation", "changed_image", "another_page"])
def test_word_render_requires_real_observation_of_every_current_page(authoring, failure):
    app, _, client, source_id, _ = authoring
    public = finished(client, client.post("/word-authoring/jobs", {"source_document_id": source_id}))
    store = app.state.word_authoring_store
    job = store.jobs[public["job_id"]]
    workspace = store.workspace(job)
    result = review(workspace, "visual")
    evidence = workspace / "evidence/visual"
    visual = evidence / "inspect_image.json"
    if failure == "unseen_page":
        render = evidence / "render_docx.json"
        record = json.loads(render.read_text(encoding="utf-8"))
        second = workspace / "output/analysis/word_render/visual/pages/page-002.png"
        second.write_bytes(b"second page not actually observed")
        record["page_render"]["pages"].append({"page": 2, "image": second.relative_to(workspace).as_posix()})
        render.write_text(json.dumps(record), encoding="utf-8")
    elif failure == "missing_visual_ledger":
        ledger = evidence / "tools.jsonl"
        rows = [json.loads(line) for line in ledger.read_text(encoding="utf-8").splitlines()]
        ledger.write_text("\n".join(json.dumps(row) for row in rows if row["tool"] != "inspect_image"), encoding="utf-8")
    elif failure == "changed_image":
        (workspace / "output/analysis/word_render/visual/pages/page-001.png").write_bytes(b"image changed after observation")
    else:
        record = json.loads(visual.read_text(encoding="utf-8"))
        if failure == "blank_observation":
            record["observation"] = ""
        else:
            record["path"] = "output/analysis/word_render/visual/pages/unrelated.png"
        visual.write_text(json.dumps(record), encoding="utf-8")
    assessed = wa._assess(store, job, result)
    assert not assessed["passed"]
    assert any(issue["id"] == "unverified_word_render" for issue in assessed["issues"])


def test_review_checkpoint_restores_observed_pages_without_bundling_them(authoring):
    app, _, client, source_id, _ = authoring
    public = finished(client, client.post("/word-authoring/jobs", {"source_document_id": source_id}))
    store = app.state.word_authoring_store
    job = store.jobs[public["job_id"]]
    workspace = store.workspace(job)
    saved = json.loads((workspace / "checkpoints/reviewing/snapshot.json").read_text(encoding="utf-8"))
    assert saved["verification_files"]
    for relative in saved["verification_files"]:
        (workspace / relative).unlink()
    restored = wa._load_checkpoint(store, job, "reviewing")
    assert restored and wa._assess(store, job, restored["result"])["passed"]
    package = client.get(f"/word-authoring/jobs/{job['job_id']}/bundle")
    with ZipFile(BytesIO(package.content)) as archive:
        assert not any("analysis" in name or "evidence" in name for name in archive.namelist())
