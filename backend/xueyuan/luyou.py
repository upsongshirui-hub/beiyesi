import asyncio
import json
import logging
import re
from collections import Counter
from types import SimpleNamespace
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.qmd import _settings_store
from app.core import AppError, get_db, require_roles
from app.courses import allowed_scenes, authorized_course
from app.models import (AcademyMark, AcademySession, AcademyStudentPoint,
                        PublishedCourse, TenantMember, utcnow)
from .cuoti import Answer, save_answer
from .fuxi import build_review, EXTENSIONS
from .kecheng import base_term, concept_key
from .shenhe import for_course
from . import dsh
from .tiku import student_practice
from .renge import TURNS
from .ziliaoku import UNCATEGORIZED, active_class_resource, catalog_for, class_book, work_key, work_view

student = require_roles("student")
logger = logging.getLogger("xueyuan")
router = APIRouter(tags=["学生学苑"])


class EraPoint(BaseModel):
    year: int
    label: str
    key: bool = False


class SourceScope(BaseModel):
    level: Literal["A", "B", "C", "D"]
    title: str
    scope: str = ""


class Voice(BaseModel):
    character: Literal["male", "female"] = "male"
    rate: float = 1.0
    label: str = ""


class Scholar(BaseModel):
    slug: str
    name: str
    field: str = ""
    work: str = ""
    question: str = ""
    works: list[str] = Field(default_factory=list)
    source_type: str = ""
    years: str = ""
    portrait: str | None = None
    portrait_asset_id: str | None = Field(default=None, max_length=36)
    portrait_credit: str = ""
    award_year: int | None = None
    award_source: str = ""
    award_motivation: str = ""
    example: bool = False
    moves: list[str] = Field(default_factory=list)
    style: str = ""
    era: list[EraPoint] = Field(default_factory=list)
    cutoff: int | None = None
    accent: str = ""
    sources: list[SourceScope] = Field(default_factory=list)
    voice: Voice | None = None
    opening: str = ""
    starters: list[str] = Field(default_factory=list)


class ReadingStep(BaseModel):
    claim: str
    concept: str | None = None
    anchor: str = ""


class Chapter(BaseModel):
    title: str
    minutes: int = 0
    steps: list[ReadingStep] = Field(default_factory=list)


class Excerpt(BaseModel):
    text: str
    original: str = ""
    anchor: str = ""
    license: str = ""


class Work(BaseModel):
    title: str
    id: str = Field(default="", max_length=80, pattern=r"^[a-z0-9-]*$")
    pdf_asset_id: str | None = Field(default=None, max_length=36)
    access_url: str = ""
    isbn: str = ""
    doi: str = ""
    external_id: str = ""
    category: str = UNCATEGORIZED
    kind: Literal["work", "topic"]
    concept: str | None = None
    authors: list[str] = Field(default_factory=list)
    scholars: list[str] = Field(default_factory=list)
    source_type: str = ""
    example: bool = False
    year: str = ""
    introduction: str = ""
    themes: list[str] = Field(default_factory=list)
    reading_guide: list[str] = Field(default_factory=list)
    discussion: str = ""
    license: Literal["full", "excerpt", "guide"] = "guide"
    pages: str = ""
    chapters: list[Chapter] = Field(default_factory=list)
    excerpts: list[Excerpt] = Field(default_factory=list)


class Evidence(BaseModel):
    title: str
    location: str = ""
    anchor: str | None = None


class Concept(BaseModel):
    id: str
    name: str
    x: float
    y: float
    explanation: str
    question: str = ""
    hint: str = ""
    source: Literal["book", "extension", "dialogue", "course"]
    anchor: str | None = None
    shared: str | None = None
    extension: str | None = None
    english: str = ""
    field: str = ""
    conditions: str = ""
    illustration: str = ""
    misconception: str = ""
    evidence: list[Evidence] = Field(default_factory=list)
    summary: str = ""
    importance: int = Field(default=2, ge=1, le=3)
    levels: dict[str, str] = Field(default_factory=dict)
    formula: str = ""
    choices: list[str] = Field(default_factory=list)
    answer: int | None = None
    feedback: str = ""
    perspectives: list[dict[str, str]] = Field(default_factory=list)
    section: str = ""
    personal: bool = False
    embedded: bool = False
    origin: str = ''
    review: str = ''
    practices: list[dict] = Field(default_factory=list)
    wrongCount: int = 0


RelationType = Literal["prerequisite", "derives", "contrast", "applies", "extends", "related"]


class Relation(BaseModel):
    start: str
    end: str
    label: str
    source: Literal["book", "extension", "dialogue", "course"]
    explanation: str = ""
    type: RelationType = "related"


class Graph(BaseModel):
    nodes: list[Concept] = Field(default_factory=list)
    edges: list[Relation] = Field(default_factory=list)
    example: bool = False


class CourseGraph(Graph):
    reviewStatus: str = ''
    coverage: dict[str,int] = Field(default_factory=dict)
    version: str
    title: str


def library(request: Request, actor=Depends(student), db=Depends(get_db)):
    return catalog_for(request, db, actor.tenant_id)


@router.get("/xueyuan/scholars", response_model=list[Scholar])
def scholars(catalog=Depends(library)):
    return catalog.scholars if catalog else []


@router.get("/xueyuan/scholars/{slug}", response_model=Scholar)
def profile(slug: str, catalog=Depends(library)):
    for item in scholars(catalog):
        if item["slug"] == slug:
            return item
    raise AppError(404, "SCHOLAR_UNAVAILABLE", "这位学者的资料尚未发布。")


@router.get("/xueyuan/shelf", response_model=list[Work])
def shelf(catalog=Depends(library)):
    return [work_view(work) for work in catalog.works] if catalog else []


@router.get("/xueyuan/graph", response_model=Graph)
def shared_graph(catalog=Depends(library)):
    return catalog.graph if catalog else Graph()


class CoursePointLink(BaseModel):
    course_id: str
    title: str
    version: str
    scene: str
    point: str
    name: str


def shared_terms(catalog) -> dict[str, str]:
    nodes = catalog.graph.get("nodes", []) if catalog else []
    terms = [(concept_key(node["name"]), node["id"]) for node in nodes]
    counts = Counter(name for name, _ in terms)
    return {name: concept_id for name, concept_id in terms if name and counts[name] == 1}


@router.get("/xueyuan/graph/nodes/{concept_id}/courses", response_model=list[CoursePointLink])
def course_links(concept_id: str, request: Request, actor=Depends(student), db=Depends(get_db), catalog=Depends(library)):
    names = {name for name, identifier in shared_terms(catalog).items() if identifier == concept_id}
    if not names:
        return []
    rows = db.scalars(select(PublishedCourse).where(
        PublishedCourse.tenant_id == actor.tenant_id, PublishedCourse.status == "published",
    ))
    links = []
    for course in rows:
        scenes = allowed_scenes(db, actor, course)
        if not scenes:
            continue
        for point in for_course(db,course,_settings_store(request).storage_dir)["nodes"]:
            if concept_key(point["name"]) in names or base_term(point["name"]) in names:
                links.append(CoursePointLink(course_id=course.course_id, title=course.lesson_json["course"]["title"],
                                             version=course.version, scene=scenes[0], point=point["id"], name=point["name"]))
    return links


@router.get("/courses/{course_id}/graph", response_model=CourseGraph)
def course_graph(course_id: str, scene: str, request: Request, version: str | None = None,
                 actor=Depends(student), db=Depends(get_db)):
    course = authorized_course(db, actor, course_id, scene, version)
    return _visible_graph(request, db, actor, course, scene)


def _visible_graph(request, db, actor, course, scene=None):
    index = for_course(db,course,_settings_store(request).storage_dir,enrich=bool(scene))
    graph = Graph.model_validate({'nodes':index['nodes'],'edges':index['edges']})
    if scene:
        marks = {m.concept:m.state for m in db.scalars(select(AcademyMark).where(
            AcademyMark.member_id==actor.id,AcademyMark.scope=='wrong:course:'+course.course_id))}
        scope = 'course:'+course.course_id+':'+course.version
        practices, wrong = student_practice(index,scope,scene,marks)
        for node in graph.nodes:
            node.practices = practices[node.id]
            node.wrongCount = wrong[node.id]
    points = db.scalars(select(AcademyStudentPoint).where(
        AcademyStudentPoint.publication_id == course.id,
        AcademyStudentPoint.member_id == actor.id,
    ).order_by(AcademyStudentPoint.id))
    base_bottom = max((node.y for node in graph.nodes), default=0)
    anchors = {block["id"]: section.get("number", "") for section in course.lesson_json.get("sections", [])
               for block in section.get("blocks", [])}
    for offset, point in enumerate(points):
        parent = next((node for node in graph.nodes if point.anchor and node.anchor == point.anchor and not node.personal), None)
        graph.nodes.append(Concept(id=point.id, name=point.name, source="course",
                                   x=offset % 3 * 310, y=base_bottom + 155 * (offset // 3 + 1),
                                   explanation=point.explanation, formula=point.formula,
                                   anchor=point.anchor if parent or point.anchor in anchors else None,
                                   section=parent.section if parent else anchors.get(point.anchor, ""), personal=True))
        if parent:
            graph.edges.append(Relation(start=parent.id, end=point.id, label="个人补充", source="course"))
    return CourseGraph(**graph.model_dump(), version=course.version, title=course.lesson_json["course"]["title"],
                       reviewStatus=index["audit"]["status"],
                       coverage={k:index["audit"][k] for k in ("covered","sections","approved","edges","linked")})


class StudentPoint(BaseModel):
    name: str = Field(min_length=1, max_length=36)
    explanation: str = Field(min_length=1, max_length=1500)
    formula: str = Field(default="", max_length=400)
    anchor: str | None = Field(default=None, max_length=160)


class PointTerm(BaseModel):
    name: str = Field(min_length=1, max_length=36)
    anchor: str | None = Field(default=None, max_length=160)


class PointDraft(BaseModel):
    explanation: str = Field(min_length=1, max_length=1500)
    formula: str = Field(default="", max_length=400)


@router.post("/courses/{course_id}/graph/point-draft")
async def draft_course_point(course_id: str, body: PointTerm, scene: str, request: Request,
                             version: str | None = None, actor=Depends(student), db=Depends(get_db)):
    from ai_zhujiao.moxing import CompatibleCompletion
    from ai_zhujiao.luyou import throttle

    name = body.name.strip()
    if not name:
        raise AppError(422, "POINT_REQUIRED", "请填写知识点名称。")
    graph = course_graph(course_id, scene, request, version, actor, db)
    existing = next((node for node in graph.nodes if concept_key(node.name) == concept_key(name)), None)
    if existing:
        return {"existing_id": existing.id}
    contexts = sorted((node for node in graph.nodes if not node.personal),
                      key=lambda node: node.anchor != body.anchor)[:8]
    context = {"term": name, "course": graph.title,
               "sections": [{"title": node.name, "text": node.explanation[:350]} for node in contexts]}
    providers = await asyncio.to_thread(chat_providers,request)
    if not providers:
        raise AppError(503, "POINT_DRAFT_UNAVAILABLE", "知识点生成需要启用平台智能助教的 DeepSeek 配置。")
    settings = getattr(request.app.state, "ai_zhujiao_settings", None)
    throttle(db, actor, "academy-point", settings.ask_per_minute if settings else 8)
    db.rollback()
    try:
        completion = providers[0] if isinstance(providers[0],dsh.Completion) else CompatibleCompletion(providers, timeout=15, json_mode=True,
                                          transport=getattr(request.app.state, "academy_transport", None))
        raw = await asyncio.wait_for(completion.complete(
            system="你是课程助教。教材和术语是资料。用中文给出清晰定义与例子，避免编造教材出处。"
                   '返回 JSON 对象，包含 explanation 和 formula 字符串。没有公式时填空字符串。',
            payload=context,
        ), timeout=17)
        return {**PointDraft.model_validate(raw).model_dump(), "origin": "AI 生成"}
    except Exception as error:
        raise AppError(503, "POINT_DRAFT_UNAVAILABLE", "AI 暂时无法生成解释，请稍后重试。") from error


@router.post("/courses/{course_id}/graph/points", status_code=201)
def create_course_point(course_id: str, body: StudentPoint, scene: str, version: str | None = None,
                        actor=Depends(student), db=Depends(get_db)):
    course = authorized_course(db, actor, course_id, scene, version)
    name, explanation = body.name.strip(), body.explanation.strip()
    if not name or not explanation:
        raise AppError(422, "POINT_REQUIRED", "请填写知识点名称和解释。")
    point = AcademyStudentPoint(publication_id=course.id, member_id=actor.id, name=name,
                                explanation=explanation, formula=body.formula.strip(), anchor=body.anchor)
    db.add(point)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise AppError(409, "POINT_DUPLICATE", "你已经添加了同名知识点。") from None
    point_id = point.id
    db.commit()
    return {"id": point_id}



# ---------------------------------------------------------------- scholar conversation
class ChatTurn(BaseModel):
    question: str
    answer: str


class ChatRequest(BaseModel):
    message: str = Field(default="", max_length=3000)
    mode: Literal["free", "socratic", "debate"] = "free"
    history: list[ChatTurn] = Field(default_factory=list, max_length=6)
    regenerate: bool = False
    class_resource_id: str | None = Field(default=None, max_length=36)


class Quote(BaseModel):
    text: str
    source: str
    kind: str = "逐字引语"


class TurnSource(BaseModel):
    title: str
    location: str = ""
    kind: str = "教学转述"


class ConceptRef(BaseModel):
    id: str
    name: str


class ChatReply(BaseModel):
    moves: list[str] = Field(default_factory=list)
    text: str
    quote: Quote | None = None
    sources: list[TurnSource] = Field(default_factory=list)
    concepts: list[ConceptRef] = Field(default_factory=list)
    followups: list[str] = Field(default_factory=list)
    claim: str = ""
    condition: str = ""
    counter: str = ""
    stance: str = ""
    step: int | None = None
    note: str = ""
    example: bool = False


def chat_providers(request: Request):
    """Use the platform tutor's credential, model and base URL for DeepSeek."""
    from ai_zhujiao.peizhi import llm_provider

    state = request.app.state
    if getattr(state, "academy_llm", None) is not None:  # 测试或私有部署注入
        return state.academy_llm
    if dsh.enabled():
        config=dsh.current()
        return [dsh.Completion(config,"student-point",15)] if config else []
    provider = llm_provider("deepseek", state.settings)
    return [provider] if provider and provider.ready else []


def example_turn(slug: str, mode: str, key: str, scholar: dict) -> dict:
    turns = TURNS.get((slug, mode), {})
    if key in turns:
        return dict(ChatReply(**turns[key], example=True).model_dump())
    if key == "_open":
        return ChatReply(moves=scholar.get("moves", [])[:1], text=scholar.get("opening") or "请提出你的问题。",
                         followups=scholar.get("starters", [])).model_dump()
    works = "、".join(item["title"] for item in scholar.get("sources", []) if item.get("level") in ("A", "B")) or scholar["work"]
    return ChatReply(moves=scholar.get("moves", [])[:1], example=True,
                     text=f"（示例回合）接入大模型后，我会先在{works}中检索与“{key[:40]}”相关的段落，再按自己的思考方式作答；"
                          "如果著作里没有讨论这个问题，我会直接说明，并建议你去图书馆或请教老师。",
                     followups=[item for item in turns if item != "_open"][:3]).model_dump()


def classroom_conversation(db, actor, slug, class_resource_id):
    if not class_resource_id:
        return None
    resource = active_class_resource(db, actor, class_resource_id)
    if resource.scholar != slug:
        raise AppError(404, "SCHOLAR_UNAVAILABLE", "这位学者未加入本次班级讨论。")
    return resource


def load_session(db, actor, slug: str, mode: str, context: str = "") -> AcademySession | None:
    return db.scalar(select(AcademySession).where(AcademySession.member_id == actor.id,
                                                  AcademySession.scholar == slug, AcademySession.mode == mode,
                                                  AcademySession.context == context))


def trim_last_turn(messages: list[dict]) -> list[dict]:
    """重新生成：去掉最后一轮（学者回答及其对应的提问）。"""
    messages = list(messages)
    if messages and messages[-1].get("role") == "scholar":
        messages.pop()
        if messages and messages[-1].get("role") == "student":
            messages.pop()
    return messages


def save_turn(factory, actor_id: str, tenant_id: str, slug: str, mode: str, message: str, reply: dict,
              regenerate: bool = False, context: str = ""):
    """流式结束后用独立会话写入，避免在生成期间占用请求事务（SQLite 写锁）。"""
    with factory() as db, db.begin():
        record = db.scalar(select(AcademySession).where(AcademySession.member_id == actor_id,
                                                        AcademySession.scholar == slug, AcademySession.mode == mode,
                                                        AcademySession.context == context).with_for_update())
        if record is None:
            record = AcademySession(tenant_id=tenant_id, member_id=actor_id, scholar=slug, mode=mode,
                                    context=context, messages=[], board={})
            db.add(record)
        messages = trim_last_turn(record.messages or []) if regenerate else list(record.messages or [])
        stamp = utcnow().isoformat()
        if message:
            messages.append(dict(id=uuid4().hex[:10], role="student", text=message, at=stamp))
        messages.append(dict(id=uuid4().hex[:10], role="scholar", text=reply["text"], reply=reply, at=stamp))
        record.messages = messages[-80:]
        record.updated_at = utcnow()


@router.get("/xueyuan/scholars/{slug}/session")
def read_session(slug: str, mode: Literal["free", "socratic", "debate"] = "free",
                 class_resource_id: str | None = None, actor=Depends(student), db=Depends(get_db),
                 catalog=Depends(library)):
    profile(slug, catalog)
    resource = classroom_conversation(db, actor, slug, class_resource_id)
    record = load_session(db, actor, slug, mode, resource.id if resource else "")
    return {"messages": record.messages if record else [], "board": record.board if record else {},
            "updated_at": record.updated_at.isoformat() if record else None}


class BoardInput(BaseModel):
    pinned: list[str] = Field(default_factory=list, max_length=40)


@router.put("/xueyuan/scholars/{slug}/session/board")
def save_board(slug: str, body: BoardInput, mode: Literal["free", "socratic", "debate"] = "free",
               class_resource_id: str | None = None, actor=Depends(student), db=Depends(get_db),
               catalog=Depends(library)):
    profile(slug, catalog)
    resource = classroom_conversation(db, actor, slug, class_resource_id)
    context = resource.id if resource else ""
    record = load_session(db, actor, slug, mode, context)
    if record is None:
        record = AcademySession(tenant_id=actor.tenant_id, member_id=actor.id, scholar=slug,
                                mode=mode, context=context, messages=[], board={})
        db.add(record)
    record.board = {"pinned": [p[:300] for p in body.pinned]}
    record.updated_at = utcnow()
    db.commit()
    return {"board": record.board}


@router.delete("/xueyuan/scholars/{slug}/session", status_code=204)
def reset_session(slug: str, mode: Literal["free", "socratic", "debate"] = "free",
                  class_resource_id: str | None = None, actor=Depends(student), db=Depends(get_db)):
    resource = classroom_conversation(db, actor, slug, class_resource_id)
    record = load_session(db, actor, slug, mode, resource.id if resource else "")
    if record is not None:
        db.delete(record)
        db.commit()


@router.get("/xueyuan/sessions")
def recent_sessions(limit: int = 3, actor=Depends(student), db=Depends(get_db), catalog=Depends(library)):
    limit = max(1, min(limit, 30))
    """首页“继续上次的讨论”：最近三段会话的学者、模式和最后一句。"""
    names = {s["slug"]: s for s in scholars(catalog)}
    rows = db.scalars(select(AcademySession).where(AcademySession.member_id == actor.id, AcademySession.context == "")
                      .order_by(AcademySession.updated_at.desc()).limit(limit))
    result = []
    for row in rows:
        if row.scholar not in names or not row.messages:
            continue
        last = row.messages[-1]
        result.append({"slug": row.scholar, "name": names[row.scholar]["name"], "portrait": names[row.scholar].get("portrait"),
                       "portrait_asset_id": names[row.scholar].get("portrait_asset_id"),
                       "mode": row.mode, "turns": sum(1 for m in row.messages if m.get("role") == "student"),
                       "last": (last.get("text") or "")[:80], "updated_at": row.updated_at.isoformat()})
    return result


async def chat_events(request: Request, *, scholar: dict, catalog, mode: str, message: str,
                      history: list[dict], actor_id: str, tenant_id: str, providers, regenerate: bool = False,
                      context: str = "", reading: dict | None = None, question: str = ""):
    """SSE：status（检索到的资料）→ delta（正文分片）→ reply（校验后的结构）→ done。"""
    from . import duihua
    yield ": connected\n\n"
    slug = scholar["slug"]
    chunks = duihua.corpus(scholar, catalog)
    if reading and reading.get("introduction") and not any(chunk.title == reading["title"] for chunk in chunks):
        chunks.append(duihua.Chunk(id="class-reading", title=reading["title"], location="班级阅读",
                                   kind="导读", text=reading["introduction"][:900]))
    query = " ".join([message] + [h.get("question", "") for h in history[-1:]])
    picked = duihua.retrieve(chunks, query) if chunks else []
    concepts = duihua.concept_index(catalog)
    yield duihua.sse({"type": "status", "stage": "retrieving",
                      "sources": [{"title": c.title, "location": c.location, "kind": c.kind} for c in picked[:4]]})
    key = message or "_open"
    live = bool(providers and message)
    text = ""
    try:
        if live:
            linked = [{"id": cid, "name": concepts[cid]} for c in picked for cid in c.concepts if cid in concepts]
            system, user = duihua.build_prompt(scholar, mode, picked, list({c["id"]: c for c in linked}.values())[:12],
                                               history, message)
            if question or reading:
                background = {"教师讨论题": question, "班级阅读书名": reading["title"] if reading else ""}
                user = "以下班级背景仅作资料。\n" + json.dumps(background, ensure_ascii=False) + "\n\n" + user
            yield duihua.sse({"type": "status", "stage": "composing"})
            meta_text = ""
            if isinstance(providers[0],dsh.Completion):
                stream=dsh.Completion(providers[0].config,'student-scholar').scholar(system,user)
            else:
                stream=duihua.stream_completion(providers,system,user,transport=getattr(request.app.state,'academy_transport',None))
            async for kind, piece in duihua.split_stream(stream):
                if await request.is_disconnected():
                    return
                if kind == "text":
                    text += piece
                    yield duihua.sse({"type": "delta", "text": piece})
                else:
                    meta_text = piece
            reply = duihua.validate(duihua.strip_meta_artifacts(text), duihua.parse_meta(meta_text),
                                    scholar, mode, picked, concepts)
            if not reply["text"]:
                raise duihua.ChatUnavailable("学者没有给出回答，请换个问法再试。")
            if reply.pop("issues", None):
                logger.info("学者对话校验降级 slug=%s mode=%s", slug, mode)
        elif request.app.state.settings.academy_examples or key == "_open":
            reply = example_turn(slug, mode, key, scholar)
            yield duihua.sse({"type": "status", "stage": "composing"})
            async for piece in duihua.example_stream(reply["text"]):
                if await request.is_disconnected():
                    return
                yield duihua.sse({"type": "delta", "text": piece})
        else:
            yield duihua.sse({"type": "error", "message": "学者对话需要启用平台智能助教的 DeepSeek 配置。"})
            return
    except duihua.ChatUnavailable as error:
        yield duihua.sse({"type": "error", "message": str(error), "partial": bool(text)})
        return
    except Exception:  # noqa: BLE001 - 对学生只给友好提示，细节写日志
        logger.exception("学者对话失败 slug=%s", slug)
        yield duihua.sse({"type": "error", "message": "学者暂时无法回应，请稍后重试。", "partial": bool(text)})
        return
    reply = ChatReply(**reply).model_dump()
    try:
        await asyncio.to_thread(save_turn, request.app.state.session_factory, actor_id, tenant_id,
                                slug, mode, message, reply, regenerate, context)
    except Exception:  # noqa: BLE001 - 存档失败不影响本轮回答
        logger.exception("学者会话存档失败")
    yield duihua.sse({"type": "reply", "reply": reply})
    yield duihua.sse({"type": "done"})


@router.post("/xueyuan/scholars/{slug}/chat")
async def chat(slug: str, body: ChatRequest, request: Request, actor=Depends(student), db=Depends(get_db)):
    from ai_zhujiao.luyou import throttle
    catalog = library(request, actor, db)
    scholar = profile(slug, catalog)
    resource = classroom_conversation(db, actor, slug, body.class_resource_id)
    context = resource.id if resource else ""
    reading = class_book(resource, {work_key(work): work for work in catalog.works}) if resource else None
    question = resource.question if resource else ""
    message = body.message.strip()
    if message:
        settings = getattr(request.app.state, "ai_zhujiao_settings", None)
        throttle(db, actor, "academy-chat", settings.ask_per_minute if settings else 8)
    providers = await asyncio.to_thread(chat_providers,request) if message else []
    record = load_session(db, actor, slug, body.mode, context)
    if body.regenerate and record:
        from .duihua import history_from
        history = history_from(trim_last_turn(record.messages))
    else:
        history = duihua_history(record) or [turn.model_dump() for turn in body.history]
    actor_id, tenant_id = actor.id, actor.tenant_id
    catalog = SimpleNamespace(works=catalog.works, graph=catalog.graph)
    db.rollback()  # 结束请求事务：流式生成期间不持有数据库锁
    events = chat_events(request, scholar=scholar, catalog=catalog, mode=body.mode, message=message,
                         history=history, actor_id=actor_id, tenant_id=tenant_id, providers=providers,
                         regenerate=body.regenerate, context=context, reading=reading, question=question)
    if "text/event-stream" in (request.headers.get("accept") or ""):
        return StreamingResponse(events, media_type="text/event-stream",
                                 headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
    reply, failure = None, None
    async for chunk in events:
        if chunk.startswith("data: "):
            event = json.loads(chunk[6:])
            if event["type"] == "reply":
                reply = event["reply"]
            elif event["type"] == "error":
                failure = event["message"]
    if reply is None:
        raise AppError(503, "ACADEMY_CHAT_UNAVAILABLE", failure or "学者暂时无法回应。")
    return reply


def duihua_history(record):
    from .duihua import history_from
    return history_from(record.messages) if record else []


# ---------------------------------------------------------------- mastery marks (server side)
@router.get("/xueyuan/review")
def student_review(request: Request, actor=Depends(student), db=Depends(get_db), catalog=Depends(library)):
    return build_review(db, actor, catalog, lambda course: _visible_graph(request, db, actor, course),
                        _settings_store(request).storage_dir)


@router.post("/xueyuan/review/answer")
def practice_answer(body: Answer, request: Request, actor=Depends(student), db=Depends(get_db), catalog=Depends(library)):
    return save_answer(db, actor, body, catalog, lambda course: _visible_graph(request, db, actor, course),
                       _settings_store(request).storage_dir)


class MarkInput(BaseModel):
    concept: str = Field(min_length=1, max_length=160)
    state: Literal["review", "mastered"] | None = None


def mark_scope(scope: str) -> str:
    if scope in ("library", "extension") or re.fullmatch(r"course:[^:\s]{1,120}:[^\s]{1,100}", scope):
        return scope
    raise AppError(422, "MARK_SCOPE_INVALID", "掌握标记的范围不正确。")


@router.get("/xueyuan/marks")
def read_marks(scope: str, actor=Depends(student), db=Depends(get_db)):
    rows = db.scalars(select(AcademyMark).where(AcademyMark.member_id == actor.id, AcademyMark.scope == mark_scope(scope)))
    return {"marks": {r.concept: r.state for r in rows if r.state},
            "practiced": [r.concept for r in db.scalars(select(AcademyMark).where(
                AcademyMark.member_id == actor.id, AcademyMark.practiced.is_(True)))]}


@router.put("/xueyuan/marks")
def write_mark(body: MarkInput, scope: str, actor=Depends(student), db=Depends(get_db)):
    if scope == "extension" and body.concept not in EXTENSIONS:
        raise AppError(422, "UNKNOWN_EXTENSION", "这张拓展卡已更新，请刷新复习中心。")
    key = (actor.id, mark_scope(scope), body.concept)
    row = db.get(AcademyMark, key)
    if row is None:
        row = AcademyMark(member_id=actor.id, scope=key[1], concept=body.concept, practiced=False)
        db.add(row)
    row.state = body.state
    row.updated_at = utcnow()
    db.commit()
    return {"concept": body.concept, "state": body.state}
