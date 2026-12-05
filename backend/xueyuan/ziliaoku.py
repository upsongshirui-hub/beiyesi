from hashlib import sha256
from urllib.parse import urlsplit

from sqlalchemy import select

from app.core import AppError
from app.models import AcademyClassResource, AcademyLibrary, Classroom, ClassroomMember

UNCATEGORIZED = "未分类"
DEFAULT_CATEGORIES = ("经济思想与经典", "宏观与货币", "制度与发展", "行为与决策", "创新与增长", UNCATEGORIZED)
SEPARATOR = " / "
CATEGORY_TREE = {
    "经济学与金融": ["经济思想史与经典", "微观经济学与产业组织", "宏观经济学", "货币银行与央行政策",
              "金融市场与投资", "国际经济", "制度与发展", "公共经济与政策", "行为经济学", "创新与增长"],
    "会计与管理": ["财务会计与报表", "管理会计与成本", "审计与内控", "战略与组织", "市场营销与消费者行为", "运营与供应链"],
    "数据与分析": ["统计与概率", "计量经济学与因果推断", "时间序列与预测", "数据挖掘与机器学习", "商业分析与数据可视化"],
}
LEGACY_CATEGORIES = {
    "经济思想与经典": "经济思想史与经典", "宏观与货币": "宏观经济学", "制度与发展": "制度与发展",
    "行为与决策": "行为经济学", "创新与增长": "创新与增长",
}
LEGACY_TITLES = {
    "和约的经济后果": "国际经济",
    "Interest and Prices": "货币银行与央行政策",
    "Central Bank Communication and Policy Effectiveness": "货币银行与央行政策",
    "Fiscal Requirements for Price Stability": "货币银行与央行政策",
}


def category_path(value, title=""):
    value = (value or "").strip()
    if not value or value == UNCATEGORIZED:
        return UNCATEGORIZED
    parent, separator, child = value.partition(SEPARATOR)
    if separator and parent in {*CATEGORY_TREE, UNCATEGORIZED} and child.strip():
        return parent + SEPARATOR + child.strip()
    if value in LEGACY_CATEGORIES:
        child = LEGACY_CATEGORIES[value]
        if value == "宏观与货币":
            child = LEGACY_TITLES.get(title.strip("《》"), child)
        return "经济学与金融" + SEPARATOR + child
    return UNCATEGORIZED + SEPARATOR + value


def book_url(value):
    value = value.strip()
    if not value:
        return ""
    try:
        url = urlsplit(value)
        if (url.scheme in {"http", "https"} and url.hostname and not url.username and not url.password
                and not any(c.isspace() or c == "\\" or ord(c) < 32 for c in value)):
            return value
    except ValueError:
        pass
    raise AppError(422, "ACADEMY_INVALID_URL", "请填写有效的 HTTP 或 HTTPS 来源链接。")


def catalog_for(request, db, tenant_id):
    catalog = db.get(AcademyLibrary, tenant_id)
    if catalog is not None or not request.app.state.settings.academy_examples:
        return catalog
    from .shoufa import launch_library
    return launch_library()


def work_key(work: dict) -> str:
    return work.get("id") or "work-" + sha256(work["title"].encode()).hexdigest()[:24]


def work_view(work: dict) -> dict:
    return {**work, "id": work_key(work), "category": category_path(work.get("category"), work["title"])}


def visible_class_resources(actor):
    membership = select(ClassroomMember.id).where(
        ClassroomMember.tenant_id == AcademyClassResource.tenant_id,
        ClassroomMember.classroom_id == AcademyClassResource.classroom_id,
        ClassroomMember.member_id == actor.id,
        ClassroomMember.status == "active",
    ).exists()
    return select(AcademyClassResource).join(
        Classroom, Classroom.id == AcademyClassResource.classroom_id,
    ).where(AcademyClassResource.tenant_id == actor.tenant_id, AcademyClassResource.active.is_(True),
            Classroom.tenant_id == actor.tenant_id, Classroom.status == "active", membership)


def active_class_resource(db, actor, resource_id):
    row = db.scalar(visible_class_resources(actor).where(AcademyClassResource.id == resource_id))
    if row is None:
        raise AppError(404, "ACADEMY_CLASS_RESOURCE_NOT_FOUND", "这项班级资源已撤回，或当前账号无权访问。")
    return row


def class_book(row, books):
    if row.catalog_work_id:
        return books.get(row.catalog_work_id)
    if row.pdf_asset_id:
        return {"id": row.id, "title": row.title, "authors": [row.author] if row.author else [],
                "category": "班级阅读", "kind": "work", "concept": None, "pdf_asset_id": row.pdf_asset_id}
    if row.book_url is not None:
        return {"id": row.id, "title": row.title, "authors": [row.author] if row.author else [],
                "category": "班级阅读", "kind": "work", "access_url": row.book_url}
    return None
