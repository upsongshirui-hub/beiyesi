"""审核草稿逐条采纳（T4.4）。

原实现只能整份载入。现在教师可以勾选要采纳的资源，未勾选的留在草稿里、不进入课程，
并且取舍要如实记进草稿证据——否则事后没人知道这份课程是"部分采纳"来的。
"""
from copy import deepcopy

from app import lesson_pipeline as pipeline

from test_lesson_review import prepare_candidate
from test_qmd_api import ok, workflow  # noqa: F401 —— workflow 是 fixture，必须导入才会被发现


def _two_item_plan(monkeypatch):
    """样例教材只产出一个设计项；临时拆成两项，才能验证"只采纳其中一项"。"""
    original = pipeline._local_blueprint

    def plan(qmd):
        result = original(qmd)
        first = deepcopy(result["items"][0])
        second = deepcopy(first)
        second["item_id"] = f"{first['item_id']}_b"
        second["title"] = f"{first['title']}（其二）"
        result["items"] = [first, second]
        return result

    monkeypatch.setattr(pipeline, "_local_blueprint", plan)


def _draft(client, job):
    return ok(client.get(f"/generation-jobs/{job['job_id']}/review-draft"))


def test_only_the_accepted_resources_are_installed(workflow, monkeypatch):
    _two_item_plan(monkeypatch)
    client, source_id, before, job, _ = prepare_candidate(workflow, monkeypatch)
    route = f"/generation-jobs/{job['job_id']}/review-draft"
    resources = [resource for resource in _draft(client, job)["resources"] if resource.get("id")]
    # 草稿里既有设计驱动的资源，也有教材原文/模板补充；逐条采纳按资源 id 生效。
    designed = [resource for resource in resources if resource.get("blueprint_item_id")]
    assert len(designed) >= 2, "样例应产生多个设计资源，才能验证逐条采纳"

    accepted = [designed[0]["id"]]
    installed = ok(client.post(route, {"expected_head_revision_id": before["revision_id"],
                                      "accepted_resource_ids": accepted}))
    assert installed["review_draft_job_id"] == job["job_id"]
    assert [resource["id"] for resource in installed["resources"]] == accepted

    after = ok(client.get(f"/source-documents/{source_id}"))
    assert [resource["id"] for resource in after["resources"]] == accepted

    review = after["generation_evidence"]["review_draft"]
    assert review["partial"] is True, "部分采纳必须留痕"
    assert review["accepted_resource_ids"] == accepted
    rejected = {resource["blueprint_item_id"] for resource in designed
                if resource["id"] not in accepted}
    assert set(review["rejected_item_ids"]) == rejected
    assert any("其余未采纳" in warning for warning in after["resource_warnings"])
    # 原任务仍是审核未通过：逐条采纳不会把失败结论洗成成功。
    assert after["generation_evidence"]["final_review_report"]["verdict"] != "pass"


def test_installing_without_a_selection_still_takes_the_whole_draft(workflow, monkeypatch):
    client, source_id, before, job, _ = prepare_candidate(workflow, monkeypatch)
    route = f"/generation-jobs/{job['job_id']}/review-draft"
    draft = _draft(client, job)
    before_ids = [resource["id"] for resource in draft["resources"]]

    ok(client.post(route, {"expected_head_revision_id": before["revision_id"]}))
    after = ok(client.get(f"/source-documents/{source_id}"))
    assert [resource["id"] for resource in after["resources"]] == before_ids
    assert "partial" not in after["generation_evidence"]["review_draft"]


def test_invalid_selections_are_rejected_without_touching_the_course(workflow, monkeypatch):
    client, source_id, before, job, _ = prepare_candidate(workflow, monkeypatch)
    route = f"/generation-jobs/{job['job_id']}/review-draft"

    unknown = client.post(route, {"expected_head_revision_id": before["revision_id"],
                                  "accepted_resource_ids": ["not-in-draft"]})
    assert unknown.status_code == 422
    assert unknown.json()["code"] == "UNKNOWN_DRAFT_RESOURCE"
    assert unknown.json()["details"]["resource_ids"] == ["not-in-draft"]

    empty = client.post(route, {"expected_head_revision_id": before["revision_id"],
                                "accepted_resource_ids": []})
    assert empty.status_code == 422
    assert empty.json()["code"] == "EMPTY_DRAFT_SELECTION"

    # 失败的选择不得改动课程。
    after = ok(client.get(f"/source-documents/{source_id}"))
    assert after["revision_id"] == before["revision_id"]
    assert after.get("resources") == [] or not after.get("resources")
