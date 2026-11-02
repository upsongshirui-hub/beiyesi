"""Selected lessons preserve preceding source setup without expanding content."""
from copy import deepcopy

import pytest

from app.lesson_context import prerequisite_blocks
from app.qmd import DirectoryConfirmation, DirectoryNode, SourceBlock, SourceDocument, build_qmd


@pytest.fixture
def scoped_item():
    def block(identity, text, *, kind="paragraph", level=None, **payload):
        return SourceBlock(block_id=identity, block_type=kind, text=text, outline_level=level,
                           source_anchor=f"word:{identity}", source_hash="a" * 64,
                           payload=payload)
    blocks = [
        block("chapter", "第6章 时间序列", kind="heading", level=0),
        block("introduction", "此处的正文与习题不应导入分节教材。"),
        block("imports", "import numpy as np", kind="code", language="python", code_role="source",
              code_group="setup", native_source={"style": "SourceCode"}),
        block("setup_values", "values = np.arange(6)", kind="code", language="python", code_role="source", code_group="setup"),
        block("prior_output", "values = [0, 1, 2, 3, 4, 5]", kind="code", language="python", code_role="output", code_group="prior_output"),
        block("prior_r", "values <- c(1, 2, 3)", kind="code", language="r", code_role="source", code_group="prior_r"),
        block("unclassified", "return value", kind="code", language="python", code_role="unclassified", code_group="unclassified"),
        block("section_one", "6.1 分解", kind="heading", level=1),
        block("section_body", "分解的教材内容。"),
        block("selected_code", "print(values.mean())", kind="code", language="python", code_role="source", code_group="selected_code"),
        block("section_two", "6.2 趋势", kind="heading", level=1),
        block("later_code", "print(values.sum())", kind="code", language="python", code_role="source", code_group="later_code"),
    ]
    source = SourceDocument(source_document_id="src_context", filename="第6章.docx", media_type="docx",
                            source_sha256="b" * 64, file_bytes=100, parsed_at="2026-09-25T00:00:00+00:00",
                            blocks=blocks, directory=[DirectoryNode(node_id="chapter", title=blocks[0].text, level=0,
                                source_anchor="word:chapter", children=[
                                    DirectoryNode(node_id=identity, title=title, level=1, source_anchor=f"word:{identity}")
                                    for identity, title in [("section_one", "6.1 分解"), ("section_two", "6.2 趋势")]])])
    confirmation = DirectoryConfirmation(include_full_text=False, selected_node_ids=["section_one"], chapter_title="第6章")
    qmd = build_qmd(source, confirmation)
    return {"source": source, "confirmation": confirmation, "qmd": qmd, "confirmed_qmd": qmd.model_copy(deep=True),
            "resources": {"resources": [], "generation_evidence": {"pipeline_version": "design-review-v1", "review": {"verdict": "pass"}}},
            "head_revision_id": "rev_saved", "providers": {"gpt": "gpt-6-astra"}}


def test_only_preceding_python_source_is_exposed_in_source_order(scoped_item):
    original = deepcopy(scoped_item)
    blocks = prerequisite_blocks(scoped_item)
    assert [block.block_id for block in blocks] == ["imports", "setup_values"]
    assert all(block.block_type == "paragraph" and block.origin == "source" for block in blocks)
    assert [block.source_anchor for block in blocks] == [["word:imports"], ["word:setup_values"]]
    assert all(block.source_hash == "a" * 64 for block in blocks)
    assert blocks[0].content == {"text": "import numpy as np", "language": "python", "code_role": "source",
                                 "code_group": "setup", "native_source": {"style": "SourceCode"}}
    assert scoped_item == original
    assert [block.block_id for block in scoped_item["qmd"].blocks] == ["section_one", "section_body", "selected_code"]


def test_returned_blocks_are_detached_and_stable_without_changing_evidence(scoped_item):
    first = prerequisite_blocks(scoped_item)
    second = prerequisite_blocks(scoped_item)
    assert [block.model_dump(mode="json") for block in first] == [block.model_dump(mode="json") for block in second]
    first[0].content["native_source"]["style"] = "changed in preview"
    first[0].source_anchor.append("preview:only")
    assert scoped_item["source"].blocks[2].payload["native_source"]["style"] == "SourceCode"
    assert second[0].source_anchor == ["word:imports"]
    assert scoped_item["resources"]["generation_evidence"] == {"pipeline_version": "design-review-v1", "review": {"verdict": "pass"}}
    assert scoped_item["head_revision_id"] == "rev_saved"


@pytest.mark.parametrize("same_identity", ["block_id", "source_anchor"])
def test_already_displayed_prerequisite_is_not_duplicated(scoped_item, same_identity):
    displayed = prerequisite_blocks(scoped_item)[0]
    if same_identity == "source_anchor":
        displayed.block_id = "teacher_inserted_setup"
    scoped_item["qmd"].blocks.append(displayed)
    assert [block.block_id for block in prerequisite_blocks(scoped_item)] == ["setup_values"]


@pytest.mark.parametrize("selected_ids", [["section_one", "section_two"], ["section_two", "section_one"]])
def test_multiple_sections_use_first_original_section_order(scoped_item, selected_ids):
    scoped_item["confirmation"].selected_node_ids = selected_ids
    scoped_item["qmd"] = build_qmd(scoped_item["source"], scoped_item["confirmation"])
    assert [block.block_id for block in prerequisite_blocks(scoped_item)] == ["imports", "setup_values"]


def test_later_section_receives_all_preceding_source_cells_but_not_outputs(scoped_item):
    scoped_item["confirmation"].selected_node_ids = ["section_two"]
    scoped_item["qmd"] = build_qmd(scoped_item["source"], scoped_item["confirmation"])
    assert [block.block_id for block in prerequisite_blocks(scoped_item)] == ["imports", "setup_values", "selected_code"]


@pytest.mark.parametrize("scope", ["full_text", "chapter_root", "empty_selection", "unconfirmed", "no_qmd"])
def test_no_prerequisites_for_full_or_unavailable_scope(scoped_item, scope):
    if scope == "full_text":
        scoped_item["confirmation"].include_full_text = True
    elif scope == "chapter_root":
        scoped_item["confirmation"].selected_node_ids = ["chapter"]
    elif scope == "empty_selection":
        scoped_item["confirmation"].selected_node_ids = []
    elif scope == "unconfirmed":
        scoped_item["confirmation"] = None
    else:
        scoped_item["qmd"] = scoped_item["confirmed_qmd"] = None
    assert prerequisite_blocks(scoped_item) == []


def test_confirmed_scope_before_generation_can_report_prerequisites(scoped_item):
    scoped_item["qmd"] = None
    assert [block.block_id for block in prerequisite_blocks(scoped_item)] == ["imports", "setup_values"]
