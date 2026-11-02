"""Export a saved draft with the same controlled renderer as teacher preview."""
from __future__ import annotations

import base64
import json
import mimetypes
import re
from pathlib import Path
from zipfile import ZipFile

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response

from .core import AppError, require_roles
from .lesson_context import prerequisite_blocks
from .qmd import _settings_store

router = APIRouter(tags=["教材与 QMD"])
ROOT = Path(__file__).resolve().parents[2]

# 两种导出**各自可用、不互相迁就**（T6.4 / §2.9 F3）：
# - student：学生版，带讲解与互动；**如实标注联网依赖**（讲解音频需要联网）。
# - archive：教师存档版，轻量、不含音频、不加载讲解播放器，但保留讲稿文本。
EXPORT_PROFILES = ("student", "archive")


def _export_narrations(request: Request, actor, source_id: str) -> list[dict]:
    """导出用的讲解清单：与发布会发出去的一致（只含已确认讲解）。"""
    from .course_publication import _narration_records
    return [{"section_block_id": record.get("section_block_id"),
             "section_title": record.get("section_title", ""),
             "narration_id": record["id"], "scenes": record.get("scenes", [])}
            for record in _narration_records(request, actor, source_id)]


def export_html(item, *, profile: str = "archive", narrations: list[dict] | None = None,
                narration_audio_base: str = ""):
    qmd = item.get("qmd")
    if qmd is None:
        raise AppError(409, "QMD_REQUIRED", "请先完成 QMD 生成")
    source = item["source"]
    narrations = narrations or []
    state = {"chapterTitle": qmd.chapter_title, "courseTitle": qmd.course_title,
             "blocks": qmd.model_dump(mode="json")["blocks"],
             "resources": (item.get("resources") or {}).get("resources", []),
             "learningObjectives": qmd.learning_objectives,
             "sourceDocumentId": source.source_document_id}
    if profile == "student":
        # 只有学生版带讲解数据。存档版不带——旧实现两者都不带却仍内嵌播放器，
        # 结果是"既没有讲解，也不会报错"。
        state["narrations"] = narrations
        state["narrationAudioBase"] = narration_audio_base
    prerequisites = (item["preview_prerequisite_blocks"] if "preview_prerequisite_blocks" in item
                     else prerequisite_blocks(item))
    if prerequisites:
        state["prerequisiteBlocks"] = [block.model_dump(mode="json") for block in prerequisites]
    # Only embed referenced, locally stored raster assets. No external fetches.
    references = set()
    def collect(value):
        if isinstance(value, dict):
            for ref in value.get("image_refs", []):
                asset = ref.get("asset_path")
                if not ref.get("external") and isinstance(asset, str) and asset.startswith("word/media/") and ".." not in Path(asset).parts:
                    references.add(asset)
            for child in value.values():
                collect(child)
        elif isinstance(value, list):
            for child in value:
                collect(child)
    collect(source.model_dump(mode="json"))
    assets = {}
    original = Path(item["path"])
    converted = original.with_suffix(".docx")
    archive_path = converted if converted.is_file() else original
    if references:
        with ZipFile(archive_path) as archive:
            for asset in sorted(references):
                mime = mimetypes.guess_type(asset)[0]
                if mime in {"image/png", "image/jpeg", "image/gif", "image/webp"} and asset in archive.namelist():
                    assets[asset] = "data:" + mime + ";base64," + base64.b64encode(archive.read(asset)).decode("ascii")
    # QMD text never becomes executable code. JSON escapes HTML delimiters so
    # even an original textbook example containing </script> remains data.
    def script_json(value):
        return json.dumps(value, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    renderer_files = ["lesson-python.js", "lesson-interactions.js"]
    style_files = ["teacher.css"]
    if profile == "student":
        renderer_files.append("narration-player.js")
        style_files.append("narration.css")
    renderer_files.append("lesson-preview.js")
    renderer = "\n".join((ROOT / "web" / filename).read_text(encoding="utf-8") for filename in renderer_files)
    renderer = "\n".join(line for line in renderer.splitlines() if not line.startswith("import ")).replace("export function ", "function ")
    # Source includes template strings containing script end tags; escape these
    # too, otherwise the browser terminates the enclosing export script early.
    renderer = renderer.replace("</script", "<\\/script")
    stylesheet = "\n".join((ROOT / "web" / name).read_text(encoding="utf-8") for name in style_files)
    # Export must render the same LaTeX as the platform, without external font requests.
    katex_dir = ROOT / "web/vendor/katex"
    katex_css = (katex_dir / "katex.min.css").read_text(encoding="utf-8")
    # The vendored distribution intentionally keeps modern WOFF2 fonts only.
    katex_css = re.sub(r',url\(fonts/[^)]+\.(?:woff|ttf)\) format\("(?:woff|truetype)"\)', '', katex_css)
    def embed_math_font(match):
        name = match.group(1)
        path = katex_dir / "fonts" / name
        mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
        return "url(data:" + mime + ";base64," + base64.b64encode(path.read_bytes()).decode("ascii") + ")"
    katex_css = re.sub(r"url\(fonts/([A-Za-z0-9_.-]+)\)", embed_math_font, katex_css)
    stylesheet += "\n" + katex_css
    math_runtime = (katex_dir / "katex.min.js").read_text(encoding="utf-8").replace("</script", "<\\/script")
    renderer = math_runtime + "\n" + renderer
    plot_font = base64.b64encode((ROOT / "web/fonts/JinkeCJK-Regular.otf").read_bytes()).decode("ascii")
    plot_font_license = (ROOT / "web/fonts/OFL-NotoSansCJK.txt").read_text(encoding="utf-8")
    title = qmd.chapter_title or source.filename
    local_check = item.get("dry_run") or "local-deterministic" in item.get("providers", {}).values() or any(
        "本地" in str(warning) for warning in (item.get("resources") or {}).get("warnings", []))
    banner = '<aside style="padding:14px;text-align:center;background:#fff1cc;color:#45391e">本地结构验收产物：尚未完成整章 AI 生成。</aside>' if local_check else ''
    evidence = (item.get("resources") or {}).get("generation_evidence") or {}
    if evidence.get("review_draft") or (evidence.get("final_review_report") or {}).get("verdict") in {"revise", "reject"}:
        banner += '<aside style="padding:14px;text-align:center;background:#fff1cc;color:#45391e">待审核草稿：自动审核尚未通过，供教师预览和校订。</aside>'
    elif (evidence.get("teacher_changes") or {}).get("requires_review"):
        banner += '<aside style="padding:14px;text-align:center;background:#fff1cc;color:#45391e">教师已修改：历史审核不代表当前版本，请重新检查相关内容和实验。</aside>'
    import html
    # 两种导出各自的抬头：把"这是什么版本、哪些需要联网"说清楚（T6.4 / §2.9 F3）。
    banner = (
        '<aside style="padding:14px;text-align:center;background:#e8f0ff;color:#1c3354">'
        f'学生版 · 含 {len(narrations)} 段智慧讲解与互动内容。<strong>讲解音频需要联网播放</strong>；'
        '互动演示、公式与讲稿字幕可离线查看。</aside>' if profile == "student" else
        '<aside style="padding:14px;text-align:center;background:#eef0ee;color:#33403a">'
        '教师存档版 · 轻量，不含音频与讲解播放器；已确认讲解的讲稿文本附在文末。</aside>') + banner
    # 存档版把讲稿作为**文本**留下：不带音频，但内容不丢。
    appendix = ""
    if profile == "archive" and narrations:
        blocks_html = []
        for row in narrations:
            sentences = [str(sentence.get("caption") or sentence.get("speak") or "")
                         for scene in row.get("scenes") or []
                         for sentence in scene.get("sentences") or []]
            text = " ".join(part for part in sentences if part)
            blocks_html.append(f'<section><h3>{html.escape(str(row.get("section_title") or ""))}</h3>'
                               f'<p>{html.escape(text)}</p></section>')
        appendix = ('<section class="archive-narration"><h2>智慧讲解脚本（存档）</h2>'
                    '<p>教师存档版不含音频；以下为已确认讲解的讲稿文本。</p>'
                    + "".join(blocks_html) + "</section>")
    return f'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)} · 教师预览</title>
<style>{stylesheet}
html,body{{margin:0;height:100%;overflow:hidden;background:#f6f4ed}}body{{display:flex;flex-direction:column}}body>aside{{flex:none}}.lesson-preview{{flex:1;height:auto;min-height:0;max-height:none;width:100%}}.lesson-preview main{{min-width:0}}
</style></head><body><noscript>此互动教材需要浏览器启用 JavaScript。</noscript>
<script>
{renderer}
const state={script_json(state)};
const embeddedAssets={script_json(assets)};
// Embedded derivative of Noto Sans CJK SC, licensed under SIL OFL 1.1.
const notebookFontLicense={script_json(plot_font_license)};
setNotebookFontData({script_json(plot_font)});
document.body.innerHTML={script_json(banner)}+renderLessonPreview(state)+{script_json(appendix)};
document.querySelectorAll('.lesson-figure img').forEach(img=>{{
 const encoded=img.getAttribute('src').split('/media/').slice(1).join('/media/');
 const asset=decodeURIComponent(encoded);
 if(embeddedAssets[asset])img.src=embeddedAssets[asset];
 else {{const note=document.createElement('p');note.textContent='此图需在平台中核对原始附件';img.replaceWith(note);}}
}});
mountLessonPreview(document.body,state.resources);
</script></body></html>'''


@router.get("/source-documents/{source_id}/export-html")
def download_html(source_id: str, request: Request, profile: str = "archive",
                  actor=Depends(require_roles("teacher", "admin"))):
    """导出两种版本之一（T6.4）：`student` 学生版 / `archive` 教师存档版。

    默认 `archive`：不明说就**不**往离线包里塞讲解播放器——旧实现两者都不带却仍内嵌
    播放器，结果"既没有讲解，也不会报错"。
    """
    if profile not in EXPORT_PROFILES:
        raise AppError(422, "UNKNOWN_EXPORT_PROFILE", "不支持的导出类型",
                       {"profiles": list(EXPORT_PROFILES)})
    item = _settings_store(request).owned(source_id, actor)
    narrations = _export_narrations(request, actor, source_id)
    content = export_html(item, profile=profile, narrations=narrations,
                          narration_audio_base=f"/api/v1/source-documents/{source_id}/narration-audio/")
    return Response(content, media_type="text/html", headers={
        "Content-Disposition": f'attachment; filename="{source_id}-{profile}.html"',
        "Cache-Control": "no-store"})
