from pathlib import Path

import pytest

from app.word_preview_runtime import adapt_preview_script, inject_preview_runtime, render_preview_html, render_preview_script


PREFIX = "http://127.0.0.1:8000/api/v1/word-authoring/preview/one-scoped-token/"


@pytest.mark.parametrize("html", [
    '<!doctype html><html><HEAD lang="zh"><title>课件</title><script src="lesson.js"></script></HEAD></html>',
    '<!doctype html><script src="lesson.js"></script><main>课件</main>',
    '<main>课件</main><script src="lesson.js"></script>',
])
def test_adapter_runs_before_lesson_scripts_and_retains_original_document(html):
    result = inject_preview_runtime(html, PREFIX)
    assert result.index('data-jinke-preview-runtime') < result.index('src="lesson.js"')
    assert result.count('data-jinke-preview-runtime="1"') == 1
    assert PREFIX in result
    assert '__JINKE_PREVIEW_ASSET_PREFIX__' not in result
    assert '<main>课件</main>' in result or '<title>课件</title>' in result
    assert '<script src="lesson.js"></script>' in result
    if html.lower().startswith('<!doctype'):
        assert result.lower().startswith('<!doctype html>')


@pytest.mark.parametrize("prefix", ["/preview/token/", "file:///preview/token/", "http://host/",
    "http://host/preview/token", "http://user:password@host/preview/token/",
    "http://host/preview/token/?another=1", "http://host/preview/token/#other"])
def test_adapter_requires_a_scoped_absolute_http_prefix(prefix):
    with pytest.raises(ValueError):
        inject_preview_runtime('<html></html>', prefix)


def test_response_keeps_sandbox_and_does_not_modify_generated_artifact(tmp_path):
    path = tmp_path / 'index.html'
    original = '\ufeff<!doctype html><html><head></head><body>原始课件</body></html>'.encode('utf-8')
    path.write_bytes(original)
    headers = {'Content-Security-Policy': "sandbox allow-scripts; worker-src blob:",
               'Access-Control-Allow-Origin': '*', 'Cache-Control': 'no-store'}
    response = render_preview_html(path, asset_prefix=PREFIX, headers=headers)
    assert response.status_code == 200
    assert response.headers['content-security-policy'] == headers['Content-Security-Policy']
    assert response.headers['access-control-allow-origin'] == '*'
    assert 'allow-same-origin' not in response.headers['content-security-policy']
    assert b'data-jinke-preview-runtime="1"' in response.body
    assert path.read_bytes() == original
    assert 'text/html' in response.headers['content-type']


def test_other_generated_scripts_are_preserved_byte_for_byte():
    # Similar function names are insufficient to authorize changing a script.
    source = b'/* teacher script */\r\nfunction teardownWorker() {\r\n  ready = null;\r\n}\r\n'
    assert adapt_preview_script(source) is source
    assert adapt_preview_script(b'\xff\xfeinvalid javascript') == b'\xff\xfeinvalid javascript'


def test_script_response_keeps_cors_and_original_bytes(tmp_path):
    path = tmp_path / 'lesson.js'
    original = b"self.onmessage = event => self.postMessage(event.data);"
    path.write_bytes(original)
    response = render_preview_script(path, headers={'Access-Control-Allow-Origin': '*', 'Cache-Control': 'no-store'})
    assert response.body == original
    assert response.headers['access-control-allow-origin'] == '*'
    assert 'application/javascript' in response.headers['content-type']
    assert path.read_bytes() == original
