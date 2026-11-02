from fastapi.testclient import TestClient

from test_m1 import setup  # noqa: F401


def test_unexpected_api_errors_remain_json_and_keep_diagnostic_headers(setup, caplog):
    app, _, _, _ = setup

    @app.get('/api/v1/diagnostic-test')
    def broken():
        raise RuntimeError('private internal detail')

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get('/api/v1/diagnostic-test')
    assert response.status_code == 500
    body = response.json()
    assert body['code'] == 'INTERNAL_ERROR' and body['details'] is None
    assert body['request_id'] == response.headers['X-Request-ID']
    assert response.headers['Cache-Control'] == 'no-store'
    assert 'private internal detail' not in response.text
    assert body['request_id'] in caplog.text
