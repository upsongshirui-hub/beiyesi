"""Section acceptance selects source subtrees before either generation job."""
from argparse import Namespace
import importlib.util
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

from fastapi.testclient import TestClient
import pytest


spec = importlib.util.spec_from_file_location("accept_qmd_sections", Path(__file__).parents[2] / "tools/accept_qmd.py")
acceptance = importlib.util.module_from_spec(spec)
spec.loader.exec_module(acceptance)


def sample_docx():
    paragraphs = [
        ("1", "第9章 时间序列"), (None, "整章引言不属于所选范围"),
        ("2", "9.1 分解方法"), (None, "序列可以分为趋势、季节与残差。"),
        ("3", "9.1.1 加法分解"), (None, "加法分解保留在父节中。"),
        ("2", "9.2 趋势分析"), (None, "观察时间序列的趋势变化。"),
        ("2", "9.3 未选择的预测"), (None, "此节不得进入生成结果。"),
    ]
    body = "".join('<w:p>' + (f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else "") +
                   f'<w:r><w:t>{text}</w:t></w:r></w:p>' for style, text in paragraphs)
    styles = "".join(f'<w:style w:type="paragraph" w:styleId="{level}"><w:name w:val="标题 {level}"/>'
                     f'<w:pPr><w:outlineLvl w:val="{level - 1}"/></w:pPr></w:style>' for level in (1, 2, 3))
    namespace = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    result = BytesIO()
    with ZipFile(result, "w") as archive:
        archive.writestr("word/document.xml", f'<w:document {namespace}><w:body>{body}</w:body></w:document>')
        archive.writestr("word/styles.xml", f'<w:styles {namespace}>{styles}</w:styles>')
    return result.getvalue()


@pytest.fixture
def workflow(tmp_path, monkeypatch):
    materials = tmp_path / "input"
    materials.mkdir()
    (materials / "第9章_时间序列.docx").write_bytes(sample_docx())
    args = Namespace(materials=str(materials), output=str(tmp_path / "acceptance"),
                     chapter=[9], sections=["9.2", "9.1"], mode="local", serve_port=None, resume=False)
    requests = []
    class RecordingClient(TestClient):
        def post(self, url, **kwargs):
            requests.append((url, kwargs.get("json")))
            return super().post(url, **kwargs)
    monkeypatch.setattr(acceptance, "TestClient", RecordingClient)
    return args, requests


def read_result(args):
    output = Path(args.output)
    report = json.loads((output / "report.json").read_text(encoding="utf-8"))
    sample = report["samples"][0]
    saved = json.loads((output / "materials" / (sample["source_document_id"] + ".json")).read_text(encoding="utf-8"))
    return report, sample, saved


def test_api_generates_only_selected_subtrees_in_source_order(workflow):
    args, requests = workflow
    acceptance.run(args)
    report, sample, saved = read_result(args)
    scope = sample["generation_scope"]
    assert report["requested_sections"] == ["9.2", "9.1"]
    assert scope["sections"] == ["9.1", "9.2"]
    assert scope["include_full_text"] is False
    assert scope["source_total_blocks"] == 10
    assert scope["selected_source_blocks"] == sample["qmd_blocks"] == 6
    confirmation = next(body for url, body in requests if url.endswith("/confirm-outline"))
    assert confirmation["include_full_text"] is False
    assert confirmation["chapter_ids"] == scope["chapter_ids"]
    assert saved["confirmation"]["selected_node_ids"] == scope["chapter_ids"]
    assert [job["operation"] for job in sample["jobs"]] == ["word_to_qmd", "qmd_to_resources"]
    assert all(job["dry_run"] is True for job in sample["jobs"])
    expected = saved["source"]["blocks"][2:8]
    assert [block["block_id"] for block in saved["qmd"]["blocks"]] == [block["block_id"] for block in expected]
    assert [block["source_anchor"] for block in saved["qmd"]["blocks"]] == [[block["source_anchor"]] for block in expected]
    assert [block["content"] for block in saved["qmd"]["blocks"] if block["block_type"] == "heading"] == [
        "9.1 分解方法", "9.1.1 加法分解", "9.2 趋势分析"]
    selected_ids = {block["block_id"] for block in expected}
    assert all(resource["source_block_id"] in selected_ids for resource in saved["resources"]["resources"])
    # The immutable GPT-operation output already has the subset. There was no
    # full-chapter generation followed by a preview-only truncation.
    job = json.loads((Path(args.output) / "materials" / (sample["jobs"][0]["job_id"] + ".json")).read_text(encoding="utf-8"))
    assert [block["block_id"] for block in job["result"]["qmd"]["blocks"]] == [block["block_id"] for block in expected]


@pytest.mark.parametrize("original,requested", [(None, ["9.1", "9.2"]), (["9.1"], ["9.2"]), (["9.1"], None)])
def test_resume_rejects_changed_scope_without_touching_saved_materials(workflow, original, requested):
    args, requests = workflow
    args.sections = original
    acceptance.run(args)
    output = Path(args.output)
    files = [output / "report.json", *sorted((output / "materials").glob("*.json"))]
    before = {file.name: file.read_bytes() for file in files}
    requests.clear()
    args.resume = True
    args.sections = requested
    with pytest.raises(RuntimeError, match="different section scope"):
        acceptance.run(args)
    assert not any(url.endswith("/generation-jobs") or url.endswith("/confirm-outline") or url.endswith("/revisions")
                   for url, _ in requests)
    assert before == {file.name: file.read_bytes() for file in files}
    assert set(before) == {"report.json", *(file.name for file in (output / "materials").glob("*.json"))}


def test_same_scope_resume_accepts_reversed_argument_order(workflow):
    args, requests = workflow
    acceptance.run(args)
    args.resume = True
    args.sections = ["9.1", "9.2"]
    requests.clear()
    acceptance.run(args)
    _, sample, _ = read_result(args)
    assert sample["resumed_qmd"] is True
    assert [job["operation"] for job in sample["jobs"]] == ["qmd_to_resources"]
    assert not any(url.endswith("/confirm-outline") for url, _ in requests)


@pytest.mark.parametrize("sections,match", [(["9.1", "9.1"], "Duplicate"), (["9.a"], "numbered"),
                                          (["6.1"], "belong"), (["9.1", "9.1.1"], "Overlapping")])
def test_bad_section_arguments_rejected_before_writing(workflow, sections, match):
    args, requests = workflow
    args.sections = sections
    with pytest.raises(ValueError, match=match):
        acceptance.run(args)
    assert not Path(args.output).exists()
    assert requests == []


def test_missing_section_rejected_before_confirmation_or_generation(workflow):
    args, requests = workflow
    args.sections = ["9.99"]
    with pytest.raises(ValueError, match="Requested sections not found: 9.99"):
        acceptance.run(args)
    assert not any(url.endswith("/confirm-outline") or url.endswith("/generation-jobs") for url, _ in requests)


def test_sections_require_one_chapter():
    with pytest.raises(ValueError, match="exactly one"):
        acceptance.validate_sections([6, 8], ["6.1", "6.2"])
