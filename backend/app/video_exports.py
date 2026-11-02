"""视频成品导出：PPTX（图片版）+ 离线包 ZIP。

PPTX 采用"PowerPoint 模板内嵌 + 只替换标题页/追加场景页"的方式：
模板 `pptx_template/template.pptx` 由 PowerPoint 生成（含合法的 master/layout/theme），
运行时不需要 Office，也不手写主控 XML，生成结果可被 PowerPoint/WPS 正常打开。
离线包带 mp4/srt/片段/逐屏帧与自包含 index.html。
"""
from __future__ import annotations

import html
import json
import re
import subprocess
import zipfile
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from .teaching_video_render import executable

TEMPLATE = Path(__file__).resolve().parent / "pptx_template" / "template.pptx"
EMU_PER_INCH = 914400
SLIDE_W = int(13.333 * EMU_PER_INCH)
SLIDE_H = int(7.5 * EMU_PER_INCH)
MARGIN = int(0.5 * EMU_PER_INCH)

_SLIDE_TEMPLATE = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
<p:cSld><p:spTree>
<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>
{picture}
{textbox}
</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>"""

_SLIDE_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="{layout}"/>
{image_rel}
</Relationships>"""


def _picture(rel_id: str, x: int, y: int, cx: int, cy: int, name: str = "Frame") -> str:
    return (f'<p:pic><p:nvPicPr><p:cNvPr id="2" name="{escape(name)}"/><p:cNvPicPr><a:picLocks noChangeAspect="1"/>'
            f'</p:cNvPicPr><p:nvPr/></p:nvPicPr><p:blipFill><a:blip r:embed="{rel_id}"/><a:stretch><a:fillRect/>'
            f'</a:stretch></p:blipFill><p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
            f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>')


def _textbox(text: str, x: int, y: int, cx: int, cy: int, *, size: int = 2000, bold: bool = False,
             color: str = "24302A", shape_id: int = 3) -> str:
    paragraphs = "".join(
        f'<a:p><a:pPr algn="l"/><a:r><a:rPr lang="zh-CN" sz="{size}" b="{1 if bold else 0}">'
        f'<a:solidFill><a:srgbClr val="{color}"/></a:solidFill></a:rPr><a:t>{escape(line)}</a:t></a:r></a:p>'
        for line in str(text).split(chr(10)))
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="{shape_id}" name="Caption"/><p:cNvSpPr><a:spLocks noGrp="1"/>'
            f'</p:cNvSpPr><p:nvPr/></p:nvSpPr><p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/>'
            f'</a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr><p:txBody>'
            f'<a:bodyPr wrap="square" anchor="t"><a:normAutofit/></a:bodyPr><a:lstStyle/>{paragraphs}'
            f'</p:txBody></p:sp>')


def _title_slide(title: str, subtitle: str) -> str:
    box = _textbox(title, MARGIN, int(2.4 * EMU_PER_INCH), SLIDE_W - 2 * MARGIN,
                   int(1.5 * EMU_PER_INCH), size=3600, bold=True, shape_id=2)
    sub = _textbox(subtitle, MARGIN, int(4.0 * EMU_PER_INCH), SLIDE_W - 2 * MARGIN,
                   int(0.9 * EMU_PER_INCH), size=1600, color="5F6F64", shape_id=3)
    return _SLIDE_TEMPLATE.replace("{picture}", "").replace("{textbox}", box + sub)


def _slide_parts(title: str, caption: str, image_bytes: bytes | None, image_name: str,
                 layout_target: str, slide_index: int) -> dict[str, bytes]:
    image_rel = (f'<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" '
                 f'Target="../media/{image_name}"/>') if image_bytes else ""
    picture = ""
    text = str(title) + chr(10) + str(caption)
    if image_bytes:
        image_h = int(5.6 * EMU_PER_INCH)
        image_w = int(image_h * 16 / 9)
        max_w = SLIDE_W - 2 * MARGIN
        if image_w > max_w:
            image_w = max_w
            image_h = int(image_w * 9 / 16)
        x = (SLIDE_W - image_w) // 2
        y = MARGIN
        picture = _picture("rId2", x, y, image_w, image_h, name="场景画面")
        textbox = _textbox(text, MARGIN, y + image_h + int(0.12 * EMU_PER_INCH),
                           SLIDE_W - 2 * MARGIN, int(0.95 * EMU_PER_INCH), size=1400, shape_id=3)
    else:
        textbox = _textbox(text, MARGIN, int(2.2 * EMU_PER_INCH), SLIDE_W - 2 * MARGIN,
                           int(2.6 * EMU_PER_INCH), size=1800, shape_id=3)
    slide = _SLIDE_TEMPLATE.replace("{picture}", picture).replace("{textbox}", textbox)
    rels = _SLIDE_RELS.replace("{layout}", layout_target).replace("{image_rel}", image_rel)
    parts = {
        f"ppt/slides/slide{slide_index}.xml": slide.encode("utf-8"),
        f"ppt/slides/_rels/slide{slide_index}.xml.rels": rels.encode("utf-8"),
    }
    if image_bytes:
        parts[f"ppt/media/{image_name}"] = image_bytes
    return parts


def _template_parts() -> dict[str, bytes]:
    if not TEMPLATE.is_file():
        raise RuntimeError("PPTX 模板缺失：backend/app/pptx_template/template.pptx")
    with zipfile.ZipFile(TEMPLATE) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def _scene_plan(folder: Path, job: dict[str, Any], manifest: dict[str, Any]) -> list[dict[str, Any]]:
    narration = manifest.get("narration") or {}
    scenes = narration.get("scenes") or []
    segments = sorted(folder.glob("segment-*.mp4"))
    plan: list[dict[str, Any]] = []
    cursor = 0
    ffmpeg = executable("ffmpeg")
    frames_dir = folder / "exports" / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    for index, scene in enumerate(scenes, 1):
        sentences = scene.get("sentences") or []
        caption = " ".join(str(item.get("caption") or "") for item in sentences)[:180]
        image_path = None
        if segments and ffmpeg and cursor < len(segments):
            candidate = frames_dir / f"scene-{index:02d}.png"
            try:
                subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-y", "-ss", "0.2",
                                "-i", str(segments[cursor]), "-frames:v", "1", "-vf", "scale=1280:-2",
                                str(candidate)],
                               check=True, capture_output=True, timeout=60)
                if candidate.is_file():
                    image_path = str(candidate)
            except (OSError, subprocess.SubprocessError):
                image_path = None
        plan.append({"index": index, "title": str(scene.get("title") or f"第 {index} 屏"),
                     "caption": caption, "image_path": image_path})
        cursor += max(1, len(sentences))
    return plan


def build_pptx(folder: Path, title: str, scenes: list[dict[str, Any]], out_path: Path) -> Path:
    """以 PowerPoint 模板为基底：替换标题页、追加场景页（模板已通过 PowerPoint 打开验证）。"""
    parts = _template_parts()
    template_slide_rels = parts.get("ppt/slides/_rels/slide1.xml.rels", b"").decode("utf-8")
    match = re.search(r'Target="(\.\./slideLayouts/slideLayout\d+\.xml)"', template_slide_rels)
    layout_target = match.group(1) if match else "../slideLayouts/slideLayout7.xml"
    parts["ppt/slides/slide1.xml"] = _title_slide(title, "贝叶斯 · 教学视频导出").encode("utf-8")

    added: dict[str, bytes] = {}
    slide_rels: list[str] = []
    overrides: list[str] = []
    for index, scene in enumerate(scenes, start=2):
        image = scene.get("image_path")
        image_bytes = Path(image).read_bytes() if image and Path(image).is_file() else None
        image_name = f"scene{index}.png"
        added.update(_slide_parts(str(scene.get("title") or ""), str(scene.get("caption") or ""),
                                  image_bytes, image_name, layout_target, index))
        slide_rels.append(f'<Relationship Id="rId{10 + index}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide{index}.xml"/>')
        overrides.append(f'<Override PartName="/ppt/slides/slide{index}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>')

    presentation = parts["ppt/presentation.xml"].decode("utf-8")
    first_slide = re.search(r'<p:sldId [^/]*/>', presentation)
    first = first_slide.group(0) if first_slide else '<p:sldId id="256" r:id="rId2"/>'
    sld_list = first + "".join(f'<p:sldId id="{255 + index}" r:id="rId{10 + index}"/>'
                               for index in range(2, len(scenes) + 2))
    presentation = re.sub(r"<p:sldIdLst>.*?</p:sldIdLst>", f"<p:sldIdLst>{sld_list}</p:sldIdLst>",
                          presentation, count=1, flags=re.S)
    parts["ppt/presentation.xml"] = presentation.encode("utf-8")

    rels = parts["ppt/_rels/presentation.xml.rels"].decode("utf-8")
    parts["ppt/_rels/presentation.xml.rels"] = rels.replace(
        "</Relationships>", "".join(slide_rels) + "</Relationships>").encode("utf-8")

    content_types = parts["[Content_Types].xml"].decode("utf-8")
    parts["[Content_Types].xml"] = content_types.replace(
        "</Types>", "".join(overrides) + "</Types>").encode("utf-8")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, payload in parts.items():
            archive.writestr(name, payload)
        for name, payload in added.items():
            archive.writestr(name, payload)
    return out_path


OFFLINE_HTML = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title>
<style>
:root{{--bg:#f6f7f2;--surface:#fff;--ink:#24302a;--muted:#5f6f64;--brand:#37715d;--line:#e2e8de}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--ink);font-family:"Noto Sans SC","Microsoft YaHei",sans-serif}}
.wrap{{max-width:960px;margin:0 auto;padding:24px}}
h1{{font-size:22px;margin:0 0 6px}}.muted{{color:var(--muted);font-size:13px}}
video{{width:100%;border-radius:12px;background:#000;margin:14px 0}}
details{{background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:10px 14px;margin:10px 0}}
summary{{cursor:pointer;font-weight:600}}ul{{margin:8px 0 0;padding-left:18px}}
a{{color:var(--brand)}}.clip{{display:block;margin:6px 0}}
</style></head><body><div class="wrap">
<h1>{title}</h1><p class="muted">离线包 · 由贝叶斯教学平台导出 · 包含成片、字幕、片段与逐屏画面</p>
<video controls preload="metadata" src="teaching-video.mp4"></video>
<details open><summary>字幕</summary><p><a href="subtitles.srt">subtitles.srt</a></p></details>
<details><summary>片段（可插入课件）</summary><ul>{clips}</ul></details>
<details><summary>逐屏画面</summary><ul>{frames}</ul></details>
<p class="muted">本页面不依赖网络，可直接双击打开。</p>
</div></body></html>"""


def build_bundle(folder: Path, job: dict[str, Any], manifest: dict[str, Any]) -> Path:
    """离线包：mp4 + srt + 片段 + 逐屏帧 + 自包含 index.html。"""
    exports = folder / "exports"
    exports.mkdir(parents=True, exist_ok=True)
    out_path = exports / f"video-bundle-{job['job_id'][-8:]}.zip"
    plan = _scene_plan(folder, job, manifest)
    clips = sorted((folder / "clips").glob("clip-*.mp4"))
    frames = [Path(item["image_path"]) for item in plan if item.get("image_path")]
    title = job.get("title") or job.get("topic") or "教学视频"
    clip_items = "".join(f'<li class="clip"><a href="clips/{clip.name}">{clip.name}</a></li>' for clip in clips) or "<li>无片段</li>"
    frame_items = "".join(f'<li><a href="frames/{frame.name}">{frame.name}</a></li>' for frame in frames) or "<li>无逐屏画面</li>"
    offline = OFFLINE_HTML.format(title=html.escape(str(title)), clips=clip_items, frames=frame_items)
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as archive:
        video = folder / "teaching-video.mp4"
        if video.is_file():
            archive.write(video, "teaching-video.mp4")
        srt = folder / "subtitles.srt"
        if srt.is_file():
            archive.write(srt, "subtitles.srt")
        for clip in clips:
            archive.write(clip, f"clips/{clip.name}")
        for frame in frames:
            if frame.is_file():
                archive.write(frame, f"frames/{frame.name}")
        archive.writestr("index.html", offline)
        archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        if (folder / "script.json").is_file():
            archive.write(folder / "script.json", "script.json")
    return out_path


def build_export(kind: str, folder: Path, job: dict[str, Any]) -> dict[str, Any]:
    manifest_path = folder / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError("manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    title = str(job.get("title") or job.get("topic") or "教学视频")
    exports = folder / "exports"
    exports.mkdir(parents=True, exist_ok=True)
    if kind == "pptx":
        plan = _scene_plan(folder, job, manifest)
        path = exports / f"teaching-video-{job['job_id'][-8:]}.pptx"
        build_pptx(folder, title, plan, path)
    elif kind == "bundle":
        path = build_bundle(folder, job, manifest)
    else:
        raise ValueError("unsupported export kind")
    return {"kind": kind, "filename": path.name, "bytes": path.stat().st_size, "path": str(path)}
