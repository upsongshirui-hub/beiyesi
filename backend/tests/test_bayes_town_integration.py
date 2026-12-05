"""Integration tests for unified green branding and embedded Bayes Town (/xiaozhen)."""
from __future__ import annotations

from pathlib import Path

from starlette.testclient import TestClient

from test_m1 import ok, setup, student  # noqa: F401


ROOT = Path(__file__).resolve().parents[2]


def test_unified_forest_green_brand_logo():
    main_svg = (ROOT / "web" / "brand.svg").read_text(encoding="utf-8")
    home_svg = (ROOT / "web" / "homepage" / "assets" / "brand.svg").read_text(encoding="utf-8")
    assert "#2b5a4a" in main_svg
    assert "#17324D" not in main_svg
    assert main_svg.strip() == home_svg.strip()


def test_bayes_town_routes_identity_and_experiments(setup):  # noqa: F811
    app, _, admin, factory = setup
    pupil, _member_id = student(admin, factory, number="20240088", name="林同学")

    with TestClient(app) as anon:
        for path in (
            "/xiaozhen/",
            "/xiaozhen/api/info",
            "/xiaozhen/static/assets/world.json",
            "/xiaozhen/shiyan/yinhang",
            "/xiaozhen/shiyan/kafei",
            "/xiaozhen/shiyan/kafei/juqing",
        ):
            res = anon.get(path)
            assert res.status_code == 200, (path, res.status_code, res.text[:200])
        me_anon = anon.get("/xiaozhen/api/me")
        assert me_anon.status_code == 200
        assert me_anon.json()["authenticated"] is False

    # Student session uses student portal cookie and exposes their student number to Bayes Town.
    me_res = pupil.http.get("/xiaozhen/api/me")
    assert me_res.status_code == 200
    me = me_res.json()
    assert me["authenticated"] is True
    assert me["xh"] == "20240088"
    assert me["name"] == "林同学"
    assert me["role"] == "student"

    joined = pupil.http.post("/xiaozhen/api/join", json={"name": "", "look": 0, "student": "", "resume": ""})
    assert joined.status_code == 200
    assert joined.json()["player"]["name"] == me["name"]

    bank = pupil.http.get(f"/xiaozhen/api/yinhang/{me['xh']}")
    assert bank.status_code == 200
    assert bank.json()["xh"] == me["xh"]

    story = pupil.http.post("/xiaozhen/api/kafei/story/start", json={"xuehao": me["xh"], "name": me["name"]})
    assert story.status_code == 200
    assert story.json()["xh"] == me["xh"]

    cafe = pupil.http.post("/xiaozhen/api/kafei/start", json={"xuehao": me["xh"], "name": me["name"]})
    assert cafe.status_code == 200

    # Exercise seasonal_decompose, diagnose (acf/pacf/ljungbox/adfuller), ses_grid, and Holt-Winters fit.
    for payload in (
        {"xh": me["xh"], "op": "decompose", "s": "sales", "params": {"model": "additive", "period": 7}},
        {"xh": me["xh"], "op": "diagnose", "s": "sales", "params": {"diff": 0, "lags": 35}},
        {"xh": me["xh"], "op": "protocol", "s": "sales", "params": {"protocol": "rolling"}},
        {"xh": me["xh"], "op": "ses_grid", "s": "sales", "params": {}},
        {"xh": me["xh"], "op": "fit", "s": "sales", "params": {"model": "hw_add"}},
    ):
        op_res = pupil.http.post("/xiaozhen/api/kafei/op", json=payload)
        assert op_res.status_code == 200, (payload, op_res.text[:300])


def test_bayes_town_server_side_ownership_and_isolation(setup):  # noqa: F811
    app, _, admin, factory = setup
    pupil_a, _ = student(admin, factory, number="20240088", name="林同学")
    pupil_b, _ = student(admin, factory, number="20240099", name="陈同学")

    # 1. Unauthenticated callers cannot read or write any private experiment save or join.
    with TestClient(app) as anon:
        for method, path, body in (
            ("GET", "/xiaozhen/api/yinhang/20240088", None),
            ("POST", "/xiaozhen/api/yinhang/20240088", {"stage": 1}),
            ("GET", "/xiaozhen/api/yinhang/20240088/summary", None),
            ("POST", "/xiaozhen/api/kafei/start", {"xuehao": "20240088", "name": "林同学"}),
            ("GET", "/xiaozhen/api/kafei/state?xh=20240088", None),
            ("POST", "/xiaozhen/api/kafei/op", {"xh": "20240088", "op": "decompose", "s": "sales", "params": {"model": "additive", "period": 7}}),
            ("POST", "/xiaozhen/api/kafei/story/start", {"xuehao": "20240088", "name": "林同学"}),
            ("GET", "/xiaozhen/api/kafei/story/summary?xh=20240088", None),
            ("GET", "/xiaozhen/api/kafei/ledger-evidence?xh=20240088", None),
            ("POST", "/xiaozhen/api/join", {"name": "匿名", "look": 0, "student": "20240088", "resume": ""}),
        ):
            res = anon.request(method, path, json=body)
            assert res.status_code == 401, (method, path, res.status_code, res.text[:200])

    # 2. Both students can initialize and read/write their own bank & coffee saves.
    assert pupil_a.http.get("/xiaozhen/api/yinhang/20240088").status_code == 200
    assert pupil_b.http.get("/xiaozhen/api/yinhang/20240099").status_code == 200
    assert pupil_a.http.post("/xiaozhen/api/kafei/start", json={"xuehao": "20240088", "name": "林同学"}).status_code == 200
    assert pupil_b.http.post("/xiaozhen/api/kafei/start", json={"xuehao": "20240099", "name": "陈同学"}).status_code == 200
    assert pupil_a.http.post("/xiaozhen/api/kafei/story/start", json={"xuehao": "20240088", "name": "林同学"}).status_code == 200
    assert pupil_b.http.post("/xiaozhen/api/kafei/story/start", json={"xuehao": "20240099", "name": "陈同学"}).status_code == 200

    # 3. Student A cannot read or modify Student B's saves (and vice versa).
    for client, target_xh in ((pupil_a, "20240099"), (pupil_b, "20240088")):
        for method, path, body in (
            ("GET", f"/xiaozhen/api/yinhang/{target_xh}", None),
            ("POST", f"/xiaozhen/api/yinhang/{target_xh}", {"stage": 1}),
            ("GET", f"/xiaozhen/api/yinhang/{target_xh}/summary", None),
            ("POST", "/xiaozhen/api/kafei/start", {"xuehao": target_xh, "name": "冒充"}),
            ("GET", f"/xiaozhen/api/kafei/state?xh={target_xh}", None),
            ("GET", f"/xiaozhen/api/kafei/data?xh={target_xh}&s=sales", None),
            ("POST", "/xiaozhen/api/kafei/op", {"xh": target_xh, "op": "decompose", "s": "sales", "params": {"model": "additive", "period": 7}}),
            ("GET", f"/xiaozhen/api/kafei/export?xh={target_xh}&fmt=py", None),
            ("POST", "/xiaozhen/api/kafei/story/start", {"xuehao": target_xh, "name": "冒充"}),
            ("GET", f"/xiaozhen/api/kafei/story/chapter?xh={target_xh}&ch=prologue", None),
            ("GET", f"/xiaozhen/api/kafei/story/summary?xh={target_xh}", None),
            ("GET", f"/xiaozhen/api/kafei/ledger-evidence?xh={target_xh}", None),
        ):
            res = client.http.request(method, path, json=body)
            assert res.status_code == 403, (method, path, target_xh, res.status_code, res.text[:200])

    # 4. Students cannot call debug clock mutation endpoint.
    assert pupil_a.http.post("/xiaozhen/api/debug", json={"season": "winter"}).status_code == 403
