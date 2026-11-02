"""Local Windows launcher. Runtime records never authorize stopping an unknown process."""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
from contextlib import contextmanager
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import sysconfig
import tempfile
import threading
import time
import urllib.request
import uuid
import webbrowser
from html.parser import HTMLParser

# 兼容旧品牌环境变量：JINKE_* 优先，旧 JINKE_* 自动镜像
import os as _os
for _key in list(_os.environ):
    if _key.startswith('ZHI' + 'XU_'):
        _os.environ.setdefault('JINKE_' + _key[6:], _os.environ[_key])


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "student" / "qianduan"
STATE = BACKEND / "data" / "launcher"
EXCLUDED = {"node_modules", "chanwu", "__pycache__", ".git"}


def load_env_file(path: Path) -> int:
    """把 backend/.env 读进环境（`start_platform.cmd` 走 .ps1 时会做，直接跑本脚本时也要做）。

    为什么必须在这里做：本脚本是文档里写着的启动方式之一，但它原先**只转发进程已有的环境变量**。
    于是"直接 python tools/start_platform.py"起的平台既没有密钥也没有模型名，
    界面会如实显示"模型服务待配置"，教师看到的是**什么都生成不了** ——
    而真正的原因只是**启动方式**不同。这里补上，两条启动路径行为一致。
    已存在的环境变量优先（命令行显式传入 > .env）。
    """
    if not path.is_file():
        return 0
    loaded = 0
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if not key or key in os.environ:
            continue
        os.environ[key] = value
        loaded += 1
    return loaded


ENV_LOADED = load_env_file(BACKEND / ".env")


def configure_runtime_defaults(port: int) -> None:
    """Match the double-click entry, including its database and login defaults."""
    defaults = {
        "DATABASE_URL": "sqlite:///./backend/data/jinke.db",
        "ALLOWED_ORIGINS": f"http://127.0.0.1:{port},http://localhost:{port}",
        "SMS_MODE": "development",
    }
    for key, value in defaults.items():
        if not os.environ.get(key):
            os.environ[key] = value


RUNTIME_ENV_KEYS = {
    "DATABASE_URL", "TENANT_ID", "TENANT_NAME", "ALLOWED_ORIGINS", "COOKIE_SECURE", "SESSION_COOKIE",
    "PORTAL_ENVIRONMENT_LABEL", "PRIMARY_PORTAL_URL", "LOGIN_IP_LIMIT", "SMS_MODE", "REGISTRATION_MODE", "MATERIAL_UPLOAD_BYTES",
    "QMD_STORAGE_DIR", "OMML2MML_XSL", "MEDIA_STORAGE_DIR", "CONTENT_REVIEW_RULES_PATH",
    "CREDENTIALS_PATH", "USAGE_DAILY_TOKEN_WARNING",
    "PLAYWRIGHT_BROWSERS_PATH", "XDG_CACHE_HOME",
}
RUNTIME_ENV_PREFIXES = ("OPENAI_", "GPT_", "DEEPSEEK_", "TTS_", "NARRATION_", "TUTOR_", "AI_ZHUJIAO_",
                        "DASHSCOPE_", "XFYUN_", "TENCENTCLOUD_", "ZHIPU_", "MOONSHOT_", "ARK_", "MODEL_",
                        "JINKE_", "DSH_", "BAILIAN_", "BL_", "VIDEO_", "OCR_")
PUBLICATION_VERSION = "retained-assets-v3-prebuilt"
PREBUILT_STAMP = ".prebuilt-build.json"


def quick_fingerprint(base: Path, paths: list[Path]) -> str:
    digest = hashlib.sha256()
    files = set()
    for path in paths:
        if path.is_file():
            files.add(path)
        elif path.is_dir():
            files.update(p for p in path.rglob("*") if p.is_file() and not EXCLUDED.intersection(p.relative_to(base).parts))
    for path in sorted(files, key=lambda item: item.relative_to(base).as_posix()):
        stat = path.stat()
        digest.update(path.relative_to(base).as_posix().encode("utf-8") + b"\0")
        digest.update(str(stat.st_size).encode())
        digest.update(str(stat.st_mtime_ns).encode())
    return digest.hexdigest()


def cached_fingerprint(key: str, base: Path, paths: list[Path], extra: str = "") -> str:
    """缓存内容指纹：先比 mtime/大小，命中就直接返回，避免每次启动读取全部文件。"""
    cache_path = STATE / "fingerprints.json"
    cache = read_json(cache_path)
    quick = quick_fingerprint(base, paths)
    entry = cache.get(key)
    if isinstance(entry, dict) and entry.get("quick") == quick and entry.get("extra") == extra:
        return entry.get("digest", "")
    value = fingerprint(base, paths, extra)
    cache[key] = {"quick": quick, "extra": extra, "digest": value}
    save_json(cache_path, cache)
    return value


def fingerprint(base: Path, paths: list[Path], extra: str = "") -> str:
    """Include names and bytes, so deletions and restored timestamps also invalidate builds."""
    digest = hashlib.sha256(extra.encode("utf-8"))
    files = set()
    for path in paths:
        if path.is_file():
            files.add(path)
        elif path.is_dir():
            files.update(p for p in path.rglob("*") if p.is_file()
                         and not EXCLUDED.intersection(p.relative_to(base).parts))
    for path in sorted(files, key=lambda item: item.relative_to(base).as_posix()):
        digest.update(path.relative_to(base).as_posix().encode("utf-8") + b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def save_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)


@contextmanager
def startup_lock():
    """Serialize builds and startup across double clicks; release once the server is ready."""
    import msvcrt
    STATE.mkdir(parents=True, exist_ok=True)
    with (STATE / "startup.lock").open("a+b") as handle:
        if handle.tell() == 0:
            handle.write(b"0")
            handle.flush()
        deadline = time.monotonic() + 180
        while True:
            handle.seek(0)
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise RuntimeError("另一个启动窗口仍在准备项目，请等待其完成后再试。")
                time.sleep(.2)
        locked = True

        def release():
            nonlocal locked
            if locked:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                locked = False
        try:
            yield release
        finally:
            release()


def run(arguments: list[str], cwd: Path = ROOT) -> None:
    env = dict(os.environ)
    if arguments[1:3] == ["-m", "pip"]:
        # Also reaches pip's isolated-build child, which otherwise re-enables
        # the user's cache even when the parent receives --no-cache-dir.
        env["PIP_NO_CACHE_DIR"] = "1"
    subprocess.run(arguments, cwd=cwd, env=env, check=True)


def dependency_plan() -> tuple[str, bool, bool]:
    locked = BACKEND / "requirements-lock.txt"
    stamp = fingerprint(ROOT, [locked, BACKEND / "pyproject.toml"], str(Path(sys.executable).resolve()))
    missing = False
    for line in locked.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = re.fullmatch(r"([\w.-]+)==([^\s;]+)", line)
        if not match:
            missing = True
            break
        try:
            if importlib.metadata.version(match[1]) != match[2]:
                missing = True
        except importlib.metadata.PackageNotFoundError:
            missing = True
    saved = read_json(STATE / "dependencies.json")
    import tomllib
    project_name = tomllib.loads((BACKEND / "pyproject.toml").read_text(encoding="utf-8"))["project"]["name"]
    canonical_name = lambda value: re.sub(r"[-_.]+", "-", value).lower()
    try:
        installed = next(item for item in importlib.metadata.distributions(path=[sysconfig.get_path("purelib")])
                         if canonical_name(item.metadata["Name"]) == canonical_name(project_name))
        source = json.loads(installed.read_text("direct_url.json") or "{}")
        editable_here = source.get("dir_info", {}).get("editable") and source.get("url") == BACKEND.as_uri()
    except (importlib.metadata.PackageNotFoundError, ValueError, StopIteration):
        editable_here = False
    return stamp, missing, not editable_here or bool(saved and saved.get("digest") != stamp)


def editable_build_flags() -> list[str]:
    # A fresh Python 3.12+ venv has pip but no setuptools. Let pip provision an
    # isolated build environment unless all local build requirements are ready.
    import tomllib
    from packaging.requirements import Requirement
    requirements = tomllib.loads((BACKEND / "pyproject.toml").read_text(encoding="utf-8"))["build-system"]["requires"]
    try:
        for requirement_text in [*requirements, "wheel"]:
            requirement = Requirement(requirement_text)
            if importlib.metadata.version(requirement.name) not in requirement.specifier:
                return []
    except importlib.metadata.PackageNotFoundError:
        return []
    return ["--no-build-isolation"]


def prepare_dependencies() -> None:
    stamp, install_locked, install_project = dependency_plan()
    if install_locked:
        print("正在准备后端依赖（首次运行或依赖已变更）…", flush=True)
        run([sys.executable, "-m", "pip", "install", "--no-cache-dir", "-r", str(BACKEND / "requirements-lock.txt")])
    if install_project:
        print("正在注册当前项目后端…", flush=True)
        run([sys.executable, "-m", "pip", "install", "--no-cache-dir", "--no-deps", *editable_build_flags(), "-e", str(BACKEND)])
    save_json(STATE / "dependencies.json", {"digest": stamp})


def frontend_plan() -> tuple[str, str, bool, bool]:
    inputs = [FRONTEND / "yuanma"] + [p for p in FRONTEND.iterdir() if p.is_file() and p.name != PREBUILT_STAMP]
    sources = cached_fingerprint("fe-sources", FRONTEND, inputs)
    dependency_files = [FRONTEND / name for name in ("package.json", "pnpm-lock.yaml", "pnpm-workspace.yaml")]
    dependencies = cached_fingerprint("fe-deps", FRONTEND, dependency_files)
    previous = read_json(STATE / "student-build.json")
    build_digest = cached_fingerprint("fe-output", FRONTEND, [FRONTEND / "dist"])
    bundled = read_json(FRONTEND / PREBUILT_STAMP)
    if (not previous and bundled.get("sources") == sources
            and bundled.get("dependencies") == dependencies
            and bundled.get("output") == build_digest
            and bundled.get("publication") == PUBLICATION_VERSION):
        try:
            validate_student_build(FRONTEND / "dist")
        except (OSError, RuntimeError):
            pass
        else:
            return sources, dependencies, False, False
    local_tools = all((FRONTEND / "node_modules" / name).is_file()
                      for name in ("typescript/bin/tsc", "vite/bin/vite.js"))
    need_install = not local_tools or bool(previous and previous.get("dependencies") != dependencies)
    if not previous and local_tools:
        installed_lock = FRONTEND / "node_modules" / ".pnpm" / "lock.yaml"
        need_install = not installed_lock.is_file() or installed_lock.read_bytes() != (FRONTEND / "pnpm-lock.yaml").read_bytes()
    need_build = (not (FRONTEND / "dist" / "rukou.html").is_file()
                  or previous.get("sources") != sources or previous.get("output") != build_digest or need_install
                  or previous.get("publication") != PUBLICATION_VERSION)
    return sources, dependencies, need_install, need_build


def validate_student_build(staging: Path) -> None:
    """Validate Vite's complete static/dynamic dependency graph before publishing."""
    def require_file(relative: str) -> None:
        target = (staging / relative).resolve()
        if not target.is_relative_to(staging.resolve()) or not target.is_file() or not target.stat().st_size:
            raise RuntimeError(f"学生端构建不完整，缺少资源：{relative}")

    require_file("rukou.html")
    manifest = read_json(staging / ".vite" / "manifest.json")
    if not manifest or not any(isinstance(item, dict) and item.get("isEntry") for item in manifest.values()):
        raise RuntimeError("学生端构建缺少有效入口清单，现有页面保持可用。")
    for item in manifest.values():
        if not isinstance(item, dict) or not isinstance(item.get("file"), str):
            raise RuntimeError("学生端构建清单格式异常。")
        for relative in [item["file"], *item.get("css", []), *item.get("assets", [])]:
            require_file(relative)
        for dependency in [*item.get("imports", []), *item.get("dynamicImports", [])]:
            if dependency not in manifest:
                raise RuntimeError(f"学生端构建缺少懒加载模块：{dependency}")

    class EntryResources(HTMLParser):
        scripts = 0

        def handle_starttag(self, tag, attrs):
            attributes = dict(attrs)
            address = attributes.get("src") if tag == "script" else attributes.get("href") if tag == "link" else None
            if address and address.startswith("/student/assets/"):
                require_file(address.removeprefix("/student/"))
                if tag == "script":
                    self.scripts += 1
    entry = EntryResources()
    entry.feed((staging / "rukou.html").read_text(encoding="utf-8"))
    if not entry.scripts:
        raise RuntimeError("学生端入口没有可加载的应用脚本。")


def publish_student_build(staging: Path, destination: Path) -> None:
    validate_student_build(staging)

    def publish_file(source: Path, target: Path) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.is_file() and source.read_bytes() == target.read_bytes():
            return
        temporary = target.with_name(target.name + "." + uuid.uuid4().hex + ".tmp")
        try:
            shutil.copyfile(source, temporary)
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)

    # Keep every older hashed asset: an already-open page can lazy-load it later.
    # A failed copy leaves the previous entry HTML intact. Publish the entry last.
    for source in sorted((staging / "assets").rglob("*")):
        if source.is_file():
            publish_file(source, destination / source.relative_to(staging))
    publish_file(staging / ".vite/manifest.json", destination / ".vite/manifest.json")
    publish_file(staging / "rukou.html", destination / "rukou.html")


def student_build_temp_root() -> Path:
    """Use known writable project state, avoiding packaged-app LOCALAPPDATA redirection."""
    root = STATE / "build-cache"
    root.mkdir(parents=True, exist_ok=True)
    return root.resolve()


@contextmanager
def build_workspace(parent: Path, prefix: str):
    parent = parent.resolve()
    # Python's Windows mkdir(0o700), used by mkdtemp, can be denied in managed
    # directories and retry thousands of times. Inherit the user's existing ACL.
    workspace = (parent / (prefix + uuid.uuid4().hex)).resolve()
    if not workspace.is_relative_to(parent):
        raise RuntimeError("临时构建目录超出指定范围。")
    workspace.mkdir()
    try:
        yield workspace
    finally:
        # Do not let Python's permission-reset cleanup loop mask a build error.
        # Protected leftovers are excluded from packaging and never reused.
        shutil.rmtree(workspace, ignore_errors=True)


def run_student_build(node: str, staging: Path) -> None:
    cache = student_build_temp_root()
    # Fresh scratch storage for each attempt; pipe transport avoids native delete.
    for attempt in range(2):
        with build_workspace(cache, "esbuild-") as build_temp:
            if not build_temp.is_relative_to(cache):
                raise RuntimeError("学生端构建缓存目录超出用户缓存范围。")
            build_env = os.environ.copy()
            build_env.update(JINKE_BUILD_DIR=str(staging), TEMP=str(build_temp), TMP=str(build_temp))
            # Fail early with a useful reason if current-user scratch is protected.
            probe = build_temp / "write-delete-check.tmp"
            try:
                probe.write_bytes(b"build check")
                probe.unlink()
            except OSError as error:
                raise RuntimeError(f"学生端构建缓存不可写或不可删除：{build_temp}。{error}") from error
            try:
                completed = subprocess.run(
                    [node, "--require", str(ROOT / "tools/esbuild_pipe.cjs"),
                     str(FRONTEND / "node_modules/vite/bin/vite.js"), "build", "--config",
                     "goujian_peizhi.ts", "--configLoader", "native", "--manifest"],
                    cwd=FRONTEND, env=build_env, check=True, capture_output=True,
                    text=True, encoding="utf-8", errors="replace")
                print(completed.stdout or "", end="", flush=True)
                print(completed.stderr or "", end="", file=sys.stderr, flush=True)
                return
            except subprocess.CalledProcessError as error:
                print(error.stdout or "", end="", flush=True)
                print(error.stderr or "", end="", file=sys.stderr, flush=True)
                message = (error.stderr or "").lower()
                temp_denied = "esbuild" in message and "remove " in message and any(
                    reason in message for reason in ("access is denied", "eacces", "eperm", "拒绝访问"))
                if not temp_denied:
                    raise
                if attempt:
                    raise RuntimeError("学生端构建临时文件仍无法删除；已换用独立构建缓存并重试一次。"
                                       f"请检查 Windows 对此目录的删除权限或文件占用：{cache}。"
                                       "原学生页面未替换。") from error
                print("构建临时文件被占用，正在换用新的构建缓存重试一次…", flush=True)
                time.sleep(.5)


def prepare_frontend(skip: bool) -> None:
    sources, dependencies, need_install, need_build = frontend_plan()
    if not need_build:
        print("学生端与 AI 助教已是最新构建；教师端由同一主服务提供。", flush=True)
        return
    if skip:
        raise RuntimeError("学生端构建缺失或源码/资源已变化，不能跳过构建。请移除 -SkipStudentBuild 后重试。")
    node = shutil.which("node")
    if not node:
        raise RuntimeError("需要 Node.js 24.12 或更新版本来构建学生端。")
    if need_install:
        pnpm = shutil.which("pnpm.cmd") or shutil.which("pnpm")
        if not pnpm:
            raise RuntimeError("学生端依赖需更新，请安装 pnpm 11 后重试。")
        print("正在准备学生端依赖…", flush=True)
        try:
            run([pnpm, "install", "--frozen-lockfile", "--ignore-scripts"], FRONTEND)
        except Exception:
            local = all((FRONTEND / "node_modules" / name).is_file() for name in ("typescript/bin/tsc", "vite/bin/vite.js"))
            if not local:
                raise
            print("包管理器依赖同步失败（存储锁不可用），已检测到本地依赖，沿用现有依赖继续构建。", flush=True)
    print("正在构建学生端与最新 AI 助教；教师端将由同一主服务提供…", flush=True)
    print("正在检查学生端类型…", flush=True)
    run([node, str(FRONTEND / "node_modules/typescript/bin/tsc"), "--project", "leixing_peizhi.json"], FRONTEND)
    print("类型检查通过，正在生成学生页面…", flush=True)
    # Vite clears outDir before building. Never point it at the live dist folder.
    with build_workspace(FRONTEND, ".startup-build-") as staging:
        if not staging.is_relative_to(FRONTEND.resolve()):
            raise RuntimeError("学生端临时构建目录超出当前项目。")
        run_student_build(node, staging)
        publish_student_build(staging, FRONTEND / "dist")
    save_json(STATE / "student-build.json", {"sources": sources, "dependencies": dependencies,
                                           "publication": PUBLICATION_VERSION,
                                           "output": fingerprint(FRONTEND, [FRONTEND / "dist"])})


def prepare_database() -> None:
    from alembic.config import Config
    from alembic.migration import MigrationContext
    from alembic.script import ScriptDirectory
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from app.config import Settings
    from app.models import Tenant

    from app.env_compat import migrate_legacy_database

    settings = Settings()
    resolved = migrate_legacy_database(settings.database_url)
    if resolved != settings.database_url:
        # 迁移子进程与后续启动都使用同一个（旧数据）文件，避免先建出空的新库。
        settings.database_url = resolved
        os.environ["DATABASE_URL"] = resolved
    engine = create_engine(settings.database_url)
    try:
        with engine.connect() as connection:
            current = set(MigrationContext.configure(connection).get_current_heads())
        expected = set(ScriptDirectory.from_config(Config(str(BACKEND / "alembic.ini"))).get_heads())
        if current != expected:
            print("正在准备数据库结构…", flush=True)
            run([sys.executable, "-m", "alembic", "-c", str(BACKEND / "alembic.ini"), "upgrade", "head"])
        with Session(engine) as session:
            tenant_exists = session.get(Tenant, settings.tenant_id) is not None
        if not tenant_exists:
            run([sys.executable, "-m", "app.cli", "init-tenant"])
    finally:
        engine.dispose()


def process_identity(pid: int) -> dict:
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        return {}
    try:
        created, exited, system, user = (wintypes.FILETIME() for _ in range(4))
        size = wintypes.DWORD(32768)
        executable = ctypes.create_unicode_buffer(size.value)
        if not kernel.GetProcessTimes(handle, *[ctypes.byref(v) for v in (created, exited, system, user)]):
            return {}
        if not kernel.QueryFullProcessImageNameW(handle, 0, executable, ctypes.byref(size)):
            return {}
        return {"pid": pid, "created": (created.dwHighDateTime << 32) | created.dwLowDateTime,
                "executable": os.path.normcase(executable.value)}
    finally:
        kernel.CloseHandle(handle)


def listening_pids(port: int) -> set[int]:
    # IPv4 table: the application intentionally binds only 127.0.0.1.
    class Row(ctypes.Structure):
        _fields_ = [(name, wintypes.DWORD) for name in ("state", "address", "port", "remote", "remote_port", "pid")]
    api = ctypes.WinDLL("iphlpapi").GetExtendedTcpTable
    size = wintypes.ULONG(0)
    api(None, ctypes.byref(size), False, socket.AF_INET, 5, 0)
    buffer = ctypes.create_string_buffer(size.value)
    status = api(buffer, ctypes.byref(size), False, socket.AF_INET, 5, 0)
    if status:
        raise RuntimeError("无法确认端口归属，请稍后重新运行启动器。")
    count = wintypes.DWORD.from_buffer(buffer).value
    rows = (Row * count).from_buffer(buffer, ctypes.sizeof(wintypes.DWORD))
    return {row.pid for row in rows if row.state == 2 and socket.ntohs(row.port & 0xFFFF) == port
            and row.address in (0, int.from_bytes(socket.inet_aton("127.0.0.1"), "little"))}


def runtime_digest() -> str:
    config = {key: value for key, value in os.environ.items()
              if key in RUNTIME_ENV_KEYS or key.startswith(RUNTIME_ENV_PREFIXES)}
    return cached_fingerprint("runtime", ROOT, [BACKEND / "app", BACKEND / "ai_zhujiao", BACKEND / "alembic", BACKEND / ".env",
                              BACKEND / "pyproject.toml", BACKEND / "requirements-lock.txt", Path(__file__)],
                       json.dumps(config, sort_keys=True))


def verified_runtime(record: dict, pids: set[int]) -> bool:
    identity = record.get("identity", {})
    return (record.get("root") == str(ROOT) and isinstance(identity.get("pid"), int)
            and pids == {identity["pid"]} and bool(record.get("token"))
            and identity == process_identity(identity["pid"]))


def wait_ready(port: int, timeout: float = 30) -> bool:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with opener.open(f"http://127.0.0.1:{port}/login", timeout=1) as response:
                if response.status == 200:
                    return True
        except (OSError, ValueError):
            pass
        time.sleep(.2)
    return False


def open_platform_browser(url: str) -> bool:
    # Shell URL associations can report success without showing a window.
    # Use an installed Windows browser directly for the desktop entry.
    if os.name == "nt":
        for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"),
                     os.environ.get("LOCALAPPDATA")):
            if not base:
                continue
            browser = Path(base) / "Microsoft/Edge/Application/msedge.exe"
            if not browser.is_file():
                continue
            try:
                subprocess.Popen([str(browser), "--new-window", url], close_fds=True)
                print("已请求浏览器打开登录页。", flush=True)
                return True
            except OSError:
                continue
    try:
        return bool(webbrowser.open(url))
    except (OSError, webbrowser.Error):
        return False


def show_url(port: int, no_browser: bool) -> None:
    base_url = f"http://127.0.0.1:{port}/login"
    print(f"访问地址：http://127.0.0.1:{port}/（会自动进入登录页）\n教师端：登录后进入教学工作台\n学生端：登录后进入课程课堂，可使用 AI 助教\n管理端：http://127.0.0.1:{port}/admin/login", flush=True)
    if not no_browser:
        # 打开根地址：服务端会清理旧缓存并跳到最新登录页，避免浏览器缓存旧页面。
        if not open_platform_browser(f"http://127.0.0.1:{port}/"):
            print(f"平台服务已运行，但浏览器未能自动打开。请手动访问：{base_url}", flush=True)


def shutdown_server(server, worker, record_path: Path, stop_path: Path, token: str) -> None:
    server.should_exit = True
    worker.join(timeout=25)
    if worker.is_alive():
        server.force_exit = True
        worker.join(timeout=5)
    if worker.is_alive():
        print("服务仍在完成清理，请保留此窗口；新入口会等待旧服务退出。", flush=True)
        # Preserve the runtime identity until shutdown actually completes.
        # This non-daemon thread must not be discarded with active DB work.
        worker.join()
    if not worker.is_alive():
        if read_json(record_path).get("token") == token:
            record_path.unlink(missing_ok=True)
        if read_json(stop_path).get("token") == token:
            stop_path.unlink(missing_ok=True)


def serve(port: int, no_browser: bool, release_startup=lambda: None, restart: bool = False) -> None:
    import uvicorn
    record_path = STATE / f"runtime-{port}.json"
    stop_path = STATE / f"restart-{port}.json"
    digest = runtime_digest()
    pids = listening_pids(port)
    if pids:
        record = read_json(record_path)
        if not verified_runtime(record, pids):
            raise RuntimeError(f"端口 {port} 已被其他或旧启动方式的进程占用（PID: {', '.join(map(str, sorted(pids)))}）。"
                               "本入口不会连接或关闭身份不明的服务。请关闭旧平台启动窗口后再双击本项目的 start_platform.cmd。")
        # 显式 -Restart 时即使代码相同也重启，给"窗口关了但进程还在"一个恢复入口。
        if record.get("digest") == digest and not restart:
            if not wait_ready(port):
                raise RuntimeError("本项目服务仍在运行，但登录页未就绪。请检查原启动窗口。")
            print("检测到本项目已运行，使用同一服务。", flush=True)
            release_startup()
            show_url(port, no_browser)
            return
        if not restart:
            # 正在有人用平台时，第二个启动窗口不能悄悄把服务顶掉（会表现为"生成报错"）。
            # 只有显式 --restart 才替换；否则复用当前实例并提示如何更新。
            if not wait_ready(port):
                raise RuntimeError("本项目服务仍在运行，但登录页未就绪。请检查原启动窗口。")
            print("检测到本项目已在运行，且代码有更新。为避免打断正在进行的生成，本次不自动重启。", flush=True)
            print("如需加载新代码：关闭原启动窗口后重新启动，或运行 start_platform.cmd -Restart。", flush=True)
            release_startup()
            show_url(port, no_browser)
            return
        print("后端源码或配置已更新，正在重启本启动器管理的主项目…", flush=True)
        save_json(stop_path, {"token": record["token"]})
        deadline = time.monotonic() + 30
        while process_identity(record["identity"]["pid"]) == record["identity"] and time.monotonic() < deadline:
            time.sleep(.2)
        if process_identity(record["identity"]["pid"]) == record["identity"] or listening_pids(port):
            raise RuntimeError("本项目旧服务尚未完成退出，请检查原启动窗口后重试；没有终止任何其他进程。")
    token = uuid.uuid4().hex
    identity = process_identity(os.getpid())
    if not identity:
        raise RuntimeError("无法验证当前启动进程身份，已停止启动。")
    server = uvicorn.Server(uvicorn.Config("app.main:app", host="127.0.0.1", port=port, proxy_headers=False,
                                         timeout_graceful_shutdown=20))
    worker = threading.Thread(target=server.run, name="platform-server", daemon=False)
    worker.start()
    try:
        deadline = time.monotonic() + 60
        while not server.started and worker.is_alive() and time.monotonic() < deadline:
            time.sleep(.1)
        if not server.started or listening_pids(port) != {os.getpid()} or not wait_ready(port):
            raise RuntimeError("服务未能就绪，请查看上面的启动错误。浏览器没有打开旧服务。")
        save_json(record_path, {"root": str(ROOT), "identity": identity, "digest": digest, "token": token})
        release_startup()
        show_url(port, no_browser)
        print("请保留此窗口；按 Ctrl+C 可停止本项目。", flush=True)
        while worker.is_alive():
            if read_json(stop_path).get("token") == token:
                print("新启动入口请求更新，本项目正在退出…", flush=True)
                break
            time.sleep(.5)
    except KeyboardInterrupt:
        print("\n正在停止本项目…", flush=True)
    finally:
        shutdown_server(server, worker, record_path, stop_path, token)


def prepare_auxiliary() -> None:
    """工具运行时与视频渲染浏览器的准备：已就绪且配置未变时跳过，避免每次启动多等几秒。"""
    marker = STATE / "aux-prepare.json"
    marker_data = read_json(marker)
    sentinel = ROOT / "node_modules/@deepseek-ai/dsh/lib/bin.js"
    digest = cached_fingerprint("aux-prepare", ROOT, [ROOT / "package.json",
                                                      ROOT / "tools/provision_tools_runtime.py",
                                                      ROOT / "tools/prepare_video_browser.py"])
    if sentinel.is_file() and marker_data.get("digest") == digest:
        return
    run([sys.executable, "-B", str(ROOT / "tools/provision_tools_runtime.py")])
    run([sys.executable, "-B", str(ROOT / "tools/prepare_video_browser.py")])
    save_json(marker, {"digest": digest})


def acquire_single_instance():
    """防止多个启动窗口同时运行（UI-19）：后启动的直接复用已运行服务或提示退出。"""
    if os.name != "nt":
        return None
    import ctypes
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.CreateMutexW(None, False, "Local\\JinkePlatformLauncher")
    if not handle:
        return None
    if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        kernel32.CloseHandle(handle)
        return False
    return handle


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--skip-student-build", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--restart", action="store_true", help="代码更新时强制替换正在运行的实例")
    args = parser.parse_args()
    instance = acquire_single_instance()
    if instance is False and args.restart:
        # 显式 -Restart：通知已在运行的实例退出，等它让出单实例锁后再由本进程启动。
        record = read_json(STATE / f"runtime-{args.port}.json")
        if record.get("root") == str(ROOT) and record.get("token"):
            print("正在重启「贝叶斯 · 智能教学平台」…（等待旧实例退出）", flush=True)
            save_json(STATE / f"restart-{args.port}.json", {"token": record["token"]})
            deadline = time.monotonic() + 40
            while time.monotonic() < deadline and listening_pids(args.port):
                time.sleep(.3)
            for _ in range(100):
                instance = acquire_single_instance()
                if instance is not False:
                    break
                time.sleep(.2)
    if instance is False:
        print("贝叶斯 · 智能教学平台已在运行（或正在启动）。")
        record = read_json(STATE / f"runtime-{args.port}.json")
        if record.get("root") == str(ROOT):
            print(f"请使用已打开的窗口；访问地址：http://127.0.0.1:{args.port}/")
            print("如需强制重启（例如窗口已关闭但进程仍在），运行：start_platform.cmd -Restart", flush=True)
            show_url(args.port, args.no_browser)
        else:
            print(f"端口 {args.port} 上的服务不是由本目录启动；请先关闭旧窗口。")
        return
    configure_runtime_defaults(args.port)
    if os.name != "nt":
        raise RuntimeError("此双击启动入口用于 Windows。")
    if not 1 <= args.port <= 65535:
        raise RuntimeError("端口必须介于 1 和 65535。")
    os.chdir(ROOT)
    started_at = time.monotonic()
    sys.path.insert(0, str(BACKEND))
    os.environ["PYTHONPATH"] = str(BACKEND)
    print("正在启动「贝叶斯 · 智能教学平台」…（首次启动稍慢，之后会快很多）", flush=True)
    if args.check:
        _, pip, editable = dependency_plan()
        _, _, install, build = frontend_plan()
        print(json.dumps({"backend_install_needed": pip or editable, "student_install_needed": install,
                          "student_build_needed": build, "port_owners": sorted(listening_pids(args.port))}, ensure_ascii=False))
        return
    with startup_lock() as release_startup:
        # Refuse unknown listeners before installing, building, or changing a database.
        pids = listening_pids(args.port)
        if pids and not verified_runtime(read_json(STATE / f"runtime-{args.port}.json"), pids):
            raise RuntimeError(f"端口 {args.port} 已被身份未确认的服务占用（PID: {', '.join(map(str, sorted(pids)))}）。"
                               "请关闭旧平台启动窗口再重试。本入口不会打开其他项目或停止无关进程。")
        print("· 检查后端依赖…", flush=True)
        prepare_dependencies()
        prepare_auxiliary()
        print("· 检查学生端构建…", flush=True)
        prepare_frontend(args.skip_student_build)
        print("· 检查数据库结构…", flush=True)
        prepare_database()
        if not args.prepare_only:
            print("· 启动服务…", flush=True)
            serve(args.port, args.no_browser, release_startup, restart=args.restart)
            print(f"本次启动用时约 {time.monotonic() - started_at:.1f} 秒。", flush=True)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n已取消启动。", flush=True)
        raise SystemExit(130)
    except Exception as error:
        print(f"启动失败：{error}", file=sys.stderr, flush=True)
        raise SystemExit(1)
