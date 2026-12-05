"""Private migration must use the installation being packaged, without a launcher."""
from pathlib import Path
from zipfile import ZipFile

import pytest

from tools import package_source


def test_repackage_extracted_installation_preserves_its_own_relative_configuration(tmp_path, monkeypatch):
    monkeypatch.setattr(package_source, "ROOT", tmp_path)
    monkeypatch.setenv("JINKE_DSH_CONFIG_HOME", str(tmp_path / "other-machine-dsh"))
    monkeypatch.setenv("JINKE_BL_CONFIG_HOME", str(tmp_path / "other-machine-bl"))
    backend = tmp_path / "backend"
    backend.mkdir()
    dsh = tmp_path / "deploy/config/dsh"
    bl = tmp_path / "deploy/config/bailian"
    dsh.mkdir(parents=True)
    bl.mkdir(parents=True)
    backend.joinpath(".env").write_text(
        'JINKE_DSH_CONFIG_HOME="./deploy/config/dsh"\n'
        'JINKE_BL_CONFIG_HOME=./deploy/config/bailian\n'
        'CREDENTIALS_PATH=./backend/credentials.json\n'
        'DASHSCOPE_API_KEY=fixture-key\n', encoding="utf-8")
    dsh.joinpath(".credentials.yaml").write_bytes(b"refs:\n  DEEPSEEK_API_KEY: fixture-dsh\n")
    dsh.joinpath("settings.yaml").write_bytes(b"agent-default-model: {}\n")
    bl.joinpath("config.json").write_bytes(b'{"fixture":"installed-profile"}')
    backend.joinpath("credentials.json").write_bytes(b'{"fixture":"credential-mapping"}')
    entries = package_source.preserved_configuration()
    assert entries["deploy/config/dsh/.credentials.yaml"] == dsh.joinpath(".credentials.yaml").read_bytes()
    assert entries["deploy/config/bailian/config.json"] == bl.joinpath("config.json").read_bytes()
    assert entries["backend/credentials.json"] == backend.joinpath("credentials.json").read_bytes()
    assert b"DASHSCOPE_API_KEY=fixture-key" in entries["backend/.env"]
    assert str(tmp_path).encode() not in entries["backend/.env"]


def test_repackaging_excludes_previous_generated_notices_and_build_stamp(tmp_path):
    frontend = tmp_path / 'student/qianduan'
    frontend.mkdir(parents=True)
    frontend.joinpath('.prebuilt-build.json').write_text('{}')
    frontend.joinpath('package.json').write_text('{}')
    for name in package_source.REGENERATED_FILES:
        if '/' not in name:
            tmp_path.joinpath(name).write_text('old notice')
    names = {relative.as_posix() for _, relative in package_source.source_files(tmp_path, True)}
    assert not names & package_source.REGENERATED_FILES
    assert 'student/qianduan/package.json' in names


def test_source_archive_preserves_root_tests_without_bytecode(tmp_path):
    tests = tmp_path / 'tests'
    tests.mkdir()
    tests.joinpath('test_video_pipeline.py').write_text('def test_contract(): pass\n')
    cache = tests / '__pycache__'
    cache.mkdir()
    cache.joinpath('test_video_pipeline.cpython-313.pyc').write_bytes(b'cache')
    names = {relative.as_posix() for _, relative in package_source.source_files(tmp_path, True)}
    assert 'tests/test_video_pipeline.py' in names
    assert not any('__pycache__' in name for name in names)


def test_source_preserves_linux_deployment_and_ci_without_server_configuration(tmp_path):
    files = {
        '.github/workflows/core-deployment.yml': 'name: public checks\n',
        'deploy/linux/bayes-web.service': '[Service]\nUser=bayes\n',
        'deploy/linux/runtime.env.example': 'REGISTRATION_MODE=invite\n',
        'deploy/server.env': 'PRIVATE-CONFIG-DO-NOT-SHIP\n',
        'deploy/config/credentials.json': 'PRIVATE-CONFIG-DO-NOT-SHIP\n',
    }
    for name, content in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding='utf-8')
    names = {relative.as_posix() for _, relative in package_source.source_files(tmp_path)}
    assert names == {'.github/workflows/core-deployment.yml',
                     'deploy/linux/bayes-web.service', 'deploy/linux/runtime.env.example'}


def package_fixture(root):
    """A complete synthetic package, without loading an installed platform or account."""
    files = {
        'start_platform.cmd', 'run_backend.ps1', 'backend/app/main.py',
        'web/course-flow.js', 'tools/dsh/runtime.mjs', 'tools/mcp/ocr_server.mjs',
        'backend/.env.example', 'Dockerfile', '.dockerignore', 'compose.yaml',
        'start_server.sh', 'start_windows_server.cmd', 'run_server.ps1',
        'tools/prepare_video_browser.py', 'tools/prepare_backend.py',
        'tools/serve_platform.py', 'tools/provision_tools_runtime.py',
        'package.json', 'package-lock.json', '.npmrc', 'deploy/server.env.example',
        'student/qianduan/dist/rukou.html', 'student/qianduan/dist/.vite/manifest.json',
        'web/teacher.html', 'LICENSE', 'NOTICE', 'AGENTS.md',
        '.agents/skills/jinke-engineering/SKILL.md',
    }
    runtime = 'web/vendor/pyodide/v0.27.7/full/'
    files.update(runtime + name for name in (
        'pyodide.js', 'python_stdlib.zip', 'openblas-0.3.26.zip',
        'networkx-3.4.2-py3-none-any.whl', 'decorator-5.1.1-py3-none-any.whl',
        'setuptools-69.5.1-py3-none-any.whl', 'pyodide.asm.js',
        'pyodide-lock.json', 'pyodide.asm.wasm'))
    for name in files:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('public fixture\n', encoding='utf-8')
    # Build validation has its own tests; keep this test focused on archive contents.
    launcher = root / 'tools/start_platform.py'
    launcher.write_text(
        'from pathlib import Path\n'
        'FRONTEND = Path(__file__).resolve().parents[1] / "student/qianduan"\n'
        'PUBLICATION_VERSION = "fixture"\n'
        'def validate_student_build(path): pass\n'
        'def frontend_plan(): return "sources", "dependencies", False, False\n'
        'def fingerprint(base, paths): return "output"\n', encoding='utf-8')


@pytest.mark.parametrize('runtime', [False, True], ids=['source', 'deployment'])
def test_public_archives_exclude_private_paths_before_entering_them(tmp_path, monkeypatch, runtime):
    package_fixture(tmp_path)
    private_files = (
        'backend/data/jinke.db', 'backend/data/materials/student.json',
        'backend/.env', 'backend/.env.production', 'backend/credentials.json',
        'xiaozhen/data/town_bags.sqlite3', 'xiaozhen/data/shiyan/student.json',
        'xiaozhen/frontend/static/assets/chars/production-art.png',
        'deploy/server.env', 'deploy/config/dsh/.credentials.yaml',
        'deploy/config/bailian/config.json', 'tools/.dsh/settings.yaml',
        'student/qianduan/node_modules.copy-failed/pkg/index.js',
        'student/qianduan/dist.pre-bayes/assets/old.js',
        'docs/交付验收-20261019/evidence/accounts.json',
        'outputs/accounts.json', 'verification-artifacts/accounts.json',
        '.test-tmp/accounts.json', 'backend/private.pem', 'backend/private.key',
        'backend/private.pfx', 'backend/cache.sqlite3-wal', 'backend/cache.db-journal',
    )
    for name in private_files:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('PRIVATE-FIXTURE-DO-NOT-SHIP', encoding='utf-8')
    town = tmp_path / 'xiaozhen/data/npcs.json'
    town.write_text('{"npcs": []}', encoding='utf-8')
    original_scandir = package_source.os.scandir

    def checked_scandir(folder):
        relative = Path(folder).relative_to(tmp_path)
        assert not package_source.excluded(relative, runtime), f'Entered excluded directory: {relative}'
        return original_scandir(folder)

    monkeypatch.setattr(package_source.os, 'scandir', checked_scandir)
    monkeypatch.setattr(package_source, 'ROOT', tmp_path)
    output = tmp_path / 'release/public.zip'
    monkeypatch.setattr('sys.argv', ['package_source.py', *(['--deploy'] if runtime else []), '--output', str(output)])
    assert package_source.main() == 0
    with ZipFile(output) as archive:
        names = {name.removeprefix('智能教学平台/') for name in archive.namelist()}
        assert not names.intersection(private_files)
        assert not any(name.startswith(('backend/data/', 'deploy/config/')) for name in names)
        assert 'backend/.env' not in names
        assert 'deploy/server.env' not in names
        assert 'backend/.env.example' in names
        assert 'xiaozhen/data/npcs.json' in names
        assert {'LICENSE', 'NOTICE'} <= names
        assert {'AGENTS.md', '.agents/skills/jinke-engineering/SKILL.md'} <= names
        assert ('student/qianduan/dist/rukou.html' in names) is runtime
        assert ('web/vendor/pyodide/v0.27.7/full/pyodide.js' in names) is runtime
        assert all(b'PRIVATE-FIXTURE-DO-NOT-SHIP' not in archive.read(name) for name in archive.namelist())
    assert output.with_suffix('.sha256').is_file()


@pytest.mark.parametrize('private_flags', [
    ['--with-data'], ['--with-config'], ['--with-data', '--with-config'],
])
def test_private_archives_require_confirmation_before_reading_or_writing(tmp_path, monkeypatch, private_flags):
    output = tmp_path / 'not-created/private.zip'
    monkeypatch.setattr(package_source, 'ROOT', tmp_path)
    monkeypatch.setattr('sys.argv', ['package_source.py', '--deploy', *private_flags, '--output', str(output)])

    def forbidden(*args, **kwargs):
        pytest.fail('Private data/configuration read before explicit confirmation')

    monkeypatch.setattr(package_source, 'preserved_configuration', forbidden)
    monkeypatch.setattr(package_source, 'source_files', forbidden)
    with pytest.raises(SystemExit) as error:
        package_source.main()
    assert error.value.code == 2
    assert not output.parent.exists()


def test_confirmed_private_configuration_is_explicit_and_uses_fixture_accounts(tmp_path, monkeypatch):
    package_fixture(tmp_path)
    monkeypatch.setattr(package_source, 'ROOT', tmp_path)
    dsh = tmp_path / 'deploy/config/dsh'
    bailian = tmp_path / 'deploy/config/bailian'
    dsh.mkdir(parents=True)
    bailian.mkdir(parents=True)
    dsh.joinpath('.credentials.yaml').write_text('fixture: private-dsh\n')
    bailian.joinpath('config.json').write_text('{"fixture":"private-bailian"}')
    tmp_path.joinpath('backend/.env').write_text(
        'JINKE_DSH_CONFIG_HOME=./deploy/config/dsh\n'
        'JINKE_BL_CONFIG_HOME=./deploy/config/bailian\n'
        'DASHSCOPE_API_KEY=private-fixture-key\n', encoding='utf-8')
    for key in ('DEEPSEEK_API_KEY', 'DASHSCOPE_API_KEY', 'OPENAI_API_KEY', 'GPT_API_KEY', 'CREDENTIALS_PATH'):
        monkeypatch.delenv(key, raising=False)
    output = tmp_path / 'release/private.zip'
    monkeypatch.setattr('sys.argv', [
        'package_source.py', '--deploy', '--with-config', '--yes-i-understand', '--output', str(output)])
    assert package_source.main() == 0
    with ZipFile(output) as archive:
        assert b'private-fixture-key' in archive.read('智能教学平台/backend/.env')
        assert b'private-fixture-key' in archive.read('智能教学平台/deploy/server.env')
        assert b'private-dsh' in archive.read('智能教学平台/deploy/config/dsh/.credentials.yaml')
        assert '智能教学平台/配置保留说明.txt' in archive.namelist()
        assert not any(name.startswith('智能教学平台/backend/data/') for name in archive.namelist())


def test_confirmed_private_data_uses_consistent_fixture_snapshot_without_configuration(tmp_path, monkeypatch):
    import sqlite3

    package_fixture(tmp_path)
    monkeypatch.setattr(package_source, 'ROOT', tmp_path)
    database = tmp_path / 'backend/data/jinke.db'
    database.parent.mkdir()
    with sqlite3.connect(database) as connection:
        connection.execute('CREATE TABLE fixture_accounts (name TEXT)')
        connection.execute('INSERT INTO fixture_accounts VALUES (?)', ('synthetic-student',))
    before = database.read_bytes()
    media = tmp_path / 'backend/data/media/fixture.txt'
    media.parent.mkdir()
    media.write_text('synthetic-media', encoding='utf-8')
    tmp_path.joinpath('backend/.env').write_text('DASHSCOPE_API_KEY=not-requested-fixture\n')
    output = tmp_path / 'release/data.zip'
    monkeypatch.setattr('sys.argv', [
        'package_source.py', '--deploy', '--with-data', '--yes-i-understand', '--output', str(output)])
    assert package_source.main() == 0
    assert database.read_bytes() == before
    with ZipFile(output) as archive:
        assert archive.read('智能教学平台/backend/data/media/fixture.txt') == b'synthetic-media'
        assert '智能教学平台/业务数据说明.txt' in archive.namelist()
        assert '智能教学平台/backend/.env' not in archive.namelist()
        assert '智能教学平台/deploy/server.env' not in archive.namelist()
        assert not any(name.startswith('智能教学平台/deploy/config/') for name in archive.namelist())
        snapshot = tmp_path / 'fixture-snapshot.db'
        snapshot.write_bytes(archive.read('智能教学平台/backend/data/jinke.db'))
    with sqlite3.connect(snapshot) as connection:
        assert connection.execute('PRAGMA integrity_check').fetchone() == ('ok',)
        assert connection.execute('SELECT name FROM fixture_accounts').fetchall() == [('synthetic-student',)]


@pytest.mark.parametrize('state,uncertain', [('prepared',False), ('queued',False), ('running',False), ('done',True)])
def test_private_backup_rejects_database_tasks_without_job_json(tmp_path, monkeypatch, state, uncertain):
    import sqlite3
    import json
    package_fixture(tmp_path)
    monkeypatch.setattr(package_source, 'ROOT', tmp_path)
    database = tmp_path/'backend/data/jinke.db'
    database.parent.mkdir()
    with sqlite3.connect(database) as db:
        db.execute('CREATE TABLE generation_task (job_id TEXT, state TEXT, payload TEXT)')
        db.execute('INSERT INTO generation_task VALUES (?, ?, ?)', ('wa_synthetic', state, json.dumps({'execution_unconfirmed': uncertain})))
    output = tmp_path/'release/refused.zip'
    monkeypatch.setattr('sys.argv', ['package_source.py', '--deploy', '--with-data', '--yes-i-understand', '--output', str(output)])
    with pytest.raises(RuntimeError, match='数据库制作任务'):
        package_source.main()
    assert not output.exists()
