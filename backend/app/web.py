"""Serve only explicit application assets; never expose the workspace or DB."""
from pathlib import Path
from html import escape
from urllib.parse import urlsplit

from fastapi import Request
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parents[2]


def attach_web(app):
    web_root = ROOT / 'web'
    student_root = ROOT / 'student' / 'qianduan' / 'dist'
    app.mount('/portal-assets', StaticFiles(directory=str(web_root)), name='portal-assets')

    def portal_page(filename):
        settings = app.state.settings
        label = settings.portal_environment_label.strip()
        if not label:
            return FileResponse(web_root / filename)
        target = settings.primary_portal_url.strip()
        link = ''
        try:
            parsed = urlsplit(target)
            valid_target = parsed.scheme in {'http', 'https'} and parsed.hostname and not parsed.username and not parsed.password
        except ValueError:
            valid_target = False
        if valid_target:
            link = f'<a href="{escape(target, quote=True)}">返回正式教师登录入口 →</a>'
        banner = (f'<aside class="environment-notice" role="note" aria-label="当前运行环境"><strong>{escape(label)}</strong>'
                  '<p>这是独立验收空间，账号和教材与正式平台分别保存。原教师账号请通过正式入口登录。</p>'
                  f'{link}</aside>')
        content = (web_root / filename).read_text(encoding='utf-8')
        return HTMLResponse(content.replace('<!-- environment-banner -->', banner))

    @app.middleware("http")
    async def no_store_html(request, call_next):
        response = await call_next(request)
        content_type = response.headers.get("content-type", "")
        # Public gallery works revalidate with their ETag instead (student_works.public_content).
        if content_type.startswith("text/html") and not request.url.path.startswith(("/api/v1/public/gallery/", "/works/")):
            response.headers["Cache-Control"] = "no-store, max-age=0"
            response.headers["Pragma"] = "no-cache"
        return response

    @app.get('/home', include_in_schema=False)
    @app.get('/', include_in_schema=False)
    def home():
        # The public homepage and its feedback API share the platform origin.
        # Login keeps its existing explicit route and role selection.
        return FileResponse(web_root / 'homepage' / 'index.html')

    @app.get('/assignments/view', include_in_schema=False)
    def work_view():
        # One gallery work, full page. The page loads the work into a sandboxed frame.
        return FileResponse(web_root / 'homepage' / 'work-view.html')

    @app.get('/classrooms', include_in_schema=False)
    @app.get('/assignments', include_in_schema=False)
    @app.get('/team', include_in_schema=False)
    def project_section(request: Request):
        # Share the homepage header, dialogs and footer; serve only this page's content.
        slug = request.url.path.strip('/')
        folder = web_root / 'homepage'
        before, content = (folder / 'index.html').read_text(encoding='utf-8').split('<!-- project-content:start -->', 1)
        _, after = content.split('<!-- project-content:end -->', 1)
        fragment = (folder / (slug + '.html')).read_text(encoding='utf-8')
        before = before.replace('href="/home" aria-current="page"', 'href="/home"').replace(
            f'<a href="/{slug}">', f'<a href="/{slug}" aria-current="page">')
        title = {'classrooms': '课程选择', 'assignments': '作业展示', 'team': '团队介绍'}[slug]
        before = before.replace('<title>智商博学 · 项目主页</title>', f'<title>智商博学 · {title}</title>')
        return HTMLResponse(before + fragment + after)

    @app.get('/login', include_in_schema=False)
    @app.get('/admin/login', include_in_schema=False)
    def login():
        return portal_page('login.html')

    @app.get('/admin/', include_in_schema=False)
    def portal():
        return FileResponse(web_root / 'workspace.html')

    @app.get('/teacher/', include_in_schema=False)
    def teacher():
        return portal_page('teacher.html')

    @app.get('/lab', include_in_schema=False)
    @app.get('/lab/', include_in_schema=False)
    def experiment_lab():
        return FileResponse(web_root / 'jupyter-lab.html')

    @app.get('/student/{asset_path:path}', include_in_schema=False)
    def student(asset_path: str):
        if not (student_root / 'rukou.html').is_file():
            return HTMLResponse('<html lang="zh-CN"><meta charset="utf-8"><title>学生端构建待完成</title><p>学生端尚未构建，请按运行说明完成构建后重试。</p><a href="/login">返回登录</a></html>', status_code=503)
        target = (student_root / asset_path).resolve()
        if not target.is_relative_to(student_root.resolve()):
            return HTMLResponse('Not found', status_code=404)
        if asset_path.startswith('assets/'):
            if target.is_file():
                return FileResponse(target)
            return HTMLResponse('Not found', status_code=404, headers={'Cache-Control': 'no-store'})
        if '.' in Path(asset_path).name and asset_path != 'rukou.html':
            return HTMLResponse('Not found', status_code=404)
        # Do not retain an entry document that may refer to an earlier build.
        # Hashed assets are preserved across publication for already-open pages.
        return FileResponse(student_root / 'rukou.html', headers={'Cache-Control': 'no-store, no-cache, must-revalidate'})
