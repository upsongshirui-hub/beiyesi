"""Package the current source tree without entering test/temp/runtime folders."""
from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import os
from pathlib import Path
import stat
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIRS = {".agents", ".github", "backend", "deploy", "docs", "student", "tests", "tools", "web", "xiaozhen"}
EXCLUDED_DIRS = {
    ".git", ".venv", ".tools", ".pytest_cache", ".npm-cache",
    ".npm-cache-probe", ".pnpm-store", "__pycache__", "node_modules",
    "artifacts", "release", "dist", "chanwu", ".dsh", ".bailian",
    "outputs", "verification-artifacts", ".tmp", ".test-tmp", ".acl-recovery",
}
SOURCE_ROOT_FILES = {".gitignore", ".dockerignore", ".npmrc", "Dockerfile", "LICENSE", "NOTICE", "COPYING"}
SOURCE_SUFFIXES = {".py", ".md", ".cmd", ".ps1", ".css", ".html", ".js",
                   ".mjs", ".json", ".toml", ".ini", ".yaml", ".yml", ".txt", ".sh", ".service", ".example"}
REGENERATED_FILES = {"源码包说明.txt", "部署包说明.txt", "业务数据说明.txt", "配置保留说明.txt",
                     "student/qianduan/.prebuilt-build.json"}


def excluded(relative: Path, runtime: bool = False) -> bool:
    parts = relative.parts
    for part in parts:
        name = part.lower()
        runtime_dir = runtime and (
            name == "dist" and parts[:2] == ("student", "qianduan"))
        if (name in EXCLUDED_DIRS and not runtime_dir) or name.endswith(".egg-info"):
            return True
        if name.startswith(("pytest-", "pip-", "openapi-dump-", ".startup-build-",
                            "node_modules.", "dist.pre-", "交付验收-")):
            return True
    if parts[:2] in {("backend", "data"), ("backend", "backend")}:
        return True
    if parts[:2] == ("xiaozhen", "data") and len(parts) > 2 and parts[2:] != ("npcs.json",):
        return True  # Keep fictional definitions, exclude town save files.
    if parts[:4] == ("xiaozhen", "frontend", "static", "assets") and len(parts) > 4 and parts[4] in {"ground", "sprites", "chars", "ui"}:
        return True  # The optional site art pack is not part of source/deploy exports.
    if parts[:2] == ("deploy", "config") or relative.as_posix() == "deploy/server.env":
        return True
    if not runtime and parts[:3] == ("web", "vendor", "pyodide"):
        return True
    name = relative.name.lower()
    if name.startswith(".env") and name != ".env.example":
        return True
    if name in {"credentials.json", "credentials.yaml", ".credentials.yaml",
                "test-identities.json", "yunxing_zhuangtai.json"}:
        return True
    return (name.endswith((".db", ".db-wal", ".db-shm", ".db-journal", ".sqlite", ".sqlite3",
                           ".log", ".pyc", ".pem", ".key", ".p12", ".pfx", ".jks", ".keystore"))
            or ".sqlite-" in name or ".sqlite3-" in name)


def source_files(root: Path, runtime: bool = False):
    def walk(folder: Path):
        with os.scandir(folder) as entries:
            children = sorted(entries, key=lambda entry: entry.name.casefold())
        for entry in children:
            path = Path(entry.path)
            relative = path.relative_to(root)
            if relative.as_posix() in REGENERATED_FILES:
                continue
            # Decide exclusions before inspecting/entering the protected directory.
            if excluded(relative, runtime):
                continue
            info = entry.stat(follow_symlinks=False)
            if entry.is_symlink() or getattr(info, "st_file_attributes", 0) & 0x400:
                continue  # Do not follow Windows junctions or other reparse points.
            if stat.S_ISDIR(info.st_mode):
                yield from walk(path)
            elif stat.S_ISREG(info.st_mode):
                yield path, relative

    with os.scandir(root) as entries:
        children = sorted(entries, key=lambda entry: entry.name.casefold())
    for entry in children:
        path = Path(entry.path)
        if entry.name in REGENERATED_FILES:
            continue
        if entry.name in SOURCE_DIRS:
            yield from walk(path)
        elif entry.name in SOURCE_ROOT_FILES or path.suffix.lower() in SOURCE_SUFFIXES:
            if not excluded(Path(entry.name)) and entry.is_file(follow_symlinks=False):
                yield path, Path(entry.name)


def preserved_configuration() -> dict[str, bytes]:
    """Explicit private handoff: preserve API keys while removing host-bound paths."""
    path = ROOT / "backend/.env"
    values = {}
    if path.is_file():
        for raw in path.read_text(encoding="utf-8-sig").splitlines():
            line = raw.strip()
            if line and not line.startswith("#") and "=" in line:
                key, _, value = line.partition("=")
                values[key.strip()] = value.strip()
    # Direct invocation must preserve this installation's configuration too;
    # it cannot assume a launcher populated the shell environment.
    def configured_path(*names, fallback):
        value = next((values[name].strip("\"'") for name in names if values.get(name)), None)
        value = value or next((os.environ[name] for name in names if os.getenv(name)), None) or fallback
        return (ROOT / Path(value)).resolve()
    dsh_home = configured_path("JINKE_DSH_CONFIG_HOME", "DSH_HOME", fallback=Path.home() / ".dsh")
    bl_home = configured_path("JINKE_BL_CONFIG_HOME", "BAILIAN_CONFIG_DIR", fallback=Path.home() / ".bailian")
    entries = {}
    for name in ("settings.yaml", ".credentials.yaml"):
        source = dsh_home / name
        if source.is_file():
            entries["deploy/config/dsh/" + name] = source.read_bytes()
    if (bl_home / "config.json").is_file():
        entries["deploy/config/bailian/config.json"] = (bl_home / "config.json").read_bytes()
    if "deploy/config/dsh/.credentials.yaml" not in entries and not (values.get("DEEPSEEK_API_KEY", "").strip("\"'") or os.getenv("DEEPSEEK_API_KEY")):
        raise RuntimeError("未找到可保留的 DSH 凭据，拒绝生成缺配置的迁移包。")
    if "deploy/config/bailian/config.json" not in entries:
        raise RuntimeError("未找到可保留的百炼 CLI 配置。")
    for name in ("DEEPSEEK_API_KEY", "DASHSCOPE_API_KEY", "OPENAI_API_KEY", "GPT_API_KEY"):
        if os.getenv(name) and not values.get(name, "").strip("\"'"):
            values[name] = os.environ[name]
    credential_path = values.get("CREDENTIALS_PATH", "").strip("\"'") or os.getenv("CREDENTIALS_PATH")
    if credential_path:
        source = ROOT / credential_path
        if source.is_file():
            entries["backend/credentials.json"] = source.read_bytes()
            values["CREDENTIALS_PATH"] = "./backend/credentials.json"
    for name in ("JINKE_DSH_BIN", "JINKE_BL_BIN", "JINKE_VIDEO_PYTHON", "PYTHONPATH"):
        values.pop(name, None)
    # 迁移包里不复用来源机的短信模式：development 会把验证码显示给回环访客，
    # 换机/换网络后可能变成"任何人可自助注册"。到目标机由运维显式改 provider。
    values.update({"SMS_MODE": "disabled",
                   "DATABASE_URL": "sqlite:///./backend/data/jinke.db",
                   "QMD_STORAGE_DIR": "./backend/data/materials", "MEDIA_STORAGE_DIR": "./backend/data/media",
                   "OCR_QUEUE_DIR": "./backend/data/ocr-queue",
                   "JINKE_MODEL_TRANSPORT": "dsh", "JINKE_TOOL_TRANSPORT": "dsh", "JINKE_MEDIA_TRANSPORT": "bl",
                   "JINKE_DSH_CONFIG_HOME": "./deploy/config/dsh", "DSH_HOME": "./deploy/config/dsh",
                   "JINKE_BL_CONFIG_HOME": "./deploy/config/bailian", "BAILIAN_CONFIG_DIR": "./deploy/config/bailian"})
    # Compose overrides only path-sensitive settings; its server.env can reuse the keys.
    encoded = ("# Private migration configuration: existing API credentials retained.\n" +
               "\n".join(key + "=" + value for key, value in values.items()) + "\n").encode("utf-8")
    entries["backend/.env"] = encoded
    entries["deploy/server.env"] = encoded
    return entries


def assert_data_quiescent(root: Path) -> None:
    """Reject known active/uncertain executions before creating a private ZIP.

    Operators must still stop web/worker services for a consistent file backup.
    """
    import json
    import sqlite3
    from contextlib import closing
    data = root/'backend/data'
    authoritative = set()
    for database in (data/'jinke.db', data/'zhixu.db'):
        if not database.is_file():
            continue
        with closing(sqlite3.connect(database.as_uri()+'?mode=ro', uri=True)) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='generation_task'").fetchone():
                continue
            for job_id, state, payload in db.execute('SELECT job_id, state, payload FROM generation_task'):
                authoritative.add(job_id)
                if state in {'prepared', 'queued', 'running'} or json.loads(payload).get('execution_unconfirmed'):
                    raise RuntimeError('仍有数据库制作任务进行中或执行状态未确认，请先停止服务、核对旧进程和任务，再打包业务数据。')
    for pattern in ('materials/job_*.json', 'materials/word-authoring/wa_*/job.json', 'video-jobs/*/job.json'):
        for path in data.glob(pattern):
            job = json.loads(path.read_text(encoding='utf-8'))
            if job.get('job_id') not in authoritative and job.get('status') in {'queued', 'running', 'retrying', 'finalizing'}:
                raise RuntimeError('仍有制作任务进行中，请完成或停止任务后再打包业务数据。')


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--deploy", "--runtime", dest="runtime", action="store_true", help="Portable deployment: prebuilt pages, browser Python, dependency locks and Windows/Linux/Docker entries")
    parser.add_argument("--with-data", action="store_true", help="Include a consistent SQLite snapshot and course/media data (contains student PII)")
    parser.add_argument("--with-config", action="store_true", help="Explicitly include existing server API and DSH/Bailian credentials for private migration (contains live secrets)")
    parser.add_argument("--yes-i-understand", action="store_true",
                        help="Required with --with-config or --with-data: confirms the archive will contain secrets and/or student PII")
    args = parser.parse_args()
    if args.with_data and not args.runtime:
        parser.error("--with-data requires --runtime")
    if args.with_config and not args.runtime:
        parser.error("--with-config requires --deploy")
    # 交付包安全闸门：这两个开关会把可用密钥或学生隐私写进 zip，必须显式确认。
    if (args.with_config or args.with_data) and not args.yes_i_understand:
        parser.error(
            "--with-config 会把可用的 API/CLI 明文凭据写进交付包，--with-data 会包含学生手机号等个人信息。\n"
            "确认收件人与传输渠道安全后，请追加 --yes-i-understand 再执行；日常交付请只使用 --deploy。")
    if args.with_config or args.with_data:
        print("[警告] 本次交付包将包含敏感内容："
              + ("API/CLI 凭据 " if args.with_config else "")
              + ("学生账号与业务数据 " if args.with_data else "")
              + "——请通过受控渠道交付，并在收件方完成轮换/清理。", flush=True)
    output = (args.output or ROOT / "release" /
              ("智能教学平台源码-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".zip")).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    stamp = None
    if args.runtime:
        import importlib.util
        spec = importlib.util.spec_from_file_location("platform_pack_launcher", ROOT / "tools/start_platform.py")
        launcher = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(launcher)
        launcher.validate_student_build(launcher.FRONTEND / "dist")
        sources, dependencies, _, needs_build = launcher.frontend_plan()
        if needs_build:
            raise RuntimeError("学生端成品与当前源码不一致，请先运行启动器 --prepare-only。")
        for required in (ROOT / "package.json", ROOT / "package-lock.json", ROOT / "Dockerfile",
                         ROOT / "compose.yaml", ROOT / "tools/serve_platform.py", ROOT / "start_server.sh",
                         ROOT / "web/vendor/pyodide/v0.27.7/full/pyodide.js",
                         ROOT / "web/vendor/pyodide/v0.27.7/full/python_stdlib.zip",
                         ROOT / "web/vendor/pyodide/v0.27.7/full/openblas-0.3.26.zip",
                         ROOT / "web/vendor/pyodide/v0.27.7/full/networkx-3.4.2-py3-none-any.whl",
                         ROOT / "web/vendor/pyodide/v0.27.7/full/decorator-5.1.1-py3-none-any.whl",
                         ROOT / "web/vendor/pyodide/v0.27.7/full/setuptools-69.5.1-py3-none-any.whl",
                         ROOT / "web/vendor/pyodide/v0.27.7/full/pyodide.asm.js",
                         ROOT / "web/vendor/pyodide/v0.27.7/full/pyodide-lock.json",
                         ROOT / "web/vendor/pyodide/v0.27.7/full/pyodide.asm.wasm"):
            if not required.is_file():
                raise RuntimeError("运行包缺少工具依赖：" + str(required.relative_to(ROOT)))
        stamp = {"sources": sources, "dependencies": dependencies,
                 "publication": launcher.PUBLICATION_VERSION,
                 "output": launcher.fingerprint(launcher.FRONTEND, [launcher.FRONTEND / "dist"])}
    count = 0
    if args.with_data:
        assert_data_quiescent(ROOT)
    configuration = preserved_configuration() if args.with_config else {}
    with ZipFile(output, "x", compression=ZIP_DEFLATED, compresslevel=6) as archive:
        for path, relative in source_files(ROOT, args.runtime):
            archive.write(path, str(Path("智能教学平台") / relative))
            count += 1
        if args.with_data:
            import sqlite3
            import json
            from contextlib import closing
            for folder in (ROOT / "backend/data/materials", ROOT / "backend/data/video-jobs"):
                jobs = folder.glob("job_*.json") if folder.name == "materials" else folder.glob("*/job.json")
                for job in jobs:
                    if json.loads(job.read_text(encoding="utf-8")).get("status") in {"queued", "running", "finalizing"}:
                        raise RuntimeError("仍有制作任务进行中，请完成后再打包业务数据。")
            # Keep the inactive legacy account database too; it is not disposable cache.
            for database in (ROOT / "backend/data/jinke.db", ROOT / "backend/data/zhixu.db"):
                if not database.exists() and database.name == "zhixu.db":
                    continue
                snapshot = output.with_name(output.name + "." + database.name + ".snapshot.db")
                if snapshot.exists():
                    raise RuntimeError("数据库快照已存在，未覆盖。")
                with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as source_db:
                    with closing(sqlite3.connect(snapshot)) as snapshot_db:
                        source_db.backup(snapshot_db)
                        if snapshot_db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                            raise RuntimeError("数据库快照完整性检查失败。")
                archive.write(snapshot, "智能教学平台/backend/data/" + database.name)
                snapshot.unlink()
                count += 1
            for directory in ("materials", "media", "narration", "ocr-queue", "video-jobs", "media-tasks"):
                for path in sorted((ROOT / "backend/data" / directory).rglob("*")):
                    if path.is_file() and not path.is_symlink():
                        archive.write(path, str(Path("智能教学平台") / path.relative_to(ROOT)))
                        count += 1
            archive.writestr("智能教学平台/业务数据说明.txt", "本包包含原平台账号数据库的 SQLite 一致性快照、课件、声音及视频数据。原目录保持不变。若存在历史 zhixu.db 也保留，其不替代当前使用的 jinke.db。\n")
        if args.runtime:
            import json
            archive.writestr("智能教学平台/student/qianduan/.prebuilt-build.json", json.dumps(stamp))
            if args.with_config:
                for name, contents in configuration.items():
                    archive.writestr("智能教学平台/" + name, contents)
                archive.writestr("智能教学平台/配置保留说明.txt", "已按用户要求保留原平台 API、DSH 凭据和百炼 CLI 配置，仅放在服务端配置目录。新服务器仍需设置 ALLOWED_ORIGINS 为实际访问地址。\n")
            archive.writestr("智能教学平台/部署包说明.txt", """这是优先用于 Windows 本地部署的可移植部署包。
包含教师端、已编译学生端、浏览器 Python 实验资源、后端源码、依赖锁文件及部署入口。
没有绑定本机 Python：后端及 DSH/百炼/视频工具在目标系统安装，不包含本机虚拟环境或 DLL。
公共默认包不包含业务数据、backend/.env、deploy/server.env 或模型登录态；先复制 backend/.env.example 为 backend/.env 并配置本机账号。
Windows：安装 Python 3.12、Node.js 24.12+，双击 start_platform.cmd，首次联网安装依赖。完整 Word 制作审核还需要 Microsoft Word COM、Edge 和 Python 全页渲染依赖。
Windows Server：配置 backend/.env 后运行 start_windows_server.cmd，客户端访问服务器IP:8000。
Linux 已接入 LibreOffice/Chromium 工具与构建资源；完整 Docker 镜像和真实供应商制作仍需目标环境验收，详见 docs/跨设备部署.md。
未修改源码时直接使用学生端成品；源码变化后重新构建并打包。
是否保留原 API 与 CLI 凭据见“配置保留说明.txt”；没有此文件时需在新设备配置模型账号。
业务数据是否包含见根目录“业务数据说明.txt”；没有此文件时需要另备份 backend/data。
详细步骤、模型配置和验收边界见 docs/跨设备部署.md。
""")
        else:
            archive.writestr("智能教学平台/源码包说明.txt", """这是当前项目的源码包。
解压后从 start_platform.cmd 启动；新电脑需安装 Python、Node，并准备依赖及 DSH/百炼配置。
包内保留 backend/.env.example，实际账号配置需在运行电脑上设置。
为避免测试目录权限错误，未包含 artifacts、临时目录、缓存、虚拟环境及 node_modules。
未包含实际账号数据库、课程/视频数据、本地密钥或 .env；此包不能代替课程数据备份。
""")
    with ZipFile(output) as archive:
        damaged = archive.testzip()
        if damaged:
            raise RuntimeError("压缩包校验失败：" + damaged)
        names = {name.removeprefix("智能教学平台/") for name in archive.namelist()}
        if len(archive.namelist()) != len(set(archive.namelist())):
            raise RuntimeError("压缩包存在重复文件条目，拒绝交付。")
        required = {"start_platform.cmd", "run_backend.ps1", "backend/app/main.py",
                    "web/course-flow.js", "tools/dsh/runtime.mjs",
                    "tools/mcp/ocr_server.mjs", "backend/.env.example"}
        if args.runtime:
            required.update({"Dockerfile", ".dockerignore", "compose.yaml", "start_server.sh",
                             "start_windows_server.cmd", "run_server.ps1", "tools/prepare_video_browser.py", "tools/prepare_backend.py",
                             "tools/serve_platform.py", "tools/provision_tools_runtime.py",
                             "package.json", "package-lock.json", ".npmrc", "deploy/server.env.example",
                             "student/qianduan/dist/rukou.html", "student/qianduan/dist/.vite/manifest.json",
                             "web/teacher.html", "web/vendor/pyodide/v0.27.7/full/pyodide.asm.wasm"})
        if not required <= names:
            raise RuntimeError("源码包缺少必要文件：" + ", ".join(sorted(required - names)))
        allowed_generated = set(configuration)
        if args.with_data:
            allowed_generated.update(name for name in names if name.startswith("backend/data/"))
        if any(excluded(Path(name), args.runtime) for name in names - allowed_generated):
            raise RuntimeError("源码包包含应排除的本地文件")
    with output.open("rb") as contents:
        digest = hashlib.file_digest(contents, "sha256").hexdigest()
    output.with_suffix(".sha256").write_text(digest + "  " + output.name + "\n", encoding="utf-8")
    print(f"完整性检查通过：{count} 个源码文件，{output.stat().st_size / 1024 / 1024:.1f} MB")
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
