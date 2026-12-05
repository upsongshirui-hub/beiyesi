import io
from pathlib import PurePosixPath

from fastapi import APIRouter, Depends, File, Request, UploadFile
from fastapi.responses import FileResponse
from PIL import Image, ImageOps, UnidentifiedImageError
from pypdf import PdfReader
from pypdf.errors import PdfReadError
from sqlalchemy import select

from app.core import AppError, get_db, require_roles
from app.media_store import MediaStore
from app.models import AcademyAsset, AcademyClassResource, TenantMember
from .ziliaoku import catalog_for, visible_class_resources

router = APIRouter(tags=["学苑文件"])
admin = require_roles("admin")
teacher = require_roles("teacher")
student = require_roles("student")
SUFFIX = {"pdf": ".pdf", "portrait": ".webp"}


def store_for(request):
    return MediaStore(request.app.state.media_store.directory / "academy")


def asset_record(db, tenant_id, asset_id, kind=None, member_id=None):
    row = db.get(AcademyAsset, asset_id)
    if (row is None or row.tenant_id != tenant_id or (kind and row.kind != kind)
            or (member_id and row.member_id != member_id)):
        raise AppError(404, "ACADEMY_ASSET_NOT_FOUND", "文件不存在或无权访问。")
    return row


def asset_metadata(row):
    return {"id": row.id, "filename": row.filename, "kind": row.kind, **row.metadata_json}


def safe_filename(filename, kind):
    name = PurePosixPath((filename or kind).replace("\\", "/")).name
    name = "".join(char for char in name if char.isprintable()).strip()
    extension = ".pdf" if kind == "pdf" else ".webp"
    return (PurePosixPath(name).stem[:190] or kind) + extension


def read_pdf(raw):
    if not raw.startswith(b"%PDF-"):
        raise AppError(422, "ACADEMY_INVALID_PDF", "请选择有效的 PDF 文件。")
    try:
        reader = PdfReader(io.BytesIO(raw))
        if reader.is_encrypted:
            raise AppError(422, "ACADEMY_PDF_ENCRYPTED", "请上传可直接打开的 PDF。")
        pages = len(reader.pages)
        if not pages:
            raise AppError(422, "ACADEMY_INVALID_PDF", "PDF 中没有可阅读的页面。")
        metadata = reader.metadata
        return {"pages": pages,
                "title": str(metadata.title or "").strip()[:300] if metadata else "",
                "author": str(metadata.author or "").strip()[:200] if metadata else ""}
    except (PdfReadError, ValueError, TypeError, IndexError, KeyError, RecursionError, OSError):
        raise AppError(422, "ACADEMY_INVALID_PDF", "无法读取 PDF，请检查文件后重试。") from None


def prepare_portrait(raw):
    try:
        with Image.open(io.BytesIO(raw), formats=["JPEG", "PNG", "WEBP"]) as image:
            if image.width * image.height > 25_000_000:
                raise AppError(422, "ACADEMY_PORTRAIT_DIMENSIONS", "图片尺寸过大，请缩小后上传。")
            image = ImageOps.exif_transpose(image).convert("RGB")
            image.thumbnail((1400, 1400))
            output = io.BytesIO()
            image.save(output, "WEBP", quality=88)
            return output.getvalue()
    except (Image.DecompressionBombError, UnidentifiedImageError, OSError, ValueError):
        raise AppError(422, "ACADEMY_INVALID_PORTRAIT", "请选择可打开的 JPG、PNG 或 WebP 图片。") from None


def upload(kind, request, file, actor, db):
    limit = request.app.state.settings.material_upload_bytes if kind == "pdf" else 10 * 1024 * 1024
    raw = file.file.read(limit + 1)
    if len(raw) > limit:
        raise AppError(413, "ACADEMY_FILE_TOO_LARGE", f"文件须小于或等于 {limit / (1024 * 1024):g} MB。")
    data = read_pdf(raw) if kind == "pdf" else {}
    if kind == "portrait":
        raw = prepare_portrait(raw)
    storage = store_for(request)
    saved = storage.save(raw, suffix=SUFFIX[kind])
    db.execute(select(TenantMember.id).where(TenantMember.id == actor.id).with_for_update())
    record = db.scalar(select(AcademyAsset).filter_by(member_id=actor.id, kind=kind, digest=saved["digest"]))
    if record is None:
        record = AcademyAsset(tenant_id=actor.tenant_id, member_id=actor.id, kind=kind,
                              digest=saved["digest"], filename=safe_filename(file.filename, kind),
                              metadata_json=data)
        db.add(record)
    db.commit()
    return asset_metadata(record)


@router.post("/admin/academy/assets/pdf", status_code=201)
def admin_pdf(request: Request, file: UploadFile = File(...), actor=Depends(admin), db=Depends(get_db)):
    return upload("pdf", request, file, actor, db)


@router.post("/admin/academy/assets/portrait", status_code=201)
def admin_portrait(request: Request, file: UploadFile = File(...), actor=Depends(admin), db=Depends(get_db)):
    return upload("portrait", request, file, actor, db)


@router.post("/teacher/academy/assets/pdf", status_code=201)
def teacher_upload(request: Request, file: UploadFile = File(...), actor=Depends(teacher), db=Depends(get_db)):
    return upload("pdf", request, file, actor, db)


def asset_response(request, record):
    path = store_for(request).path(record.digest, SUFFIX[record.kind])
    return FileResponse(path, filename=record.filename, content_disposition_type="inline",
                        media_type="application/pdf" if record.kind == "pdf" else "image/webp",
                        headers={"Cache-Control": "private, no-store"})


@router.get("/admin/academy/assets/{asset_id}")
def admin_asset(asset_id: str, request: Request, actor=Depends(admin), db=Depends(get_db)):
    return asset_response(request, asset_record(db, actor.tenant_id, asset_id))


@router.get("/teacher/academy/assets/{asset_id}")
def teacher_asset(asset_id: str, request: Request, actor=Depends(teacher), db=Depends(get_db)):
    return asset_response(request, asset_record(db, actor.tenant_id, asset_id, "pdf", actor.id))


@router.get("/xueyuan/assets/{asset_id}")
def student_asset(asset_id: str, request: Request, actor=Depends(student), db=Depends(get_db)):
    record = asset_record(db, actor.tenant_id, asset_id)
    catalog = catalog_for(request, db, actor.tenant_id)
    if record.kind == "portrait":
        visible = catalog and any(person.get("portrait_asset_id") == asset_id for person in catalog.scholars)
    else:
        visible = catalog and any(book.get("pdf_asset_id") == asset_id for book in catalog.works)
        if not visible:
            visible = db.scalar(visible_class_resources(actor).where(AcademyClassResource.pdf_asset_id == asset_id).limit(1))
    if not visible:
        raise AppError(404, "ACADEMY_ASSET_NOT_FOUND", "文件尚未发布或当前账号无权访问。")
    return asset_response(request, record)
