"""Fetch reviewed Pyodide 0.27.7 files, checking byte counts and SHA256.

No environment or account configuration is loaded. --check is offline/read-only.
A mirror can replace the CDN base; reviewed hashes remain fixed.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import shutil
from urllib.parse import urlparse
from urllib.request import urlopen
import uuid

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = Path(__file__).with_name("prepare_pyodide_manifest.json")


def load_manifest(path: Path = MANIFEST) -> dict:
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if manifest.get("schema_version") != 1 or manifest.get("version") != "0.27.7":
        raise ValueError("Unsupported Pyodide manifest")
    names = set()
    for row in manifest["files"]:
        name = row["path"]
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name) or name in names:
            raise ValueError("Unsafe or duplicate manifest path")
        if len(row["sha256"]) != 64 or any(c not in "0123456789abcdef" for c in row["sha256"]):
            raise ValueError("Invalid SHA256")
        if not isinstance(row["bytes"], int) or not 0 < row["bytes"] < 100_000_000:
            raise ValueError("Invalid file size")
        if urlparse(row["url"]).scheme != "https":
            raise ValueError("Manifest URL must use HTTPS")
        names.add(name)
    if not {"pyodide.js", "pyodide.asm.js", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json", "PYODIDE-LICENSE.txt"} <= names:
        raise ValueError("Incomplete Pyodide manifest")
    return manifest


def matches(path: Path, row: dict) -> bool:
    if path.is_symlink() or not path.is_file() or path.stat().st_size != row["bytes"]:
        return False
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest() == row["sha256"]


def fetch_file(row: dict, destination: Path, *, base_url: str | None = None) -> dict:
    target = destination / row["path"]
    if target.is_symlink():
        raise ValueError("Refusing to replace a symlink")
    if matches(target, row):
        return {"path": row["path"], "status": "verified_existing"}
    url = row["url"]
    if base_url and url.startswith("https://cdn.jsdelivr.net/pyodide/v0.27.7/full/"):
        if urlparse(base_url).scheme != "https":
            raise ValueError("Mirror must use HTTPS")
        url = base_url.rstrip("/") + "/" + row["path"]
    temporary = destination / (row["path"] + "." + uuid.uuid4().hex + ".part")
    try:
        with urlopen(url, timeout=90) as response, temporary.open("xb") as output:
            if urlparse(response.geturl()).scheme != "https":
                raise ValueError("Redirect downgraded HTTPS")
            count = 0
            while block := response.read(256 * 1024):
                count += len(block)
                if count > row["bytes"]:
                    raise ValueError("Download exceeded reviewed file size")
                output.write(block)
        if not matches(temporary, row):
            raise ValueError("Pyodide byte count or SHA256 mismatch: " + row["path"])
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    return {"path": row["path"], "status": "downloaded_and_verified"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "web/vendor/pyodide/v0.27.7/full")
    parser.add_argument("--base-url", help="HTTPS mirror of reviewed v0.27.7/full directory")
    parser.add_argument("--check", action="store_true", help="Offline hash check; never downloads or writes")
    args = parser.parse_args(argv)
    manifest = load_manifest()
    directory = args.output.absolute()
    if any(p.is_symlink() for p in (directory, *directory.parents)):
        raise ValueError("Output directory must not traverse symlinks")
    if args.check:
        failed = [row["path"] for row in manifest["files"] if not matches(directory / row["path"], row)]
        print(json.dumps({"passed": not failed, "version": manifest["version"], "files": len(manifest["files"]), "missing_or_mismatched": failed}))
        return 1 if failed else 0
    if args.base_url and urlparse(args.base_url).scheme != "https":
        parser.error("--base-url must use HTTPS")
    directory.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(lambda row: fetch_file(row, directory, base_url=args.base_url), manifest["files"]))
    shutil.copyfile(MANIFEST, directory / "verified-manifest.json")
    print(json.dumps({"passed": True, "version": manifest["version"], "files": len(results), "results": results}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
