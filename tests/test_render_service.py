"""独立渲染服务与平台侧客户端测试。"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "backend"))

from app import render_client, render_service  # noqa: E402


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


@pytest.fixture(autouse=True)
def clean_jobs():
    with render_service._LOCK:
        render_service._JOBS.clear()
    yield
    with render_service._LOCK:
        render_service._JOBS.clear()


@pytest.fixture()
def manifest(workdir):
    path = workdir / "job" / "manifest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{}", encoding="utf-8")
    return path


def _wait(client: TestClient, job_id: str, statuses: set[str], timeout: float = 5.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        state = client.get(f"/render/{job_id}").json()
        if state.get("status") in statuses:
            return state
        time.sleep(0.03)
    raise AssertionError(f"等待状态 {statuses} 超时：{client.get(f'/render/{job_id}').json()}")


def test_health_reports_dependencies():
    client = TestClient(render_service.app)
    body = client.get("/healthz").json()
    assert body["ok"] is True and body["service"] == "jinke-render-service"
    assert {"ffmpeg", "ffprobe", "playwright", "font", "browser"} <= set(body["dependencies"])


def test_submit_and_poll_success(manifest, monkeypatch):
    def fake_render(manifest_path, options):
        return {"output_path": str(manifest_path.parent / "teaching-video.mp4"),
                "duration_seconds": 1.0, "has_audio": True, "sentences": 1, "renderer": "test"}

    monkeypatch.setattr(render_service, "render", fake_render)
    client = TestClient(render_service.app)
    submitted = client.post("/render", json={"manifest_path": str(manifest), "timeout_seconds": 60})
    assert submitted.status_code == 202
    job_id = submitted.json()["job_id"]
    state = _wait(client, job_id, {"succeeded"})
    assert state["result"]["has_audio"] is True


def test_cancel_stops_render(manifest, monkeypatch):
    from app.teaching_video_render import RenderCancelled

    def fake_render(manifest_path, options):
        flag = Path(manifest_path).parent / "render-cancel.flag"
        for _ in range(400):
            if flag.is_file():
                raise RenderCancelled("用户已停止视频制作")
            time.sleep(0.01)
        raise AssertionError("取消未到达渲染器")

    monkeypatch.setattr(render_service, "render", fake_render)
    client = TestClient(render_service.app)
    job_id = client.post("/render", json={"manifest_path": str(manifest)}).json()["job_id"]
    _wait(client, job_id, {"running"})
    assert client.post(f"/render/{job_id}/cancel").status_code == 200
    state = _wait(client, job_id, {"cancelled"})
    assert state["error_code"] == "RENDER_CANCELLED"


def test_unknown_job_is_404():
    client = TestClient(render_service.app)
    assert client.get("/render/rnd_missing").status_code == 404
    assert client.post("/render/rnd_missing/cancel").status_code == 404


def _mock_client(handler):
    def factory(_timeout):
        return httpx.Client(transport=httpx.MockTransport(handler), timeout=5.0)
    return factory


def test_client_submits_polls_and_returns_result(workdir, monkeypatch):
    seq = {"poll": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path == "/render":
            return httpx.Response(202, json={"job_id": "rnd_1", "status": "queued"})
        if request.method == "GET" and request.url.path == "/render/rnd_1":
            seq["poll"] += 1
            if seq["poll"] < 2:
                return httpx.Response(200, json={"job_id": "rnd_1", "status": "running"})
            return httpx.Response(200, json={"job_id": "rnd_1", "status": "succeeded",
                                             "result": {"output_path": "x.mp4", "has_audio": True}})
        return httpx.Response(404, json={})

    monkeypatch.setenv("JINKE_RENDER_SERVICE_URL", "http://render.test")
    monkeypatch.setattr(render_client, "_client_factory", _mock_client(handler))
    result = render_client.render_via_service(workdir / "manifest.json", 60, poll_seconds=0)
    assert result["output_path"] == "x.mp4"


def test_client_cancel_propagates(workdir, monkeypatch):
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path))
        if request.method == "POST" and request.url.path == "/render":
            return httpx.Response(202, json={"job_id": "rnd_2"})
        if request.method == "POST" and request.url.path == "/render/rnd_2/cancel":
            return httpx.Response(200, json={"job_id": "rnd_2", "status": "cancelled"})
        return httpx.Response(200, json={"job_id": "rnd_2", "status": "running"})

    monkeypatch.setenv("JINKE_RENDER_SERVICE_URL", "http://render.test")
    monkeypatch.setattr(render_client, "_client_factory", _mock_client(handler))
    with pytest.raises(render_client.RenderServiceError) as caught:
        render_client.render_via_service(workdir / "manifest.json", 60, lambda: True, poll_seconds=0)
    assert caught.value.code == "RENDER_CANCELLED"
    assert ("POST", "/render/rnd_2/cancel") in calls


def test_client_unavailable_raises_for_fallback(workdir, monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    monkeypatch.setenv("JINKE_RENDER_SERVICE_URL", "http://render.test")
    monkeypatch.setattr(render_client, "_client_factory", _mock_client(handler))
    with pytest.raises(render_client.RenderServiceError) as caught:
        render_client.render_via_service(workdir / "manifest.json", 60, poll_seconds=0)
    assert caught.value.code == "RENDER_SERVICE_UNAVAILABLE"
