"""Bounded, versioned student work bundles. Static resources never consult login cookies."""

from datetime import timedelta
from pathlib import Path, PurePosixPath
import gzip, hashlib, os, re, secrets, threading, zipfile
from urllib.parse import quote, unquote
from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response, RedirectResponse, FileResponse
from pydantic import Field
from sqlalchemy import select, func, update
from . import student_works as sw
from .core import AppError, audit, get_db, require_roles
from .models import (
    Classroom,
    ClassroomMember,
    StudentWork as Work,
    StudentWorkVersion as Version,
    StudentWorkFile as File,
    new_id,
    utcnow,
)
from .work_archive import (
    MAX_UPLOAD,
    MiB,
    entry_errors,
    ext,
    fail,
    inspect_files,
    mime,
    unpack,
)

router = APIRouter()
static = APIRouter()
pupil = Depends(require_roles("student"))
staff = Depends(require_roles("teacher", "admin"))
session = Depends(get_db)
TEXT_FIELDS = ("subject", "title", "question", "method", "findings")
REVIEW_FIELDS = (
    "review_highlight",
    "review_improve",
    "reviewer_member_id",
    "featured",
    "return_reason",
)
MISS = {}
lock = threading.Lock()


def nf():
    raise AppError(404, "WORK_NOT_FOUND", "作品或文件不可用")


def files(db, v):
    return list(
        db.scalars(select(File).where(File.version_id == v.id).order_by(File.path))
    )


def disclosed_rows(rows):
    # A duplicate of an excluded teaching handout must not be downloadable under another filename.
    blocked = {f.sha256 for f in rows if f.visibility != "public"}
    return [f for f in rows if f.visibility == "public" and f.sha256 not in blocked]


def latest(db, w):
    return db.scalar(
        select(Version)
        .where(Version.work_id == w.id, Version.status.not_in(("draft", "withdrawn")))
        .order_by(Version.number.desc())
        .limit(1)
    )


def pub(db, w):
    v = (
        db.get(Version, w.published_version_id)
        if w and w.published_version_id
        else None
    )
    return v if v and v.work_id == w.id and v.status == "approved" else None


def claim(db, w, revision):
    if (
        db.execute(
            update(Work)
            .where(Work.id == w.id, Work.revision == revision)
            .values(revision=Work.revision)
        ).rowcount
        != 1
    ):
        raise AppError(409, "WORK_CHANGED", "作品已变化，请刷新后再操作")


def refresh_token(v):
    if v.expires <= utcnow():
        v.token = secrets.token_urlsafe(32)
        v.expires = utcnow() + timedelta(days=7)


def storage(req, w, v):
    from .web import ROOT

    return (
        (ROOT / req.app.state.settings.qmd_storage_dir).resolve().parent
        / "student_works"
        / w.id
        / v.id
    )


def capacity(request, db, member, incoming):
    from shutil import disk_usage
    from .web import ROOT

    root = Path(request.app.state.settings.qmd_storage_dir)
    root = (ROOT / root).resolve().parent
    root.mkdir(parents=True, exist_ok=True)
    free = disk_usage(root).free
    if free < incoming + 256 * MiB:
        fail("服务器剩余空间不足，请联系管理员；本次不会发布作品", 507)
    used = (
        db.scalar(
            select(func.sum(File.size))
            .select_from(File)
            .join(Version, Version.id == File.version_id)
            .join(Work, Work.id == Version.work_id)
            .where(
                Work.tenant_id == member.tenant_id, Work.student_member_id == member.id
            )
        )
        or 0
    )
    if used + incoming > 512 * MiB:
        fail("作品历史和草稿合计达到个人 512 MiB 配额，请联系管理员", 413)


def version(db, w, status, snapshot, entry):
    n = db.scalar(select(func.max(Version.number)).where(Version.work_id == w.id)) or 0
    v = Version(
        id=new_id(),
        work_id=w.id,
        number=n + 1,
        status=status,
        entry=entry,
        snapshot=snapshot,
        report={},
        token=secrets.token_urlsafe(32),
        expires=utcnow() + timedelta(days=7),
        paused=False,
    )
    db.add(v)
    db.flush()
    return v


def mirror(db, w):
    s = {k: getattr(w, k) for k in (*TEXT_FIELDS, *REVIEW_FIELDS)}
    s.update(
        legacy=True,
        submitted_at=sw.iso(w.submitted_at),
        reviewed_at=sw.iso(w.reviewed_at),
    )
    v = version(db, w, w.status, s, w.file_name)
    v.legacy_content = w.content
    db.add(
        File(
            version_id=v.id,
            path=w.file_name,
            size=w.file_size,
            sha256=w.file_sha256,
            mime=mime(w.file_name),
            visibility="public",
            reason="",
            material=False,
        )
    )
    return v


def reviewed(db, w, decision):
    v = latest(db, w)
    if not v:
        v = mirror(db, w)
    if decision == "hide":
        invalidate_previews(db, w)
        w.published_version_id = None
        return
    if decision == "approve" and not v.snapshot.get("legacy"):
        errors = entry_errors(
            v.entry,
            {f.path for f in disclosed_rows(files(db, v))},
            v.report,
        )
        if errors:
            fail(errors[0])
    v.status = w.status
    v.snapshot = {
        **v.snapshot,
        **{k: getattr(w, k) for k in REVIEW_FIELDS},
        "reviewed_at": sw.iso(w.reviewed_at),
    }
    if decision == "approve":
        invalidate_previews(db, w)
        w.published_version_id = v.id


def public_row(db, w):
    from types import SimpleNamespace
    from datetime import datetime

    v = pub(db, w)
    if not v:
        return w
    s = v.snapshot

    def date(x, default):
        return datetime.fromisoformat(x) if x else default

    return SimpleNamespace(
        id=w.id,
        student_member_id=w.student_member_id,
        classroom_id=w.classroom_id,
        **{k: s.get(k, getattr(w, k)) for k in (*TEXT_FIELDS, *REVIEW_FIELDS)},
        file_kind="ipynb" if ext(v.entry) == "ipynb" else "html",
        submitted_at=date(s.get("submitted_at"), v.created_at),
        reviewed_at=date(s.get("reviewed_at"), v.created_at),
        live_domains=s.get("domains", []),
    )


class Configure(sw.CleanModel):
    entry: str = Field(max_length=512)
    notes: str = Field(default="", max_length=3000)
    domains: list[str] = Field(default_factory=list, max_length=8)
    source_note: str = Field(default="", max_length=500)
    source_checks: dict[str, str] = Field(default_factory=dict, max_length=8)
    hidden: dict[str, str] = Field(default_factory=dict, max_length=1500)
    materials: list[str] = Field(default_factory=list, max_length=1500)
    secret_note: str = Field(default="", max_length=600)


class Submission(sw.WorkText):
    revision: int = Field(ge=0)


class Policy(sw.CleanModel):
    revision: int
    visible_materials: list[str] = Field(default_factory=list, max_length=1500)
    hidden: dict[str, str] = Field(default_factory=dict, max_length=1500)


class Action(sw.CleanModel):
    revision: int
    action: str
    version_id: str = ""


def domain(value):
    x = value.strip().lower().rstrip(".")
    if (
        len(x) > 253
        or not re.fullmatch(
            r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", x
        )
        or x.endswith((".local", ".localhost", ".internal", ".test", ".invalid"))
    ):
        fail("请填写公开 HTTPS 数据源的域名（不含协议、端口和路径）")
    return x


def author(db, m, id, draft=False):
    v = db.get(Version, id)
    if not v:
        nf()
    w = sw.own_work(db, m, v.work_id)
    if draft and (v.status != "draft" or v.expires <= utcnow()):
        fail("草稿已提交或过期，请重新上传", 409)
    return w, v


def detail(db, w, v):
    ff = files(db, v)
    r = v.report
    s = v.snapshot
    visible = {f.path for f in disclosed_rows(ff)}
    errors = entry_errors(v.entry, visible, r) if not s.get("legacy") else []
    if r.get("secrets") and not s.get("secret_note"):
        errors.append("发现疑似密钥，请移除；如为误报，请填写文件和理由供教师核实。")
    with lock:
        missing = list(MISS.get(v.token, ()))
    return {
        "id": v.id,
        "revision": w.revision if w.status != "withdrawn" else 0,
        "number": v.number,
        "status": v.status,
        "legacy": bool(s.get("legacy")),
        "token": v.token,
        "offline_token": v.token + ".offline",
        "source_checks": s.get("source_checks", {}),
        "entry": v.entry,
        "candidates": r.get("candidates", []),
        "report": {
            k: r.get(k, []) for k in ("excluded", "warnings", "secrets", "domains")
        }
        | {"errors": errors},
        "files": [
            {
                "path": f.path,
                "size": f.size,
                "visibility": f.visibility,
                "reason": f.reason,
                "material": f.material,
            }
            for f in ff
        ],
        "missing": missing,
        "paused": v.paused,
        **{
            k: s.get(k, [] if k == "domains" else "")
            for k in ("notes", "domains", "source_note", "secret_note")
        },
    }


@router.post("/student/work-bundles/inspect")
async def inspect(
    request: Request, classroom_id: str, work_id: str = "", member=pupil, db=session
):
    joined = db.scalar(
        select(ClassroomMember.id)
        .join(
            Classroom,
            (Classroom.id == ClassroomMember.classroom_id)
            & (Classroom.tenant_id == ClassroomMember.tenant_id),
        )
        .where(
            Classroom.tenant_id == member.tenant_id,
            Classroom.id == classroom_id,
            Classroom.status == "active",
            ClassroomMember.member_id == member.id,
            ClassroomMember.status == "active",
        )
    )
    if not joined:
        raise AppError(403, "CLASSROOM_REQUIRED", "请先加入班级")
    w = sw.own_work(db, member, work_id) if work_id else None
    if w and (w.classroom_id != classroom_id or w.status == "withdrawn"):
        nf()
    purge_drafts(db, request, member)
    num = db.scalar(
        select(func.count())
        .select_from(Version)
        .join(Work, Work.id == Version.work_id)
        .where(
            Work.student_member_id == member.id,
            Version.status == "draft",
            Version.expires > utcnow(),
        )
    )
    if num >= 8:
        fail("最多保留八份未提交草稿，请提交或移除草稿后再试", 409)
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_UPLOAD:
            fail("作品包超过 32 MiB", 413)
        body.extend(chunk)
    name = unquote(request.headers.get("x-file-name", ""))
    from starlette.concurrency import run_in_threadpool

    items, excluded = await run_in_threadpool(unpack, name, body)
    capacity(request, db, member, sum(map(len, items.values())))
    r = await run_in_threadpool(inspect_files, items, excluded)
    entry = next((c["path"] for c in r["candidates"]), "")
    if not w:
        w = Work(
            id=new_id(),
            tenant_id=member.tenant_id,
            student_member_id=member.id,
            classroom_id=classroom_id,
            subject="other",
            title="作品草稿",
            question="",
            method="",
            findings="",
            file_kind="html",
            file_name="work.html",
            file_size=0,
            file_sha256="0" * 64,
            content="",
            status="withdrawn",
            revision=1,
        )
        db.add(w)
        db.flush()
    else:
        claim(db, w, w.revision)
    v = version(db, w, "draft", {}, entry)
    v.report = r
    folder = storage(request, w, v)
    folder.mkdir(parents=True, exist_ok=False)
    try:
        for p, b in items.items():
            sha = hashlib.sha256(b).hexdigest()
            target = folder / sha
            if not target.exists():
                target.write_bytes(b)
            material = bool(
                re.search(
                    r"实验指导|指导书|课程材料|作业要求|任务书|题目说明|课程讲义|实验六.*(?:docx|pdf)$",
                    p,
                    re.I,
                )
            )
            db.add(
                File(
                    version_id=v.id,
                    path=p,
                    size=len(b),
                    sha256=sha,
                    mime=mime(p),
                    material=material,
                    visibility="teacher_hidden" if material else "public",
                    reason="课程材料默认隐藏" if material else "",
                )
            )
        db.flush()
        result = detail(db, w, v)
        db.commit()
        return result
    except Exception:
        for target in folder.iterdir():
            target.unlink()
        folder.rmdir()
        raise


@router.get("/student/work-bundles/{id}")
def show_draft(id: str, member=pupil, db=session):
    w, v = author(db, member, id)
    return detail(db, w, v)


@router.post("/student/work-bundles/{id}/configure")
def configure(id: str, p: Configure, member=pupil, db=session):
    w, v = author(db, member, id, True)
    draft_lock(db, v)
    ff = files(db, v)
    paths = {f.path for f in ff}
    if (
        p.entry not in {x["path"] for x in v.report["candidates"]}
        or (set(p.hidden) | set(p.materials)) - paths
    ):
        fail("文件选择无效")
    domains = sorted(set(map(domain, p.domains)))
    if domains and not p.source_note:
        fail("请说明实时数据的来源和内容")
    for f in ff:
        f.material = f.material or f.path in p.materials
        reason = p.hidden.get(f.path)
        if reason is not None and (not reason.strip() or len(reason) > 600):
            fail("请填写有效的隐藏理由")
        f.visibility = (
            "author_hidden" if reason else "teacher_hidden" if f.material else "public"
        )
        f.reason = reason or ("课程材料默认隐藏" if f.material else "")
    v.entry = p.entry
    v.snapshot = dict(
        notes=p.notes,
        domains=domains,
        source_note=p.source_note,
        source_checks={
            d: p.source_checks[d][:180] for d in domains if d in p.source_checks
        },
        secret_note=p.secret_note,
    )
    db.flush()
    out = detail(db, w, v)
    db.commit()
    return out


@router.post("/student/work-bundles/{id}/submit")
def submit(id: str, p: Submission, member=pupil, db=session):
    w, v = author(db, member, id)
    prior = v.snapshot.get("submitted_revision")
    if v.status != "draft" and prior == p.revision:
        return sw.summary(w)
    author(db, member, id, True)
    draft_lock(db, v)
    claim(db, w, 1 if p.revision == 0 and w.status == "withdrawn" else p.revision)
    if p.revision and w.status == "withdrawn":
        fail("草稿状态已变化", 409)
    errors = detail(db, w, v)["report"]["errors"]
    if errors:
        fail(errors[0])
    latest_before = latest(db, w)
    if latest_before and latest_before.number > v.number:
        fail("已有更新版本，请重新上传", 409)
    now = utcnow()
    s = {k: getattr(p, k) for k in TEXT_FIELDS}
    v.snapshot = {
        **v.snapshot,
        **s,
        "submitted_revision": p.revision,
        "submitted_at": sw.iso(now),
    }
    v.status = "pending"
    f = db.scalar(select(File).where(File.version_id == v.id, File.path == v.entry))
    for k, value in s.items():
        setattr(w, k, value)
    w.file_name = PurePosixPath(v.entry).name[:160]
    w.file_kind = "ipynb" if ext(v.entry) == "ipynb" else "html"
    w.file_size = f.size
    w.file_sha256 = f.sha256
    w.content = ""
    w.revision = p.revision + 1
    w.status = "pending"
    w.return_reason = ""
    w.review_highlight = w.review_improve = ""
    w.reviewed_at = None
    w.featured = False
    w.submitted_at = w.updated_at = now
    audit(
        db,
        member,
        "student_work.submitted",
        "student_work",
        w.id,
        {"version": v.number},
    )
    db.commit()
    return sw.summary(w)


def teacher_detail(db, w, v):
    result = detail(db, w, v)
    prev = pub(db, w)
    old = {f.path: f.sha256 for f in files(db, prev)} if prev else {}
    new = {f.path: f.sha256 for f in files(db, v)}
    result.update(
        diff={
            "added": sorted(new.keys() - old.keys()),
            "removed": sorted(old.keys() - new.keys()),
            "changed": sorted(k for k in new.keys() & old.keys() if new[k] != old[k]),
            "fields": [
                k
                for k in (*TEXT_FIELDS, "notes", "domains", "source_note")
                if prev and prev.snapshot.get(k) != v.snapshot.get(k)
            ]
            + (["entry"] if prev and prev.entry != v.entry else []),
        },
        versions=[
            {"id": x.id, "number": x.number, "status": x.status}
            for x in db.scalars(
                select(Version)
                .where(Version.work_id == w.id, Version.status != "draft")
                .order_by(Version.number.desc())
            )
        ],
        published_version_id=w.published_version_id,
        paused=prev.paused if prev else False,
    )
    return result


@router.get("/teacher/works/{id}/bundle")
def teacher_bundle(id: str, member=staff, db=session):
    w = sw.teacher_work(db, member, id)
    v = latest(db, w)
    if not v:
        nf()
    refresh_token(v)
    db.commit()
    return teacher_detail(db, w, v)


@router.post("/teacher/works/{id}/bundle-policy")
def policy(id: str, p: Policy, member=staff, db=session):
    w = sw.teacher_work(db, member, id)
    claim(db, w, p.revision)
    v = latest(db, w)
    if not v or v.status != "pending":
        fail("只能调整待审核版本", 409)
    ff = files(db, v)
    paths = {f.path for f in ff}
    if (set(p.hidden) | set(p.visible_materials)) - paths:
        fail("文件不存在")
    for f in ff:
        if f.visibility == "author_hidden":
            continue
        reason = p.hidden.get(f.path)
        if reason is not None and (not reason.strip() or len(reason) > 600):
            fail("请填写隐藏理由")
        f.reason = reason or (
            "课程材料默认隐藏"
            if f.material and f.path not in p.visible_materials
            else ""
        )
        f.visibility = "teacher_hidden" if f.reason else "public"
    w.revision += 1
    db.flush()
    result = teacher_detail(db, w, v)
    db.commit()
    return result


@router.post("/teacher/works/{id}/bundle-action")
def action(id: str, p: Action, member=staff, db=session):
    w = sw.teacher_work(db, member, id)
    claim(db, w, p.revision)
    v = pub(db, w)
    if p.action == "rollback":
        target = db.get(Version, p.version_id)
        if not target or target.work_id != w.id or target.status != "approved":
            nf()
        w.published_version_id = target.id
        if w.status == "hidden":
            w.status = "approved"
    elif not v:
        nf()
    elif p.action == "unpublish":
        w.published_version_id = None
        if w.status == "approved":
            w.status = "hidden"
    elif p.action in {"pause", "resume"}:
        v.paused = p.action == "pause"
    else:
        fail("操作无效")
    invalidate_previews(db, w)
    w.revision += 1
    audit(
        db,
        member,
        "student_work." + p.action,
        "student_work",
        w.id,
        {"version_id": w.published_version_id},
    )
    db.commit()
    return teacher_detail(db, w, latest(db, w))


def get_public(db, request, id):
    w = db.get(Work, id)
    if not w or w.tenant_id != request.app.state.settings.tenant_id:
        nf()
    v = pub(db, w)
    if not v:
        nf()
    return w, v


def by_token(db, request, token):
    raw = token.removesuffix(".offline")
    v = db.scalar(
        select(Version).where(Version.token == raw, Version.expires > utcnow())
    )
    w = db.get(Work, v.work_id) if v else None
    if (
        not w
        or w.tenant_id != request.app.state.settings.tenant_id
        or v.status == "withdrawn"
    ):
        nf()
    return w, v


def base(w, v, token=None):
    return "/works/preview/" + token + "/" if token else f"/works/{w.id}/v/{v.id}/"


def manifest(db, w, v, token=None):
    return {
        "entry": v.entry,
        "base": base(w, v, token),
        "files": [
            {"path": f.path, "size": f.size} for f in disclosed_rows(files(db, v))
        ],
        "notes": v.snapshot.get("notes", ""),
        "domains": v.snapshot.get("domains", []),
        "source_note": v.snapshot.get("source_note", ""),
        "paused": v.paused or bool(token and token.endswith(".offline")),
        "title": v.snapshot.get("title") or w.title,
        "legacy": bool(v.snapshot.get("legacy")),
        "archive": (
            "/works-zip/preview/" + token
            if token
            else "/works-zip/" + w.id + "/" + v.id
        ),
    }


@router.get("/public/gallery/{id}/bundle")
def public_manifest(id: str, request: Request, db=session):
    w, v = get_public(db, request, id)
    info = manifest(db, w, v)
    info.update(
        author=sw.surname(
            sw.names(db, w.tenant_id, [w.student_member_id]).get(w.student_member_id)
        )
        + "同学",
        className=sw.classroom_names(db, w.tenant_id, [w.classroom_id]).get(
            w.classroom_id, ""
        ),
        subject=v.snapshot.get("subject", w.subject),
    )
    return info


@static.get("/works-info/{token}")
def preview_manifest(token: str, request: Request, db=session):
    return manifest(db, *by_token(db, request, token), token)


def data_for(request, w, v, f):
    if v.snapshot.get("legacy"):
        return v.legacy_content.encode("utf8")
    p = storage(request, w, v) / f.sha256
    if not p.is_file():
        nf()
    return p.read_bytes()


def make_zip(request, db, w, v, *, preview=False):
    visible = disclosed_rows(files(db, v))
    fingerprint = hashlib.sha256(
        str([(f.path, f.sha256) for f in visible]).encode()
    ).hexdigest()
    folder = storage(request, w, v)
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / ("z-" + fingerprint[:32] + ".zip")
    if preview and v.status != "approved":
        # A draft's visibility changes repeatedly; never accumulate ZIP caches for these combinations.
        from tempfile import NamedTemporaryFile
        from starlette.background import BackgroundTask

        with NamedTemporaryFile(dir=folder, suffix=".tmp", delete=False) as tmpfile:
            temp = Path(tmpfile.name)
        try:
            with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED, compresslevel=3) as z:
                for f in visible:
                    z.writestr(f.path, data_for(request, w, v, f))
            return FileResponse(
                temp,
                filename="work-preview.zip",
                media_type="application/zip",
                headers={"Cache-Control": "no-store"},
                background=BackgroundTask(temp.unlink, missing_ok=True),
            )
        except Exception:
            temp.unlink(missing_ok=True)
            raise
    if not dest.exists():
        tmp = folder / (new_id() + ".tmp")
        try:
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=3) as z:
                for f in visible:
                    z.writestr(f.path, data_for(request, w, v, f))
            os.replace(tmp, dest)
        finally:
            tmp.unlink(missing_ok=True)
    return FileResponse(
        dest,
        filename="student-work.zip",
        media_type="application/zip",
        headers={"Cache-Control": "no-store"},
    )


@static.get("/works-zip/preview/{token}")
def preview_zip(token: str, request: Request, db=session):
    return make_zip(request, db, *by_token(db, request, token), preview=True)


@static.get("/works-zip/{work_id}/{vid}")
def public_zip(work_id: str, vid: str, request: Request, db=session):
    w, v = get_public(db, request, work_id)
    if vid != v.id:
        nf()
    return make_zip(request, db, w, v)


def send_public_document(request, body, headers):
    # The authorized version was checked before this function. Include CSP so
    # pausing a live source makes a previous conditional request return 200.
    h = {**headers, "Cache-Control": "private, no-cache"}
    etag = sw._etag(body + b"\0" + h["Content-Security-Policy"].encode("utf8"))
    validator = request.headers.get("if-none-match", "")
    if etag in validator:
        return sw._send(request, body, etag, None, h)
    return sw._send(request, body, etag, gzip.compress(body, 3, mtime=0), h)


def send_file(path, request, db, w, v, token=None):
    f = db.scalar(
        select(File).where(
            File.version_id == v.id,
            File.path == path,
            File.visibility == "public",
            File.sha256.not_in(
                select(File.sha256).where(
                    File.version_id == v.id, File.visibility != "public"
                )
            ),
        )
    )
    if not f:
        if token:
            with lock:
                if len(MISS) >= 512 and v.token not in MISS:
                    MISS.pop(next(iter(MISS)))
                missed = MISS.setdefault(v.token, [])
                if path[:480] not in missed and len(missed) < 100:
                    missed.append(path[:480])
        nf()
    suffix = ext(path)
    h = {
        "Cache-Control": "no-store",
        "Access-Control-Allow-Origin": "*",
        "Cross-Origin-Resource-Policy": "cross-origin",
        "Referrer-Policy": "no-referrer",
        "X-Content-Type-Options": "nosniff",
        "X-Robots-Tag": "noindex, nofollow",
    }
    dl = "download" in request.query_params
    view = "view" in request.query_params
    file_path = storage(request, w, v) / f.sha256
    if dl:
        h["Content-Disposition"] = "attachment; filename*=UTF-8''" + quote(
            PurePosixPath(path).name, safe=""
        )
        typ = "application/octet-stream"
    else:
        typ = f.mime
    if (
        dl
        or suffix
        in {
            "mp4",
            "webm",
            "mp3",
            "ogg",
            "wav",
            "pdf",
            "png",
            "jpg",
            "jpeg",
            "webp",
            "gif",
            "wasm",
        }
    ) and not v.snapshot.get("legacy"):
        if not file_path.is_file():
            nf()
        return FileResponse(file_path, media_type=typ, headers=h)
    b = data_for(request, w, v, f)
    if dl:
        return Response(b, media_type=typ, headers=h)
    if suffix == "ipynb" and "chart" in request.query_params:
        from .work_viewers import notebook_chart

        resp = notebook_chart(b, request.query_params["chart"])
        resp.headers.update(h)
        return resp
    if view and suffix not in {
        "html",
        "htm",
        "ipynb",
        "svg",
        "png",
        "jpeg",
        "jpg",
        "webp",
        "gif",
        "mp4",
        "webm",
        "pdf",
        "mp3",
        "wav",
        "ogg",
    }:
        from .work_viewers import preview_file

        resp = preview_file(path, b, request.query_params.get("sheet", ""))
        resp.headers.update(h)
        return resp
    domains = (
        []
        if v.paused or (token and token.endswith(".offline"))
        else v.snapshot.get("domains", [])
    )
    cache_document = (
        not token and path == v.entry and suffix in {"html", "htm", "ipynb"}
    )
    if suffix in {"html", "htm", "svg", "ipynb"}:
        h["Content-Security-Policy"] = (
            "sandbox allow-scripts allow-popups allow-modals; default-src 'none'; script-src 'self' https: blob: 'unsafe-inline' 'wasm-unsafe-eval'; style-src 'self' https: 'unsafe-inline'; img-src 'self' https: data: blob:; font-src 'self' https: data:; media-src 'self' blob: https:; worker-src 'self' blob:; connect-src 'self' blob: "
            + " ".join("https://" + domain(d) for d in domains)
            + "; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'"
        )
        if suffix == "ipynb":
            from .work_viewers import preview_file

            resp = preview_file(path, b, "")
            h["Content-Security-Policy"] = h["Content-Security-Policy"].replace(
                "connect-src 'self' blob:",
                "connect-src 'self' blob: " + sw.RUNNER_CONNECT,
            )
            if cache_document and resp.status_code == 200:
                return send_public_document(request, resp.body, h)
            resp.headers.update(h)
            return resp
        if cache_document:
            return send_public_document(request, b, h)
    else:
        if suffix not in {
            "css",
            "js",
            "mjs",
            "json",
            "geojson",
            "txt",
            "csv",
            "tsv",
            "xml",
            "woff",
            "woff2",
            "ttf",
            "otf",
            "bin",
            "ktx",
            "ktx2",
            "gltf",
            "glb",
            "czml",
            "terrain",
            "ico",
            "jpeg",
            "jpg",
            "png",
            "webp",
            "gif",
        }:
            h["Content-Disposition"] = "attachment; filename*=UTF-8''" + quote(
                PurePosixPath(path).name, safe=""
            )
        h["Content-Security-Policy"] = (
            "sandbox; default-src 'none'; base-uri 'none'; form-action 'none'"
        )
    if (
        len(b) > 2048
        and ("gzip" in request.headers.get("accept-encoding", ""))
        and (
            typ.startswith("text/") or suffix in {"json", "js", "mjs", "geojson", "svg"}
        )
    ):
        b = gzip.compress(b, 3)
        h.update({"Content-Encoding": "gzip", "Vary": "Accept-Encoding"})
    return Response(b, media_type=typ, headers=h)


@static.get("/works/preview/{token}/{path:path}")
def preview_file_route(token: str, path: str, request: Request, db=session):
    return send_file(path, request, db, *by_token(db, request, token), token)


@static.get("/works/{work_id}/v/{vid}/{path:path}")
def published_file(work_id: str, vid: str, path: str, request: Request, db=session):
    w, v = get_public(db, request, work_id)
    if v.id != vid:
        nf()
    return send_file(path, request, db, w, v)


def bundle_redirect(db, w, preview=False, download=False):
    v = latest(db, w) if preview else pub(db, w)
    if not v:
        return None
    if preview:
        refresh_token(v)
        db.commit()
    return RedirectResponse(
        base(w, v, v.token if preview else None)
        + quote(v.entry, safe="/")
        + ("?download=1" if download else ""),
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
    )


def draft_lock(db, v):
    if (
        db.execute(
            update(Version)
            .where(Version.id == v.id, Version.status == "draft")
            .values(status="draft")
        ).rowcount
        != 1
    ):
        fail("草稿已经提交", 409)


def drop_draft(db, request, w, v):
    from sqlalchemy import delete

    draft_lock(db, v)
    folder = storage(request, w, v)
    # Revoke before unlinking. Windows can hold a tile open after the author closes the preview.
    v.expires = utcnow()
    v.token = secrets.token_urlsafe(32)
    db.commit()
    try:
        if folder.is_dir() and not folder.is_symlink():
            for child in folder.iterdir():
                if child.is_file() and re.fullmatch(
                    r"[a-f0-9]{64}|z-[a-f0-9]{32}\.zip", child.name
                ):
                    child.unlink(missing_ok=True)
            if any(folder.iterdir()):
                return  # an active preview ZIP may still be streaming
            folder.rmdir()
    except (PermissionError, FileNotFoundError):
        return  # next upload sweeps expired drafts
    db.execute(delete(File).where(File.version_id == v.id))
    db.delete(v)
    db.flush()
    if w.status == "withdrawn" and not db.scalar(
        select(Version.id).where(Version.work_id == w.id).limit(1)
    ):
        db.delete(w)


def purge_drafts(db, request, member):
    rows = db.execute(
        select(Work, Version)
        .join(Version, Version.work_id == Work.id)
        .where(
            Work.tenant_id == member.tenant_id,
            Work.student_member_id == member.id,
            Version.status == "draft",
            Version.expires <= utcnow(),
        )
        .limit(8)
    ).all()
    for w, v in rows:
        drop_draft(db, request, w, v)
    if rows:
        db.commit()


@router.post("/student/work-bundles/{id}/discard")
def discard(id: str, request: Request, member=pupil, db=session):
    w, v = author(db, member, id, True)
    drop_draft(db, request, w, v)
    db.commit()
    return {"discarded": True}


@router.get("/teacher/works/{id}/bundle-file")
def review_original(id: str, path: str, request: Request, member=staff, db=session):
    w = sw.teacher_work(db, member, id)
    v = latest(db, w)
    f = (
        db.scalar(select(File).where(File.version_id == v.id, File.path == path))
        if v
        else None
    )
    if not f:
        nf()
    return Response(
        data_for(request, w, v, f),
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": "attachment; filename*=UTF-8''"
            + quote(PurePosixPath(path).name, safe=""),
            "Cache-Control": "no-store",
        },
    )


def restore_summary(db, w, v):
    from datetime import datetime

    for key in (*TEXT_FIELDS, *REVIEW_FIELDS):
        if key in v.snapshot:
            setattr(w, key, v.snapshot[key])
    f = db.scalar(select(File).where(File.version_id == v.id, File.path == v.entry))
    w.status = "approved"
    w.file_kind = "ipynb" if ext(v.entry) == "ipynb" else "html"
    w.file_name = PurePosixPath(v.entry).name[:160]
    w.file_size = f.size
    w.file_sha256 = f.sha256
    w.content = v.legacy_content or ""
    w.submitted_at = datetime.fromisoformat(v.snapshot["submitted_at"])
    w.reviewed_at = datetime.fromisoformat(v.snapshot["reviewed_at"])


def invalidate_previews(db, w):
    for v in db.scalars(
        select(Version).where(Version.work_id == w.id, Version.status != "draft")
    ):
        v.token = secrets.token_urlsafe(32)
        v.expires = utcnow() + timedelta(days=7)


@router.post("/student/works/{id}/bundle-draft")
def clone_submission(id: str, request: Request, member=pupil, db=session):
    """A title/entry-only revision must not require uploading the same files again."""
    import shutil

    w = sw.own_work(db, member, id)
    old = latest(db, w)
    if not old or w.status == "withdrawn":
        nf()
    purge_drafts(db, request, member)
    count = db.scalar(
        select(func.count(Version.id))
        .join(Work, Work.id == Version.work_id)
        .where(
            Work.student_member_id == member.id,
            Version.status == "draft",
            Version.expires > utcnow(),
        )
    )
    if count >= 8:
        fail("最多保留八份未提交草稿", 409)
    ff = files(db, old)
    capacity(request, db, member, sum(f.size for f in ff))
    claim(db, w, w.revision)
    v = version(
        db,
        w,
        "draft",
        {
            k: old.snapshot[k]
            for k in ("domains", "source_note", "secret_note", "notes")
            if k in old.snapshot
        },
        old.entry,
    )
    v.report = (
        old.report
        if not old.snapshot.get("legacy")
        else inspect_files({old.entry: old.legacy_content.encode("utf8")}, [])
    )
    folder = storage(request, w, v)
    folder.mkdir(parents=True, exist_ok=False)
    try:
        for f in ff:
            dest = folder / f.sha256
            if not dest.exists():
                if old.snapshot.get("legacy"):
                    dest.write_bytes(old.legacy_content.encode("utf8"))
                else:
                    original = storage(request, w, old) / f.sha256
                    try:
                        os.link(original, dest)
                    except OSError:
                        shutil.copyfile(original, dest)
            disclosure = (
                "author_hidden"
                if f.visibility == "author_hidden"
                else "teacher_hidden"
                if f.material or f.visibility == "teacher_hidden"
                else "public"
            )
            db.add(
                File(
                    version_id=v.id,
                    path=f.path,
                    size=f.size,
                    sha256=f.sha256,
                    mime=f.mime,
                    material=f.material,
                    visibility=disclosure,
                    reason=f.reason
                    if disclosure != "public" and f.reason
                    else "课程材料默认隐藏"
                    if f.material
                    else "",
                )
            )
        db.flush()
        result = detail(db, w, v)
        db.commit()
        return result
    except Exception:
        for child in folder.iterdir():
            child.unlink()
        folder.rmdir()
        raise


@static.get("/works-probe/{token}")
def probe_source(token: str, url: str, nonce: str, request: Request, db=session):
    """The browser makes a CORS GET from its opaque iframe; the server never fetches the URL."""
    import json
    from urllib.parse import urlsplit
    from fastapi.responses import HTMLResponse

    _, v = by_token(db, request, token)
    try:
        u = urlsplit(url)
        host = domain(u.hostname or "")
        port = u.port
    except ValueError:
        nf()
    if (
        len(url) > 2048
        or u.scheme != "https"
        or u.username
        or u.password
        or port not in {None, 443}
        or host not in v.snapshot.get("domains", [])
        or v.paused
        or token.endswith(".offline")
        or not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", nonce)
    ):
        nf()

    def literal(value):
        return json.dumps(value, ensure_ascii=True).replace("<", "\\u003c")

    js = (
        "const url="
        + literal(url)
        + ",nonce="
        + literal(nonce)
        + """;(async()=>{let ok=false,status=0,message='';try{const r=await fetch(url,{credentials:'omit',redirect:'error',referrerPolicy:'no-referrer',signal:AbortSignal.timeout(8000)});status=r.status;ok=r.ok;message='HTTP '+r.status;await r.body?.cancel()}catch(e){message=e.name==='TimeoutError'?'请求超时':'浏览器不能读取该地址（可能是网络、跨域或重定向限制）'}parent.postMessage({kind:'bayes-work-probe',nonce,ok,status,message},'*')})();"""
    )
    return HTMLResponse(
        "<!doctype html><meta charset=utf-8><script>" + js + "</script>",
        headers={
            "Content-Security-Policy": "sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; connect-src https://"
            + host
            + "; frame-ancestors 'self'",
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
        },
    )
