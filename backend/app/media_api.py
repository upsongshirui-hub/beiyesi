"""媒体的同源流式出口（T5.7 / §2.9 补记）。

做法**照抄讲解音频**（那条路已经实测可用）：内容哈希文件 + 同源 `FileResponse`。
Starlette 的 `FileResponse` 自带 Range 支持，所以 `<video>` 能拖进度条、能边下边播。

地址里**只有 digest**：后缀从元数据里取，前端不必知道是 mp4 还是 webm。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse

from .core import require_roles

router = APIRouter(tags=["教材与 QMD"])


def _store(request: Request):
    store = getattr(request.app.state, "media_store", None)
    if store is None:  # pragma: no cover - create_app 一定会挂上
        from .core import AppError
        raise AppError(503, "MEDIA_STORE_MISSING", "媒体层未初始化")
    return store


@router.get("/source-documents/{source_id}/media/{digest}")
def teacher_media(source_id: str, digest: str, request: Request,
                  actor=Depends(require_roles("teacher", "admin"))):
    """教师侧取媒体（视频/图片）。只认 digest，路径由存储层拼，不接受调用方给路径。"""
    store = _store(request)
    item = request.app.state.qmd_store.owned(source_id, actor)
    path, media_type = store.resolve(digest)
    if (store.meta(digest) or {}).get("kind") == "on-demand-teaching-video":
        from .video_authoring import source_can_read
        if not source_can_read(request, source_id, digest, actor):
            from .core import AppError
            raise AppError(404, "MEDIA_NOT_FOUND", "媒体不存在")
    if (store.meta(digest) or {}).get("source_document_id") not in {None, item["source"].source_document_id}:
        from .core import AppError
        raise AppError(404, "MEDIA_NOT_FOUND", "媒体不存在")
    return FileResponse(path, media_type=media_type,
                        headers={"Cache-Control": "private, max-age=3600",
                                 "X-Content-Type-Options": "nosniff"})


def attach_media(app) -> None:
    app.include_router(router, prefix="/api/v1")
