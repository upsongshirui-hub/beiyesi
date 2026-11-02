"""媒体层与视频通道（T5.7）。

**测试不联网、不花钱**：桥调用被替换成预制输出，`_download` 也被替换。
验证的是平台侧的存储语义、错误处理，以及"参数走临时文件"这类容易踩的细节。
"""
import json

import pytest

from app.core import AppError
from app.media_store import MediaStore, media_type_for
from app import video


class _Completed:
    def __init__(self, stdout):
        self.stdout = stdout
        self.stderr = ""
        self.returncode = 0


@pytest.fixture(autouse=True)
def _bridge_transport(monkeypatch):
    """这些用例验证的是**经 DSH 的桥**那条路（monkeypatch 的是 `subprocess.run`）。

    默认传输已改成"平台直连 MCP 工具"（因为平台进程树读不了 ~/.dsh），所以这里显式切回桥。
    直连那条路另有测试（`test_platform_calls_tools_directly`）。
    """
    monkeypatch.setenv("JINKE_TOOL_TRANSPORT", "dsh")


def test_the_store_is_content_addressed_and_reuses(tmp_path):
    store = MediaStore(tmp_path)
    first = store.save(b"\x00\x01video-bytes", suffix=".mp4", meta={"source_document_id": "src"})
    again = store.save(b"\x00\x01video-bytes", suffix=".mp4")
    assert first["digest"] == again["digest"], "内容相同 → 同一个 digest"
    assert again["reused"] is True, "第二次不该重复占用空间"
    assert first["media_type"] == "video/mp4"
    path, media_type = store.resolve(first["digest"])
    assert path.is_file() and media_type == "video/mp4"
    assert store.url(first["digest"], "src").endswith(f"/media/{first['digest']}")


def test_the_store_refuses_bad_digests_and_unknown_types(tmp_path):
    store = MediaStore(tmp_path)
    for bad in ("../../etc/passwd", "x" * 63, "Z" * 64, ""):
        with pytest.raises(AppError) as failure:
            store.path(bad, ".mp4")
        assert failure.value.code == "MEDIA_NOT_FOUND", f"{bad!r} 不该被当成合法 digest"
    with pytest.raises(AppError) as failure:
        media_type_for(".exe")
    assert failure.value.code == "MEDIA_TYPE_UNSUPPORTED"
    with pytest.raises(AppError) as failure:
        store.save(b"payload", suffix=".exe")
    assert failure.value.code == "MEDIA_TYPE_UNSUPPORTED", "不支持的类型要在写之前拒绝"
    with pytest.raises(AppError) as failure:
        store.save(b"", suffix=".mp4")
    assert failure.value.code == "MEDIA_EMPTY"


def test_video_status_is_honest_about_cost_and_trigger():
    status = video.video_status()
    assert status["tool_present"] is True
    assert status["async_and_paid"] is True, "异步 + 收费这件事必须写在状态里"
    assert "按需触发" in status["trigger"], "要写明它不是自动流程"


def test_request_shape_goes_through_the_bridge_and_costs_nothing(monkeypatch):
    seen = {}

    def runner(server, tool, args, **kwargs):
        seen.update(tool=tool, args=args)
        return {"endpoint": "https://x/api/v1", "body": {"model": "m"}}

    monkeypatch.setattr("app.dsh_runtime.call_tool", runner)
    shape = video.request_shape("画一个片头", settings=None)
    assert shape["endpoint"].endswith("/api/v1")
    assert seen == {"tool": "video_request", "args": {"prompt": "画一个片头"}}


def test_generate_video_downloads_and_stores_into_the_media_layer(tmp_path, monkeypatch):
    payload = {"video_url": "https://oss.example/v.mp4", "model": "wanx2.1-t2v-turbo",
               "task_id": "t1", "elapsed_ms": 1234}
    monkeypatch.setattr("app.dsh_runtime.call_tool", lambda *a, **k: payload)
    monkeypatch.setattr("app.video._download", lambda url: b"fake-mp4-bytes")
    store = MediaStore(tmp_path)
    saved = video.generate_video("片头", media_store=store, source_document_id="src")
    assert saved["bytes"] == len(b"fake-mp4-bytes")
    assert saved["media_type"] == "video/mp4"
    assert saved["task_id"] == "t1"
    assert saved["url"].endswith(saved["digest"])
    assert store.resolve(saved["digest"])[1] == "video/mp4"
    assert (store.meta(saved["digest"]) or {}).get("source_document_id") == "src"


def test_bridge_failures_are_never_silent_success(tmp_path, monkeypatch):
    store = MediaStore(tmp_path)
    from app.qmd import ProviderError
    for code in ("DSH_TOOL_FAILED", "DSH_RESULT_MISSING", "DSH_RUNTIME_FAILED"):
        def failure(*a, _code=code, **kw):
            raise ProviderError("任务失败", _code, False)
        monkeypatch.setattr("app.dsh_runtime.call_tool", failure)
        with pytest.raises(AppError) as failure:
            video.generate_video("x", media_store=store, source_document_id="src")
        assert failure.value.code == code

    # 工具返回里没有 video_url → 必须报错，不能"成功但没东西"
    monkeypatch.setattr("app.dsh_runtime.call_tool", lambda *a, **k: {"task_id": "t"})
    with pytest.raises(AppError) as failure:
        video.generate_video("x", media_store=store, source_document_id="src")
    assert failure.value.code == "VIDEO_NO_URL"


def test_download_refuses_absurdly_large_files(monkeypatch):
    class _Response:
        status_code = 200
        headers = {"content-length": str(video.MAX_DOWNLOAD_BYTES + 1)}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class _Client:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def stream(self, method, url):
            return _Response()

    import httpx
    monkeypatch.setattr(httpx, "Client", _Client)
    with pytest.raises(AppError) as failure:
        video._download("https://oss.example/huge.mp4")
    assert failure.value.code == "VIDEO_TOO_LARGE"
