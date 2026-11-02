"""导出矩阵：PPTX（手写 OOXML）与离线包 ZIP 的结构测试。"""
from __future__ import annotations

import json
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "backend"))

from app import video_exports  # noqa: E402


@pytest.fixture()
def workdir(request):
    path = REPO / "artifacts" / "pytest-tmp" / request.node.name
    if path.exists():
        import shutil
        shutil.rmtree(path, ignore_errors=True)
    path.mkdir(parents=True, exist_ok=True)
    yield path
    import shutil
    shutil.rmtree(path, ignore_errors=True)


def _make_job(folder: Path) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    manifest = {
        "schema_version": 2, "size": "1280*720", "images": {}, "audio_dir": "audio",
        "narration": {"scenes": [
            {"id": "s1", "title": "第一屏 概念", "elements": [], "sentences": [
                {"speak": "第一句讲解", "caption": "第一句讲解", "audio_hash": "a" * 64}]},
            {"id": "s2", "title": "第二屏 例子", "elements": [], "sentences": [
                {"speak": "第二句讲解", "caption": "第二句讲解", "audio_hash": "b" * 64}]},
        ]},
    }
    (folder / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    (folder / "teaching-video.mp4").write_bytes(b"fake-mp4-bytes")
    (folder / "subtitles.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\n第一句讲解\n", encoding="utf-8")
    return {"job_id": "vjob_export_test", "topic": "测试视频", "status": "succeeded"}


def _xml_ok(payload: bytes) -> None:
    ET.fromstring(payload)  # 抛异常即失败


def test_pptx_export_is_valid_ooxml_package(workdir):
    folder = workdir / "job"
    job = _make_job(folder)
    artifact = video_exports.build_export("pptx", folder, job)
    path = Path(artifact["path"])
    assert path.is_file() and path.suffix == ".pptx"
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        for required in ("[Content_Types].xml", "_rels/.rels", "ppt/presentation.xml",
                         "ppt/_rels/presentation.xml.rels", "ppt/slideMasters/slideMaster1.xml",
                         "ppt/slideLayouts/slideLayout1.xml", "ppt/theme/theme1.xml",
                         "ppt/slides/slide1.xml", "ppt/slides/slide2.xml", "ppt/slides/slide3.xml",
                         "docProps/core.xml", "docProps/app.xml"):
            assert required in names, f"缺少 {required}"
        for name in names:
            if name.endswith((".xml", ".rels")):
                _xml_ok(archive.read(name))
        content_types = archive.read("[Content_Types].xml").decode("utf-8")
        assert "presentationml.slide+xml" in content_types
        presentation = archive.read("ppt/presentation.xml").decode("utf-8")
        assert "screen16x9" in presentation
        assert presentation.count("<p:sldId ") == 3   # 标题页 + 2 场景


def test_bundle_export_contains_playable_assets(workdir):
    folder = workdir / "job"
    job = _make_job(folder)
    (folder / "clips").mkdir()
    (folder / "clips" / "clip-01.mp4").write_bytes(b"clip")
    artifact = video_exports.build_export("bundle", folder, job)
    path = Path(artifact["path"])
    assert path.is_file() and path.suffix == ".zip"
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        assert {"index.html", "teaching-video.mp4", "subtitles.srt", "manifest.json",
                "clips/clip-01.mp4"} <= names
        page = archive.read("index.html").decode("utf-8")
        assert "teaching-video.mp4" in page and "subtitles.srt" in page


def test_export_rejects_unknown_kind(workdir):
    folder = workdir / "job"
    job = _make_job(folder)
    with pytest.raises(ValueError):
        video_exports.build_export("pdf", folder, job)


def test_export_requires_manifest(workdir):
    folder = workdir / "job"
    folder.mkdir()
    with pytest.raises(FileNotFoundError):
        video_exports.build_export("pptx", folder, {"job_id": "x"})
