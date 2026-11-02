"""Directory confirmation cannot widen or truncate an explicit section scope."""
from copy import deepcopy

from pydantic import ValidationError
import pytest

from app.qmd import DirectoryConfirmation, DirectoryNode, SourceBlock, SourceDocument, build_qmd
from test_qmd_api import workflow, uploaded, ok


@pytest.fixture
def nested_source():
    outline = [("chapter", "第6章", 0), ("parent", "6.1 分解", 1),
               ("child_one", "6.1.1 加法", 2), ("child_two", "6.1.2 乘法", 2),
               ("next_section", "6.2 趋势", 1)]
    blocks = []
    nodes = {}
    for identity, title, level in outline:
        blocks.extend([
            SourceBlock(block_id=identity, block_type="heading", text=title, outline_level=level,
                        source_anchor=f"word:{identity}", source_hash="a" * 64),
            SourceBlock(block_id=identity + "_body", block_type="paragraph", text=title + "正文",
                        source_anchor=f"word:{identity}:body", source_hash="a" * 64)])
        nodes[identity] = DirectoryNode(node_id=identity, title=title, level=level, source_anchor=f"word:{identity}")
    nodes["chapter"].children = [nodes["parent"], nodes["next_section"]]
    nodes["parent"].children = [nodes["child_one"], nodes["child_two"]]
    return SourceDocument(source_document_id="src_nested", filename="第6章.docx", media_type="docx", source_sha256="b" * 64,
                          file_bytes=1, parsed_at="2026-09-25T00:00:00+00:00", blocks=blocks, directory=[nodes["chapter"]])


@pytest.mark.parametrize("selected", [["parent", "child_one"], ["child_one", "parent"], ["parent", "child_one", "child_two"]])
def test_selected_parent_and_child_preserve_all_parent_descendants(nested_source, selected):
    qmd = build_qmd(nested_source, DirectoryConfirmation(selected_node_ids=selected, include_full_text=False))
    assert [block.block_id for block in qmd.blocks] == [
        "parent", "parent_body", "child_one", "child_one_body", "child_two", "child_two_body"]


@pytest.mark.parametrize("selected,expected", [
    (["child_one"], ["child_one", "child_one_body"]),
    (["child_two", "child_one"], ["child_one", "child_one_body", "child_two", "child_two_body"]),
    (["parent", "child_one", "next_section"], ["parent", "parent_body", "child_one", "child_one_body",
                                               "child_two", "child_two_body", "next_section", "next_section_body"]),
])
def test_section_boundaries_and_source_order_remain_precise(nested_source, selected, expected):
    qmd = build_qmd(nested_source, DirectoryConfirmation(selected_node_ids=selected, include_full_text=False))
    assert [block.block_id for block in qmd.blocks] == expected


@pytest.mark.parametrize("body", [
    {"selected_node_ids": [], "include_full_text": False},
    {"selected_node_ids": ["same", "same"]},
    {"selected_node_ids": ["same", " same "]},
    {"selected_node_ids": [""]},
    {"selected_node_ids": ["one"], "include_full_text": "false"},
])
def test_typed_confirmation_also_rejects_invalid_scope(body):
    with pytest.raises(ValidationError):
        DirectoryConfirmation.model_validate(body)


@pytest.mark.parametrize("body", [
    {"chapter_ids": [], "include_full_text": False},
    {"selected_node_ids": [], "include_full_text": False},
    {"include_full_text": False},
    {"chapter_ids": "not-an-array"},
    {"chapter_ids": None},
    {"chapter_ids": [1]},
    {"chapter_ids": [""]},
    {"chapter_ids": ["same", "same"]},
    {"chapter_ids": [], "include_full_text": "false"},
    {"chapter_ids": ["one"], "selected_node_ids": ["other"]},
])
def test_alias_invalid_scope_is_422_and_does_not_create_revision(workflow, body):
    app, _, factory = workflow
    client = factory()
    source_id, _ = uploaded(client)
    original = deepcopy(app.state.qmd_store.get(source_id))
    response = client.post(f"/source-document-versions/{source_id}/confirm-outline", body)
    assert response.status_code == 422, response.text
    assert app.state.qmd_store.get(source_id) == original


def test_alias_omitted_selection_keeps_default_full_document(workflow):
    app, _, factory = workflow
    client = factory()
    source_id, source = uploaded(client)
    result = ok(client.post(f"/source-document-versions/{source_id}/confirm-outline", {}))
    assert result["confirmation"]["include_full_text"] is True
    assert result["confirmation"]["selected_node_ids"] == [node["id"] for node in source["parse_result"]["chapters"]]
    saved = app.state.qmd_store.get(source_id)
    assert len(saved["confirmed_qmd"].blocks) == len(saved["source"].blocks)


def test_alias_honors_explicit_false_even_when_all_heading_ids_are_selected(workflow):
    _, _, factory = workflow
    client = factory()
    source_id, source = uploaded(client)
    ids = [node["id"] for node in source["parse_result"]["chapters"]]
    result = ok(client.post(f"/source-document-versions/{source_id}/confirm-outline", {
        "chapter_ids": ids, "include_full_text": False}))
    assert result["confirmation"]["include_full_text"] is False
    assert result["confirmation"]["selected_node_ids"] == ids


def test_alias_honors_explicit_full_text_with_empty_selection(workflow):
    app, _, factory = workflow
    client = factory()
    source_id, _ = uploaded(client)
    result = ok(client.post(f"/source-document-versions/{source_id}/confirm-outline", {
        "chapter_ids": [], "include_full_text": True}))
    assert result["confirmation"]["include_full_text"] is True
    saved = app.state.qmd_store.get(source_id)
    assert len(saved["confirmed_qmd"].blocks) == len(saved["source"].blocks)


def test_alias_unknown_node_is_rejected_without_mutation(workflow):
    app, _, factory = workflow
    client = factory()
    source_id, _ = uploaded(client)
    original = deepcopy(app.state.qmd_store.get(source_id))
    response = client.post(f"/source-document-versions/{source_id}/confirm-outline", {
        "chapter_ids": ["missing_node"], "include_full_text": False})
    assert response.status_code == 422
    assert response.json()["code"] == "UNKNOWN_DIRECTORY_NODE"
    assert app.state.qmd_store.get(source_id) == original


def test_direct_confirmation_rejects_empty_sections_and_duplicate_ids(workflow):
    app, _, factory = workflow
    client = factory()
    source_id, source = uploaded(client)
    original = deepcopy(app.state.qmd_store.get(source_id))
    node = source["parse_result"]["chapters"][0]["id"]
    for body in ({"selected_node_ids": [], "include_full_text": False}, {"selected_node_ids": [node, node]}):
        response = client.post(f"/source-documents/{source_id}/directory-confirmation", body)
        assert response.status_code == 422
        assert app.state.qmd_store.get(source_id) == original
