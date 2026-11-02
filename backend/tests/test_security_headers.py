"""安全响应头（问题清单 P1-24）。

页面必须能同源被 iframe 嵌入（课件预览），所以 X-Frame-Options= SAMEORIGIN
而不是 DENY；HSTS 只在真的走 HTTPS 时下发，避免本地 http 调试被锁死。
"""
from test_m1 import setup  # noqa: F401  （pytest fixture，必须导入）

EXPECTED_CSP = (
    "default-src 'self'; script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval' blob:; "
    "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
    "media-src 'self' data: blob:; font-src 'self' data:; "
    "worker-src 'self' blob:; child-src 'self' blob:; connect-src 'self' blob:; "
    "frame-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; "
    "frame-ancestors 'self'"
)


def test_page_responses_carry_csp_and_frame_guards(setup):
    app, _, _, _ = setup
    from starlette.testclient import TestClient

    with TestClient(app) as client:
        response = client.get("/login")
    assert response.status_code == 200
    assert response.headers["content-security-policy"] == EXPECTED_CSP
    assert response.headers["x-frame-options"] == "SAMEORIGIN"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "same-origin"
    assert "camera=()" in response.headers["permissions-policy"]
    assert "strict-transport-security" not in response.headers, "http 下不应下发 HSTS"


def test_api_responses_stay_json_first_without_html_csp(setup):
    app, _, _, _ = setup
    from starlette.testclient import TestClient

    with TestClient(app) as client:
        response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert "content-security-policy" not in response.headers
    assert response.headers["x-frame-options"] == "SAMEORIGIN"


def test_csp_is_consistent_across_teacher_and_student_shells(setup):
    app, _, _, _ = setup
    from starlette.testclient import TestClient

    with TestClient(app) as client:
        for path in ("/teacher/", "/admin/", "/student/"):
            response = client.get(path)
            assert response.headers["content-security-policy"] == EXPECTED_CSP, path
