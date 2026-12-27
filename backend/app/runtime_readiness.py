"""Read-only local prerequisites, never a provider connection or generation test.

Only Python metadata and ``node --version`` are executed. No credential file is
opened, no package is installed, and no browser, Word, DSH or media job is started.
The authenticated API can supply the existing DSH inspector's boolean metadata.
"""
from __future__ import annotations

import json
import importlib.util
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
_options_spec = importlib.util.spec_from_file_location('word_runtime_options', ROOT/'tools/dsh/word_authoring/runtime_options.py')
_options = importlib.util.module_from_spec(_options_spec)
_options_spec.loader.exec_module(_options)
_PYTHON_METADATA = r'''
import importlib.util,json,sys
names=['docx','lxml','playwright','fitz','pypdfium2','PIL','dashscope']
packages={}
for name in names:
    try: packages[name]=bool(importlib.util.find_spec(name))
    except (ImportError,ValueError): packages[name]=False
spec=importlib.util.find_spec('playwright') if packages['playwright'] else None
print(json.dumps({'executable':sys.executable,'version':list(sys.version_info[:3]),
 'packages':packages,'playwright_home':str(next(iter(spec.submodule_search_locations))) if spec else None}))
'''


def _path(root: Path, value: str | Path) -> Path:
    path = Path(value).expanduser()
    return path if path.is_absolute() else root / path


def _file(path: Path) -> bool:
    return path.is_file() and (os.name == "nt" or os.access(path, os.X_OK))


def _python_metadata(path: Path) -> dict[str, Any]:
    if not _file(path):
        return {"path": str(path), "ready": False, "reason": "解释器文件不存在或不可执行", "packages": {}}
    try:
        # Metadata only; suppress bytecode and keep production data untouched.
        result = subprocess.run([str(path), "-B", "-c", _PYTHON_METADATA], capture_output=True,
                                text=True, encoding="utf-8", timeout=10,
                                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        data = json.loads(result.stdout)
        if result.returncode or not isinstance(data, dict):
            raise ValueError("invalid metadata")
        return {**data, "path": str(path), "ready": tuple(data["version"]) >= (3, 10)}
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
        return {"path": str(path), "ready": False, "reason": "解释器不能返回本地依赖元数据", "packages": {}}


def _node() -> dict[str, Any]:
    path = shutil.which("node")
    if not path:
        return {"ready": False, "path": None, "reason": "缺少 Node.js >=24.12"}
    try:
        result = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=5)
        match = re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)\s*", result.stdout)
        ready = bool(not result.returncode and match and tuple(map(int, match.groups())) >= (24, 12, 0))
        return {"path": path, "ready": ready, "version": match.group(0).strip() if match else None,
                "reason": "Node.js 需要 >=24.12" if not ready else "已检查本地版本"}
    except (OSError, subprocess.TimeoutExpired):
        return {"path": path, "ready": False, "reason": "Node.js 不能返回版本"}


def _node_packages(root: Path) -> dict[str, Any]:
    """Check pinned packages without importing their plugins or installing them."""
    missing = []
    try:
        dependencies = json.loads((root / "package.json").read_text(encoding="utf-8"))["dependencies"]
    except (OSError, ValueError, KeyError):
        return {"ready": False, "missing": ["package.json dependencies"]}
    if not isinstance(dependencies, dict):
        return {"ready": False, "missing": ["package.json dependencies mapping"]}
    for name, version in {**dependencies, "undici": dependencies.get("undici")}.items():
        if not (name.startswith("@deepseek-ai/") or name in {"@modelcontextprotocol/sdk", "js-yaml", "zod", "ajv", "koffi", "undici"}):
            continue
        directory = root / "node_modules" / name
        try:
            installed = json.loads((directory / "package.json").read_text(encoding="utf-8"))
            if version is not None and installed.get("version") != version:
                missing.append(f"{name}@{version}")
            elif installed.get("main") and not (directory / installed["main"]).is_file():
                missing.append(f"{name} entry point")
        except (OSError, ValueError, TypeError, AttributeError):
            missing.append(f"{name}@{version}" if version is not None else name)
    return {"ready": not missing, "missing": missing, "plugins_initialized": False}


def _edge_path() -> str | None:
    if sys.platform == "win32":
        paths = [Path(os.getenv(key, fallback)) / "Microsoft/Edge/Application/msedge.exe"
                 for key, fallback in (("ProgramFiles(x86)", "C:/Program Files (x86)"),
                                       ("ProgramFiles", "C:/Program Files"), ("LOCALAPPDATA", "C:/missing"))]
    elif sys.platform == "darwin":
        paths = [Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge")]
    else:
        paths = [Path("/opt/microsoft/msedge/msedge")]
    return next((str(path) for path in paths if _file(path)), None)


def _chromium_path(metadata: dict[str, Any]) -> str | None:
    """Find the exact Playwright revision; an arbitrary cache directory is insufficient."""
    home = metadata.get("playwright_home")
    if not home:
        return None
    try:
        registry = json.loads((Path(home) / "driver/package/browsers.json").read_text(encoding="utf-8"))
        # The video renderer launches headless without a channel. Modern
        # Playwright selects headless-shell, not the full Chromium executable.
        rows = registry["browsers"]
        browser = next((row for row in rows if row["name"] == "chromium-headless-shell"), None)
        browser = browser or next(row for row in rows if row["name"] == "chromium")
        revision = browser["revision"]
    except (OSError, ValueError, KeyError, StopIteration):
        return None
    configured = os.getenv("PLAYWRIGHT_BROWSERS_PATH")
    if configured == "0":
        cache = Path(home) / "driver/package/.local-browsers"
    elif configured:
        cache = Path(configured).expanduser()
    elif sys.platform == "win32":
        cache = Path(os.getenv("LOCALAPPDATA", str(Path.home() / "AppData/Local"))) / "ms-playwright"
    elif sys.platform == "darwin":
        cache = Path.home() / "Library/Caches/ms-playwright"
    else:
        cache = Path(os.getenv("XDG_CACHE_HOME", str(Path.home() / ".cache"))) / "ms-playwright"
    if browser["name"] == "chromium-headless-shell":
        folder = f"chromium_headless_shell-{revision}"
        suffixes = {"win32": ("chrome-headless-shell-win64/chrome-headless-shell.exe",),
                    "linux": ("chrome-headless-shell-linux64/chrome-headless-shell",),
                    "darwin": ("chrome-headless-shell-mac-arm64/chrome-headless-shell", "chrome-headless-shell-mac-x64/chrome-headless-shell")}.get(sys.platform, ())
    else:
        folder = f"chromium-{revision}"
        suffixes = {"win32": ("chrome-win/chrome.exe", "chrome-win64/chrome.exe"),
                    "linux": ("chrome-linux/chrome", "chrome-linux64/chrome"),
                    "darwin": ("chrome-mac/Chromium.app/Contents/MacOS/Chromium", "chrome-mac-arm64/Chromium.app/Contents/MacOS/Chromium")}.get(sys.platform, ())
    return next((str(cache / folder / suffix) for suffix in suffixes if _file(cache / folder / suffix)), None)


def _word_com() -> dict[str, Any]:
    if sys.platform != "win32":
        return {"ready": False, "supported": False, "reason": "当前 word_render 使用 Microsoft Word COM，仅支持 Windows；Linux/macOS 未实现此渲染器"}
    registered = False
    try:
        import winreg
        # Registry presence only. Never instantiate Word.Application.
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"Word.Application\CLSID", 0, winreg.KEY_READ | view):
                    registered = True
            except OSError:
                pass
    except ImportError:
        pass
    powershell = shutil.which("powershell.exe")
    return {"ready": bool(registered and powershell), "supported": True, "com_registered": registered,
            "powershell_present": bool(powershell), "word_started": False,
            "reason": "仅检查 Word COM 注册和 PowerShell；未验证当前服务账号能实际导出" if registered and powershell
                      else "缺少 Microsoft Word COM 注册或 powershell.exe"}


def _word_renderer() -> dict[str, Any]:
    try:
        renderer = _options.renderer_choice(platform=sys.platform)
        if renderer == 'word':
            return {**_word_com(), 'renderer': renderer}
        binary = _options.libreoffice_path()
        math = _options.libreoffice_math_installed(binary)
        return {'ready': bool(binary and math), 'supported': True, 'renderer': renderer, 'path': binary,
                'math_component_present': math, 'office_started': False,
                'reason': '仅检查 Writer 路径和 Math 注册文件；尚未实际导出' if binary and math
                          else '缺少 LibreOffice Writer 或 Math 组件；只装 Writer 可能丢失原生公式'}
    except ValueError as error:
        return {'ready': False, 'supported': False, 'reason': str(error)}


def _word_browser(metadata: dict[str, Any]) -> dict[str, Any]:
    try:
        options = _options.browser_options(platform=sys.platform)
        channel = options.get('channel', 'chromium')
        if 'executable_path' in options:
            path = options['executable_path'] if _file(Path(options['executable_path'])) else None
        elif channel == 'msedge':
            path = _edge_path()
        elif channel == 'chrome':
            path = shutil.which('google-chrome') or shutil.which('chrome')
            if not path and sys.platform == 'win32':
                path = next((str(p) for key in ('ProgramFiles', 'ProgramFiles(x86)', 'LOCALAPPDATA') if (base := os.getenv(key))
                             and _file(p := Path(base)/'Google/Chrome/Application/chrome.exe')), None)
        else:
            path = _chromium_path(metadata)
        return {'ready': bool(path and metadata.get('packages', {}).get('playwright')), 'path': path,
                'channel': channel, 'selection': options, 'launched': False}
    except ValueError as error:
        return {'ready': False, 'launched': False, 'reason': str(error)}


def _bailian(root: Path) -> dict[str, Any]:
    configured = os.getenv("JINKE_BL_BIN")
    candidates = [root / "node_modules/bailian-cli/dist/bailian.mjs", root / ".tools/bailian/node_modules/bailian-cli/dist/bailian.mjs"]
    binary = Path(configured).expanduser() if configured else next((p for p in candidates if p.is_file()), None)
    rejected = bool(binary and binary.suffix.lower() in {".cmd", ".bat", ".ps1"})
    # Word's MCP runs in the job workspace. A relative JS override cannot be
    # resolved against the repository and would fail there. Native "bl" uses PATH.
    relative_js = bool(configured and binary and not binary.is_absolute() and binary.suffix.lower() in {".mjs", ".cjs", ".js"})
    found = (bool(binary and binary.is_absolute() and binary.is_file() and not rejected
                  and (binary.suffix.lower() in {".js", ".mjs", ".cjs"} or _file(binary)))
             or bool(not relative_js and not rejected and shutil.which(configured or "bl")))
    home = _path(root, os.getenv("JINKE_BL_CONFIG_HOME") or os.getenv("BAILIAN_CONFIG_DIR") or Path.home() / ".bailian")
    config_present = (home / "config.json").is_file()
    return {"ready": bool(found and config_present), "cli_present": found, "config_file_present": config_present,
            "profile_requested": bool(os.getenv("JINKE_BL_CONFIG")), "profile_validated": False,
            "credentials_read": False, "network_verified": False,
            "missing": [*([] if found else ["百炼 CLI（JS覆盖路径须为绝对路径；不能是 cmd/bat/ps1）"]),
                        *([] if config_present else ["百炼 config.json / CLI profile 配置"])],
            "note": "配置文件存在仅为本地前提；未读取 profile 或密钥，未验证登录、模型权限、余额或端点"}


def _media_executable(root: Path, name: str) -> str | None:
    suffix = ".exe" if sys.platform == "win32" else ""
    local = root / ".tools/ffmpeg/bin" / (name + suffix)
    if _file(local):
        return str(local)
    system = shutil.which(name)
    if system:
        return system
    if name == "ffmpeg":
        bundled = root / "node_modules/ffmpeg-static" / (name + suffix)
    elif sys.platform == "win32":
        arch = "x64" if platform.machine().lower() in {"amd64", "x86_64"} else "ia32"
        bundled = root / "node_modules/ffprobe-static/bin/win32" / arch / "ffprobe.exe"
    else:
        return None
    return str(bundled) if _file(bundled) else None


def _group(checks: dict[str, dict[str, Any]]) -> dict[str, Any]:
    missing = [check.get("label", name) for name, check in checks.items() if not check.get("ready")]
    return {"ready": not missing, "prerequisites_ready": not missing, "network_verified": False,
            "checks": checks, "missing_configuration": missing}


def inspect_readiness(*, root: Path = ROOT, dsh_status: dict[str, Any] | None = None,
                      rules: Path | None = None, bridge: Path | None = None) -> dict[str, Any]:
    root = root.resolve()
    try:
        word_python = _options.python_path(root, platform=sys.platform)
        python = _python_metadata(word_python)
    except ValueError as error:
        word_python = root / '.venv' / ('Scripts/python.exe' if sys.platform == 'win32' else 'bin/python')
        python = {'ready': False, 'packages': {}, 'reason': str(error)}
    node = _node()
    packages = _node_packages(root)
    dsh_bin = _path(root, os.getenv("JINKE_DSH_BIN") or "node_modules/@deepseek-ai/dsh/lib/bin.js")
    config_home = _path(root, os.getenv("JINKE_DSH_CONFIG_HOME") or os.getenv("DSH_HOME") or Path.home() / ".dsh")
    if dsh_status is None:
        dsh = {"ready": False, "configuration_checked": False,
               "settings_file_present": (config_home / "settings.yaml").is_file(),
               "credentials_file_present": (config_home / ".credentials.yaml").is_file(),
               "label": "教学智能体凭据配置未检查（离线CLI不读取凭据；由认证能力接口检查）"}
    else:
        dsh = {"ready": bool(dsh_status.get("installed") and dsh_status.get("configured") and dsh_status.get("configuration_readable", True)),
               "configuration_checked": True, "label": "教学智能体模型配置/凭据未就绪"}
    modules = python.get("packages", {})
    bailian = _bailian(root)
    checks = {
        "python": {**python, "label": "Word 工具解释器（JINKE_WORD_PYTHON 或项目 .venv，Python >=3.10）"},
        "python_packages": {"ready": all(modules.get(name) for name in ("docx", "lxml", "playwright")),
                            "missing": [name for name in ("docx", "lxml", "playwright") if not modules.get(name)], "label": "Word Python 依赖（python-docx / lxml / playwright）"},
        "node": {**node, "label": "Node.js >=24.12"},
        "dsh_packages": {**packages, "label": "教学智能体 / MCP Node 依赖（按 package.json 锁定版本）"},
        "dsh_binary": {"ready": dsh_bin.is_file(), "label": "教学智能体运行组件 lib/bin.js"},
        "dsh_configuration": dsh,
        "rules_v12": {"ready": (rules or root / "docs/prompts/word_authoring_v12.md").is_file(), "label": "v12 制作规则文件"},
        "word_bridge": {"ready": (bridge or root / "tools/dsh/word_runtime.mjs").is_file(), "label": "Word 制作桥 word_runtime.mjs"},
        "browser": {**_word_browser(python), "label": "Word 网页检查浏览器（所配置路径/通道必须已安装）"},
        "word_render": {**_word_renderer(), "label": "Word 排版必需门禁：Microsoft Word 或 LibreOffice Writer 实际导出"},
        "pdf_page_renderer": {"ready": bool(modules.get("fitz") or modules.get("pypdfium2") and modules.get("PIL")),
                              "label": "PDF 页面渲染依赖（PyMuPDF 或 pypdfium2 + Pillow）"},
        "bailian": {**bailian, "label": "逐页视觉检查的百炼 CLI / profile 本地配置"},
    }
    video_python = _path(root, os.getenv("JINKE_VIDEO_PYTHON") or (word_python if word_python.is_file() else shutil.which("python") or "python"))
    video_metadata = python if video_python == word_python else _python_metadata(video_python)
    # Match teaching_video_render.browser_executable, then its Playwright fallback.
    from .teaching_video_render import EDGE_CANDIDATES
    video_candidates = [os.getenv("JINKE_VIDEO_BROWSER"), *EDGE_CANDIDATES]
    video_browser = next((str(p) for value in video_candidates if value and _file(p := Path(value))), None) or _chromium_path(video_metadata)
    ffmpeg, ffprobe = (_media_executable(root, name) for name in ("ffmpeg", "ffprobe"))
    video = _group({"python": {**video_metadata, "label": "视频执行解释器"},
                    "playwright": {"ready": bool(video_metadata.get("packages", {}).get("playwright")), "label": "视频 Python playwright 依赖"},
                    "browser": {"ready": bool(video_browser), "path": video_browser, "launched": False, "label": "视频浏览器安装（现有浏览器或匹配版本的 Playwright Chromium）"},
                    "ffmpeg": {"ready": bool(ffmpeg), "path": ffmpeg, "label": "FFmpeg 可执行文件"},
                    "ffprobe": {"ready": bool(ffprobe), "path": ffprobe, "label": "FFprobe 可执行文件"}})
    narration = _group({"node": node, "dsh_packages": packages, "dsh_binary": checks["dsh_binary"],
                        "dsh_configuration": dsh, "bailian": {**bailian, "label": "配音百炼 CLI / profile 本地配置"}})
    return {"schema_version": 1, "assessment": "local_prerequisites_only", "read_only": True,
            "network_verified": False, "generation_performed": False, "credentials_read": False,
            "dsh_configuration_source": "existing_inspector_metadata" if dsh_status is not None else "file_presence_only",
            "backend_python": {"path": sys.executable, "version": platform.python_version()},
            "word_authoring": _group(checks), "video": video, "narration": narration,
            "limitations": ["仅检查本地前提，不证明供应商连接、凭据有效、模型权限、余额、生成质量或真实渲染成功。",
                            "未启动浏览器、Word、教学智能体、视频/配音任务；未联网或安装依赖。",
                            "CLI 不加载 .env；使用当前进程环境和配置文件存在性。配音检查针对教学智能体 → 百炼 CLI 通道，未检查旧直连 SDK 通道。"]}
