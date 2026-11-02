from pathlib import Path
import json
import os

import pytest

from app.core import AppError
from app.qmd import (DirectoryConfirmation, QmdStore, build_qmd, parse_source,
                     serialize_qmd, validate_qmd)


MATERIALS = Path(r"C:\Users\Lenovo\Desktop\教材文件夹")


def _sample_path(name: str) -> Path:
    path = MATERIALS / name
    if not path.exists():
        pytest.skip("本机验收教材未挂载")
    return path


def test_chapter6_source_to_qmd_preserves_traceability(tmp_path):
    path = _sample_path("第6章_时间序列预测_从历史规律到商业决策.docx")
    source = parse_source(path.read_bytes(), path.name)
    assert source.source_sha256
    assert len(source.blocks) > 500
    assert len(source.directory) >= 1
    assert source.summary["tables"] >= 20
    qmd = build_qmd(source, DirectoryConfirmation(chapter_title="第 6 章", include_full_text=True))
    assert qmd.schema == "jinke-teaching-qmd"
    assert qmd.schema_version == 1
    assert len(qmd.blocks) == len(source.blocks)
    assert not validate_qmd(qmd)
    rendered = serialize_qmd(qmd)
    assert rendered.startswith("---\n{")
    assert "jinke-block" in rendered
    assert "source_anchor" in rendered
    # The source file is copied only to a server-controlled opaque path.
    store = QmdStore(tmp_path)
    store.add(source, path.read_bytes())
    assert (tmp_path / f"{source.source_document_id}.source").exists()


def test_qmd_selection_can_limit_to_a_confirmed_section():
    path = _sample_path("第6章_时间序列预测_从历史规律到商业决策.docx")
    source = parse_source(path.read_bytes(), path.name)
    first = source.directory[0].children[0]
    qmd = build_qmd(source, DirectoryConfirmation(selected_node_ids=[first.node_id], include_full_text=False))
    assert qmd.blocks
    assert qmd.blocks[0].block_id == first.node_id
    assert len(qmd.blocks) < len(source.blocks)


def test_unsupported_document_format_is_rejected():
    with pytest.raises(AppError) as error:
        parse_source(b"hello", "notes.txt")
    assert error.value.code == "UNSUPPORTED_DOCUMENT_FORMAT"


def test_atomic_store_retries_temporary_windows_replace_lock(tmp_path, monkeypatch):
    store = QmdStore(tmp_path)
    target = tmp_path / "job_fixture.json"
    target.write_text('{"status":"queued"}', encoding="utf-8")
    real_replace, attempts = os.replace, []

    def temporarily_locked(source, destination):
        attempts.append(source)
        if len(attempts) <= 2:
            assert json.loads(target.read_text(encoding="utf-8"))["status"] == "queued"
            raise PermissionError(13, "fixture sharing violation")
        real_replace(source, destination)

    monkeypatch.setattr("app.qmd.os.replace", temporarily_locked)
    monkeypatch.setattr("app.qmd.time.sleep", lambda _: None)
    store._write_json(target, {"status": "running"})
    assert len(attempts) == 3
    assert len(set(attempts)) == 1
    assert json.loads(target.read_text(encoding="utf-8")) == {"status": "running"}
    assert not list(tmp_path.glob("*.tmp"))


def test_atomic_store_preserves_previous_record_when_lock_persists(tmp_path, monkeypatch):
    store = QmdStore(tmp_path)
    target = tmp_path / "job_fixture.json"
    target.write_text('{"status":"queued"}', encoding="utf-8")
    attempts = []

    def always_locked(*args):
        attempts.append(args)
        raise PermissionError(13, "fixture persistent lock")

    monkeypatch.setattr("app.qmd.os.replace", always_locked)
    monkeypatch.setattr("app.qmd.time.sleep", lambda _: None)
    with pytest.raises(PermissionError):
        store._write_json(target, {"status": "running"})
    assert len(attempts) == 6
    assert json.loads(target.read_text(encoding="utf-8")) == {"status": "queued"}
    assert not list(tmp_path.glob("*.tmp"))


def test_chapter8_toc_and_inline_math_survive_qmd_and_store_restart(tmp_path):
    path = _sample_path("第8章_经济网络分析与系统性风险.docx")
    source = parse_source(path.read_bytes(), path.name)
    store = QmdStore(tmp_path)
    store.add(source, path.read_bytes())
    qmd = store.confirm(source.source_document_id, DirectoryConfirmation(include_full_text=True))
    assert not validate_qmd(qmd)
    store.put_qmd(source.source_document_id, qmd)
    restored = QmdStore(tmp_path).get(source.source_document_id)["qmd"]
    assert len(restored.blocks) == len(source.blocks)
    assert [b.source_anchor for b in restored.blocks] == [[b.source_anchor] for b in source.blocks]
    toc = next(block for block in restored.blocks if block.block_id == "src_p_5")
    assert toc.block_type == "paragraph" and toc.heading_level is None
    assert toc.content["source_role"] == "table_of_contents"
    formula = next(block for block in restored.blocks if block.block_id == "src_p_552")
    assert formula.block_type == "formula" and formula.heading_level is None
    assert formula.content["native_math"] and formula.content["inline"]
    assert "table_of_contents" in serialize_qmd(restored)
