"""智能助教接口。挂载在 /api/v1 下，复用平台的登录、CSRF、课程授权。

GET  /ai-zhujiao/status                    可用的大模型与语音（不含密钥）
POST /courses/{course_id}/ai-zhujiao?scene= 答疑 / 拓展 / 讲解（text/event-stream）
POST /ai-zhujiao/tts                       服务端语音合成，返回同源音频
"""
from __future__ import annotations

import asyncio
from contextlib import suppress
from datetime import timedelta
import json

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import case, or_
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.core import AppError, current_member, get_db, require_roles
from app.courses import authorized_course
from app.models import AuthThrottle, utcnow
from xueyuan import dsh
from app.security import digest

from . import yuyin
from .bianjie import BoundedTutor
from .moxing import CompatibleCompletion, ZhujiaoFailure
from .peizhi import ZhujiaoSettings

router = APIRouter(tags=['智能助教'])


def event_response(events):
    content = ''.join('data: ' + json.dumps(event, ensure_ascii=False) + '\n\n' for event in events)
    return Response(content, media_type='text/event-stream', headers={'Cache-Control': 'no-store', 'X-Accel-Buffering': 'no'})


def sse(event: dict) -> str:
    return 'data: ' + json.dumps(event, ensure_ascii=False) + '\n\n'


def progressive_requested(request) -> bool:
    """客户端明确要 text/event-stream 时才走渐进式（问题清单 P0-11）。

    这样旧的同步客户端/测试仍拿到“一次性、先授权后出内容”的响应，
    真实学生端（jiekou.ts 逐块读 SSE）则立刻拿到响应头与心跳。
    """
    accept = (request.headers.get('accept') or '').lower()
    return 'text/event-stream' in accept


async def stream_answer(request, tutor, lesson, payload, reauthorize):
    """渐进式 SSE：先占住连接、发心跳，再校验授权，最后逐事件 flush。

    授权时序保持不变：生成期间账号/会话/课件被撤回时，**先报错、不吐任何答案内容**。
    逐事件 flush 让前端在第一个 delta 到达时就能渲染，而不是等整段组装完。
    """
    yield ': connected\n\n'
    # 先告诉前端“在思考”，mood 用中性值，最终 meta 会带上真实 mood/provider。
    yield sse({'type': 'meta', 'mood': 'thinking', 'mode': payload.get('mode') or 'auto', 'provider': ''})
    # 只报告阶段，不将草稿或引文交给客户端。旧的注入式 tutor 保持双参数协议。
    reviewing = asyncio.get_running_loop().create_future()
    options = {'on_review': lambda: reviewing.set_result(None)} if isinstance(tutor, BoundedTutor) else {}
    task = asyncio.create_task(tutor.answer(lesson, payload, **options))
    waiting = {task, reviewing}
    try:
        while not task.done():
            ready, _ = await asyncio.wait(waiting, timeout=5, return_when=asyncio.FIRST_COMPLETED)
            if await request.is_disconnected():
                raise AppError(499, 'REQUEST_CANCELLED', '提问已取消。')
            if reviewing in ready and not task.done():
                waiting.remove(reviewing)
                yield sse({'type': 'progress', 'stage': 'review'})
            elif not task.done():
                yield ': keep-alive\n\n'
        try:
            events = await task
        except ZhujiaoFailure as failure:
            yield sse({'type': 'error', 'message': failure.message})
            return
        except AppError as error:
            yield sse({'type': 'error', 'message': error.message})
            return
        except Exception:
            yield sse({'type': 'error', 'message': '智能助教暂时不可用，请稍后重试。'})
            return
        # 生成期间权限可能被撤回：出任何内容前重新校验（与同步路径同一规则）。
        try:
            checked = reauthorize()
            if asyncio.iscoroutine(checked):
                await checked
        except AppError as error:
            yield sse({'type': 'error', 'message': error.message})
            return
        for event in events:
            yield sse(event)
    finally:
        reviewing.cancel()
        task.cancel()
        with suppress(asyncio.CancelledError, Exception):
            await task


async def answer_until_disconnect(request, tutor, lesson, payload):
    task = asyncio.create_task(tutor.answer(lesson, payload))
    try:
        while not task.done():
            await asyncio.wait({task}, timeout=0.25)
            if await request.is_disconnected():
                raise AppError(499, 'REQUEST_CANCELLED', '提问已取消。')
        return await task
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError, Exception):
            await task


class SpeechRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    text: str = Field(min_length=1, max_length=2000)
    provider: str = Field(min_length=1, max_length=20)
    character: str = Field(default='male', pattern='^(male|female)$')
    rate: float = Field(default=1.0, ge=0.5, le=2.0)


def throttle(db, actor, bucket: str, limit: int):
    key = digest('ai-zhujiao:' + bucket + ':' + actor.tenant_id + ':' + actor.id)
    if limit <= 0:
        raise AppError(429, 'AI_ZHUJIAO_RATE_LIMIT', '操作较频繁，请稍等一分钟再试。')
    now = utcnow()
    expired = AuthThrottle.window_started_at < now - timedelta(minutes=1)
    # The admission test and increment must share one database write. Separate
    # reads let concurrent questions/TTS consume a provider slot with lost counts.
    insert = postgres_insert if db.get_bind().dialect.name == 'postgresql' else sqlite_insert
    statement = insert(AuthThrottle).values(key=key, attempts=1, window_started_at=now)
    statement = statement.on_conflict_do_update(
        index_elements=[AuthThrottle.key],
        set_={
            'attempts': case((expired, 1), else_=AuthThrottle.attempts + 1),
            'window_started_at': case((expired, now), else_=AuthThrottle.window_started_at),
        },
        where=or_(expired, AuthThrottle.attempts < limit),
    ).returning(AuthThrottle.key)
    if db.execute(statement).scalar_one_or_none() is None:
        db.rollback()
        raise AppError(429, 'AI_ZHUJIAO_RATE_LIMIT', '操作较频繁，请稍等一分钟再试。')
    db.commit()


def tutor_for(request: Request) -> BoundedTutor:
    state = request.app.state
    if getattr(state, 'ai_zhujiao', None) is not None:
        return state.ai_zhujiao
    settings: ZhujiaoSettings = state.ai_zhujiao_settings
    if dsh.enabled():
        completion = dsh.Completion(dsh.current(), timeout=settings.llm_timeout)
    else:
        completion = CompatibleCompletion(settings.llm_providers(state.settings), settings.llm_timeout, settings.json_mode)
    return BoundedTutor(completion, review=settings.review, timeout=settings.answer_timeout)


@router.get('/ai-zhujiao/status')
def status(request: Request, actor=Depends(require_roles('student'))):
    settings: ZhujiaoSettings = request.app.state.ai_zhujiao_settings
    if dsh.enabled():
        providers = [dsh.Completion(config)] if (config := dsh.current()) else []
    else:
        providers = settings.llm_providers(request.app.state.settings)
    return {
        'llm': {'ready': bool(providers) or getattr(request.app.state, 'ai_zhujiao', None) is not None,
                'providers': [provider.label for provider in providers]},
        'tts': yuyin.describe(settings),
        'modes': ['auto', 'dayi', 'tuozhan', 'jiangjie'],
    }


@router.post('/courses/{course_id}/ai-zhujiao')
async def ask(course_id: str, scene: str, request: Request, db=Depends(get_db),
              actor=Depends(require_roles('student'))):
    try:
        payload = await request.json()
    except ValueError:
        raise AppError(422, 'INVALID_QUESTION', '提问内容格式不正确。') from None
    if not isinstance(payload, dict):
        raise AppError(422, 'INVALID_QUESTION', '提问内容格式不正确。')
    course = authorized_course(db, actor, course_id, scene, payload.get('version'))
    lesson = course.lesson_json
    throttle(db, actor, 'ask', request.app.state.ai_zhujiao_settings.ask_per_minute)
    tutor = await asyncio.to_thread(tutor_for,request)

    def reauthorize():
        db.expire_all()
        member = current_member(request, db)
        authorized_course(db, member, course_id, scene, payload.get('version'))

    if progressive_requested(request):
        return StreamingResponse(
            stream_answer(request, tutor, lesson, payload, reauthorize),
            media_type='text/event-stream',
            headers={'Cache-Control': 'no-store', 'X-Accel-Buffering': 'no'},
        )
    try:
        events = await answer_until_disconnect(request, tutor, lesson, payload)
    except ZhujiaoFailure as failure:
        raise AppError(failure.status, 'AI_ZHUJIAO_UNAVAILABLE', failure.message) from None
    # 生成期间账号、会话或课件权限可能被撤回：返回前重新校验授权。
    reauthorize()
    return event_response(events)


@router.post('/ai-zhujiao/tts')
async def speech(body: SpeechRequest, request: Request, db=Depends(get_db),
                 actor=Depends(require_roles('student'))):
    settings: ZhujiaoSettings = request.app.state.ai_zhujiao_settings
    throttle(db, actor, 'tts', settings.tts_per_minute)
    try:
        audio, media_type = await yuyin.synthesize(settings, body.provider, body.text, body.character, body.rate,
                                                   getattr(request.app.state, 'ai_zhujiao_transport', None),
                                                   getattr(request.app.state, 'ai_zhujiao_cosyvoice', None))
    except ZhujiaoFailure as failure:
        raise AppError(failure.status, 'AI_ZHUJIAO_TTS_UNAVAILABLE', failure.message) from None
    return Response(audio, media_type=media_type, headers={'Cache-Control': 'no-store'})


def attach(app, settings: ZhujiaoSettings | None = None):
    """在主程序 create_app 中调用一次即可接入智能助教。"""
    app.state.ai_zhujiao_settings = settings or ZhujiaoSettings()
    app.include_router(router, prefix='/api/v1')
    return app
