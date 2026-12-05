"""Inspect bounded student archives. Names from the archive never become disk paths."""

from io import BytesIO
from pathlib import PurePosixPath
from html.parser import HTMLParser
from urllib.parse import urlsplit, unquote
import base64
import zlib
import json, mimetypes, posixpath, re, stat, unicodedata, zipfile
from .core import AppError

MiB = 1024**2
MAX_UPLOAD, MAX_TOTAL, MAX_SINGLE, MAX_FILES = 32 * MiB, 96 * MiB, 24 * MiB, 1500
SKIP = {
    ".git",
    ".svn",
    ".venv",
    "venv",
    "env",
    "node_modules",
    "__pycache__",
    ".ipynb_checkpoints",
    "__macosx",
    ".idea",
    ".vscode",
    ".pytest_cache",
    ".ssh",
    ".aws",
}
SECRET = re.compile(
    r"""sk-[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|-----BEGIN [\w ]*PRIVATE KEY-----|\b(?:api_key|token|secret|password)\s*['"]?\s*[:=]\s*['"][^'"\r\n]{4,}['"]""",
    re.I,
)
TEXT = set(
    "html htm ipynb py js mjs css r sql json geojson yaml yml toml txt ini md csv tsv xml sh bat env jsx ts tsx".split()
)


def fail(msg, code=422):
    raise AppError(code, "WORK_BUNDLE_INVALID", msg)


def ext(path):
    return PurePosixPath(path).suffix.lower().lstrip(".")


def mime(path):
    return (
        {
            "js": "application/javascript",
            "mjs": "application/javascript",
            "css": "text/css",
            "wasm": "application/wasm",
            "geojson": "application/geo+json",
            "json": "application/json",
            "ipynb": "application/x-ipynb+json",
            "svg": "image/svg+xml",
            "html": "text/html",
            "htm": "text/html",
            "pdf": "application/pdf",
        }.get(ext(path))
        or mimetypes.guess_type(path)[0]
        or "application/octet-stream"
    )


def clean_name(value):
    p = unicodedata.normalize("NFC", value)
    if (
        len(p) > 480
        or any(ord(c) < 32 or ord(c) == 127 for c in p)
        or any(c in p for c in '\\:*?"<>|#%')
        or any(
            not x
            or x in {".", ".."}
            or x.endswith((" ", "."))
            or re.fullmatch(r"(?i)(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?", x)
            for x in p.split("/")
        )
    ):
        fail("压缩包含不安全或不兼容的路径，请重命名后重新打包")
    return p


def unpack(name, body):
    if len(body) > MAX_UPLOAD:
        fail("压缩包最多 32 MiB", 413)
    if ext(name) != "zip":
        if ext(name) not in {"html", "htm", "ipynb"} or "/" in name:
            fail("请选择 HTML、Notebook 或 ZIP")
        if len(body) > MAX_SINGLE:
            fail("单个文件最多 24 MiB", 413)
        return {clean_name(name): body}, []
    files = {}
    excluded = []
    seen = set()
    total = 0
    try:
        with zipfile.ZipFile(BytesIO(body)) as z:
            if len(z.infolist()) > MAX_FILES * 2:
                fail("ZIP 条目过多", 413)
            for i in z.infolist():
                raw = i.orig_filename.rstrip("/")
                if not i.flag_bits & 2048 and not raw.isascii():
                    b = raw.encode("cp437")
                    for enc in ("gbk", "utf8"):
                        try:
                            raw = b.decode(enc)
                            break
                        except UnicodeError:
                            pass
                p = clean_name(raw)
                parts = p.lower().split("/")
                typ = stat.S_IFMT(i.external_attr >> 16)
                if typ not in {0, stat.S_IFDIR, stat.S_IFREG} or i.flag_bits & 1:
                    fail("不支持符号链接、特殊文件或加密文件")
                leaf = parts[-1]
                skip = (
                    any(x in SKIP for x in parts)
                    or leaf.startswith(".env")
                    or leaf
                    in {
                        ".ds_store",
                        "thumbs.db",
                        "credentials.json",
                        "secrets.toml",
                        "id_rsa",
                        "id_ed25519",
                        ".npmrc",
                        ".pypirc",
                    }
                    or ext(leaf)
                    in {
                        "pyc",
                        "pyo",
                        "key",
                        "pem",
                        "pfx",
                        "p12",
                        "exe",
                        "dll",
                        "so",
                        "dylib",
                    }
                )
                if skip:
                    if not i.is_dir():
                        excluded.append(p)
                    continue
                if i.is_dir():
                    continue
                if p.casefold() in seen:
                    fail("文件名重复或仅大小写不同：" + p)
                seen.add(p.casefold())
                total += i.file_size
                if (
                    len(seen) > MAX_FILES
                    or total > MAX_TOTAL
                    or i.file_size > MAX_SINGLE
                ):
                    fail("超过限制：最多 1500 个文件，解压 96 MiB，单文件 24 MiB", 413)
                if i.file_size > MiB and i.file_size > max(1, i.compress_size) * 100:
                    fail("压缩率异常，请分拆或改用不压缩的 ZIP", 413)
                files[p] = z.read(i)
    except (
        zipfile.BadZipFile,
        NotImplementedError,
        RuntimeError,
        OSError,
        UnicodeError,
        EOFError,
    ):
        fail("ZIP 无法完整读取，请重新压缩")
    if (
        files
        and all("/" in p for p in files)
        and len({p.split("/")[0] for p in files}) == 1
    ):
        files = {p.split("/", 1)[1]: v for p, v in files.items()}
    if not files:
        fail("没有可提交的文件")
    return files, excluded


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs = []
        self.title = ""
        self.in_title = False

    def handle_starttag(self, tag, attrs):
        self.in_title = tag == "title"
        a = dict(attrs)
        for k in ("src", "href", "poster"):
            if a.get(k):
                self.refs.append((a[k], tag not in {"a", "base"}))

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if self.in_title:
            self.title += data[:200]


def png_chunks_valid(data):
    # Verify the container and checksums, without inflating or rendering the image.
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return False
    pos, pixel_data = 8, False
    while pos + 12 <= len(data):
        size = int.from_bytes(data[pos : pos + 4], "big")
        kind = data[pos + 4 : pos + 8]
        end = pos + 8 + size
        if end + 4 > len(data) or (pos == 8 and (kind != b"IHDR" or size != 13)):
            return False
        if zlib.crc32(memoryview(data)[pos + 4 : end]) != int.from_bytes(
            data[end : end + 4], "big"
        ):
            return False
        if kind == b"IEND":
            return size == 0 and pixel_data and end + 4 == len(data)
        if kind == b"IDAT":
            pixel_data |= size > 0
        pos = end + 4
    return False


def notebook_scan_text(nb):
    """Scan textual content; validated PNG output is binary, not source text."""
    for cell in nb.get("cells", []):
        if not isinstance(cell, dict):
            continue
        for output in (
            cell.get("outputs", []) if isinstance(cell.get("outputs"), list) else []
        ):
            data = output.get("data") if isinstance(output, dict) else None
            if not isinstance(data, dict):
                continue
            png = data.get("image/png")
            if isinstance(png, list) and all(isinstance(x, str) for x in png):
                png = "".join(png)
            if not isinstance(png, str):
                continue
            try:
                raw = base64.b64decode("".join(png.split()), validate=True)
            except ValueError:
                continue
            if not png_chunks_valid(raw):
                continue
            data["image/png"] = "[validated PNG output]"
    return json.dumps(nb, ensure_ascii=False)


def inspect_files(files, excluded):
    report = {
        "excluded": excluded,
        "warnings": [],
        "errors": [],
        "secrets": [],
        "domains": [],
        "candidates": [],
        "deps": {},
        "invalid": {},
        "embedded_archives": [],
    }
    domains = set()
    lookup = {p.casefold(): p for p in files}
    for p, data in files.items():
        suffix = ext(p)
        if suffix not in TEXT:
            continue
        text = data.decode("utf-8-sig", errors="replace")
        refs = []
        if re.search(
            r"(?:data:application/(?:zip|x-zip-compressed);base64,|UEsDB[A-Za-z0-9+/=]{240})",
            text,
            re.I,
        ):
            report["embedded_archives"].append(p)
        if suffix != "ipynb" and SECRET.search(text):
            report["secrets"].append(p)
        if suffix in {"html", "htm", "ipynb"}:
            title = ""
            if suffix == "ipynb":
                try:
                    nb = json.loads(text)
                    cells = nb["cells"]
                    assert isinstance(cells, list) and all(
                        isinstance(c, dict) for c in cells
                    )
                    if not any(c.get("outputs") for c in cells):
                        report["warnings"].append(p + "：没有保存的输出")
                    if SECRET.search(notebook_scan_text(nb)):
                        report["secrets"].append(p)
                    if "ipywidgets" in text:
                        report["warnings"].append(p + "：交互控件可能需要内核")
                except (AssertionError, ValueError, TypeError, KeyError):
                    report["invalid"][p] = "Notebook 结构无效"
                    if SECRET.search(text):
                        report["secrets"].append(p)
            else:
                parser = Links()
                try:
                    parser.feed(text)
                    title = parser.title
                    refs = parser.refs
                except ValueError:
                    report["invalid"][p] = "无法解析 HTML"
                if "<" not in text:
                    report["invalid"][p] = "HTML 为空"
            report["candidates"].append({"path": p, "title": title[:160]})
        if suffix in {"css", "html", "htm", "js", "mjs"}:
            refs.extend(
                (m.group(1), True)
                for m in re.finditer(
                    r"""(?:\bfetch\(\s*|\burl\(\s*)["']([^"'\r\n]{1,500})["']""", text
                )
            )
            refs.extend(
                (m.group(1), True)
                for m in re.finditer(r"""url\(\s*([^'"\s()]{1,500})\s*\)""", text)
            )
        deps = set()
        for ref, required in refs:
            try:
                u = urlsplit(ref)
                host = u.hostname
            except ValueError:
                continue
            if u.scheme in {"http", "https"} or u.netloc:
                if host:
                    domains.add(host)
                continue
            if (
                u.scheme in {"data", "blob", "mailto", "tel", "javascript"}
                or not u.path
            ):
                continue
            if u.path.startswith("/") or "\\" in ref or u.scheme:
                report["warnings"].append(f"{p}：检查绝对路径 {ref[:120]}")
                continue
            dest = posixpath.normpath(
                posixpath.join(posixpath.dirname(p), unquote(u.path))
            )
            if required:
                deps.add(dest)
            if dest not in files:
                report["warnings"].append(
                    f"{p}："
                    + ("大小写不匹配 " if dest.casefold() in lookup else "缺少 ")
                    + dest[:240]
                )
        if deps:
            report["deps"][p] = sorted(deps)
    report["domains"] = sorted(domains)
    report["warnings"] = list(dict.fromkeys(report["warnings"]))[:500]
    sole_nb = sum(ext(c["path"]) == "ipynb" for c in report["candidates"]) == 1
    report["candidates"].sort(
        key=lambda c: (
            c["path"].lower() != "index.html",
            not (sole_nb and ext(c["path"]) == "ipynb"),
            c["path"].count("/"),
            c["path"],
        )
    )
    return report


def entry_errors(entry, visible, report):
    if not entry or entry not in {c["path"] for c in report.get("candidates", [])}:
        return ["请选择 HTML 或 Notebook 主展示；Python 应用需附静态入口。"]
    pending = [entry]
    seen = set()
    errors = []
    while pending:
        p = pending.pop()
        if p in seen:
            continue
        seen.add(p)
        if p not in visible:
            errors.append("主展示需要的文件缺失或隐藏：" + p)
            continue
        if p in report.get("invalid", {}):
            errors.append(p + "：" + report["invalid"][p])
        pending.extend(report.get("deps", {}).get(p, []))
    for p in report.get("embedded_archives", []):
        if p in visible:
            errors.append(
                "请移除内嵌的整份 ZIP，或隐藏此文件："
                + p
                + "。整包下载可能绕过附件逐个审核。"
            )
    return errors[:100]
