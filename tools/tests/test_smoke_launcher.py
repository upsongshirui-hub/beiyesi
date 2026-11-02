"""The acceptance launcher must never copy production accounts or materials."""
import importlib.util
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "smoke_launcher", Path(__file__).parents[1] / "smoke_launcher.py")
launcher = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(launcher)


def test_smoke_storage_is_empty_and_inside_artifacts(tmp_path, monkeypatch):
    monkeypatch.setattr(launcher, "ROOT", tmp_path)
    monkeypatch.setattr(launcher.os, "environ", {})
    production = tmp_path / "backend/data/materials"
    production.mkdir(parents=True)
    (production / "private.json").write_text("private course")
    target = launcher.configure_smoke_environment(tmp_path / "artifacts/smoke", 8010)
    assert not list((target / "materials").iterdir())
    assert not (target / "jinke.db").exists()
    assert launcher.os.environ["DATABASE_URL"] == f"sqlite:///{target.as_posix()}/jinke.db"
    assert launcher.os.environ["ALLOWED_ORIGINS"] == "http://127.0.0.1:8010,http://localhost:8010"
    assert (production / "private.json").read_text() == "private course"


def test_smoke_storage_rejects_business_directory(tmp_path, monkeypatch):
    monkeypatch.setattr(launcher, "ROOT", tmp_path)
    with pytest.raises(ValueError, match="artifacts"):
        launcher.configure_smoke_environment(tmp_path / "backend/data", 8010)
