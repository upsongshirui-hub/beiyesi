from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.classes import owned
from app.core import AppError, audit, begin_idempotency, finish_idempotency, get_db, require_roles
from app.models import AcademyClassResource, AcademyShelf, Classroom, ClassroomMember
from .wenjian import asset_record
from .ziliaoku import active_class_resource, catalog_for, class_book, visible_class_resources, work_view

router = APIRouter(tags=["班级学苑资源"])
teacher = require_roles("teacher")
student = require_roles("student")


class ResourceInput(BaseModel):
    book_id: str | None = Field(default=None, max_length=80)
    pdf_asset_id: str | None = Field(default=None, max_length=36)
    personal_book_id: str | None = Field(default=None, max_length=36)
    title: str = Field(default="", max_length=300)
    author: str = Field(default="", max_length=200)
    scholar: str | None = Field(default=None, max_length=80)
    question: str = Field(default="", max_length=1000)


def catalog_choices(request, db, tenant_id):
    catalog = catalog_for(request, db, tenant_id)
    books = {work["id"]: work for item in catalog.works for work in [work_view(item)]} if catalog else {}
    people = {person["slug"]: person for person in catalog.scholars} if catalog else {}
    return books, people


def resource_view(row, books, people):
    person = people.get(row.scholar)
    return {"id": row.id, "classroom_id": row.classroom_id, "question": row.question, "active": row.active,
            "book": class_book(row, books),
            "scholar": {key: person.get(key) for key in ("slug", "name", "field", "portrait", "portrait_asset_id")} if person else None,
            "created_at": row.created_at.isoformat(), "book_unavailable": bool(row.catalog_work_id and row.catalog_work_id not in books),
            "scholar_unavailable": bool(row.scholar and not person)}


@router.get("/teacher/academy/classrooms/{classroom_id}/resources")
def teacher_resources(classroom_id: str, request: Request, actor=Depends(teacher), db=Depends(get_db)):
    owned(db, actor, classroom_id)
    books, people = catalog_choices(request, db, actor.tenant_id)
    rows = db.scalars(select(AcademyClassResource).filter_by(tenant_id=actor.tenant_id, classroom_id=classroom_id)
                      .order_by(AcademyClassResource.created_at.desc()))
    return {
        "items": [resource_view(row, books, people) for row in rows],
        "books": [{"id": work["id"], "title": work["title"]} for work in books.values()],
        "scholars": [{"slug": person["slug"], "name": person["name"]} for person in people.values()],
    }


@router.post("/teacher/academy/classrooms/{classroom_id}/resources", status_code=201)
def publish_resource(classroom_id: str, body: ResourceInput, request: Request,
                     actor=Depends(teacher), db=Depends(get_db)):
    owned(db, actor, classroom_id)
    books, people = catalog_choices(request, db, actor.tenant_id)
    readings = [value for value in (body.book_id, body.pdf_asset_id, body.personal_book_id) if value]
    if len(readings) > 1 or not (readings or body.scholar):
        raise AppError(422, "ACADEMY_CLASS_RESOURCE_REQUIRED", "请选择一项阅读资料或一位学者。")
    if (body.book_id and body.book_id not in books) or (body.scholar and body.scholar not in people):
        raise AppError(422, "ACADEMY_CATALOG_CHANGED", "馆藏或学者已更新，请刷新后重新选择。")
    payload = body.model_dump(exclude={"personal_book_id"} if not body.personal_book_id else None)
    cached = begin_idempotency(db, request, actor, payload)
    if cached is not None:
        return cached
    title, author = body.title.strip(), body.author.strip()
    link = None
    if body.personal_book_id:
        from .shoucang import personal_book
        entry = personal_book(db.get(AcademyShelf, actor.id), body.personal_book_id)
        title, author, link = entry["title"], entry["author"], entry["access_url"]
    if body.pdf_asset_id:
        pdf = asset_record(db, actor.tenant_id, body.pdf_asset_id, "pdf", actor.id)
        title = title or pdf.metadata_json.get("title") or pdf.filename.removesuffix(".pdf")
        author = author or pdf.metadata_json.get("author", "")
    row = AcademyClassResource(tenant_id=actor.tenant_id, classroom_id=classroom_id,
                               catalog_work_id=body.book_id, pdf_asset_id=body.pdf_asset_id,
                               title=title, author=author, book_url=link, scholar=body.scholar, question=body.question.strip())
    db.add(row)
    db.flush()
    result = resource_view(row, books, people)
    audit(db, actor, "academy.class_resource.published", "classroom", classroom_id, {"resource_id": row.id})
    finish_idempotency(db, request, actor, payload, result, status_code=201)
    db.commit()
    return result


@router.delete("/teacher/academy/classrooms/{classroom_id}/resources/{resource_id}")
def withdraw_resource(classroom_id: str, resource_id: str, actor=Depends(teacher), db=Depends(get_db)):
    owned(db, actor, classroom_id)
    row = db.get(AcademyClassResource, resource_id)
    if row is None or row.tenant_id != actor.tenant_id or row.classroom_id != classroom_id:
        raise AppError(404, "ACADEMY_CLASS_RESOURCE_NOT_FOUND", "班级资源不存在。")
    if row.active:
        row.active = False
        audit(db, actor, "academy.class_resource.withdrawn", "classroom", classroom_id, {"resource_id": row.id})
        db.commit()
    return {"active": False}


@router.get("/xueyuan/classrooms/{classroom_id}/resources")
def class_resources(classroom_id: str, request: Request, actor=Depends(student), db=Depends(get_db)):
    allowed = db.scalar(select(Classroom.id).join(ClassroomMember, ClassroomMember.classroom_id == Classroom.id)
                        .where(Classroom.id == classroom_id, Classroom.tenant_id == actor.tenant_id,
                               Classroom.status == "active", ClassroomMember.tenant_id == actor.tenant_id,
                               ClassroomMember.member_id == actor.id, ClassroomMember.status == "active"))
    if not allowed:
        raise AppError(404, "CLASSROOM_NOT_FOUND", "当前账号无权访问这个班级。")
    books, people = catalog_choices(request, db, actor.tenant_id)
    rows = db.scalars(visible_class_resources(actor).where(AcademyClassResource.classroom_id == classroom_id)
                      .order_by(AcademyClassResource.created_at.desc()))
    return {"items": [resource_view(row, books, people) for row in rows]}


@router.get("/xueyuan/class-resources/{resource_id}")
def resource_detail(resource_id: str, request: Request, actor=Depends(student), db=Depends(get_db)):
    row = active_class_resource(db, actor, resource_id)
    books, people = catalog_choices(request, db, actor.tenant_id)
    return resource_view(row, books, people)
