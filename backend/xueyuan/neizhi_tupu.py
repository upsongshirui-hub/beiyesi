"""Read the static atlas shipped with a published website. Never run page scripts."""

from hashlib import sha256
import json
from pathlib import PurePosixPath
import re

from lxml import etree, html

from app.core import AppError
from app.word_course_bridge import resolve_snapshot_file


# Only accept plain data literals. Quotes and comments must be tokenized before
# interpreting brackets, unquoted keys or trailing commas. No JS expressions.
_TOKEN = re.compile(
    r"""\s+|//[^\n\r]*|/\*.*?\*/|"(?:[^"\\\r\n]|\\.)*"|'(?:[^'\\\r\n]|\\.)*'|[a-zA-Z_$][\w$]*|-?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?|[][{}:,]""",
    re.S,
)
_ASSIGN = re.compile(
    r"(?m)^[ \t]*(?:window\s*\.\s*(CONCEPTS|KG)|(?:var|let|const)\s+(sectionMap))\s*=\s*(?=[\[{])"
)
_FIELDS = {
    "tool": "工具",
    "theory": "理论",
    "concept": "概念",
    "method": "方法",
    "model": "模型",
    "risk": "风险",
    "data": "数据",
    "practice": "实践",
    "person": "人物",
    "ai": "AI",
    "governance": "治理",
}


def _literal(source, start):
    tokens = []
    depth = 0
    end = min(len(source), start + 1024 * 1024)
    while start < end and len(tokens) < 90000:
        match = _TOKEN.match(source, start, end)
        if not match:
            break
        value = match[0]
        start = match.end()
        if value.isspace() or value.startswith("/"):
            continue
        if value in ("[", "{"):
            depth += 1
            if depth > 16:
                break
        elif value in ("]", "}"):
            depth -= 1
            if tokens[-1] == ",":
                tokens.pop()
        elif value.startswith((".", "-.")):
            value = value.replace(".", "0.", 1)
        elif value.startswith("'"):
            value = '"' + value[1:-1].replace("\\'", "'").replace('"', '\\"') + '"'
        elif (
            value[0].isalpha()
            and tokens
            and tokens[-1] in ("{", ",")
            and source[start : start + 64].lstrip().startswith(":")
        ):
            value = json.dumps(value)
        tokens.append(value)
        if depth == 0:
            if source[start : start + 128].lstrip()[:1] not in ("", ";", "}"):
                break
            return json.loads("".join(tokens))
    raise ValueError("Unsupported lesson data")


def _text(value, limit=2000):
    if not isinstance(value, str):
        return ""
    return value.strip()[:limit].encode("utf8", "replace").decode("utf8")


def _read_site(storage, site):
    def asset(path, limit):
        file = resolve_snapshot_file(storage, site["snapshotId"], path)
        if file.stat().st_size > limit:
            raise ValueError("oversized")
        return file.read_text(encoding="utf-8-sig")

    entry = site["entry"]
    page = html.fromstring(asset(entry, 16 * 1024 * 1024), parser=html.HTMLParser(no_network=True))
    atlas, mapping = {}, {}
    external = 0
    for script in page.xpath("//script[not(ancestor::template)]"):
        src = script.get("src", "").split("?")[0]
        if src:
            if external >= 4 or not re.fullmatch(
                r"(?:[\w.-]+/)*(?:data|kg-data|concepts|graph)\.js", src, re.I
            ):
                continue
            external += 1
            try:
                source = asset(str(PurePosixPath(entry).parent / src), 1024 * 1024)
            except (AppError, OSError, ValueError):
                continue
        else:
            source = script.text or ""
        for match in _ASSIGN.finditer(source):
            try:
                value = _literal(source, match.end())
            except ValueError:
                continue
            if match[2] and isinstance(value, dict):
                mapping.update({k: v.lstrip("#") for k, v in value.items() if isinstance(v, str)})
            elif match[1] == "CONCEPTS" and isinstance(value, list) and value:
                atlas = {"nodes": value}
            elif match[1] == "KG" and isinstance(value, dict) and isinstance(value.get("nodes"), list):
                atlas = value
    if not atlas:
        return {}, {}, {}
    # The visible TOC also covers merged ranges and old sectionMap tables
    # copied from another chapter. Associate sub-anchors with their section.
    parents = {}
    for section in page.xpath("//section[@id][not(ancestor::section)]"):
        for child in section.xpath(".//*[@id]"):
            parents[child.get("id")] = section.get("id")
    for link in page.xpath('//a[starts-with(@href,"#")]'):
        match = re.match(r"\s*(\d+(?:\.\d+)+)(?:\s*[—–-]\s*(\d+(?:\.\d+)+))?", link.text_content())
        if match:
            for number in filter(None, match.groups()):
                mapping.setdefault(number, link.get("href")[1:])
    # A legacy HTML snapshot may have chapter ids but no authoring block map.
    # Only accept actual DOM sections, without minting a false platform anchor.
    atlas["_dom_sections"] = {}
    if not site.get("sectionAnchors"):
        for el in page.xpath("//section[@id]"):
            title = " ".join(el.xpath("(.//h1|.//h2|.//h3)[1]//text()")).strip()[:300]
            if not title:
                continue
            atlas["_dom_sections"][el.get("id")] = title
            if number := re.match(r"\s*(\d+(?:\.\d+)+)", title):
                atlas["_dom_sections"].setdefault(number[1], title)
    return atlas, mapping, parents


def _locations(lesson, site, mapping, parents):
    by_id = {}
    by_number = {}
    for section in lesson["sections"]:
        if not section.get("blocks"):
            continue
        key = lesson["interactive"].get("sectionAnchors", {}).get(section["id"])
        target = site.get("sectionAnchors", {}).get(key, "")
        if target:
            by_id.setdefault(target, section)
            by_id.setdefault(parents.get(target, target), section)
        if number := re.match(r"\s*(\d+(?:\.\d+)+)", section["title"]):
            by_number.setdefault(number[1], section)

    def locate(ref):
        key = ref.partition("/")[0].strip().rstrip("+").lstrip("#")
        aliases = {"实验": "lab", "延伸阅读": "summary", "小结": "summary"}
        target = mapping.get(key, aliases.get(key, key))
        return by_id.get(target) or by_id.get(parents.get(target)) or by_number.get(key)

    return locate


def _graph(lesson, site, atlas, mapping, parents):
    rows = atlas.get("nodes", [])
    if not 0 < len(rows) <= 600:
        return None
    locate = _locations(lesson, site, mapping, parents)
    groups = atlas.get("groups") or {}
    nodes, edges, ids, seen = [], [], {}, set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        key, name = _text(row.get("id"), 120), _text(row.get("label"), 150)
        definition = _text(row.get("def") or row.get("one") or row.get("desc"))
        if not key or not name or not definition or key in ids:
            continue
        ref = _text(row.get("section") or row.get("sec"), 60)
        section = locate(ref)
        anchor = section["blocks"][0]["id"] if section else None
        tag = _text(row.get("cat"), 48)
        group = groups.get(tag) if isinstance(groups, dict) else None
        field = (
            _text(group.get("name"), 48)
            if isinstance(group, dict)
            else _text(row.get("kind"), 48) or _FIELDS.get(tag, tag)
        )
        label = ref if not ref.startswith("#") and not row.get("sec") else (section or {}).get("number", "")
        identifier = "atlas_" + sha256(key.encode()).hexdigest()[:24]
        ids[key] = identifier
        index = len(nodes)
        nodes.append(
            dict(
                id=identifier,
                name=name,
                english=_text(row.get("en"), 200),
                explanation=definition,
                source="course",
                embedded=True,
                field=field,
                summary=_text(row.get("why")),
                formula=_text(row.get("formula"), 500),
                section=label,
                anchor=anchor,
                x=index % 4 * 220,
                y=index // 4 * 105,
                evidence=[dict(title=section["title"], location=ref, anchor=anchor)] if section else [],
            )
        )
        if section is None and ref and (title := atlas.get("_dom_sections", {}).get(ref.lstrip("#"))):
            nodes[-1].update(domOnly=True, evidence=[dict(title=title, location=ref, anchor=None)])
    if not nodes:
        return None

    def connect(a, b, kind="related"):
        a, b = _text(a, 120), _text(b, 120)
        if a == b or a not in ids or b not in ids:
            return
        pair = (kind, a, b) if kind == "prerequisite" else (kind, *sorted((a, b)))
        if pair in seen:
            return
        seen.add(pair)
        label = {"prerequisite": "先修", "contrast": "对照辨析", "related": "相关"}[kind]
        edges.append(
            dict(
                start=ids[a],
                end=ids[b],
                source="course",
                type=kind,
                label=label,
                explanation="课件内置图谱标注的" + label + "关系。",
            )
        )

    # KG.edges is the plotted network. The per-card related list is only
    # navigation when this network exists, not an additional set of lines.
    explicit = atlas.get("edges")
    if isinstance(explicit, list):
        for entry in explicit[:6000]:
            if isinstance(entry, list) and len(entry) >= 2:
                connect(entry[0], entry[1], "contrast" if entry[2:3] == ["contrast"] else "related")
    for row in rows:
        if not isinstance(row, dict):
            continue
        if isinstance(row.get("prereq"), list):
            for before in row["prereq"][:600]:
                connect(before, row.get("id"), "prerequisite")
        links = row.get("rel") or row.get("related")
        if not explicit and isinstance(links, list):
            for other in links[:600]:
                connect(row.get("id"), other)
    return dict(nodes=nodes, edges=edges)


def embedded_graph(lesson, storage):
    site = (lesson.get("interactive") or {}).get("wordSite")
    if not storage or not isinstance(site, dict):
        return None
    try:
        return _graph(lesson, site, *_read_site(storage, site))
    except (AppError, OSError, ValueError, KeyError, TypeError, etree.Error):
        # Old releases and unavailable/damaged snapshots keep the text graph.
        return None


def student_runtime(response, prefix):
    """Install reading + practice events inside an authorized student frame only."""
    import json
    from pathlib import Path
    from app.word_preview_runtime import _RUNTIME

    config = json.dumps(prefix, ensure_ascii=True).replace("<", "\\u003c")

    def injected(path):
        text = path.read_text(encoding="utf-8").replace("__JINKE_PREVIEW_ASSET_PREFIX__", config)
        return ('<script data-jinke-preview-runtime="1">' + text + "</script>").encode()

    adapter = Path(__file__).resolve().parents[2] / "web" / "student-word-preview-runtime.js"
    response.body = response.body.replace(injected(_RUNTIME), injected(adapter), 1)
    response.headers["content-length"] = str(len(response.body))


def visible_passages(lesson, storage, rows):
    """Read accessible paragraphs for sections missing text in the released block index."""
    from .kecheng import EXERCISE, NUMBER, heading, NON_READING

    site = lesson["interactive"]["wordSite"]
    targets = {}
    for section in lesson["sections"]:
        title = section["title"]
        if section["id"] == "chapter_exercises" or EXERCISE.match(NUMBER.sub("", heading(title)).strip()):
            continue
        blocks = [b for b in section["blocks"] if b.get("type") not in NON_READING]
        if not blocks or sum(len(rows.get(b["id"], {}).get("text", "")) for b in blocks) > 100:
            continue
        ref = lesson["interactive"].get("sectionAnchors", {}).get(section["id"])
        dom = site.get("sectionAnchors", {}).get(ref)
        if dom:
            targets[dom] = (blocks[0]["id"], section)
    if not targets:
        return {}
    try:
        path = resolve_snapshot_file(storage, site["snapshotId"], site["entry"])
        if path.stat().st_size > 16 * 1024 * 1024:
            return {}
        page = html.fromstring(path.read_text(encoding="utf-8-sig"), parser=html.HTMLParser(no_network=True))
        for part in page.xpath(
            '//nav|//aside|//script|//style|//form|//button|//template|//fieldset|//details|//*[@hidden or @aria-hidden="true"]'
        ):
            part.drop_tree()
        result = {}
        for el in page.xpath("//section[@id]|//article[@id]"):
            if el.get("id") not in targets:
                continue
            anchor, section = targets[el.get("id")]
            text = rows.get(anchor, {}).get("text", "")
            for para in el.xpath(".//p|.//dd|.//blockquote"):
                if any(
                    re.search(
                        "quiz|feedback|answer|exercise|question|solution|exam", e.get("class", ""), re.I
                    )
                    for e in [para, *para.iterancestors()]
                ):
                    continue
                value = " ".join(para.text_content().split())
                if (
                    not 8 <= len(value) <= 1500
                    or value in text
                    or re.search("答案|点击|选项|提交|解析[:：]|[？?]", value)
                ):
                    continue
                text += "\n" + value
                if len(text) > 32000:
                    break
            if text.strip():
                result[anchor] = dict(
                    text=text.strip(),
                    title=section["title"],
                    sid=section["id"],
                    number=section.get("number", ""),
                    explicit=False,
                    formula="",
                )
        return result
    except (AppError, OSError, KeyError, TypeError, ValueError, etree.Error):
        return {}
