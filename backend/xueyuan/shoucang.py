from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.core import AppError, get_db, require_roles
from app.models import AcademyBookRecommendation, AcademyClassResource, AcademyShelf, TenantMember
from .banji import catalog_choices
from .ziliaoku import active_class_resource, book_url, class_book, visible_class_resources

router = APIRouter(prefix="/xueyuan/my-shelf", tags=["我的书架"])
reader = require_roles("student", "teacher")
BookScope = Literal["catalog", "class"]


class CategoryInput(BaseModel):
    name: str = Field(min_length=1, max_length=40)


class BookInput(BaseModel):
    category_ids: list[str] = Field(default_factory=list, max_length=100)


class PersonalBookInput(BookInput):
    title: str = Field(min_length=1, max_length=300)
    author: str = Field(default="", max_length=200)
    access_url: str = Field(default="", max_length=2048)


def personal_book(shelf, reference):
    entry = next((item for item in shelf.personal_books if item["id"] == reference), None) if shelf else None
    if entry is None:
        raise AppError(404, "ACADEMY_PERSONAL_BOOK_NOT_FOUND", "个人书目不存在。")
    return entry


def validate_categories(shelf, values):
    ids = list(dict.fromkeys(values))
    if not set(ids) <= {category["id"] for category in shelf.categories}:
        raise AppError(422, "ACADEMY_INVALID_CATEGORY", "所选分类已更新，请重新选择。")
    return ids


def writable_shelf(db, actor):
    db.execute(select(TenantMember.id).where(TenantMember.id == actor.id).with_for_update())
    shelf = db.get(AcademyShelf, actor.id)
    if shelf is None:
        shelf = AcademyShelf(member_id=actor.id, categories=[], books=[], personal_books=[])
        db.add(shelf)
    return shelf


def category_name(body, categories, except_id=None):
    name = body.name.strip()
    if not name or not name.isprintable():
        raise AppError(422, "ACADEMY_CATEGORY_REQUIRED", "请输入有效的分类名称。")
    if name in {"全部收藏", "全部书目", "未分类"} or any(
        row["name"].casefold() == name.casefold() and row["id"] != except_id for row in categories
    ):
        raise AppError(409, "ACADEMY_CATEGORY_EXISTS", "已存在同名分类，请使用其他名称。")
    return name


@router.get("")
def my_shelf(request: Request, actor=Depends(reader), db=Depends(get_db)):
    shelf = db.get(AcademyShelf, actor.id)
    if shelf is None:
        return {"categories": [], "books": []}
    books, _ = catalog_choices(request, db, actor.tenant_id)
    class_ids = [entry["ref"] for entry in shelf.books if entry["scope"] == "class"]
    classes = {row.id: row for row in db.scalars(
        visible_class_resources(actor).where(AcademyClassResource.id.in_(class_ids))
    )} if class_ids else {}
    result = []
    for entry in shelf.books:
        if entry["scope"] == "catalog":
            book = books.get(entry["ref"])
        else:
            row = classes.get(entry["ref"])
            book = class_book(row, books) if row is not None else None
        result.append({**entry, "book": book})
    recommendations = dict(db.execute(select(AcademyBookRecommendation.book_id, AcademyBookRecommendation.status)
                                      .filter_by(member_id=actor.id)).all())
    result.extend({"scope": "personal", "ref": entry["id"], "category_ids": entry["category_ids"],
                   "book": {"id": entry["id"], "title": entry["title"], "authors": [entry["author"]] if entry["author"] else [],
                            "access_url": entry["access_url"], "category": "个人书目", "kind": "work"},
                   "recommendation": recommendations.get(entry["id"])} for entry in shelf.personal_books)
    return {"categories": shelf.categories, "books": result}


@router.post("/categories", status_code=201)
def create_category(body: CategoryInput, actor=Depends(reader), db=Depends(get_db)):
    shelf = writable_shelf(db, actor)
    if len(shelf.categories) >= 100:
        raise AppError(422, "ACADEMY_CATEGORY_LIMIT", "此书架最多可创建 100 个分类。")
    category = {"id": str(uuid4()), "name": category_name(body, shelf.categories)}
    shelf.categories = [*shelf.categories, category]
    db.commit()
    return category


@router.patch("/categories/{category_id}")
def rename_category(category_id: str, body: CategoryInput, actor=Depends(reader), db=Depends(get_db)):
    shelf = writable_shelf(db, actor)
    if not any(row["id"] == category_id for row in shelf.categories):
        raise AppError(404, "ACADEMY_CATEGORY_NOT_FOUND", "分类不存在。")
    category = {"id": category_id, "name": category_name(body, shelf.categories, category_id)}
    shelf.categories = [category if row["id"] == category_id else row for row in shelf.categories]
    db.commit()
    return category


@router.delete("/categories/{category_id}", status_code=204)
def remove_category(category_id: str, actor=Depends(reader), db=Depends(get_db)):
    shelf = writable_shelf(db, actor)
    shelf.categories = [row for row in shelf.categories if row["id"] != category_id]
    shelf.books = [{**entry, "category_ids": [value for value in entry["category_ids"] if value != category_id]}
                   for entry in shelf.books]
    shelf.personal_books = [{**entry, "category_ids": [value for value in entry["category_ids"] if value != category_id]}
                            for entry in shelf.personal_books]
    db.commit()


@router.put("/books/{scope}/{reference}")
def save_book(scope: BookScope, reference: str, body: BookInput, request: Request,
              actor=Depends(reader), db=Depends(get_db)):
    books, _ = catalog_choices(request, db, actor.tenant_id)
    book = (books.get(reference) if scope == "catalog"
            else class_book(active_class_resource(db, actor, reference), books))
    if not book:
        raise AppError(404, "ACADEMY_BOOK_UNAVAILABLE", "书目已下架或当前账号无权访问。")
    shelf = writable_shelf(db, actor)
    ids = validate_categories(shelf, body.category_ids)
    index = next((i for i, entry in enumerate(shelf.books)
                  if entry["scope"] == scope and entry["ref"] == reference), None)
    entry = {"scope": scope, "ref": reference, "category_ids": ids}
    entries = list(shelf.books)
    if index is None:
        if len(entries) + len(shelf.personal_books) >= 1000:
            raise AppError(422, "ACADEMY_SHELF_LIMIT", "此书架最多可收藏 1000 本书。")
        entries.insert(0, entry)
    else:
        entries[index] = entry
    shelf.books = entries
    db.commit()
    return {**entry, "book": book}


@router.delete("/books/{scope}/{reference}", status_code=204)
def remove_book(scope: BookScope, reference: str, actor=Depends(reader), db=Depends(get_db)):
    shelf = writable_shelf(db, actor)
    shelf.books = [entry for entry in shelf.books if (entry["scope"], entry["ref"]) != (scope, reference)]
    db.commit()


def store_personal(db, shelf, body, reference):
    title = body.title.strip()
    if not title or not title.isprintable():
        raise AppError(422, "ACADEMY_BOOK_TITLE", "请输入有效的书名。")
    entry = dict(id=reference, title=title, author=body.author.strip(), access_url=book_url(body.access_url),
                 category_ids=validate_categories(shelf, body.category_ids))
    saved = [item for item in shelf.personal_books if item["id"] != reference]
    if len(saved) + len(shelf.books) >= 1000:
        raise AppError(422, "ACADEMY_SHELF_LIMIT", "此书架最多可保存 1000 条书目。")
    shelf.personal_books = [entry, *saved]
    db.commit()
    return entry


@router.post("/personal", status_code=201)
def create_personal(body: PersonalBookInput, actor=Depends(reader), db=Depends(get_db)):
    return store_personal(db, writable_shelf(db, actor), body, str(uuid4()))


@router.put("/personal/{reference}")
def edit_personal(reference: str, body: PersonalBookInput, actor=Depends(reader), db=Depends(get_db)):
    shelf = writable_shelf(db, actor)
    personal_book(shelf, reference)
    return store_personal(db, shelf, body, reference)


@router.delete("/personal/{reference}", status_code=204)
def remove_personal(reference: str, actor=Depends(reader), db=Depends(get_db)):
    shelf = writable_shelf(db, actor)
    personal_book(shelf, reference)
    shelf.personal_books = [entry for entry in shelf.personal_books if entry["id"] != reference]
    db.commit()


@router.post("/personal/{reference}/recommend")
def recommend(reference: str, actor=Depends(reader), db=Depends(get_db)):
    entry = personal_book(writable_shelf(db, actor), reference)
    row = db.scalar(select(AcademyBookRecommendation).filter_by(member_id=actor.id, book_id=reference).with_for_update())
    if row is None or row.status == "rejected":
        summary = {name: entry[name] for name in ("title", "author", "access_url")}
        if row is None:
            row = AcademyBookRecommendation(tenant_id=actor.tenant_id, member_id=actor.id, book_id=reference, book=summary)
            db.add(row)
        else:
            row.book = summary
            row.status = "pending"
        db.commit()
    return {"status": row.status}
