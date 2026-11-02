"""Complete draft recovery and reversible deletion through the teacher API."""
from copy import deepcopy

from app.qmd import QmdStore
from test_qmd_api import workflow, uploaded, confirm, ok  # noqa: F401
from test_m1 import setup, teacher, student  # noqa: F401
from test_qmd_api import sample_docx


def draft(workflow):
    app, settings, factory = workflow
    client = factory()
    source, result = uploaded(client)
    confirm(client, source, result)
    store = app.state.qmd_store
    item = store.get(source)
    store.put_qmd(source, item["confirmed_qmd"])
    bundle = {"resources": [{"id": "test-video", "type": "video", "digest": "a" * 64}],
              "generation_evidence": {"final_review_report": {"verdict": "pass"}}}
    store.put_resources(source, bundle)
    return client, source, item, store


def test_restore_complete_draft_and_undo_rollback_after_restart(workflow):
    client, source, item, store = draft(workflow)
    old_head = item["head_revision_id"]
    old_qmd = item["qmd"].model_dump(mode="json")
    old_bundle = deepcopy(item["resources"])
    item["qmd"] = item["qmd"].model_copy(update={"chapter_title": "错误课件"})
    item["resources"] = {"resources": []}
    store.new_revision(item, "teacher_edit")
    changed = item["head_revision_id"]
    response = ok(client.post(f"/source-documents/{source}/rollback", {"expected_head_revision_id": changed}))
    assert response["qmd"] == old_qmd and item["resources"] == old_bundle
    assert response["head_revision_id"] not in {changed, old_head}
    history = ok(client.get(f"/source-documents/{source}/revisions"))["items"]
    assert history[0]["restored_from_revision_id"] == old_head
    restored = QmdStore(store.storage_dir)
    again = restored.get(source)
    restored.rollback(again, changed, again["head_revision_id"])
    assert again["qmd"].chapter_title == "错误课件" and again["resources"]["resources"] == []


def test_rollback_and_delete_protect_other_teacher_and_concurrent_edit(workflow):
    client, source, item, store = draft(workflow)
    other = workflow[2]("teacher_b")
    body = {"expected_head_revision_id": item["head_revision_id"]}
    assert other.get(f"/source-documents/{source}/revisions").status_code == 404
    assert other.post(f"/source-documents/{source}/rollback", body).status_code == 404
    store.new_revision(item, "teacher_edit")
    assert client.post(f"/source-documents/{source}/rollback", body).status_code == 409
    job = store.create_job(source, "qmd_to_resources")
    body["expected_head_revision_id"] = item["head_revision_id"]
    assert client.post(f"/source-documents/{source}/rollback", body).json()["code"] == "GENERATION_IN_PROGRESS"
    headers = {"Origin": "http://testserver", "X-CSRF-Token": client.csrf}
    assert client.http.delete(f"/api/v1/source-documents/{source}", headers=headers).status_code == 409
    assert not item.get("deleted_at")
    store.update_job(job["job_id"], status="cancelled")


def test_deleted_source_is_hidden_and_restoration_is_owner_scoped(workflow):
    client, source, item, store = draft(workflow)
    other = workflow[2]("teacher_b")
    headers = {"Origin": "http://testserver", "X-CSRF-Token": client.csrf}
    result = ok(client.http.delete(f"/api/v1/source-documents/{source}", headers=headers))
    assert result["recoverable"]
    assert client.get(f"/source-documents/{source}").status_code == 404
    assert ok(client.get("/source-documents"))["items"] == []
    deleted = ok(client.get("/source-documents?deleted=true"))["items"]
    assert deleted[0]["source_document_id"] == source
    assert other.post(f"/source-documents/{source}/restore").status_code == 404
    assert other.get("/source-documents?deleted=true").json()["items"] == []
    ok(client.post(f"/source-documents/{source}/restore"))
    assert client.get(f"/source-documents/{source}").status_code == 200
    assert item["resources"]["resources"][0]["digest"] == "a" * 64


def test_delete_withdraws_student_release_and_restore_requires_republication(setup):
    app, _, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    pupil, _ = student(admin, factory, number="008891")
    output = ok(instructor.write("/source-documents/uploads", files={"file": ("test.docx", sample_docx())}))
    source = output["source_document_id"]
    ok(instructor.write(f"/source-document-versions/{source}/confirm-outline", {
        "include_full_text": True, "chapter_ids": [], "course_title": "测试课程", "chapter_title": "错误课件",
        "audience": "本科生", "learning_objectives": []}))
    store = app.state.qmd_store
    item = store.get(source)
    store.put_qmd(source, item["confirmed_qmd"])
    release = ok(instructor.write(f"/source-documents/{source}/publish", {"public": True}))
    content_url = f"/courses/{release['course_id']}/content?scene=gongkai&version={release['version']}"
    assert pupil.get(content_url).status_code == 200
    headers = {"Origin": "http://testserver", "X-CSRF-Token": instructor.csrf}
    ok(instructor.http.delete(f"/api/v1/source-documents/{source}", headers=headers))
    assert pupil.get(content_url).status_code == 404
    assert all(course["course_id"] != release["course_id"] for course in ok(instructor.get("/teacher/published-courses"))["items"])
    assert all(course["id"] != release["course_id"] for course in ok(pupil.get("/student/dashboard"))["courses"])
    ok(instructor.write(f"/source-documents/{source}/restore"))
    assert pupil.get(content_url).status_code == 404
    publication = ok(instructor.get(f"/source-documents/{source}/publication"))["publication"]
    assert publication["status"] == "withdrawn"
    history = ok(instructor.get(f"/source-documents/{source}/publication/versions"))["items"]
    assert history and history[0]["version"] == release["version"]
    republished = ok(instructor.write(f"/source-documents/{source}/publish", {"public": True}))
    assert pupil.get(f"/courses/{republished['course_id']}/content?scene=gongkai&version={republished['version']}").status_code == 200
