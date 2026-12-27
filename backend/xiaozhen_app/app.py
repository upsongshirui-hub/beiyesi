"""智商博学小镇 · 集成 FastAPI 子应用工厂。"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Literal
from urllib.parse import unquote

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from xiaozhen_app.jingji import luyou as jingji_mod, scenes, workshops
from xiaozhen_app.shiyan import yinhang as bank_mod
from xiaozhen_app.shiyan.jiaojie import router as handover_router
from xiaozhen_app.shiyan.kafei import juqing as juqing_mod, luyou as kafei_mod
from xiaozhen_app.xiaozhen.yinqing import Town
from xiaozhen_app.xiaozhen.duihua import ECON_NPCS


def _resolve_platform_user(request: Request | WebSocket, session_factory, settings) -> dict:
    empty = {"authenticated": False, "xh": "", "name": "", "role": "", "student_number": "", "locked": False}
    if not session_factory or not settings:
        return empty
    from app.models import AuthSession, TenantMember, utcnow
    from app.portal_sessions import cookie_name as portal_cookie_name
    from app.security import digest

    candidate_names = [
        portal_cookie_name(settings, "student"),
        settings.session_cookie,
        portal_cookie_name(settings, "teacher"),
        portal_cookie_name(settings, "admin"),
    ]
    now = utcnow()
    with session_factory() as db:
        for cookie_name in candidate_names:
            token = (request.cookies.get(cookie_name) or "").strip()
            if not token:
                continue
            session = db.scalar(select(AuthSession).where(
                AuthSession.token_hash == digest(token),
                AuthSession.tenant_id == settings.tenant_id,
                AuthSession.revoked_at.is_(None),
                AuthSession.expires_at > now,
            ))
            if not session:
                continue
            member = db.scalar(select(TenantMember).where(
                TenantMember.id == session.member_id,
                TenantMember.tenant_id == settings.tenant_id,
            ))
            if not member or member.status != "active" or member.user.status != "active" or member.user.must_set_password:
                continue
            if member.role == "student":
                request.state.economy_owner = f"student:{settings.tenant_id}:{member.id}"
            raw_id = (member.student_number or member.user.login_name or member.id[:16] or "").strip()
            sanitized = re.sub(r"[^0-9A-Za-z_-]", "", raw_id)[:32]
            if not sanitized:
                sanitized = re.sub(r"[^0-9A-Za-z_-]", "", member.id)[:32]
            return {
                "authenticated": True,
                "xh": sanitized,
                "name": (member.display_name or "学苑新生").strip()[:12],
                "role": member.role,
                "student_number": (member.student_number or "").strip(),
                "locked": bool(sanitized),
            }
    return empty


class JoinReq(BaseModel):
    name: str = "学苑新生"
    look: int = 0
    student: str = Field(default="", max_length=32)
    resume: str = Field(default="", max_length=128)


class MoveReq(BaseModel):
    pid: str
    i: int
    j: int
    dir: str | None = None


class TalkReq(BaseModel):
    pid: str
    npc: str
    text: str


class PidReq(BaseModel):
    pid: str


class GearReq(PidReq):
    bait: Literal["grain", "shrimp"]


class CastReq(PidReq):
    cast: str = Field(min_length=8, max_length=80)


class FishStart(CastReq):
    i: int
    j: int


class FishEnd(CastReq):
    success: bool


class PickReq(BaseModel):
    pid: str
    fid: str


class ModeReq(BaseModel):
    pid: str
    mode: str


class DebugReq(BaseModel):
    season: Literal["", "spring", "summer", "autumn", "winter"] | None = None
    hour: float | None = Field(default=None, ge=0, lt=24)
    hour_offset: float | None = None
    weather: str | None = None


def create_town_app(assets_root: Path, data_dir: Path, session_factory=None, settings=None) -> tuple[FastAPI, Town]:
    assets_root = Path(assets_root)
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    bank_mod.configure_storage(data_dir)
    kafei_mod.configure_storage(data_dir)
    juqing_mod.configure_storage(data_dir)
    economy_enabled = os.getenv("XZ_JINGJI", "on").lower() != "off"

    town = Town(assets_root, save_dir=data_dir)
    static_dir = assets_root / "frontend" / "static"

    subapp = FastAPI(title="智商博学小镇")
    subapp.state.session_factory = session_factory
    subapp.state.settings = settings
    subapp.state.town = town
    subapp.state.economy_enabled = economy_enabled and bool(session_factory)
    subapp.state.jingji_path = data_dir / "jingji" / "jingji.sqlite3"

    def _clean_xh(raw: object) -> str:
        return re.sub(r"[^0-9A-Za-z_-]", "", str(raw or "").strip())[:32]

    @subapp.middleware("http")
    async def enforce_experiment_ownership(request: Request, call_next):
        root_path = (request.scope.get("root_path") or "").rstrip("/")
        rel_path = request.url.path
        if root_path and rel_path.startswith(root_path):
            rel_path = rel_path[len(root_path):] or "/"

        personal_action = (rel_path.startswith('/api/npc/') and 'pid' in request.query_params) or rel_path.rstrip('/') in {
            '/api/move', '/api/mode', '/api/greet', '/api/talk', '/api/pick',
            '/api/fish/gear', '/api/fish/start', '/api/fish/hook', '/api/fish/end',
        }
        is_private_exp_api = (
            rel_path.startswith("/api/yinhang/")
            or rel_path.startswith("/api/jingji/")
            or (rel_path.startswith("/api/kafei/") and rel_path != "/api/kafei/cards")
        )
        if rel_path.startswith("/api/jingji/") and not economy_enabled:
            return JSONResponse({"detail": "经济服务已关闭。"}, status_code=404, headers={"Cache-Control": "no-store"})
        if rel_path.startswith("/api/jingji/") and not session_factory:
            return JSONResponse({"detail": "需要平台账号。"}, status_code=401)
        if session_factory and (is_private_exp_api or personal_action):
            platform = await run_in_threadpool(_resolve_platform_user, request, session_factory, settings)
            owner_xh = _clean_xh(platform.get("xh"))
            if not platform.get("authenticated") or not owner_xh:
                return JSONResponse(
                    {"detail": "请先登录智商博学平台后再访问实验存档。"},
                    status_code=401,
                    headers={"Cache-Control": "no-store"},
                )

            if personal_action:
                request.state.map_owner = getattr(request.state, 'economy_owner', None) or 'student:' + owner_xh
            requested_ids: list[str] = []
            if rel_path.startswith("/api/jingji/"):
                origin = request.headers.get("origin", "").rstrip("/")
                if (platform["role"] != "student" or request.headers.get("sec-fetch-site") == "cross-site"
                        or (origin and origin not in settings.allowed_origins)):
                    return JSONResponse({"detail": "仅限本人学生账号访问。"}, status_code=403)
                request.state.platform_xh = owner_xh
            if rel_path.startswith("/api/yinhang/"):
                seg = unquote(rel_path[len("/api/yinhang/"):].split("/", 1)[0]).strip()
                if seg:
                    requested_ids.append(seg)
            for key in ("xh", "xuehao"):
                val = (request.query_params.get(key) or "").strip()
                if val:
                    requested_ids.append(val)
            if request.method in {"POST", "PUT", "PATCH"}:
                ctype = (request.headers.get("content-type") or "").lower()
                if "application/json" in ctype:
                    try:
                        raw_body = await request.body()
                    except ClientDisconnect:
                        # 学生快速关闭浮窗时，浏览器可能在请求体到齐前取消，不进入业务层。
                        return Response(status_code=499)
                    if raw_body:
                        try:
                            payload = json.loads(raw_body)
                        except ValueError:
                            payload = None
                        if isinstance(payload, dict):
                            for key in ("xh", "xuehao"):
                                if key in payload and payload[key] is not None:
                                    val = str(payload[key]).strip()
                                    if val:
                                        requested_ids.append(val)

            role = platform.get("role")
            for req_id in requested_ids:
                if _clean_xh(req_id) != owner_xh or req_id != owner_xh:
                    if role == "student" or request.method != "GET":
                        return JSONResponse(
                            {"detail": "无权访问或修改其他学生的实验存档。"},
                            status_code=403,
                            headers={"Cache-Control": "no-store"},
                        )

        response = await call_next(request)
        if rel_path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    subapp.mount("/static", StaticFiles(directory=static_dir), name="static")
    subapp.include_router(kafei_mod.router)
    subapp.include_router(juqing_mod.router)
    subapp.include_router(bank_mod.router)
    if economy_enabled:
        subapp.include_router(jingji_mod.router)
        subapp.include_router(workshops.router)
        subapp.include_router(scenes.router)
    subapp.include_router(handover_router)

    def _p(pid: str, request: Request):
        p = town.players.get(pid)
        if not p:
            raise HTTPException(404, "玩家不存在，请刷新页面")
        if session_factory and (p.economy_owner or p.owner) != getattr(request.state, 'map_owner', None):
            raise HTTPException(403, '请使用自己的小镇角色。')
        return p

    @subapp.get("/")
    def index():
        full_map = all((static_dir / "assets" / name).is_dir() for name in ("ground", "sprites", "chars", "ui"))
        page = "index.html" if full_map else "experiments.html"
        return FileResponse(assets_root / "frontend" / page)

    @subapp.get("/api/me")
    def me(request: Request):
        user = _resolve_platform_user(request, session_factory, settings)
        return {**user, "jingji": economy_enabled and user["role"] == "student"}

    @subapp.get("/api/info")
    def info():
        return dict(
            clock=town.clock.snapshot(),
            llm=town.llm.status(),
            looks=town.player_looks,
            buildings=list(town.world.buildings.values()),
            npcs=[dict(id=n.id, name=n.name, job=n.d["job"]) for n in town.npcs.values()],
        )

    @subapp.post("/api/join")
    async def join(r: JoinReq, request: Request):
        platform = _resolve_platform_user(request, session_factory, settings)
        if session_factory and not platform.get("authenticated"):
            raise HTTPException(401, "请先登录智商博学平台后再进入智商博学小镇。")
        name = (r.name or "").strip()[:12] or platform.get("name") or "学苑新生"
        if platform.get("authenticated") and platform.get("xh"):
            student = platform["xh"]
        else:
            student = (r.student or "").strip() or ""
        p = town.join(name, r.look, student, r.resume)
        p.economy_owner = getattr(request.state, "economy_owner", None)
        return dict(
            player={**p.view(), "id": p.id, "public_id": p.public_id},
            look_idx=p.look_idx,
            resume=p.resume,
            **p.bag(),
        )

    @subapp.post("/api/move")
    async def move(r: MoveReq, request: Request):
        p = _p(r.pid, request)
        town.move_player(p, r.i, r.j, r.dir)
        return dict(ok=True, i=p.i, j=p.j)

    @subapp.post("/api/mode")
    async def mode(r: ModeReq, request: Request):
        p = _p(r.pid, request)
        p.mode = "roam" if r.mode == "roam" else "guide"
        return dict(mode=p.mode)

    @subapp.get("/api/npc/{nid}")
    def npc_detail(nid: str, request: Request, pid: str = ""):
        n = town.npcs.get(nid)
        if not n:
            raise HTTPException(404)
        if pid:
            n = town.personal_npc(_p(pid, request), nid)
        return n.detail(town.clock)

    @subapp.post("/api/greet")
    def greet(r: TalkReq, request: Request):
        p = _p(r.pid, request)
        n = town.npcs.get(r.npc)
        if not n:
            raise HTTPException(404, "找不到这位居民")
        if n.indoors or abs(n.i - p.i) + abs(n.j - p.j) > 3:
            raise HTTPException(409, "居民已经离开了这里，请再靠近一些")
        return town.greet(p, r.npc)

    @subapp.post("/api/talk")
    async def talk(r: TalkReq, request: Request):
        p = _p(r.pid, request)
        if r.npc not in town.npcs:
            raise HTTPException(404)
        econ = None
        if economy_enabled and r.npc in ECON_NPCS and p.economy_owner:
            econ = await run_in_threadpool(jingji_mod.private_quote, request, r.npc)
        reply = await town.talk(p, r.npc, r.text.strip()[:200], econ)
        return dict(reply=reply)

    @subapp.post("/api/fish/gear")
    async def fish_gear(r: GearReq, request: Request):
        return town.equip(_p(r.pid, request), r.bait)

    @subapp.post("/api/fish/start")
    async def fish_start(r: FishStart, request: Request):
        return town.fish_start(_p(r.pid, request), r.cast, r.i, r.j)

    @subapp.post("/api/fish/hook")
    async def fish_hook(r: CastReq, request: Request):
        return town.fish_hook(_p(r.pid, request), r.cast)

    @subapp.post("/api/fish/end")
    async def fish_end(r: FishEnd, request: Request):
        return town.fish_finish(_p(r.pid, request), r.cast, r.success)

    @subapp.post("/api/pick")
    async def pick(r: PickReq, request: Request):
        return town.pick(_p(r.pid, request), r.fid)

    @subapp.get("/api/feed")
    def feed():
        return town.feed[::-1]

    @subapp.get("/api/path")
    def path(si: int, sj: int, ti: int, tj: int):
        return town.world.path((si, sj), (ti, tj))

    @subapp.post("/api/debug")
    def debug(r: DebugReq, request: Request):
        """演示用：锁定季节（spring/summer/autumn/winter，空串=自动轮换）、时间偏移、天气。"""
        if session_factory:
            platform = _resolve_platform_user(request, session_factory, settings)
            if not platform.get("authenticated") or platform.get("role") not in {"admin", "teacher"}:
                raise HTTPException(403, "仅教师或管理员可调节小镇演示时钟。")
        if r.season is not None:
            town.clock.season_lock = r.season or None
        if r.hour_offset is not None:
            town.clock.hour_offset = r.hour_offset
        if r.hour is not None:
            town.clock.set_hour(r.hour)
        if r.weather is not None:
            town.clock.weather_lock = r.weather or None
        return town.clock.snapshot()

    @subapp.websocket("/ws")
    async def ws(sock: WebSocket):
        if session_factory:
            user = await run_in_threadpool(_resolve_platform_user, sock, session_factory, settings)
            if not user.get('authenticated'):
                await sock.close(code=1008)
                return
            sock.state.map_owner = getattr(sock.state, 'economy_owner', None) or 'student:' + user['xh']
        await sock.accept()
        town.listeners.add(sock)
        try:
            while True:
                await sock.receive_text()
        except WebSocketDisconnect:
            pass
        finally:
            town.listeners.discard(sock)

    return subapp, town


if __name__ == "__main__":
    import uvicorn

    root = Path(__file__).resolve().parents[2] / "xiaozhen"
    standalone_app, _ = create_town_app(root, root / "data")
    uvicorn.run(standalone_app, host=os.environ.get("XZ_HOST", "127.0.0.1"), port=int(os.environ.get("XZ_PORT", "8730")))
