"""视频制作任务 v2：节点状态机、事件、截止时间与取消。

这一层是**纯函数 + 文件事件**，不依赖 FastAPI、不依赖具体渲染器：
- `backend/app/teaching_video.py` 负责 HTTP 与调度；
- `backend/app/video_pipeline.py`（本文件）负责"任务长什么样、节点怎么走、什么时候停"；
- `teaching_video_render.py` 负责真正渲染。

设计对齐：
- 任务记录（job.json）与流程检查点（nodes + 产物文件）分离；
- 事件按 `stage_changed/progress/completed/failed/cancelled` + 递增 seq 落 `events.ndjson`；
- 远程/付费动作永远不自动重放（节点 retry=0，状态不明 → needs_manual）；
- 本地节点幂等：产物文件名固定（manifest/segment/…），命中即跳过。
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

SCHEMA_VERSION = 2
DEFAULT_DEADLINE_SECONDS = 45 * 60
# 单次渲染（MCP 调用）上限；节点实际超时取 min(这个值, 剩余时间)
RENDER_CALL_TIMEOUT_SECONDS = 960

TERMINAL_STATUSES = {"succeeded", "failed", "cancelled"}
ACTIVE_STATUSES = {"queued", "running", "retrying"}

# 节点顺序即执行顺序；节点名稳定，事件与前端都按它展示
NODE_ORDER: dict[str, list[str]] = {
    "lesson_video": ["prepare_manifest", "render", "verify", "publish"],
    "on_demand": ["script", "tts", "render", "verify", "publish"],
    "remote_video": ["submit", "poll", "download", "normalize", "publish"],
}
# 历史任务用的是 "on-demand"（前端/列表按它筛选），新任务用 "on_demand"；两种都认
NODE_ORDER["on-demand"] = NODE_ORDER["on_demand"]
KIND_ALIASES = {"on-demand": "on_demand", "lesson": "lesson_video"}

NODE_LABELS = {
    "prepare_manifest": "准备画面与清单",
    "script": "编写并审核讲解脚本",
    "tts": "制作语音讲解",
    "render": "合成画面、声音与字幕",
    "verify": "检查音轨、字幕与时长",
    "publish": "保存成品并写入媒体库",
    "submit": "提交远程视频任务",
    "poll": "等待远程视频完成",
    "download": "下载远程视频",
    "normalize": "统一分辨率与封装",
}

# 远程提交是"会改变外部世界"的动作：失败后不自动重放，状态不明交人工核对
NODE_RETRY_LIMITS = {"render": 0, "submit": 0, "poll": 0, "publish": 1, "tts": 2, "script": 0}


def now() -> datetime:
    return datetime.now(timezone.utc)


def iso(value: datetime | None = None) -> str:
    return (value or now()).isoformat()


def versions(renderer: str = "narrated-slides-v2") -> dict[str, str]:
    """产物可复现所需的版本信息。缺的写 unknown，不猜。"""
    return {
        "flow": "video-pipeline-v2",
        "renderer": renderer,
        "template": os.getenv("JINKE_VIDEO_TEMPLATE", "jinke-slides-1"),
        "font": os.getenv("JINKE_VIDEO_FONT", "jinke-cjk-1"),
        "model": os.getenv("JINKE_VIDEO_MODEL", "narrated-slides"),
    }


def build_nodes(kind: str) -> list[dict[str, Any]]:
    order = NODE_ORDER.get(kind) or NODE_ORDER.get(KIND_ALIASES.get(kind, ""), NODE_ORDER["lesson_video"])
    return [{"name": name, "label": NODE_LABELS.get(name, name), "status": "pending",
             "attempts": 0, "started_at": None, "finished_at": None,
             "duration_ms": None, "artifact": None, "error": None} for name in order]


def build_job(*, job_id: str, kind: str, tenant_id: str, owner_id: str,
              trace_id: str | None = None, deadline_seconds: int | None = None,
              **fields: Any) -> dict[str, Any]:
    created = now()
    job: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "job_id": job_id,
        "kind": kind,
        "tenant_id": tenant_id,
        "owner_id": owner_id,
        "trace_id": trace_id or f"tr_{job_id[-16:]}",
        "created_at": iso(created),
        "updated_at": iso(created),
        "deadline_at": iso(created + timedelta(seconds=deadline_seconds or DEFAULT_DEADLINE_SECONDS)),
        "status": "queued",
        "cancel_requested": False,
        "automatic_resumes": 0,
        "retry_count": 0,
        "event_seq": 0,
        "nodes": build_nodes(kind),
        "versions": versions(),
        "progress": {"stage": "已提交，等待开始", "done": 0, "total": 1},
        "error": None,
        "error_code": None,
        "error_kind": None,
        "error_details": None,
        "result": None,
        "recovery_attempts": [],
        "recovery_exhausted": False,
    }
    job.update(fields)
    return job


def node(job: dict[str, Any], name: str) -> dict[str, Any] | None:
    return next((item for item in job.get("nodes") or [] if item.get("name") == name), None)


def active_node_name(job: dict[str, Any]) -> str | None:
    for item in job.get("nodes") or []:
        if item.get("status") == "running":
            return item.get("name")
    return None


def begin_node(job: dict[str, Any], name: str) -> dict[str, Any]:
    item = node(job, name)
    if item is None:
        raise KeyError(f"未知节点：{name}")
    item.update(status="running", attempts=int(item.get("attempts") or 0) + 1,
                started_at=item.get("started_at") or iso(), finished_at=None, error=None)
    job["status"] = "running"
    job["progress"] = {"stage": f"{item['label']}…", "done": 0, "total": 1, "node": name}
    return item


def set_node_progress(job: dict[str, Any], name: str, done: int, total: int, stage: str | None = None) -> None:
    item = node(job, name)
    label = (item or {}).get("label", name)
    job["progress"] = {"stage": stage or f"{label}…", "done": int(done), "total": max(1, int(total)), "node": name}


def finish_node(job: dict[str, Any], name: str, artifact: dict[str, Any] | None = None) -> None:
    item = node(job, name)
    if item is None:
        raise KeyError(f"未知节点：{name}")
    item.update(status="succeeded", finished_at=iso(), error=None)
    if item.get("started_at") and item.get("finished_at"):
        started = datetime.fromisoformat(item["started_at"])
        item["duration_ms"] = int((datetime.fromisoformat(item["finished_at"]) - started).total_seconds() * 1000)
    if artifact is not None:
        item["artifact"] = artifact


def fail_node(job: dict[str, Any], name: str, code: str, message: str, kind: str = "permanent") -> None:
    item = node(job, name)
    if item is not None:
        item.update(status="failed", finished_at=iso(), error={"code": code, "message": message[:400], "kind": kind})
    job["status"] = "failed"
    job["error_code"] = code
    job["error"] = message[:400]
    job["error_kind"] = kind


def skip_node(job: dict[str, Any], name: str, reason: str = "") -> None:
    item = node(job, name)
    if item is not None:
        item.update(status="skipped", finished_at=iso(), artifact={"skipped": reason or True})


def node_summary(job: dict[str, Any]) -> dict[str, Any]:
    nodes = job.get("nodes") or []
    counts: dict[str, int] = {}
    for item in nodes:
        counts[item.get("status", "pending")] = counts.get(item.get("status", "pending"), 0) + 1
    total = len(nodes)
    done = counts.get("succeeded", 0) + counts.get("skipped", 0)
    return {"total": total, "done": done, "counts": counts, "active": active_node_name(job)}


def stop_reason(job: dict[str, Any], at: datetime | None = None) -> str | None:
    """返回需要停止的原因：`cancelled` / `timeout` / None。"""
    if job.get("cancel_requested"):
        return "cancelled"
    deadline = job.get("deadline_at")
    if deadline:
        try:
            if (at or now()) >= datetime.fromisoformat(deadline):
                return "timeout"
        except (TypeError, ValueError):
            return None
    return None


def remaining_seconds(job: dict[str, Any], at: datetime | None = None) -> float:
    deadline = job.get("deadline_at")
    if not deadline:
        return float(DEFAULT_DEADLINE_SECONDS)
    try:
        return max(0.0, (datetime.fromisoformat(deadline) - (at or now())).total_seconds())
    except (TypeError, ValueError):
        return float(DEFAULT_DEADLINE_SECONDS)


def can_retry(job: dict[str, Any]) -> bool:
    if job.get("status") not in {"failed", "cancelled"}:
        return False
    if job.get("error_code") in {"VIDEO_NARRATION_STALE", "VIDEO_NARRATION_NOT_READY", "VIDEO_IMAGE_UNSUPPORTED"}:
        return False  # 输入问题，重试无意义，要先修正讲解/图片
    return True


def reset_for_retry(job: dict[str, Any]) -> None:
    """把失败/取消的任务恢复成可执行：节点回到 pending，保留已完成节点与产物。"""
    job["status"] = "queued"
    job["cancel_requested"] = False
    job["error"] = None
    job["error_code"] = None
    job["error_kind"] = None
    job["error_details"] = None
    job["finished_at"] = None
    job["retry_count"] = int(job.get("retry_count") or 0) + 1
    job["deadline_at"] = iso(now() + timedelta(seconds=DEFAULT_DEADLINE_SECONDS))
    job["progress"] = {"stage": "已重新排队", "done": 0, "total": 1}
    for item in job.get("nodes") or []:
        if item.get("status") in {"running", "failed"}:
            item.update(status="pending", error=None, started_at=None, finished_at=None)


def error_kind_for(code: str | None, message: str = "") -> str:
    """错误三分：retryable / permanent / needs_manual。

    只根据“平台已知的错误码 + 文案特征”判断，不猜具体原因。
    """
    code = (code or "").upper()
    text = message or ""
    if code in {"MCP_CALL_TIMEOUT", "VIDEO_RENDER_TIMEOUT", "MODEL_RATE_LIMITED", "TTS_PROVIDER_FAILED"}:
        return "retryable"
    if code in {"REMOTE_STATE_UNKNOWN"}:
        return "needs_manual"
    if code in {"ARTIFACT_INVALID", "VIDEO_AUDIO_MISSING"}:
        return "needs_manual"
    if code in {"VIDEO_NARRATION_STALE", "VIDEO_NARRATION_NOT_READY", "VIDEO_IMAGE_UNSUPPORTED",
                "VIDEO_SCRIPT_INVALID", "VIDEO_REVIEW_INVALID"}:
        return "permanent"
    if "取消" in text or "cancel" in text.lower():
        return "permanent"
    if any(word in text for word in ("超时", "timeout", "限流", "稍后")):
        return "retryable"
    return "permanent"


def upgrade(job: dict[str, Any]) -> dict[str, Any]:
    """把旧版（v1）任务升级成 v2，让前端与恢复逻辑只认一种结构。"""
    if int(job.get("schema_version") or 1) >= SCHEMA_VERSION:
        return job
    kind = job.get("kind") or "lesson_video"
    status = job.get("status") or "failed"
    nodes = build_nodes(kind)
    # 旧任务已经成功过：所有节点视为完成（产物由 render-result 证明）
    if status == "succeeded":
        for item in nodes:
            item.update(status="succeeded", finished_at=job.get("finished_at") or iso())
    elif status == "failed":
        # 保留“部分完成”的事实：能确认的本地产物跳过，其余标待执行
        for item in nodes:
            if item["name"] in {"prepare_manifest", "render"} and job.get("result"):
                item.update(status="succeeded", finished_at=job.get("finished_at") or iso())
    job.update(schema_version=SCHEMA_VERSION, nodes=nodes,
               trace_id=job.get("trace_id") or f"tr_{job['job_id'][-16:]}",
               versions=job.get("versions") or versions(),
               event_seq=int(job.get("event_seq") or 0),
               cancel_requested=bool(job.get("cancel_requested")),
               retry_count=int(job.get("retry_count") or 0),
               automatic_resumes=int(job.get("automatic_resumes") or 0),
               error_kind=job.get("error_kind") or (error_kind_for(job.get("error_code"), job.get("error") or "")
                                                    if job.get("error_code") else None))
    if not job.get("deadline_at"):
        job["deadline_at"] = iso(now() + timedelta(seconds=DEFAULT_DEADLINE_SECONDS))
    return job


def mark_worker_restarted(job: dict[str, Any]) -> None:
    """进程重启：不把任务判死，标成可恢复失败；由恢复逻辑决定是否续跑。"""
    if job.get("status") not in {"queued", "running", "retrying"}:
        return
    active = active_node_name(job)
    job["status"] = "failed"
    job["error_code"] = "WORKER_RESTARTED"
    job["error"] = "服务已重启；平台会检查已完成产物并恢复。"
    job["error_kind"] = "retryable"
    for item in job.get("nodes") or []:
        if item.get("status") == "running":
            item.update(status="pending", finished_at=None,
                        error={"code": "WORKER_RESTARTED", "message": "服务重启，等待恢复", "kind": "retryable"})


def judge_enabled(environ: dict[str, str] | None = None) -> bool:
    """LLM 语义审查开关：**默认自动开启**。

    - 未设置：自动模式（只要文本模型配置了就真正执行，异常自动降级为确定性检查）；
    - `JINKE_VIDEO_JUDGE=0/false/off`：显式关闭；
    - `1/true/on/auto`：开启。
    """
    value = (environ or os.environ).get("JINKE_VIDEO_JUDGE", "auto").strip().lower()
    return value not in {"0", "false", "off", "no", "disable", "disabled"}


def judge_prompt(narration: dict[str, Any]) -> str:
    """把讲稿压成 judge 可审的纯文本（只放朗读与字幕，不含平台内部字段）。"""
    lines: list[str] = []
    for scene in (narration.get("scenes") or [])[:12]:
        title = str(scene.get("title") or "")
        if title:
            lines.append(f"## {title}")
        for sentence in (scene.get("sentences") or [])[:30]:
            speak = str(sentence.get("speak") or "").strip()
            if speak:
                lines.append(f"- {speak}")
    return "\n".join(lines)[:8000]


def preflight_narration(narration: dict[str, Any]) -> list[str]:
    """渲染前的可信检查（确定性规则，不调模型）。

    目标是把"讲稿层面的明显问题"挡在渲染之前，而不是等视频做完才发现。
    返回问题清单；为空表示可以进入渲染。
    """
    issues: list[str] = []
    scenes = narration.get("scenes") if isinstance(narration, dict) else None
    if not isinstance(scenes, list) or not scenes:
        return ["讲解没有场景，无法制作视频"]
    seen_sentences: dict[str, str] = {}
    total_chars = 0
    for scene_index, scene in enumerate(scenes, 1):
        if not isinstance(scene, dict):
            issues.append(f"第 {scene_index} 个场景格式不正确")
            continue
        scene_id = str(scene.get("id") or f"scene_{scene_index}")
        elements = scene.get("elements") or []
        element_ids = {str(element.get("id")) for element in elements if isinstance(element, dict)}
        sentences = scene.get("sentences") or []
        if not sentences:
            issues.append(f"场景 {scene_id} 没有句子")
        for sentence_index, sentence in enumerate(sentences, 1):
            if not isinstance(sentence, dict):
                issues.append(f"场景 {scene_id} 第 {sentence_index} 句格式不正确")
                continue
            speak = str(sentence.get("speak") or "").strip()
            caption = str(sentence.get("caption") or "").strip()
            label = f"场景 {scene_id} 第 {sentence_index} 句"
            if not speak:
                issues.append(f"{label}没有朗读文本")
            elif len(speak) < 4:
                issues.append(f"{label}朗读文本过短（{len(speak)} 字），学生听不清")
            elif len(speak) > 200:
                issues.append(f"{label}朗读文本过长（{len(speak)} 字），建议拆句")
            if not caption:
                issues.append(f"{label}缺少字幕")
            total_chars += len(speak)
            signature = speak[:80]
            if signature and signature in seen_sentences:
                issues.append(f"{label}与 {seen_sentences[signature]} 内容重复")
            elif signature:
                seen_sentences[signature] = label
            for action in sentence.get("actions") or []:
                if not isinstance(action, dict):
                    continue
                kind = str(action.get("type") or "")
                element_id = action.get("element_id")
                if kind in {"show", "highlight", "spotlight", "reveal", "set_value",
                           "zoom", "underline", "laser", "mark", "box", "arrow"} and not element_id:
                    issues.append(f"{label}的 {kind} 动作缺少 element_id")
                elif element_id and str(element_id) not in element_ids:
                    issues.append(f"{label}的 {kind} 动作引用了不存在的元素 {element_id}")
    if total_chars > 8000:
        issues.append(f"全片朗读共 {total_chars} 字，超过单次视频上限（约 8000 字），请选择更短的小节")
    return issues


def append_event(store: Any, job: dict[str, Any], event_type: str, *,
                 node_name: str | None = None, message: str | None = None,
                 data: dict[str, Any] | None = None) -> dict[str, Any]:
    """把事件追加到 jobs/<id>/events.ndjson；seq 递增，供断线补读。"""
    folder = Path(store.directory) / job["job_id"]
    folder.mkdir(parents=True, exist_ok=True)
    repository = getattr(store, 'repository', None)
    if repository is not None:
        return repository.add_event(job, {'ts': iso(), 'job_id': job['job_id'],
            'type': event_type, 'node': node_name, 'message': message, 'data': data or {}})
    job["event_seq"] = int(job.get("event_seq") or 0) + 1
    event = {"seq": job["event_seq"], "ts": iso(), "job_id": job["job_id"],
             "type": event_type, "node": node_name, "message": message, "data": data or {}}
    try:
        with (folder / "events.ndjson").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event, ensure_ascii=False) + "\n")
    except OSError:
        pass  # 事件写失败不打断主流程
    return event


def read_events(store: Any, job_id: str, after: int = 0, limit: int = 200) -> list[dict[str, Any]]:
    path = Path(store.directory) / job_id / "events.ndjson"
    repository = getattr(store, 'repository', None)
    if repository is not None:
        current = repository.read_events(job_id, after, limit)
        # Preserve old JSON event history; new events use transactional sequences.
        from types import SimpleNamespace
        legacy = read_events(SimpleNamespace(directory=store.directory), job_id, after, limit)
        return sorted({e['seq']: e for e in [*legacy, *current]}.values(), key=lambda e: e['seq'])[:limit]
    if not path.is_file():
        return []
    events: list[dict[str, Any]] = []
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue
            seq = int(event.get("seq") or 0)
            if seq > after:
                events.append(event)
                if len(events) >= limit:
                    break
    except OSError:
        return []
    return events


def public_view(job: dict[str, Any], events: Iterable[dict[str, Any]] | None = None) -> dict[str, Any]:
    """给前端的稳定视图：保留旧字段，新增 schema/trace/nodes/版本/错误语义。"""
    summary = node_summary(job)
    view = {key: job.get(key) for key in (
        "job_id", "kind", "topic", "request", "source_document_id", "narration_id",
        "created_at", "updated_at", "status", "progress", "result", "error", "error_code",
        "error_details", "recovery_attempts", "recovery_exhausted",
        "schema_version", "trace_id", "deadline_at", "cancel_requested", "error_kind",
        "nodes", "versions", "retry_count", "event_seq", "automatic_resumes")}
    view["node_summary"] = summary
    # 进度：前端老代码期待 {stage,done,total}；节点信息放 nodes
    progress = dict(job.get("progress") or {})
    if summary["total"]:
        progress.setdefault("stage", (node(job, summary["active"]) or {}).get("label") if summary["active"] else progress.get("stage"))
        progress["nodes_done"] = summary["done"]
        progress["nodes_total"] = summary["total"]
    view["progress"] = progress
    if events is not None:
        view["events"] = list(events)
    return view
