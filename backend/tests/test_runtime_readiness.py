"""Local prerequisite diagnostics never use a model or a real media job."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import runtime_readiness as rr


@pytest.fixture
def local_runtime(tmp_path, monkeypatch):
    (tmp_path / "package.json").write_text(json.dumps({"dependencies": {"@deepseek-ai/dsh": "1.0", "undici": "2.0"}}))
    for name, version in (("@deepseek-ai/dsh", "1.0"), ("undici", "2.0")):
        folder = tmp_path / "node_modules" / name
        folder.mkdir(parents=True)
        (folder / "package.json").write_text(json.dumps({"version": version, "main": "lib/bin.js"}))
        (folder / "lib").mkdir()
        (folder / "lib/bin.js").write_text("// only a fixture")
    for relative in ("docs/prompts/word_authoring_v12.md", "tools/dsh/word_runtime.mjs", ".bailian/config.json"):
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("fixture, never a credential")
    monkeypatch.setenv("JINKE_BL_CONFIG_HOME", str(tmp_path / ".bailian"))
    monkeypatch.setenv("JINKE_BL_BIN", str(tmp_path / "node_modules/undici/lib/bin.js"))
    monkeypatch.delenv("JINKE_DSH_BIN", raising=False)
    monkeypatch.delenv("JINKE_VIDEO_PYTHON", raising=False)
    monkeypatch.delenv("JINKE_VIDEO_BROWSER", raising=False)
    for name in ('JINKE_WORD_PYTHON','JINKE_WORD_RENDERER','JINKE_WORD_BROWSER','JINKE_WORD_BROWSER_CHANNEL','JINKE_LIBREOFFICE_BIN'):
        monkeypatch.delenv(name, raising=False)
    # The synthetic ready fixture models Word/Edge on either test host.
    monkeypatch.setenv('JINKE_WORD_BROWSER_CHANNEL','msedge')
    monkeypatch.setenv('JINKE_WORD_RENDERER','word')
    monkeypatch.setattr(rr, "_node", lambda: {"ready": True, "version": "v25.0.0"})
    monkeypatch.setattr(rr, "_python_metadata", lambda path: {
        "ready": True, "path": str(path), "packages": dict.fromkeys(("docx", "lxml", "playwright", "fitz"), True)})
    monkeypatch.setattr(rr, "_edge_path", lambda: "installed-edge-fixture")
    monkeypatch.setattr(rr, "_word_com", lambda: {"ready": True, "supported": True, "word_started": False})
    monkeypatch.setattr(rr, "_media_executable", lambda root, name: None)
    return tmp_path


def test_configured_dsh_is_only_one_prerequisite(local_runtime):
    report = rr.inspect_readiness(root=local_runtime, dsh_status={"installed": True, "configured": True})
    assert report["word_authoring"]["ready"] is True
    assert report["network_verified"] is False and report["generation_performed"] is False
    assert report["word_authoring"]["checks"]["bailian"]["profile_validated"] is False
    (local_runtime / "node_modules/@deepseek-ai/dsh/lib/bin.js").unlink()
    broken = rr.inspect_readiness(root=local_runtime, dsh_status={"installed": True, "configured": True})
    assert not broken["word_authoring"]["ready"]
    assert not broken["word_authoring"]["checks"]["dsh_binary"]["ready"]
    assert broken["word_authoring"]["checks"]["dsh_packages"]["missing"]


def test_missing_root_dependency_manifest_blocks_despite_configured_model(local_runtime):
    manifest = local_runtime / "package.json"
    original = manifest.read_bytes()
    status = {"installed": True, "configured": True, "configuration_readable": True}
    manifest.unlink()
    before = rr.inspect_readiness(root=local_runtime, dsh_status=status)["word_authoring"]
    assert before["checks"]["dsh_binary"]["ready"]
    assert before["checks"]["dsh_configuration"]["ready"]
    assert before["checks"]["dsh_packages"]["missing"] == ["package.json dependencies"]
    assert not before["ready"]
    manifest.write_bytes(original)
    after = rr.inspect_readiness(root=local_runtime, dsh_status=status)["word_authoring"]
    assert after["ready"] and not after["network_verified"]


def test_offline_audit_does_not_read_credentials_or_invoke_provider(local_runtime, monkeypatch):
    original = Path.open
    def guarded(path, *args, **kwargs):
        assert path.name not in {"config.json", "settings.yaml", ".credentials.yaml", ".env"}
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, "open", guarded)
    def forbidden(*args, **kwargs):
        raise AssertionError("offline audit must not invoke a provider or executable beyond metadata")
    monkeypatch.setattr(rr.subprocess, "run", forbidden)
    report = rr.inspect_readiness(root=local_runtime)
    assert report["credentials_read"] is False
    assert report["dsh_configuration_source"] == "file_presence_only"
    assert not report["word_authoring"]["ready"]
    assert report["word_authoring"]["checks"]["dsh_configuration"]["configuration_checked"] is False
    assert report["narration"]["checks"]["bailian"]["config_file_present"] is True
    assert not report["video"]["checks"]["ffmpeg"]["ready"]
    assert not report["video"]["checks"]["ffprobe"]["ready"]


def test_linux_cannot_pass_required_word_render_gate(monkeypatch):
    monkeypatch.setattr(rr, "sys", SimpleNamespace(platform="linux"))
    check = rr._word_com()
    assert not check["ready"] and not check["supported"]
    assert "Windows" in check["reason"] and "Linux" in check["reason"]


def test_linux_gate_requires_actual_configured_renderer_and_browser(local_runtime,monkeypatch):
    monkeypatch.setenv('JINKE_WORD_RENDERER','libreoffice')
    monkeypatch.setenv('JINKE_WORD_BROWSER_CHANNEL','chromium')
    monkeypatch.setattr(rr._options,'libreoffice_path',lambda:None)
    monkeypatch.setattr(rr,'_chromium_path',lambda metadata:None)
    report=rr.inspect_readiness(root=local_runtime,dsh_status={'installed':True,'configured':True})
    assert not report['word_authoring']['ready']
    assert not report['word_authoring']['checks']['word_render']['ready']
    assert not report['word_authoring']['checks']['browser']['ready']
    monkeypatch.setattr(rr._options,'libreoffice_path',lambda:'/synthetic/soffice')
    monkeypatch.setattr(rr._options,'libreoffice_math_installed',lambda binary:True)
    monkeypatch.setattr(rr,'_chromium_path',lambda metadata:'/synthetic/chromium')
    report=rr.inspect_readiness(root=local_runtime,dsh_status={'installed':True,'configured':True})
    assert report['word_authoring']['ready'] and not report['network_verified']
    assert report['word_authoring']['checks']['word_render']['renderer']=='libreoffice'


def test_invalid_python_override_does_not_report_ready(local_runtime,monkeypatch):
    monkeypatch.setenv('JINKE_WORD_PYTHON','relative-python')
    report=rr.inspect_readiness(root=local_runtime,dsh_status={'installed':True,'configured':True})
    assert not report['word_authoring']['ready']
    assert 'absolute' in report['word_authoring']['checks']['python']['reason']


def test_explicit_chrome_channel_can_find_x86_installation(tmp_path,monkeypatch):
    monkeypatch.setattr(rr,'sys',SimpleNamespace(platform='win32'))
    monkeypatch.setenv('JINKE_WORD_BROWSER_CHANNEL','chrome')
    monkeypatch.delenv('JINKE_WORD_BROWSER',raising=False)
    monkeypatch.setenv('ProgramFiles(x86)',str(tmp_path))
    expected=tmp_path/'Google/Chrome/Application/chrome.exe'
    monkeypatch.setattr(rr.shutil,'which',lambda name:None)
    monkeypatch.setattr(rr,'_file',lambda path:path==expected)
    report=rr._word_browser({'packages':{'playwright':True}})
    assert report['ready'] and report['path']==str(expected)


def test_bailian_missing_profile_and_shell_wrapper_are_explicit(local_runtime, monkeypatch):
    (local_runtime / ".bailian/config.json").unlink()
    wrapper = local_runtime / "bl.cmd"
    wrapper.write_text("do not execute")
    monkeypatch.setenv("JINKE_BL_BIN", str(wrapper))
    check = rr._bailian(local_runtime)
    assert not check["ready"] and not check["cli_present"] and not check["config_file_present"]
    assert len(check["missing"]) == 2 and check["network_verified"] is False


def test_corrupt_installed_package_is_a_missing_dependency(local_runtime):
    (local_runtime / "node_modules/undici/package.json").write_text("[]")
    check = rr._node_packages(local_runtime)
    assert check["ready"] is False and "undici@2.0" in check["missing"]


def test_python_package_presence_does_not_imply_browser_installed(local_runtime, monkeypatch):
    monkeypatch.setattr(rr, "_edge_path", lambda: None)
    monkeypatch.setattr(rr, "_chromium_path", lambda metadata: None)
    from app import teaching_video_render
    monkeypatch.setattr(teaching_video_render, "EDGE_CANDIDATES", ())
    report = rr.inspect_readiness(root=local_runtime, dsh_status={"installed": True, "configured": True})
    assert report["word_authoring"]["checks"]["python_packages"]["ready"]
    assert not report["word_authoring"]["checks"]["browser"]["ready"]
    assert report["video"]["checks"]["playwright"]["ready"]
    assert not report["video"]["checks"]["browser"]["ready"]


def test_playwright_requires_exact_installed_headless_shell(tmp_path, monkeypatch):
    monkeypatch.setattr(rr, 'sys', SimpleNamespace(platform='win32'))
    home = tmp_path / "playwright"
    registry = home / "driver/package/browsers.json"
    registry.parent.mkdir(parents=True)
    registry.write_text(json.dumps({"browsers": [{"name": "chromium", "revision": "222"}, {"name": "chromium-headless-shell", "revision": "333"}]}))
    cache = tmp_path / "browser-cache"
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", str(cache))
    wrong = cache / "chromium-222/chrome-win/chrome.exe"
    wrong.parent.mkdir(parents=True)
    wrong.write_text("fixture")
    monkeypatch.setattr(rr, "_file", lambda path: path.is_file())
    metadata = {"playwright_home": str(home)}
    assert rr._chromium_path(metadata) is None
    expected = cache / "chromium_headless_shell-333/chrome-headless-shell-win64/chrome-headless-shell.exe"
    expected.parent.mkdir(parents=True)
    expected.write_text("fixture")
    assert rr._chromium_path(metadata) == str(expected)


def test_old_node_and_missing_python_are_reported_without_raw_process_output(tmp_path, monkeypatch):
    monkeypatch.setattr(rr.shutil, "which", lambda name: "node-fixture")
    calls = []
    def metadata_only(command, **kwargs):
        calls.append(command)
        return SimpleNamespace(returncode=0, stdout="v18.20.0\n", stderr="do not expose diagnostics")
    monkeypatch.setattr(rr.subprocess, "run", metadata_only)
    assert rr._node()["ready"] is False
    assert rr._python_metadata(tmp_path / "absent-python")["ready"] is False
    assert calls == [["node-fixture", "--version"]]
