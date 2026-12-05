"""Bundle acceptance with disposable sessions, private disk and real HTTP handlers."""

from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED
from hashlib import sha256
from uuid import uuid4
import pytest
from app.work_archive import unpack, inspect_files, entry_errors, MiB
from app.core import AppError
from app.models import StudentWork as Work, StudentWorkVersion as Version
from test_m1 import setup, student, teacher, ok, PREFIX, ORIGIN  # noqa: F401 (fixture)
from test_student_works import classroom


def archive(entries, compression=ZIP_DEFLATED):
    b = BytesIO()
    with ZipFile(b, "w", compression) as z:
        for k, v in entries.items():
            z.writestr(k, v)
    return b.getvalue()


def inspect(pupil, room, items, id=""):
    return ok(
        pupil.http.post(
            PREFIX + "/student/work-bundles/inspect",
            params={"classroom_id": room["id"], "work_id": id},
            content=archive(items),
            headers={
                "Origin": ORIGIN,
                "X-CSRF-Token": pupil.csrf,
                "X-Jinke-Portal": "student",
                "X-File-Name": "demo.zip",
                "Idempotency-Key": str(uuid4()),
            },
        )
    )


def test_archive_and_dependency_checks():
    f, x = unpack(
        "test.zip",
        archive(
            {
                "demo/index.html": '<script src="app.js"></script>',
                "demo/app.js": "fetch('rows.csv')",
                "demo/.venv/lib.py": "x",
                "demo/rows.csv": "a,b",
            }
        ),
    )
    r = inspect_files(f, x)
    assert x == ["demo/.venv/lib.py"] and not entry_errors("index.html", set(f), r)
    assert "rows.csv" in entry_errors("index.html", set(f) - {"rows.csv"}, r)[0]
    with pytest.raises(AppError):
        unpack("a.zip", archive({"../outside.txt": "example"}))
    with pytest.raises(AppError):
        unpack("a.zip", archive({"data.csv": b"0" * (2 * MiB)}))
    raw = archive({"ab.txt": "data"}).replace(b"ab.txt", "图.txt".encode("gbk"))
    assert "图.txt" in unpack("x.zip", raw)[0]


def test_reviewed_snapshots_hidden_files_and_revocation(setup):
    app, _, admin, factory = setup
    t, _ = teacher(admin, factory, "tester")
    p, _ = student(admin, factory, "000121", "测试")
    room = classroom(t, [p])
    visitor = factory()
    base = {
        "index.html": '<h1>第一版</h1><script src="assets/ui.js"></script>',
        "assets/ui.js": "document.body.dataset.loaded=1",
        "课程材料.txt": "教材原文",
        "附件.txt": "作品说明",
    }
    d = inspect(p, room, base)
    assert d["entry"] == "index.html" and len(d["token"]) >= 43
    path = "/student/work-bundles/" + d["id"]
    data = {
        "entry": "index.html",
        "domains": ["www.chinanews.com.cn"],
        "source_note": "新闻标题",
        "hidden": {"附件.txt": "作者私有笔记"},
    }
    d = ok(p.write(path + "/configure", data))
    assert not d["report"]["errors"]
    token = d["token"]
    manifest = p.http.get("/works-info/" + token).json()
    assert len(manifest["files"]) == 2
    assert visitor.http.get(manifest["base"] + "课程材料.txt").status_code == 404
    form = {
        "title": "第一个作品",
        "subject": "other",
        "question": "这是一个测试问题",
        "revision": 0,
    }
    w = ok(p.write(path + "/submit", form))
    assert ok(p.write(path + "/submit", form))["id"] == w["id"]
    wid = w["id"]
    tw = "/teacher/works/" + wid
    gw = "/public/gallery/" + wid
    assert not ok(visitor.get("/public/gallery"))["items"]
    rep = ok(t.get(tw + "/bundle"))
    assert rep["id"] == d["id"]
    assert (
        ok(
            t.write(
                tw + "/bundle-policy",
                {"revision": w["revision"], "visible_materials": ["课程材料.txt"]},
            )
        )["revision"]
        == 2
    )
    w = ok(
        t.write(
            tw + "/review",
            {"decision": "approve", "revision": 2, "highlight": "结构清晰"},
        )
    )
    pub = ok(visitor.get(gw + "/bundle"))
    assert "课程材料.txt" in {f["path"] for f in pub["files"]}
    old = pub["base"]
    shown = visitor.http.get(old + "index.html")
    assert (
        "第一版" in shown.text
        and "allow-same-origin" not in shown.headers["Content-Security-Policy"]
    )
    assert shown.headers["access-control-allow-origin"] == "*"
    assert shown.headers["content-encoding"] == "gzip"
    etag = shown.headers["etag"]
    conditional = {"If-None-Match": etag}
    assert visitor.http.get(old + "index.html", headers=conditional).status_code == 304
    assert visitor.http.get(old + "附件.txt?download=1").status_code == 404
    assert visitor.get(gw + "/content").text == shown.text
    assert (
        "附件.txt"
        not in ZipFile(BytesIO(visitor.http.get(pub["archive"]).content)).namelist()
    )
    token = ok(t.get(tw + "/bundle"))["token"]
    assert (
        visitor.http.get("/works/preview/" + token + ".offline/index.html")
        .headers["Content-Security-Policy"]
        .split("connect-src")[1]
        .split(";")[0]
        .find("chinanews")
        < 0
    )
    base["index.html"] = "<h1>第二版</h1>"
    d2 = inspect(p, room, base, wid)
    path2 = "/student/work-bundles/" + d2["id"]
    w2 = ok(
        p.write(
            path2 + "/submit", {**form, "title": "改版作品", "revision": w["revision"]}
        )
    )
    assert ok(visitor.get("/public/gallery"))["items"][0]["title"] == form["title"]
    assert visitor.http.get(old + "index.html").status_code == 200
    assert ok(t.get(tw + "/bundle"))["diff"]["changed"] == ["index.html"]
    w2 = ok(
        t.write(
            tw + "/review",
            {
                "decision": "approve",
                "revision": w2["revision"],
                "highlight": "通过改版",
            },
        )
    )
    pub2 = ok(visitor.get(gw + "/bundle"))
    assert (
        old != pub2["base"] and visitor.http.get(old + "index.html").status_code == 404
    )
    assert (
        visitor.http.get(pub2["base"] + "课程材料.txt").status_code == 404
        and visitor.http.get(pub["archive"]).status_code == 404
    )
    state = ok(
        t.write(
            tw + "/bundle-action",
            {"action": "rollback", "version_id": d["id"], "revision": w2["revision"]},
        )
    )
    assert ok(visitor.get("/public/gallery"))["items"][0]["title"] == form["title"]
    state = ok(
        t.write(
            tw + "/bundle-action", {"action": "pause", "revision": state["revision"]}
        )
    )
    refreshed = visitor.http.get(old + "index.html", headers=conditional)
    assert refreshed.status_code == 200 and refreshed.headers["etag"] != etag
    assert "chinanews" not in refreshed.headers["Content-Security-Policy"]
    ok(
        t.write(
            tw + "/bundle-action",
            {"action": "unpublish", "revision": state["revision"]},
        )
    )
    assert (
        visitor.get(gw + "/bundle").status_code == 404
        and visitor.http.get(old + "assets/ui.js").status_code == 404
        and visitor.http.get(old + "index.html", headers=conditional).status_code == 404
    )


def test_migrate_legacy_approved_and_pending_without_publishing_pending(tmp_path):
    from alembic import command
    from sqlalchemy import create_engine, text
    from app.database_transfer import migration_config
    from app.models import StudentWorkFile
    from sqlalchemy.orm import Session
    from datetime import datetime, timezone

    engine = create_engine("sqlite:///" + (tmp_path / "prior.db").as_posix())
    now = datetime.now(timezone.utc)
    with engine.begin() as db:
        config = migration_config(db)
        command.upgrade(config, "20261128_student_work")
        for i, status in enumerate(["approved", "pending"]):
            db.execute(
                text(
                    "INSERT INTO student_work (id, created_at,tenant_id,classroom_id,student_member_id,subject,title,file_kind,file_name,file_size,file_sha256,content,status,submitted_at,updated_at,reviewed_at) VALUES (:id,:now,'local-fixture','room','student','other','迁移样例','html','index.html',8,:sha,:body,:status,:now,:now,:now)"
                ),
                {
                    "id": str(i),
                    "now": now,
                    "sha": sha256(b"<p>x</p>").hexdigest(),
                    "body": "<p>x</p>",
                    "status": status,
                },
            )
        command.upgrade(config, "head")
    with Session(engine) as s:
        from sqlalchemy import select

        for w in s.scalars(select(Work)):
            v = s.scalar(select(Version).where(Version.work_id == w.id))
            f = s.scalar(
                select(StudentWorkFile).where(StudentWorkFile.version_id == v.id)
            )
            assert (
                v.number == 1
                and v.legacy_content == w.content
                and f.size == w.file_size
                and f.path == v.entry
            )
            assert bool(w.published_version_id) == (w.status == "approved")


def test_clone_discard_cross_class_and_hidden_dependencies(setup):
    app, _, admin, factory = setup
    t, _ = teacher(admin, factory, "review1")
    other, _ = teacher(admin, factory, "review2")
    p, _ = student(admin, factory, "000122", "甲同学")
    room = classroom(t, [p])
    d = inspect(
        p,
        room,
        {
            "index.html": '<script src="app.js"></script>',
            "app.js": "void 0",
            "实验指导书.txt": "请阅读",
            "副本.txt": "请阅读",
        },
    )
    sp = "/student/work-bundles/" + d["id"]
    form = {
        "title": "版本管理",
        "subject": "other",
        "question": "演示测试作品",
        "revision": 0,
    }
    w = ok(p.write(sp + "/submit", form))
    wid = w["id"]
    tp = "/teacher/works/" + wid
    rev = w["revision"]
    assert other.get(tp + "/bundle-file?path=index.html").status_code == 404
    assert t.get(tp + "/bundle-file?path=实验指导书.txt").content.decode() == "请阅读"
    assert (
        factory().http.get("/works/preview/" + d["token"] + "/副本.txt").status_code
        == 404
    )
    r = ok(
        t.write(
            tp + "/bundle-policy", {"revision": rev, "hidden": {"app.js": "待确认"}}
        )
    )
    assert (
        t.write(
            tp + "/review",
            {"revision": r["revision"], "decision": "approve", "highlight": "试验"},
        ).status_code
        == 422
    )
    r = ok(t.write(tp + "/bundle-policy", {"revision": r["revision"]}))
    w = ok(
        t.write(
            tp + "/review",
            {"revision": r["revision"], "decision": "approve", "highlight": "好了"},
        )
    )
    clone = ok(p.write("/student/works/" + wid + "/bundle-draft"))
    assert clone["id"] != d["id"] and clone["entry"] == d["entry"]
    assert len(clone["files"]) == 4
    ok(p.write("/student/work-bundles/" + clone["id"] + "/discard"))
    assert p.http.get("/works-info/" + clone["token"]).status_code == 404
    assert factory().get("/public/gallery/" + wid + "/content").status_code == 200


def test_embedded_unfiltered_archive_requires_removal_or_hiding():
    f = {
        "index.html": b"<p>report</p>",
        "all.js": b'var download="data:application/zip;base64,UEsDB";',
    }
    report = inspect_files(f, [])
    assert entry_errors("index.html", set(f), report) and not entry_errors(
        "index.html", {"index.html"}, report
    )
