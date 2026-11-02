from copy import deepcopy

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select

from .core import AppError, begin_idempotency, finish_idempotency, get_db, require_roles
from .models import Classroom, ClassroomMember, PublishedCourse, ReadingProgress, TenantMember, utcnow
from .qmd import _settings_store, source_media_response


router = APIRouter(tags=["学生课程"])


def allowed_scenes(db, actor, course):
    teacher = db.get(TenantMember, course.teacher_member_id)
    if not teacher or teacher.status != "active" or teacher.user.status != "active":
        return []
    memberships = set(db.scalars(
        select(ClassroomMember.classroom_id)
        .join(Classroom, (Classroom.id == ClassroomMember.classroom_id) &
              (Classroom.tenant_id == ClassroomMember.tenant_id))
        .where(ClassroomMember.tenant_id == actor.tenant_id,
               ClassroomMember.member_id == actor.id,
               ClassroomMember.status == "active", Classroom.status == "active",
               Classroom.teacher_member_id == course.teacher_member_id)
    ))
    return [scene for scene in course.lesson_json["course"]["scenes"]
            if scene == "gongkai" or scene.removeprefix("banji:") in memberships]


def authorized_course(db, actor, course_id, scene, version=None):
    course = db.scalar(select(PublishedCourse).where(
        PublishedCourse.tenant_id == actor.tenant_id,
        PublishedCourse.course_id == course_id,
        PublishedCourse.status == "published",
    ))
    if not course or scene not in allowed_scenes(db, actor, course):
        raise AppError(404, "COURSE_UNAVAILABLE", "课件未发布、已撤回或不属于当前班级。")
    if version is not None and version != course.version:
        raise AppError(409, "COURSE_VERSION_CHANGED", "课件版本已更新，请从课程列表重新进入。")
    return course


def visible_lesson(db, actor, course):
    lesson = deepcopy(course.lesson_json)
    scenes = allowed_scenes(db, actor, course)
    lesson["course"]["scenes"] = scenes
    lesson["course"]["sceneLabels"] = {
        scene: lesson["course"]["sceneLabels"].get(scene, "") for scene in scenes
    }
    # 学生端有两个面，这里关的是**原生活动路由面**（实验页 / 章末测试提交 / 讨论 / 下载），
    # 不是互动阅读面：阅读面走 iframe（/portal-assets/published-lesson.html）并由
    # web/lesson-preview.js 渲染，**不读这四个开关**，所以互动图表、受控实验演示、
    # Python 运行区在开关为 False 时照常可用。
    # 别把这里读成"学生看不到实验"——能看到和能玩到，只是还不能提交与评分。
    lesson["course"]["capabilities"] = dict(
        experiment=False, assessment=False, discussion=False, download=False
    )
    lesson["course"]["download"] = False
    return lesson


@router.get("/courses/{course_id}/media/{asset_path:path}")
def published_media(course_id: str, asset_path: str, scene: str, request: Request,
                    version: str | None = None, db=Depends(get_db),
                    actor=Depends(require_roles("student"))):
    course = authorized_course(db, actor, course_id, scene, version)
    source_id = (course.lesson_json.get("interactive") or {}).get("sourceDocumentId")
    # T5.7：平台自己生成的视频/图片也走这条**学生侧**入口（地址里只有 digest）。
    # 刻意复用这条既有路由而不是新加一条：`/courses/{id}/media/{path:path}` 已经存在，
    # 再挂一条同形路由会互相遮蔽。归属校验靠媒体元数据里的 source_document_id。
    media_store = getattr(request.app.state, "media_store", None)
    if media_store is not None and len(asset_path) == 64 and all(ch in "0123456789abcdef" for ch in asset_path):
        meta = media_store.meta(asset_path)
        permitted = bool(meta and (source_id is None or meta.get("source_document_id") == source_id))
        if meta and meta.get("kind") in {"on-demand-teaching-video", "teaching-video-clip"}:
            from .video_authoring import source_can_read
            blocks = (course.lesson_json.get("interactive") or {}).get("blocks", [])
            referenced = any(block.get("block_type") == "video" and isinstance(block.get("content"), dict)
                             and block["content"].get("media_digest") == asset_path for block in blocks)
            owner = db.get(TenantMember, course.teacher_member_id)
            permitted = bool(source_id and referenced and owner and source_can_read(request, source_id, asset_path, owner))
        if permitted:
            path, media_type = media_store.resolve(asset_path)
            response = FileResponse(path, media_type=media_type)
            response.headers["Accept-Ranges"] = "bytes"
            return response
    if not source_id:
        raise AppError(404, "MEDIA_NOT_FOUND", "已发布课件没有对应图片。")
    item = _settings_store(request).get(source_id)
    if not item or item.get("course_id") != course_id:
        raise AppError(404, "MEDIA_NOT_FOUND", "已发布课件的图片不可用。")
    return source_media_response(_settings_store(request), item, asset_path)


def progress_record(db, actor, course, scene):
    return db.scalar(select(ReadingProgress).where(
        ReadingProgress.tenant_id == actor.tenant_id,
        ReadingProgress.member_id == actor.id,
        ReadingProgress.course_id == course.course_id,
        ReadingProgress.scene == scene,
        ReadingProgress.version == course.version,
    ))


def progress_view(course, record):
    total = len(course.lesson_json["sections"])
    completed = record.completed_json if record else []
    return dict(
        completed=completed, total=total, done=len(completed), contentTotal=total,
        labDone=0, labTotal=0, assessmentTotal=0, submitted=False, accuracy=None,
        resume=record.resume if record else "",
        updated=record.updated_at.isoformat() if record else "",
    )


def dashboard_courses(db, actor, classes):
    courses, progress, recent = [], {}, []
    published = db.scalars(select(PublishedCourse).where(
        PublishedCourse.tenant_id == actor.tenant_id,
        PublishedCourse.status == "published",
    ).order_by(PublishedCourse.updated_at.desc()))
    for course in published:
        scenes = allowed_scenes(db, actor, course)
        if not scenes:
            continue
        courses.append(visible_lesson(db, actor, course)["course"])
        for scene in scenes:
            record = progress_record(db, actor, course, scene)
            progress[course.course_id + "|" + scene] = progress_view(course, record)
            if record and (record.resume or record.completed_json):
                recent.append(dict(
                    id=record.id, courseId=course.course_id,
                    courseTitle=course.lesson_json["course"]["title"], scene=scene,
                    kind="content", text="阅读至当前保存位置",
                    createdAt=record.updated_at.isoformat(),
                ))
        for classroom in classes:
            if "banji:" + classroom["id"] in scenes:
                classroom["courses"].append(course.course_id)
    recent.sort(key=lambda item: item["createdAt"], reverse=True)
    return dict(courses=courses, progress=progress, classes=classes, recent=recent[:20])


@router.get("/courses/{course_id}/content")
def content(course_id: str, scene: str, request: Request, version: str | None = None,
            db=Depends(get_db), actor=Depends(require_roles("student"))):
    course = authorized_course(db, actor, course_id, scene, version)
    from .word_course_access import attach_published_site
    return attach_published_site(request, db, actor, course, visible_lesson(db, actor, course), scene)


@router.get("/courses/{course_id}/progress")
def read_progress(course_id: str, scene: str, version: str | None = None,
                  db=Depends(get_db), actor=Depends(require_roles("student"))):
    course = authorized_course(db, actor, course_id, scene, version)
    return progress_view(course, progress_record(db, actor, course, scene))


class ProgressUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: str = Field(min_length=1, max_length=160)
    resume: str | None = Field(default=None, min_length=1, max_length=160)
    completed: str | None = Field(default=None, min_length=1, max_length=160)

    @model_validator(mode="after")
    def has_update(self):
        if self.resume is None and self.completed is None:
            raise ValueError("missing progress update")
        return self


@router.post("/courses/{course_id}/progress")
def save_progress(course_id: str, scene: str, body: ProgressUpdate, request: Request,
                  version: str | None = None, db=Depends(get_db),
                  actor=Depends(require_roles("student"))):
    course = authorized_course(db, actor, course_id, scene, body.version)
    if version is not None and version != body.version:
        raise AppError(409, "COURSE_VERSION_CHANGED", "请求中的课件版本不一致。")
    sections = course.lesson_json["sections"]
    if body.completed and body.completed not in {section["id"] for section in sections}:
        raise AppError(422, "INVALID_SECTION", "章节不属于当前课件。")
    if body.resume and body.resume not in {
        block["id"] for section in sections for block in section["blocks"]
    }:
        raise AppError(422, "INVALID_POSITION", "阅读位置不属于当前课件。")
    db.scalar(select(TenantMember).where(TenantMember.id == actor.id).with_for_update())
    payload = {**body.model_dump(), "scene": scene}
    previous = begin_idempotency(db, request, actor, payload)
    if previous is not None:
        return previous
    record = progress_record(db, actor, course, scene)
    if not record:
        record = ReadingProgress(
            tenant_id=actor.tenant_id, member_id=actor.id, course_id=course_id,
            scene=scene, version=course.version, completed_json=[], resume="",
        )
        db.add(record)
    if body.resume:
        record.resume = body.resume
    if body.completed:
        record.completed_json = sorted(set(record.completed_json) | {body.completed})
    record.updated_at = utcnow()
    result = progress_view(course, record)
    finish_idempotency(db, request, actor, payload, result)
    db.commit()
    return result
