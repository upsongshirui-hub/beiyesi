"""Install runtime dependencies for the target OS; never copy a user's DSH home."""
from __future__ import annotations
import json
import os
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = {
    "@deepseek-ai/cordis-plugin-group": "lib/index.js",
    "@deepseek-ai/dsh": "lib/bin.js",
    "@deepseek-ai/dsh-sdk-minimal": "cordis.patch.yml",
    "@modelcontextprotocol/sdk": "dist/esm/server/mcp.js",
    "bailian-cli": "dist/bailian.mjs",
    "ajv": "dist/ajv.js", "js-yaml": "index.js", "zod": "index.js", "koffi": "index.js",
}

def runtime_ready() -> bool:
    wanted = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["dependencies"]
    for name, marker in REQUIRED.items():
        directory = ROOT / "node_modules" / name
        if name == "bailian-cli" and not (directory / marker).is_file():
            directory = ROOT / ".tools/bailian/node_modules" / name
        try:
            if not (directory / marker).is_file() or json.loads((directory / "package.json").read_text(encoding="utf-8"))["version"] != wanted[name]:
                return False
        except (OSError, ValueError, KeyError):
            return False
    # Peer plugins are runtime requirements, despite npm's legacy-peer-deps.
    for name, version in wanted.items():
        if not name.startswith("@deepseek-ai/"):
            continue
        try:
            installed = json.loads((ROOT / "node_modules" / name / "package.json").read_text(encoding="utf-8"))
            if installed["version"] != version:
                return False
        except (OSError, ValueError, KeyError):
            return False
    return True

def main() -> int:
    node = shutil.which("node")
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not node or not npm:
        raise RuntimeError("请先安装 Node.js 24.12 或更新的版本（含 npm）。")
    version = subprocess.check_output([node, "--version"], text=True).strip().lstrip("v")
    if tuple(map(int, version.split(".")[:2])) < (24, 12):
        raise RuntimeError("DSH 需要 Node.js 24.12 或更新的版本。")
    if not runtime_ready():
        target = ROOT / "node_modules"
        if target.exists() and target.resolve() != target.absolute():
            raise RuntimeError("现有 node_modules 是旧项目链接；请使用新解压的部署包安装，避免改动原项目依赖。")
        print("正在为当前系统安装 DSH、百炼 CLI、MCP 和视频工具…", flush=True)
        subprocess.run([npm, "ci", "--no-audit", "--no-fund"], cwd=ROOT, check=True)
    subprocess.run([node, "--input-type=module", "-e",
        "await Promise.all(['@modelcontextprotocol/sdk/server/mcp.js','js-yaml','ajv','zod','koffi'].map(x=>import(x))); console.log('DSH/MCP 依赖加载通过');"], cwd=ROOT, check=True)
    # Loading the CLI version alone never boots its plugin tree.
    from start_platform import build_workspace
    scratch = ROOT / "backend/data/startup"
    scratch.mkdir(parents=True, exist_ok=True)
    with build_workspace(scratch, "dsh-preflight-") as temporary:
        # Boot the same authoring/MCP/skill plugin tree used by production,
        # without prompting a model or consuming API credits.
        check_env = dict(os.environ, JINKE_DSH_JOBS_DIR=str(temporary))
        check = subprocess.run([node, str(ROOT / "tools/dsh/runtime.mjs")],
                               input=json.dumps({"operation": "initialize", "timeout_ms": 45000}),
                               cwd=ROOT, env=check_env, capture_output=True, text=True, encoding="utf-8", timeout=55)
        try:
            result = json.loads(check.stdout)
        except ValueError:
            result = {}
        if check.returncode or not result.get("initialized"):
            reason = result.get("error", {}).get("message", "插件或本地运行时无法加载")
            raise RuntimeError("DSH 启动检查失败：" + reason +
                               "；请按锁文件重新安装，已保留 API 配置和课程数据。")
    print("DSH 插件启动检查通过。", flush=True)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
