from uuid import uuid4
import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from . import (audit_pack, skill_api, auth, assessments, classes, roster, phone_auth, qmd, lesson_export, lesson_review, model_config,
               generation_capabilities, courses, course_publication, narration, narration_auto, usage, site_feedback, student_works, work_social,
               homepage_video, experiments)
from .config import Settings
from .core import AppError
from .db import configure_database
from .web import attach_web
import ai_zhujiao
from xueyuan.luyou import router as academy_router
from xueyuan.guanli import page_router as academy_admin_page_router
from xueyuan.guanli import router as academy_admin_router
from xueyuan.banji import router as academy_class_router
from xueyuan.shoucang import router as academy_shelf_router
from xueyuan.wenjian import router as academy_asset_router
from shijian.luyou import router as practice_router

# 页面类响应统一安全头（问题清单 P1-24）。
# 说明：页面里仍有内联 <script>（登录页、课件页），所以 script-src 暂留 'unsafe-inline'；
# 学生端 Pyodide 需要 wasm-unsafe-eval / blob:，视频与音频用 blob:。
# frame-ancestors 用 'self' 而不是 'none'：课件预览是同源 iframe，'none' 会把它挡掉。
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval' blob:; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; "
    "media-src 'self' data: blob:; "
    "font-src 'self' data:; "
    "worker-src 'self' blob:; "
    "child-src 'self' blob:; "
    "connect-src 'self' blob:; "
    "frame-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'self'"
)

PERMISSIONS_POLICY = "camera=(), microphone=(self), geolocation=()"

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None):
    settings = settings or Settings()
    from .site_archive import guard_startup
    guard_startup(settings)
    app = FastAPI(title="智商博学教学平台", version="0.1.0")
    app.state.settings = settings
    configure_database(app, settings)
    from .generation_queue import JobRepository, enabled
    if settings.generation_execution not in {'embedded', 'worker'} or settings.process_role not in {'web', 'worker'}:
        raise ValueError('Invalid generation execution mode or process role')
    app.state.generation_repository = JobRepository(app.state.engine) if enabled(settings) else None
    from .document_repository import DocumentRepository
    if settings.document_storage not in {'json', 'database'}:
        raise ValueError('Invalid JINKE_DOCUMENT_STORAGE')
    app.state.document_repository = DocumentRepository(app.state.engine) if settings.document_storage == 'database' else None
    from .narration_auto_repository import bind_for_app
    bind_for_app(app)  # Reject stale JSON configuration before any legacy job loading.
    collection = app.state.document_repository.bind(settings.qmd_storage_dir, 'materials') if app.state.document_repository else None
    if app.state.document_repository:
        from pathlib import Path
        app.state.document_repository.bind(Path(settings.qmd_storage_dir).parent/'narration', 'narration')
    app.state.qmd_store = qmd.QmdStore(settings.qmd_storage_dir, collection=collection,
                                    load_jobs=settings.process_role != 'worker')
    if app.state.document_repository:
        from .document_repository import narration_store_for
        narration_store_for(app)
    # Word authoring has its own jobs and artifacts; other course flows keep
    # using the existing source/QMD store and model adapters.
    from .word_authoring import attach_word_authoring
    attach_word_authoring(app)
    # 媒体层（T5.7）：视频/图片按内容哈希独立存放，**与 JSON 目录分开**。
    from .media_store import MediaStore
    from .media_api import attach_media
    from .video_api import attach_video
    from .ocr_api import attach_ocr
    app.state.media_store = MediaStore(settings.media_storage_dir)
    if enabled(settings):
        from types import SimpleNamespace
        from .teaching_video import jobs
        jobs(SimpleNamespace(app=app))
    from pathlib import Path
    from .generation_recovery import resume_interrupted
    from xiaozhen_app.app import create_town_app

    town_assets = Path(__file__).resolve().parents[2] / "xiaozhen"
    town_data = Path(settings.qmd_storage_dir).parent / "xiaozhen"
    town_subapp, town_engine = create_town_app(town_assets, town_data, app.state.session_factory, settings)
    app.state.town = town_engine

    @app.on_event("startup")
    async def recover_generation_workers():
        import asyncio
        await resume_interrupted(app)
        loop_tasks = getattr(app.state, "_loop_tasks", None)
        if loop_tasks is None:
            loop_tasks = []
            app.state._loop_tasks = loop_tasks
        if enabled(settings):
            from .generation_worker import reap_loop
            app.state.generation_reaper = asyncio.create_task(reap_loop(app.state.generation_repository))
            loop_tasks.append(app.state.generation_reaper)
        app.state.town_task = asyncio.create_task(town_engine.run())
        loop_tasks.append(app.state.town_task)

    @app.on_event("shutdown")
    async def stop_recovery_workers():
        import asyncio
        town_engine.running = False
        current_loop = asyncio.get_running_loop()
        workers = list(getattr(app.state, "recovery_workers", set()))
        workers.extend(getattr(app.state, "_loop_tasks", []))
        same_loop = [w for w in workers if w and w.get_loop() is current_loop]
        for worker in same_loop:
            worker.cancel()
        if same_loop:
            await asyncio.gather(*same_loop, return_exceptions=True)
        if hasattr(app.state, "_loop_tasks"):
            app.state._loop_tasks = [w for w in app.state._loop_tasks if w and w.get_loop() is not current_loop]

    attach_media(app)
    # 视频的"门"（T5.7 落地）：在此之前只有引擎没有入口，教师点不到。
    attach_video(app)
    # OCR 队列的"门"（T1.1 落地）：问题页教师看得见，但先前没有"去识别"这个动作。
    attach_ocr(app)

    @app.middleware("http")
    async def request_safety(request: Request, call_next):
        request.state.request_id = str(uuid4())
        if request.method not in {"GET", "HEAD", "OPTIONS"} and request.url.path.startswith("/api/"):
            origin = request.headers.get("origin", "").rstrip("/")
            if origin not in settings.allowed_origins or request.headers.get("sec-fetch-site") == "cross-site":
                return JSONResponse({"code": "ORIGIN_REJECTED", "message": "请求来源未获许可", "request_id": request.state.request_id, "details": None}, status_code=403)
        try:
            response = await call_next(request)
        except Exception:
            if not request.url.path.startswith("/api/"):
                raise
            logger.exception("API request failed: %s %s request_id=%s", request.method,
                             request.url.path, request.state.request_id)
            response = JSONResponse({"code": "INTERNAL_ERROR", "message": "服务暂时出现问题，请稍后重试。",
                                     "details": None, "request_id": request.state.request_id}, status_code=500)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        # P1-24：防点击劫持 + 权限策略；页面类响应再加 CSP（API 返回 JSON，不需要 CSP）。
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        response.headers["Permissions-Policy"] = PERMISSIONS_POLICY
        if request.url.path.startswith(("/works/", "/works-info/", "/works-zip/", "/works-probe/")):
            response.headers["Referrer-Policy"]="no-referrer"
            response.headers.setdefault("Cache-Control", "no-store")
            response.headers["X-Robots-Tag"]="noindex, nofollow"
        elif not request.url.path.startswith("/api/"):
            response.headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
        if request.url.scheme == "https":
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        if request.url.path.startswith("/api/v1/public/gallery/") and "Cache-Control" in response.headers:
            pass  # gallery documents revalidate; revocable chart images are not stored
        elif request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        elif request.url.path.startswith("/portal-assets/"):
            # Revalidate with the ETag on every load so a restarted server's new
            # scripts are used without the teacher clearing the browser cache.
            response.headers["Cache-Control"] = "no-cache"
        return response

    @app.exception_handler(AppError)
    async def app_error(request: Request, exc: AppError):
        return JSONResponse({"code": exc.code, "message": exc.message, "details": exc.details,
                             "request_id": request.state.request_id}, status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc):
        details = [{"field": ".".join(map(str, e["loc"])), "type": e["type"]} for e in exc.errors()]
        return JSONResponse({"code": "VALIDATION_ERROR", "message": "请求字段不符合要求", "details": details,
                             "request_id": request.state.request_id}, status_code=422)

    @app.exception_handler(IntegrityError)
    async def integrity_error(request: Request, exc):
        return JSONResponse({"code": "DATA_CONFLICT", "message": "数据已变化或存在重复，请刷新重试", "details": None,
                             "request_id": request.state.request_id}, status_code=409)

    @app.get("/api/v1/health")
    def health():
        return {"status": "ok", "stage": "M1"}

    app.include_router(auth.router, prefix="/api/v1")
    app.include_router(phone_auth.router, prefix="/api/v1")
    app.include_router(roster.router, prefix="/api/v1")
    app.include_router(classes.router, prefix="/api/v1")
    app.include_router(courses.router, prefix="/api/v1")
    app.include_router(assessments.router, prefix="/api/v1")
    app.include_router(experiments.router, prefix="/api/v1")
    app.include_router(academy_router, prefix="/api/v1")
    app.include_router(academy_admin_router, prefix="/api/v1")
    app.include_router(academy_class_router, prefix="/api/v1")
    app.include_router(academy_shelf_router, prefix="/api/v1")
    app.include_router(academy_asset_router, prefix="/api/v1")
    app.include_router(practice_router, prefix="/api/v1")
    app.include_router(course_publication.router, prefix="/api/v1")
    app.include_router(qmd.router, prefix="/api/v1")
    app.include_router(lesson_export.router, prefix="/api/v1")
    from .word_course_access import router as word_course_access_router
    app.include_router(word_course_access_router, prefix="/api/v1")
    app.include_router(lesson_review.router, prefix="/api/v1")
    app.include_router(generation_capabilities.router, prefix="/api/v1")
    app.include_router(narration.router, prefix="/api/v1")
    app.include_router(narration_auto.router, prefix="/api/v1")
    app.include_router(usage.router, prefix="/api/v1")
    app.include_router(audit_pack.router, prefix="/api/v1")
    app.include_router(model_config.router, prefix="/api/v1")
    app.include_router(skill_api.router, prefix="/api/v1")
    app.include_router(site_feedback.router, prefix="/api/v1")
    app.include_router(homepage_video.router, prefix="/api/v1")
    from . import work_bundles
    app.include_router(work_bundles.static)
    app.include_router(work_bundles.router,prefix="/api/v1")
    app.include_router(work_social.router, prefix="/api/v1")
    app.include_router(student_works.router, prefix="/api/v1")
    ai_zhujiao.attach(app)
    app.include_router(academy_admin_page_router)
    app.mount("/xiaozhen", town_subapp)
    attach_web(app)
    return app


app = create_app()
