# -*- coding: utf-8 -*-
"""按节并行：拆分与合并的最小测试（默认关闭，不改变生产行为）。"""
from app.qmd import QmdBlock, QmdDocument
from app.section_parallel import merge_bundles, section_env_enabled, split_sections


def _qmd():
    return QmdDocument(source_document_version="rev", chapter_title="章",
                       blocks=[QmdBlock(block_id=f"blk{i}", block_type="heading" if i in (1, 4) else "paragraph",
                                        content=f"内容段落 {i}", heading_level=2 if i in (1, 4) else None,
                                        source_anchor=[f"a{i}"]) for i in range(1, 7)])


def test_split_sections_keeps_blocks_and_returns_whole_when_single_section():
    docs = split_sections(_qmd())
    assert len(docs) == 2
    assert [len(doc.blocks) for doc in docs] == [3, 3]
    single = QmdDocument(source_document_version="rev", chapter_title="章",
                         blocks=[QmdBlock(block_id="blk1", block_type="paragraph", content="内容段落", source_anchor=["a"])])
    assert split_sections(single) == [single]


def test_merge_bundles_dedupes_ids_and_combines_evidence():
    def bundle(tag):
        return {"resources": [{"id": "r1", "title": "t", "type": "experiment", "blueprint_item_id": "r1"}],
                "warnings": [tag],
                "generation_evidence": {
                    "pipeline_version": "design-review-v1",
                    "design_blueprint": {"items": [{"item_id": "r1", "title": tag}], "capability_gaps": []},
                    "execution_report": {"passed": True, "items": [{"item_id": "r1"}]},
                    "delivery": {"status": "editable"},
                    "stage_evidence": [{"stage": tag}],
                }}
    merged = merge_bundles([bundle("s1"), bundle("s2")], _qmd())
    ids = [row["id"] for row in merged["resources"]]
    assert len(ids) == len(set(ids)), "资源 id 必须唯一"
    assert merged["generation_evidence"]["execution_report"]["passed"] is True
    assert merged["generation_evidence"]["delivery"]["status"] == "editable"
    assert [row["item_id"] for row in merged["generation_evidence"]["design_blueprint"]["items"]] == ["s1_r1", "s2_r1"]
    assert "structure_metrics" in merged["generation_evidence"]
    assert merged["section_parallel"]["sections"] == 2


def test_env_flag_defaults_off(monkeypatch):
    monkeypatch.delenv("JINKE_SECTION_PARALLEL", raising=False)
    assert section_env_enabled() is False
    monkeypatch.setenv("JINKE_SECTION_PARALLEL", "1")
    assert section_env_enabled() is True
