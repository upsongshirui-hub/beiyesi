"""视频生成的教师端接口（T5.7 落地）。

在这之前，视频**只有引擎、没有门**：能力真跑通过（1.2MB 真 mp4、37.7 秒、内容寻址入媒体层），
但契约里没有任何视频接口，教师端也没有入口 —— 也就是"能跑但不能用"。

本模块保留教材范围内的 Wan 素材接口。独立教学视频由 video_authoring 提供，
以教师需求为输入，不要求教材或讲解演示。平台调百炼生成、下载、
存进媒体层，回一个**同源地址**；地址与讲解音频同形，学生端已能播（发布时由
`_sections(..., media_base=...)` 把块的 `media_digest` 拼成学生侧地址）。

三条刻意的边界：

* **教师按需触发**：没有定时、没有批量、没有自动重试（每次都是真花钱）；
* **成本如实回传**：返回里带 `usage`/`elapsed_ms`/`model`，教师和用量记录都能看到；
* **失败不静默**：桥/工具/下载任何一环失败都返回明确错误码与原因（与 OCR 通道一致）。
"""
from __future__ import annotations
from .model_providers import text_provider

import json
import asyncio
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from .core import AppError, get_db, require_roles
from .video import generate_video, video_status

router = APIRouter(tags=["教材与 QMD"])


class VideoRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["knowledge", "direction"] = Field(
        default="knowledge",
        description="knowledge=按课件知识点（默认）；direction=教师补充方向，平台先做内容规划再生成")
    direction: str | None = Field(default=None, max_length=1200,
                                  description="教师希望突出的制作方向（mode=direction 时使用）")
    prompt: str | None = Field(default=None, max_length=1200,
                               description="视频内容描述；不填则按所选小节自动拟一个教学片头")
    section_block_id: str | None = Field(default=None, max_length=120,
                                         description="可选：以某个小节的标题与正文为素材")
    size: str | None = Field(default=None, max_length=32)


def _store(request: Request):
    store = getattr(request.app.state, "media_store", None)
    if store is None:  # pragma: no cover - create_app 一定会挂上
        raise AppError(503, "MEDIA_STORE_MISSING", "媒体层未初始化")
    return store


def _source(request: Request, source_id: str, actor):
    qmd_store = getattr(request.app.state, "qmd_store", None)
    if qmd_store is None:  # pragma: no cover
        raise AppError(503, "QMD_STORE_MISSING", "教材存储未初始化")
    item = qmd_store.owned(source_id, actor)
    if not item:
        raise AppError(404, "SOURCE_NOT_FOUND", "找不到这份教材")
    return item


def _compose_prompt(item: dict[str, Any], body: VideoRequest) -> str:
    """不填 prompt 时，按教材与小节自动拟一个**教学片头**式的描述。

    刻意不把整段正文塞进提示词：视频模型对长文本不敏感，堆字反而更容易跑偏；
    这里只要"主题 + 风格 + 不要文字堆砌"。
    """
    if body.prompt and body.prompt.strip():
        return body.prompt.strip()[:1200]
    qmd = item.get("qmd") or item.get("confirmed_qmd")
    document = qmd.model_dump(mode="json") if hasattr(qmd, "model_dump") else (qmd or {})
    title = str(document.get("chapter_title") or document.get("course_title") or
                getattr(item.get("source"), "filename", "") or "").strip()
    section = ""
    if body.section_block_id:
        for block in document.get("blocks") or []:
            if str(block.get("block_id")) == body.section_block_id:
                section = str(block.get("content") or "")[:60]
                break
    topic = " ".join(part for part in (title, section) if part) or "本课主题"
    return f"教学片头动画：{topic}。风格简洁专业，以概念示意图与数据曲线为主，避免堆砌文字。"


def _gpt_for(request: Request):
    """取文本模型做内容规划（与讲解同一条路径；测试用 app.state.video_gpt 替换，不联网）。"""
    provider = getattr(request.app.state, "video_gpt", None)
    if provider is not None:
        return provider
    from .qmd import OpenAIProvider

    settings = request.app.state.settings
    return text_provider(settings)


DIRECTION_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["description"],
    "properties": {"description": {"type": "string", "maxLength": 1200},
                   "knowledge_points": {"type": "array", "items": {"type": "string"}},
                   "shot_plan": {"type": "array", "items": {"type": "string"}}},
}


async def _plan_direction(request: Request, item: dict[str, Any], direction: str, section: str) -> dict:
    """把"老师的制作方向 + 本课件知识点"变成一段可用的视频描述。

    ⚠️ **如实说明**：平台目前**没有联网检索能力**（`tools/mcp` 里只有 OCR / 视频 / 契约服务），
    所以这一步是"**结合本课件 + 模型已有知识**"的内容规划，**不是**联网资料搜集。
    接入检索工具后只需在这里先取资料再规划，界面文案同步改即可。
    """
    provider = _gpt_for(request)
    system = ("你是教学视频的策划。只输出 JSON。不得编造具体数据、机构名或统计口径；"
              "方向里涉及你不确定的事实时，写成概念性表达，不要给具体数字。")
    user = json.dumps({"课件": _compose_prompt(item, VideoRequest()),
                       "小节内容": section[:4000], "老师方向": direction,
                       "要求": "description 给视频模型用（中文、≤300字、风格简洁专业、避免堆砌文字）；"
                               "knowledge_points 本节知识点最多 5 条；shot_plan 镜头要点最多 5 条"},
                      ensure_ascii=False)
    try:
        result = await provider.generate_json(system=system, user=user, schema=DIRECTION_SCHEMA,
                                              task="video_direction_plan")
    except Exception:
        # 规划失败不该让教师白等：退回"方向 + 主题"的朴素描述，并如实标注
        return {"description": f"教学动画：{direction}。结合本课件主题，风格简洁专业。",
                "planned": False, "notice": "内容规划未成功，已用你的方向直接拟描述。"}
    description = str(result.get("description") or "").strip()
    if not description:
        return {"description": f"教学动画：{direction}。风格简洁专业。", "planned": False,
                "notice": "内容规划返回为空，已用你的方向直接拟描述。"}
    return {"description": description[:1200], "planned": True,
            "knowledge_points": [str(value)[:80] for value in (result.get("knowledge_points") or [])][:5],
            "shot_plan": [str(value)[:120] for value in (result.get("shot_plan") or [])][:5]}


@router.get("/source-documents/{source_id}/video-capability")
def read_video_capability(source_id: str, request: Request,
                          actor=Depends(require_roles("teacher", "admin"))):
    """教师点之前先知道"能不能做、要花多久、要不要钱"。"""
    _source(request, source_id, actor)
    settings = request.app.state.settings
    status = video_status(settings)
    from .teaching_video import capability
    status["teaching_video"] = capability()
    status["trigger_hint"] = "由教师按需触发；每次都会真实计费，通常数十秒到数分钟"
    return status


@router.post("/source-documents/{source_id}/videos")
async def create_video(source_id: str, body: VideoRequest, request: Request,
                       actor=Depends(require_roles("teacher", "admin")), db=Depends(get_db)):
    """生成一段教学视频并存进媒体层。**这是会产生真实费用的调用。**

    两种制作方式：`knowledge`（默认，按所选小节的知识点自动拟描述）；
    `direction`（老师补充方向 → 平台**先做内容规划** → 再生成，见 `_plan_direction` 的边界说明）。
    """
    item = _source(request, source_id, actor)
    settings = request.app.state.settings
    plan: dict[str, Any] = {}
    db.commit()  # Remote planning/rendering must not hold the auth write lock.
    from .budget import paid_operation
    with paid_operation(request, actor, action="视频生成", source_id=source_id):
        if body.mode == "direction" or (body.direction or "").strip():
            direction = (body.direction or body.prompt or "").strip()
            if not direction:
                raise AppError(422, "VIDEO_DIRECTION_REQUIRED", "「补充制作方向」需要先写一句方向")
            plan = await _plan_direction(request, item, direction, _compose_prompt(item, body))
            prompt = plan["description"]
        else:
            prompt = _compose_prompt(item, body)
        saved = await asyncio.to_thread(generate_video, prompt, media_store=_store(request), source_document_id=source_id,
                               size=body.size, settings=settings)
    return {"source_document_id": source_id, "prompt": prompt, "mode": body.mode,
            # 让调用方与界面都能看到"这一步到底做了什么、有没有联网"
            "plan": {**plan, "network_search": False},
            **saved,
            "note": "视频为可选出口；不生成视频不影响发布（§2.9 F1）"}


def attach_video(app) -> None:
    app.include_router(router, prefix="/api/v1")
    from .teaching_video import router as teaching_video_router
    app.include_router(teaching_video_router,prefix="/api/v1")
    from .video_authoring import router as video_authoring_router
    app.include_router(video_authoring_router,prefix="/api/v1")
    # 远程视频 job 化（P1）：202 + job，断线可续查，绝不重复提交
    from .remote_video import router as remote_video_router
    app.include_router(remote_video_router, prefix="/api/v1")
