from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select

from app.core import AppError, audit, get_db, require_roles
from app.models import AcademyAsset, AcademyBookRecommendation, AcademyLibrary, AcademyLibraryDraft, Tenant, TenantMember
from .luyou import Graph, Scholar, Work
from .shoufa import launch_library
from .wenjian import asset_metadata
from .ziliaoku import CATEGORY_TREE, DEFAULT_CATEGORIES, category_path, work_key

page_router = APIRouter()
router = APIRouter(prefix="/admin/academy", tags=["学苑内容管理"])
admin = require_roles("admin")


@page_router.get("/admin/academy", include_in_schema=False)
def academy_admin_page():
    return FileResponse(Path(__file__).resolve().parents[2] / "web" / "academy-admin.html")


class Catalog(BaseModel):
    scholars: list[Scholar] = Field(default_factory=list, max_length=1000)
    works: list[Work] = Field(default_factory=list, max_length=5000)
    graph: Graph = Field(default_factory=Graph)

    @model_validator(mode="after")
    def normalize_books(self):
        for work in self.works:
            work.id = work_key({"id": work.id, "title": work.title})
            work.category = category_path(work.category, work.title)
        return self


class DraftInput(BaseModel):
    revision: str
    content: Catalog


class PublishInput(BaseModel):
    revision: str


def snapshot(record):
    if not record:
        return Catalog()
    return Catalog(scholars=record.scholars, works=record.works, graph=record.graph)


def revision(content):
    return sha256(content.model_dump_json().encode()).hexdigest()


def state(db, tenant_id):
    published = db.get(AcademyLibrary, tenant_id)
    draft = db.get(AcademyLibraryDraft, tenant_id)
    content = Catalog.model_validate(draft.content) if draft else snapshot(published)
    return {"content": content, "revision": revision(content), "has_draft": draft is not None,
            "default_categories": DEFAULT_CATEGORIES, "category_tree": CATEGORY_TREE,
            "published": published is not None, "pending": revision(content) != revision(snapshot(published))}


def check_revision(db, tenant_id, expected):
    db.execute(select(Tenant.id).where(Tenant.id == tenant_id).with_for_update())
    current = state(db, tenant_id)
    if current["revision"] != expected:
        raise AppError(409, "ACADEMY_DRAFT_CHANGED", "草稿已更新，请刷新页面后再编辑。")
    return current


def validate_links(content):
    for labels, keys in (
        ("人物标识", [s.slug for s in content.scholars]),
        ("书目标识", [w.id for w in content.works]),
        ("书目标题", [w.title for w in content.works]),
        ("知识点标识", [n.id for n in content.graph.nodes]),
    ):
        if len(set(keys)) != len(keys) or any(not key.strip() for key in keys):
            raise AppError(422, "ACADEMY_DUPLICATE_KEY", f"{labels}须填写且保持唯一。")
    nodes = {node.id for node in content.graph.nodes}
    scholars = {scholar.slug for scholar in content.scholars}
    if any(edge.start not in nodes or edge.end not in nodes for edge in content.graph.edges):
        raise AppError(422, "ACADEMY_INVALID_RELATION", "图谱关系的两端须引用现有知识点。")
    for work in content.works:
        if (work.concept and work.concept not in nodes) or not set(work.scholars) <= scholars:
            raise AppError(422, "ACADEMY_INVALID_WORK", f"《{work.title}》引用了不存在的人物或知识点。")
        if work.access_url:
            try:
                url = urlsplit(work.access_url)
                allowed = url.scheme in {"https", "http"} and url.hostname and not url.username and not url.password
            except ValueError:
                allowed = False
            if not allowed:
                raise AppError(422, "ACADEMY_INVALID_URL", "馆藏链接须为有效的 HTTP 或 HTTPS 地址。")


def catalog_assets(db, tenant_id, content):
    required = {(work.pdf_asset_id, "pdf") for work in content.works if work.pdf_asset_id}
    required.update((person.portrait_asset_id, "portrait") for person in content.scholars if person.portrait_asset_id)
    if not required:
        return {}
    rows = db.scalars(select(AcademyAsset).join(TenantMember, TenantMember.id == AcademyAsset.member_id)
                      .where(AcademyAsset.tenant_id == tenant_id, TenantMember.role == "admin",
                             AcademyAsset.id.in_({asset_id for asset_id, _ in required})))
    found = {(row.id, row.kind): row for row in rows}
    if not required <= found.keys():
        raise AppError(422, "ACADEMY_INVALID_ASSET", "有书籍或人物引用了无效文件，请重新上传对应的文件。")
    return {asset_id: asset_metadata(found[(asset_id, kind)]) for asset_id, kind in required}


def edit_state(db, tenant_id):
    result = state(db, tenant_id)
    result["assets"] = catalog_assets(db, tenant_id, result["content"])
    return result


@router.get("/recommendations")
def recommendations(actor=Depends(admin), db=Depends(get_db)):
    rows = db.execute(select(AcademyBookRecommendation, TenantMember.display_name)
                      .join(TenantMember, TenantMember.id == AcademyBookRecommendation.member_id)
                      .where(AcademyBookRecommendation.tenant_id == actor.tenant_id,
                             AcademyBookRecommendation.status.in_(("pending", "draft")))
                      .order_by(AcademyBookRecommendation.created_at.desc()).limit(100))
    return {"items": [{"id": row.id, "book": row.book, "status": row.status, "work_id": row.work_id,
                       "submitted_by": display_name} for row, display_name in rows]}


@router.post("/recommendations/{recommendation_id}/draft")
def stage_book(recommendation_id: str, body: PublishInput, actor=Depends(admin), db=Depends(get_db)):
    current = check_revision(db, actor.tenant_id, body.revision)
    row = db.scalar(select(AcademyBookRecommendation).filter_by(id=recommendation_id, tenant_id=actor.tenant_id)
                    .with_for_update())
    if row is None or row.status not in {"pending", "draft"}:
        raise AppError(404, "ACADEMY_RECOMMENDATION_NOT_FOUND", "这条推荐已处理或不存在。")
    content = current["content"]
    work_id = "work-" + row.id
    if any(work.id == work_id for work in content.works):
        return edit_state(db, actor.tenant_id)
    suggested_title = row.book["title"].strip("《》").casefold()
    if any(work.title.strip("《》").casefold() == suggested_title for work in content.works):
        raise AppError(409, "ACADEMY_DUPLICATE_KEY", "馆藏草稿已有同名书目。")
    if len(content.works) >= 5000:
        raise AppError(422, "ACADEMY_CATALOG_LIMIT", "馆藏已达到 5000 条书目上限。")
    content.works.append(Work(id=work_id, title=row.book["title"], kind="work", access_url=row.book["access_url"],
                              authors=[row.book["author"]] if row.book["author"] else []))
    row.status, row.work_id = "draft", work_id
    db.merge(AcademyLibraryDraft(tenant_id=actor.tenant_id, content=content.model_dump()))
    audit(db, actor, "academy.book_recommendation.staged", "academy_book_recommendation", row.id)
    db.commit()
    return edit_state(db, actor.tenant_id)


@router.post("/recommendations/{recommendation_id}/reject")
def reject_book(recommendation_id: str, actor=Depends(admin), db=Depends(get_db)):
    db.execute(select(Tenant.id).where(Tenant.id == actor.tenant_id).with_for_update())
    row = db.scalar(select(AcademyBookRecommendation).filter_by(id=recommendation_id, tenant_id=actor.tenant_id)
                    .with_for_update())
    if row is None or row.status not in {"pending", "draft"}:
        raise AppError(404, "ACADEMY_RECOMMENDATION_NOT_FOUND", "这条推荐已处理或不存在。")
    if row.status == "draft" and any(work.id == row.work_id for work in state(db, actor.tenant_id)["content"].works):
        raise AppError(409, "ACADEMY_RECOMMENDATION_IN_DRAFT", "请先从草稿移除该书目并保存。")
    row.status, row.work_id = "rejected", None
    audit(db, actor, "academy.book_recommendation.rejected", "academy_book_recommendation", row.id)
    db.commit()
    return {"status": row.status}


@router.get("")
def read_catalog(actor=Depends(admin), db=Depends(get_db)):
    return edit_state(db, actor.tenant_id)


@router.get("/examples")
def read_examples(request: Request, actor=Depends(admin)):
    if not request.app.state.settings.academy_examples:
        raise AppError(404, "ACADEMY_EXAMPLES_DISABLED", "当前环境未开启示例资料。")
    return snapshot(launch_library())


@router.put("/draft")
def save_draft(body: DraftInput, actor=Depends(admin), db=Depends(get_db)):
    check_revision(db, actor.tenant_id, body.revision)
    catalog_assets(db, actor.tenant_id, body.content)
    db.merge(AcademyLibraryDraft(tenant_id=actor.tenant_id, content=body.content.model_dump()))
    audit(db, actor, "academy.draft_saved", "academy_library", actor.tenant_id)
    db.commit()
    return edit_state(db, actor.tenant_id)


@router.post("/publish")
def publish(body: PublishInput, actor=Depends(admin), db=Depends(get_db)):
    current = check_revision(db, actor.tenant_id, body.revision)
    content = current["content"]
    validate_links(content)
    catalog_assets(db, actor.tenant_id, content)
    data = content.model_dump()
    db.merge(AcademyLibrary(tenant_id=actor.tenant_id, **data))
    if content.works:
        db.query(AcademyBookRecommendation).filter(
            AcademyBookRecommendation.tenant_id == actor.tenant_id,
            AcademyBookRecommendation.status == "draft",
            AcademyBookRecommendation.work_id.in_([work.id for work in content.works]),
        ).update({AcademyBookRecommendation.status: "published"}, synchronize_session=False)
    audit(db, actor, "academy.published", "academy_library", actor.tenant_id)
    db.commit()
    return edit_state(db, actor.tenant_id)
