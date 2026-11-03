"""Behavioral checks for the engineering tools, using only synthetic workspaces."""
from __future__ import annotations

from argparse import Namespace
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

from tools import jinke_verify as verify
from tools.verification import browser_smoke


@pytest.mark.parametrize("suffix", [".env", ".json"])
def test_postgresql_acceptance_loads_config_without_optional_dotenv(tmp_path, monkeypatch, suffix):
    import builtins
    import os
    from tools.verification import postgresql_site_acceptance as acceptance

    values = {"DATABASE_URL": "synthetic-acceptance-database", "TENANT_NAME": "合成验收"}
    config = tmp_path / ("acceptance" + suffix)
    config.write_text(
        json.dumps(values) if suffix == ".json" else "".join(f"{key}={value}\n" for key, value in values.items()),
        encoding="utf-8",
    )
    original_import = builtins.__import__

    def without_dotenv(name, *args, **kwargs):
        if name == "dotenv" or name.startswith("dotenv."):
            raise ModuleNotFoundError("Optional dotenv is deliberately unavailable")
        return original_import(name, *args, **kwargs)

    observed = {}
    monkeypatch.setattr(builtins, "__import__", without_dotenv)
    monkeypatch.setattr(os, "environ", os.environ.copy())
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.setattr(acceptance, "seed", lambda args: observed.update(
        {key: os.environ.get(key) for key in values}))
    monkeypatch.setattr(sys, "argv", [
        "acceptance", "seed", "--env-file", str(config),
        "--data-root", str(tmp_path / "acceptance-data"),
        "--credentials", str(tmp_path / "unused-credentials.json"),
        "--output", str(tmp_path / "report"),
    ])
    acceptance.main()
    assert observed == values
    assert not (tmp_path / "unused-credentials.json").exists()


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("web/teacher.js", set(verify.catalog()["features"])),
        ("web/learning-analytics.js", {"student-analytics"}),
        (".\\web\\course-flow.js", {"textbook-confirmation", "word-authoring", "narration-publication"}),
    ],
)
def test_changed_paths_select_shared_and_related_features(path, expected):
    names, unmapped = verify.selection(Namespace(feature=[], files=[path]), verify.catalog())
    assert set(names) == expected
    assert unmapped == []


def test_unknown_path_is_explicitly_unmapped_and_unknown_feature_is_rejected():
    manifest = verify.catalog()
    names, unmapped = verify.selection(Namespace(feature=[], files=["backend/app/new_workflow.py"]), manifest)
    assert names == []
    assert unmapped == ["backend/app/new_workflow.py"]
    with pytest.raises(ValueError, match="Unknown feature"):
        verify.selection(Namespace(feature=["missing-feature"], files=[]), manifest)


@pytest.mark.parametrize('layer',['unit','api'])
def test_unavailable_layer_never_discovers_or_executes_unmapped_tests(tmp_path,monkeypatch,layer):
    monkeypatch.setattr(verify,'source_snapshot',lambda output:{})
    monkeypatch.setattr(verify,'git',lambda *args:'synthetic-head')
    monkeypatch.setattr(verify,'execute',lambda *args:pytest.fail('Empty mapping must not execute a command'))
    output=tmp_path/'evidence'
    manifest={'features':{'empty':{'unit':[],'api':[]}},'limitations':{layer:'No mapped layer'}}
    args=Namespace(output=str(output),layer=layer,timeout=5)
    assert verify.run(args,manifest,['empty'],[])==1
    report=json.loads((output/'report.json').read_text(encoding='utf-8'))
    assert not report['passed'] and report['checks'][0]['status']=='not_implemented'


def test_output_is_fresh_and_existing_evidence_is_preserved(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.setattr(verify, "ROOT", project)
    output = tmp_path / "evidence"
    assert verify.output_directory(str(output)) == output.resolve()
    marker = output / "report.json"
    marker.write_text('{"original":true}', encoding="utf-8")
    with pytest.raises(ValueError, match="already contains"):
        verify.output_directory(str(output))
    assert marker.read_text(encoding="utf-8") == '{"original":true}'
    assert verify.output_directory(None) != verify.output_directory(None)


@pytest.mark.parametrize("relative", ["", "backend/data/run", ".git/evidence", "web/evidence", "student/evidence", "deploy/evidence", ".venv/evidence", "node_modules/evidence"])
def test_output_rejects_project_and_protected_trees_before_writing(tmp_path, monkeypatch, relative):
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.setattr(verify, "ROOT", project)
    target = project / relative
    with pytest.raises(ValueError, match="must not"):
        verify.output_directory(str(target))
    assert list(project.iterdir()) == []


def test_source_snapshot_tracks_cached_and_new_source_but_excludes_evidence(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.setattr(verify, "ROOT", project)
    subprocess.run(["git", "init", "-q"], cwd=project, check=True)
    tracked = project / "tracked.py"
    tracked.write_bytes(b"old\n")
    subprocess.run(["git", "add", "tracked.py"], cwd=project, check=True)
    untracked = project / "untracked.py"
    untracked.write_text("remove me\n", encoding="utf-8")
    output = project / "evidence"
    output.mkdir()
    (output / "report.json").write_text("not source", encoding="utf-8")
    before = verify.source_snapshot(output)
    assert set(before) == {"tracked.py", "untracked.py"}
    assert before["tracked.py"] == hashlib.sha256(b"old\n").hexdigest()

    tracked.write_text("changed\n", encoding="utf-8")
    untracked.unlink()
    (project / "new.py").write_text("new\n", encoding="utf-8")
    (output / "new-log.txt").write_text("still not source", encoding="utf-8")
    after = verify.source_snapshot(output)
    assert set(after) == {"tracked.py", "new.py"}
    changed = {name for name in before.keys() | after.keys() if before.get(name) != after.get(name)}
    assert changed == {"tracked.py", "untracked.py", "new.py"}


def test_environment_replaces_credentials_and_runtime_paths(tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "synthetic-do-not-inherit")
    monkeypatch.setenv("CREDENTIALS_PATH", "synthetic-existing-credentials.json")
    monkeypatch.setenv("NODE_OPTIONS", "--require synthetic-existing-hook.cjs")
    scratch = tmp_path / "scratch"
    environment = verify.environment(scratch)
    assert "DEEPSEEK_API_KEY" not in environment
    assert environment["CREDENTIALS_PATH"] == str(scratch / "no-credentials.json")
    assert environment["NODE_OPTIONS"] == ""
    assert environment["JINKE_VERIFY_SCRATCH"] == str(scratch)
    assert environment["DATABASE_URL"] == "sqlite:///" + (scratch / "isolated.db").as_posix()


def test_python_guard_blocks_synthetic_production_and_network_but_allows_scratch(tmp_path):
    """Audit hooks are irreversible, so exercise the guard in its own process."""
    project = tmp_path / "fake-project"
    scratch = tmp_path / "scratch"
    (project / "backend/data").mkdir(parents=True)
    scratch.mkdir()
    (project / "backend/.env").write_text("DUMMY=production-fixture", encoding="utf-8")
    environment = verify.environment(scratch)
    environment["JINKE_VERIFY_PROJECT"] = str(project)
    code = r'''
import json, os, socket, sqlite3
from pathlib import Path
from tools.verification.offline_guard import pytest_configure
root=Path(os.environ['JINKE_VERIFY_PROJECT'])
scratch=Path(os.environ['JINKE_VERIFY_SCRATCH'])
pytest_configure(None)
results={}
# Windows needs SystemRoot to initialize Winsock after the environment reset.
os_environment={key:value for key,value in os.environ.items()
                if key.upper() in {'SYSTEMROOT','WINDIR'}}
os.environ.clear()
os.environ.update(os_environment)
assert not any(key.startswith('JINKE_VERIFY_') for key in os.environ)
results['guard_survives_cleared_environment']=True
def denied(name, action):
    try:
        action()
    except PermissionError:
        results[name]=True
    else:
        raise AssertionError(name+' was not blocked')
denied('production_env_read',lambda:(root/'backend/.env').read_text())
denied('production_data_write',lambda:(root/'backend/data/new.json').write_text('{}'))
denied('production_database',lambda:sqlite3.connect(root/'backend/data/new.db'))
for method in ['connect','connect_ex']:
    with socket.socket() as sock:
        denied('external_'+method,lambda:getattr(sock,method)(('198.51.100.1',443)))
    for port in [8000,8010]:
        with socket.socket() as sock:
            denied('production_port_'+method+'_'+str(port),lambda:getattr(sock,method)(('127.0.0.1',port)))
fixture=scratch/'.env'
fixture.write_text('DUMMY=scratch-only',encoding='utf-8')
assert fixture.read_text(encoding='utf-8')=='DUMMY=scratch-only'
results['synthetic_env_allowed']=True
with socket.socket() as listener:
    listener.bind(('127.0.0.1',0))
    listener.listen(1)
    with socket.socket() as client:
        client.connect(listener.getsockname())
        accepted,_=listener.accept()
        accepted.close()
results['isolated_loopback_allowed']=True
print(json.dumps(results))
'''
    result = subprocess.run([sys.executable, "-B", "-c", code], cwd=verify.ROOT, env=environment,
                            capture_output=True, text=True, encoding="utf-8", timeout=20)
    assert result.returncode == 0, result.stdout + result.stderr
    checks = json.loads(result.stdout)
    assert len(checks) == 12
    assert all(checks.values())
    assert list((project / "backend/data").iterdir()) == []
    assert (project / "backend/.env").read_text(encoding="utf-8") == "DUMMY=production-fixture"


def test_browser_entry_preserves_existing_evidence(tmp_path, monkeypatch):
    project = tmp_path / "fake-project"
    project.mkdir()
    monkeypatch.setattr(browser_smoke, "PROJECT", project)
    output = tmp_path / "evidence"
    output.mkdir()
    marker = output / "browser-report.json"
    marker.write_text('{"original":true}', encoding="utf-8")
    with pytest.raises(SystemExit) as error:
        browser_smoke.main(["--feature", "textbook-confirmation", "--output", str(output)])
    assert error.value.code == 2
    assert marker.read_text(encoding="utf-8") == '{"original":true}'


@pytest.mark.parametrize("relative", ["", ".git/evidence", "deploy/evidence", "backend/data/evidence", "web/evidence"])
def test_browser_entry_rejects_protected_output_before_launch(tmp_path, monkeypatch, relative):
    project = tmp_path / "fake-project"
    project.mkdir()
    monkeypatch.setattr(browser_smoke, "PROJECT", project)
    with pytest.raises(SystemExit) as error:
        browser_smoke.main(["--feature", "textbook-confirmation", "--output", str(project / relative)])
    assert error.value.code == 2
    assert list(project.iterdir()) == []


@pytest.mark.parametrize(
    ("layer", "exit_code", "browser_available", "startup_error", "expected_status", "expected_code"),
    [
        ("unit", 7, True, False, "failed", 7),
        ("api", 124, True, False, "failed", 124),
        ("browser", 0, False, False, "not_implemented", None),
        ("browser", 0, True, True, "failed", 127),
    ],
)
def test_main_runner_never_passes_failed_timed_out_or_missing_checks(
    tmp_path, monkeypatch, layer, exit_code, browser_available, startup_error,
    expected_status, expected_code,
):
    project = tmp_path / "fake-project"
    project.mkdir()
    output = tmp_path / "evidence"
    manifest = {
        "features": {"synthetic": {
            "unit": ["synthetic.test.mjs"], "api": ["synthetic_test.py"],
            "browser": browser_available, "browser_harness": "component", "paths": [],
        }},
        "shared_paths": [],
        "limitations": {name: "Synthetic verification fixture" for name in ["unit", "api", "browser"]},
    }
    calls = []

    def fake_execute(command, environment, log, timeout):
        calls.append(command)
        if startup_error:
            raise OSError("synthetic child could not start")
        log.write_text("synthetic child result", encoding="utf-8")
        return exit_code

    monkeypatch.setattr(verify, "ROOT", project)
    monkeypatch.setattr(verify, "catalog", lambda: manifest)
    monkeypatch.setattr(verify, "git", lambda *args: "baseline" if args[0] == "rev-parse" else "")
    monkeypatch.setattr(verify, "source_snapshot", lambda output: {})
    monkeypatch.setattr(verify, "environment", lambda scratch: {})
    monkeypatch.setattr(verify, "execute", fake_execute)
    monkeypatch.setattr(sys, "argv", ["jinke_verify.py", "run", "--feature", "synthetic", "--layer", layer, "--output", str(output)])
    assert verify.main() != 0
    report = json.loads((output / "report.json").read_text(encoding="utf-8"))
    assert report["passed"] is False
    assert report["source_integrity"]["passed"] is True
    assert len(report["checks"]) == 1
    check = report["checks"][0]
    assert check["status"] == expected_status
    assert check.get("exit_code") == expected_code
    assert bool(calls) is browser_available


def test_runner_keeps_earlier_failure_when_later_layers_pass(tmp_path, monkeypatch):
    project = tmp_path / "fake-project"
    project.mkdir()
    output = tmp_path / "evidence"
    manifest = {
        "features": {"synthetic": {
            "unit": ["synthetic.test.mjs"], "api": ["synthetic_test.py"],
            "browser": True, "browser_harness": "component", "paths": [],
        }},
        "shared_paths": [],
        "limitations": {name: "Synthetic verification fixture" for name in ["unit", "api", "browser"]},
    }
    results = iter([1, 0, 0])

    def fake_execute(command, environment, log, timeout):
        log.write_text("synthetic child result", encoding="utf-8")
        return next(results)

    monkeypatch.setattr(verify, "ROOT", project)
    monkeypatch.setattr(verify, "catalog", lambda: manifest)
    monkeypatch.setattr(verify, "git", lambda *args: "baseline" if args[0] == "rev-parse" else "")
    monkeypatch.setattr(verify, "source_snapshot", lambda output: {})
    monkeypatch.setattr(verify, "environment", lambda scratch: {})
    monkeypatch.setattr(verify, "execute", fake_execute)
    monkeypatch.setattr(sys, "argv", ["jinke_verify.py", "run", "--feature", "synthetic", "--layer", "all", "--output", str(output)])
    assert verify.main() == 1
    report = json.loads((output / "report.json").read_text(encoding="utf-8"))
    assert report["passed"] is False
    assert [check["status"] for check in report["checks"]] == ["failed", "passed", "passed"]


def test_authenticated_browser_guard_isolates_data_and_production_ports(tmp_path):
    project = tmp_path / "fake-project"
    scratch = tmp_path / "scratch"
    (project / "backend/data").mkdir(parents=True)
    scratch.mkdir()
    (project / "backend/.env").write_text("DUMMY=production-fixture", encoding="utf-8")
    environment = verify.environment(scratch)
    environment["JINKE_AUTH_TEST_PROJECT"] = str(project)
    code = r'''
import json, os, sqlite3, sys
from pathlib import Path
from tools.verification import auth_browser_smoke as auth
root=Path(os.environ['JINKE_AUTH_TEST_PROJECT'])
scratch=Path(os.environ['JINKE_VERIFY_SCRATCH'])
auth.PROJECT=root
report={'denied_external_connections':[],'denied_production_access':[]}
auth.install_guard(report)
def denied(action):
    try:
        action()
    except RuntimeError:
        return
    raise AssertionError('Protected operation was allowed')
for address in [('127.0.0.1',8000),('127.0.0.1',8010),('198.51.100.1',443),'synthetic-ipc-path']:
    # Audit the connection attempt without making any operating-system call.
    denied(lambda:sys.audit('socket.connect',None,address))
denied(lambda:(root/'backend/.env').read_text())
denied(lambda:(root/'backend/data/output.json').write_text('{}'))
denied(lambda:sqlite3.connect(root/'backend/data/production.db'))
(scratch/'.env').write_text('DUMMY=synthetic',encoding='utf-8')
assert (scratch/'.env').read_text(encoding='utf-8')=='DUMMY=synthetic'
with sqlite3.connect(scratch/'isolated.db') as database:
    database.execute('create table synthetic(value integer)')
sys.audit('socket.connect',None,('127.0.0.1',49153))
print(json.dumps({'network_denials':len(report['denied_external_connections']),
                  'data_denials':len(report['denied_production_access']),
                  'scratch_allowed':True,'loopback_audit_allowed':True}))
'''
    result = subprocess.run([sys.executable, "-B", "-c", code], cwd=verify.ROOT, env=environment,
                            capture_output=True, text=True, encoding="utf-8", timeout=20)
    assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads(result.stdout) == {
        "network_denials": 4, "data_denials": 3,
        "scratch_allowed": True, "loopback_audit_allowed": True,
    }
    assert list((project / "backend/data").iterdir()) == []
