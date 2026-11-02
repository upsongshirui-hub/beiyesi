"""Student entry recovery must not reuse a document or negatively cached chunk."""
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import web


def test_student_navigation_gets_current_entry_while_older_chunks_remain_loadable(tmp_path, monkeypatch):
    (tmp_path / 'web').mkdir()
    output = tmp_path / 'student' / 'qianduan' / 'dist'
    (output / 'assets').mkdir(parents=True)
    entry = output / 'rukou.html'
    entry.write_text('<script src="/student/assets/course-old.js"></script>', encoding='utf-8')
    (output / 'assets' / 'course-old.js').write_text('export const course = "old";', encoding='utf-8')
    monkeypatch.setattr(web, 'ROOT', tmp_path)
    app = FastAPI()
    web.attach_web(app)
    with TestClient(app) as client:
        first = client.get('/student/')
        assert first.status_code == 200
        assert 'no-store' in first.headers['cache-control']
        entry.write_text('<script src="/student/assets/course-new.js"></script>', encoding='utf-8')
        current = client.get('/student/kecheng/example/ketang?scene=gongkai&_app_reload=123')
        assert current.status_code == 200
        assert 'course-new.js' in current.text
        assert 'no-store' in current.headers['cache-control']
        old_chunk = client.get('/student/assets/course-old.js')
        assert old_chunk.status_code == 200
        assert old_chunk.text.startswith('export const course')


def test_missing_chunk_cannot_be_cached_or_receive_the_entry_document(tmp_path, monkeypatch):
    (tmp_path / 'web').mkdir()
    output = tmp_path / 'student' / 'qianduan' / 'dist'
    (output / 'assets').mkdir(parents=True)
    (output / 'rukou.html').write_text('<html>current app</html>', encoding='utf-8')
    monkeypatch.setattr(web, 'ROOT', tmp_path)
    app = FastAPI()
    web.attach_web(app)
    with TestClient(app) as client:
        response = client.get('/student/assets/course-removed.js')
        assert response.status_code == 404
        # attach_web 的 no_store_html 中间件会给 HTML 响应加 max-age=0，语义仍是不可缓存。
        assert response.headers['cache-control'].startswith('no-store')
        assert 'current app' not in response.text
