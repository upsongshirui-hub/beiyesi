from app.lesson_export import export_html
from test_qmd_api import workflow, uploaded, confirm, generate


def test_export_requires_owner_and_generated_qmd(workflow):
    app, _, factory = workflow
    client, other = factory(), factory("teacher_b")
    source_id, source = uploaded(client)
    path = f"/source-documents/{source_id}/export-html"
    assert client.get(path).status_code == 409
    assert other.get(path).status_code == 404
    confirm(client, source_id, source)
    assert generate(client, source_id, "word_to_qmd", dry_run=True)["status"] == "succeeded"
    item = app.state.qmd_store.get(source_id)
    item["qmd"].blocks[0].content = '</script><script>alert("textbook example")</script>'
    exported = export_html(item)
    assert '</script><script>alert' not in exported
    assert r'\u003c/script\u003e' in exported
    assert exported.count("<script>") == 1
    assert exported.count("</script>") == 1
    response = client.get(path)
    assert response.status_code == 200
    assert response.headers["content-disposition"].startswith("attachment;")
    assert "mountLessonPreview(document.body,state.resources)" in response.text
    assert "function mountPythonNotebooks(" in response.text
    assert "new Worker(" in response.text
    assert 'setNotebookFontData("T1RUTw' in response.text
    assert "SIL OPEN FONT LICENSE Version 1.1" in response.text
    assert "KaTeX" in response.text
    assert "url(fonts/" not in response.text
    assert "import {renderPythonNotebook" not in response.text
    assert "</script>" not in exported.split("<script>", 1)[1].rsplit("</script>", 1)[0]
