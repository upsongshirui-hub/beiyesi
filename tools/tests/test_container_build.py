"""Synthetic download-boundary tests; no container or supplier is started."""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import prepare_pyodide as prepare


class Response(io.BytesIO):
    def geturl(self):
        return "https://example.invalid/reviewed-file"


def row_for(contents: bytes) -> dict:
    return {"path": "fixture.whl", "bytes": len(contents), "sha256": hashlib.sha256(contents).hexdigest(),
            "url": "https://example.invalid/fixture.whl"}


def test_corrupt_download_never_replaces_existing_file(tmp_path, monkeypatch):
    target = tmp_path / "fixture.whl"
    target.write_bytes(b"retained-old-copy")
    monkeypatch.setattr(prepare, "urlopen", lambda *a, **k: Response(b"corrupt"))
    with pytest.raises(ValueError, match="SHA256 mismatch"):
        prepare.fetch_file(row_for(b"reviewed"), tmp_path)
    assert target.read_bytes() == b"retained-old-copy"
    assert list(tmp_path.iterdir()) == [target]


def test_success_is_verified_and_reused_offline(tmp_path, monkeypatch):
    contents = b"reviewed-binary-data"
    row = row_for(contents)
    monkeypatch.setattr(prepare, "urlopen", lambda *a, **k: Response(contents))
    assert prepare.fetch_file(row, tmp_path)["status"] == "downloaded_and_verified"
    monkeypatch.setattr(prepare, "urlopen", lambda *a, **k: pytest.fail("verified cache must not use network"))
    assert prepare.fetch_file(row, tmp_path)["status"] == "verified_existing"
    assert (tmp_path / row["path"]).read_bytes() == contents


def test_overlong_response_is_rejected_and_removed(tmp_path, monkeypatch):
    monkeypatch.setattr(prepare, "urlopen", lambda *a, **k: Response(b"too much output"))
    with pytest.raises(ValueError, match="exceeded"):
        prepare.fetch_file(row_for(b"ok"), tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("filename", ["../escape", "/absolute", "nested/file", "nested\\file", "C:escape", ".", ".."])
def test_manifest_paths_cannot_escape_output(tmp_path, filename):
    manifest = prepare.load_manifest()
    manifest["files"][0]["path"] = filename
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="path"):
        prepare.load_manifest(path)


def test_offline_check_does_not_create_destination(tmp_path, monkeypatch, capsys):
    directory = tmp_path / "missing"
    monkeypatch.setattr(prepare, "urlopen", lambda *a, **k: pytest.fail("offline check used network"))
    assert prepare.main(["--check", "--output", str(directory)]) == 1
    assert not directory.exists()
    report = json.loads(capsys.readouterr().out)
    assert not report["passed"] and len(report["missing_or_mismatched"]) == len(prepare.load_manifest()["files"])


def test_symlink_destination_is_rejected_before_download(tmp_path, monkeypatch):
    link = tmp_path / "link"
    try:
        link.symlink_to(tmp_path / "elsewhere", target_is_directory=True)
    except OSError:
        pytest.skip("OS does not allow symlink creation")
    monkeypatch.setattr(prepare, "urlopen", lambda *a, **k: pytest.fail("unsafe destination used network"))
    with pytest.raises(ValueError, match="symlinks"):
        prepare.main(["--output", str(link / "runtime")])
