import { usePractice } from "@/xueyuan/dati";
import { formatMinuteTime } from "@/gongxiang/jichu/shijian";
import { Button } from "@/gongxiang/jichu/anniu";
import { ErrorView } from "@/gongxiang/jichu/fankui";
import { api } from "@/gongxiang/jiekou/qingqiu";
import { useSectionReading } from "@/xueshengduan/shuju/jiedu";
import { readHash } from "@/gongxiang/jiekou/dizhi";
import type { AssessmentMeResponse, AssessmentState, AssessmentSubmissionResult, Lesson } from "@/gongxiang/kecheng/xieyi";
import { useResumeSave } from "@/xueshengduan/shuju/weizhi";
import type { useLesson } from "@/xueshengduan/shuju/kecheng";
import { useClassroom } from "@/xueshengduan/xuexi/ketang";
import { useAiWidth } from "@/ai_zhujiao/kuandu";
import { ReadingBar, useLessonReading } from "@/ai_zhujiao/langdu";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Check, MessageCircle } from "lucide-react";
import { lazy, Suspense, useEffect, useRef, useState, type CSSProperties } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";

const Tutor = lazy(() => import("@/ai_zhujiao/ketang"));

type AssessmentMessage = {
  requestId?: unknown;
  questionId?: unknown;
  sectionId?: unknown;
  selectedIndex?: unknown;
  clientEventId?: unknown;
};

function isRecord(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === "object" && !Array.isArray(value);
}

/** 当前课件中带服务端只读标识的题目 ID；答案与解析不在学生课程内容中。 */
function gradedQuestionIds(resources: Record<string, unknown>[]): string[] {
  const ids: string[] = [];
  for (const resource of resources) {
    if (!isRecord(resource) || (resource.type !== "quiz" && resource.type !== "assessment")) continue;
    const config = isRecord(resource.config) ? resource.config : {};
    const questions = Array.isArray(resource.questions)
      ? resource.questions
      : Array.isArray(config.questions) ? config.questions : [];
    for (const question of questions) {
      if (!isRecord(question) || question.server_graded !== true ||
        typeof question.assessment_question_id !== "string" || !question.assessment_question_id) continue;
      ids.push(question.assessment_question_id);
    }
  }
  return ids;
}

/** GET .../assessments/me 的已答回显 → 播放器 `initialAssessments`（camelCase）。 */
function toAssessmentState(data: AssessmentMeResponse | undefined): AssessmentState {
  const state: AssessmentState = {};
  if (!data || !Array.isArray(data.items)) return state;
  for (const item of data.items) {
    if (!isRecord(item) || typeof item.question_id !== "string" || !item.question_id) continue;
    if (!Number.isInteger(item.latest_selected_index) || typeof item.latest_is_correct !== "boolean") continue;
    state[item.question_id] = {
      selectedIndex: item.latest_selected_index,
      isCorrect: item.latest_is_correct,
      explanation: typeof item.explanation === "string" ? item.explanation : "",
      attemptCount: Number.isInteger(item.attempt_count) && item.attempt_count > 0 ? item.attempt_count : 1,
    };
  }
  return state;
}

export default function PublishedClassroom({ lesson, context }: {
  lesson: Lesson;
  context: ReturnType<typeof useLesson>;
}) {
  const preview = lesson.interactive!;
  const record = usePractice();
  const locationState = useLocation().state;
  const { progress, scene, path, key } = context;
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const frame = useRef<HTMLIFrameElement>(null);
  const mounted = useRef(false);
  const initialized = useRef(false);
  const state = useClassroom();
  const tutorWidth = useAiWidth();
  const [showInfo, setShowInfo] = useState(false);
  const [hasKnowledgeGraph, setHasKnowledgeGraph] = useState(false);
  const requested = useRef<{ id: string; until: number } | null>(null);
  const initialOffset = useRef(0);
  const serverGradedIds = gradedQuestionIds(preview.resources);
  const hasServerGraded = serverGradedIds.length > 0;
  // 仅当课件带服务端判分题目时才读取本人已答回显；未接入自测的课件不产生额外请求。
  const assessments = useQuery({
    queryKey: ["assessments", "me", lesson.course.id, scene, lesson.version],
    queryFn: ({ signal }) => api<AssessmentMeResponse>(path("/assessments/me"), { signal }),
    enabled: hasServerGraded,
    staleTime: 0,
    retry: false,
  });
  const assessmentState = toAssessmentState(assessments.data);
  const assessmentStateRef = useRef<AssessmentState>(assessmentState);
  assessmentStateRef.current = assessmentState;
  const assessmentPendingRef = useRef(hasServerGraded && assessments.isLoading);
  assessmentPendingRef.current = hasServerGraded && assessments.isLoading;
  const assessmentEnabledRef = useRef(hasServerGraded);
  assessmentEnabledRef.current = hasServerGraded;
  const first = lesson.sections[0];
  const fromGraph = readHash(window.location.hash);
  const entryBlock = lesson.sections.flatMap(section => section.blocks).find(block => block.id === fromGraph)?.id;
  const lessonReading = useLessonReading({
    frame,
    resolve: (readerId) => {
      const match = /^lesson-block-(\d+)/.exec(readerId);
      const anchor = match ? preview.blocks[Number(match[1])]?.block_id : undefined;
      return typeof anchor === "string" ? sectionFor(anchor)?.blocks[0]?.id : undefined;
    },
    onFocusBlock: jump,
    blocked: state.video ? "正在播放视频" : "",
    onLessonClick: () => useClassroom.getState().showAssistant(false),
  });
  const current = lesson.sections.find(section => section.blocks.some(block => block.id === state.current)) || first;
  const ready = initialized.current && !!progress.data && state.lessonKey === JSON.stringify([...key, lesson.version]);
  const resumeSave = useResumeSave(context, lesson.version, state.current, ready);
  const read = new Set([...(progress.data?.completed || []), ...resumeSave.pending]);
  const completed = read.has(current.id);
  const reading = useSectionReading(resumeSave, current.id, completed, ready);

  function sectionFor(anchor: string) {
    const exact = lesson.sections.find(section => preview.sectionAnchors[section.id] === anchor);
    if (exact) return exact;
    const position = preview.blocks.findIndex(block => block.block_id === anchor);
    if (position < 0) return undefined;
    let selected = first;
    let best = -1;
    for (const section of lesson.sections) {
      const at = preview.blocks.findIndex(block => block.block_id === preview.sectionAnchors[section.id]);
      if (at <= position && at >= best && at >= 0) { selected = section; best = at; }
    }
    return selected;
  }

  function jump(sectionId: string, offset = 0) {
    const section = lesson.sections.find(value => value.id === sectionId || value.blocks.some(block => block.id === sectionId));
    if (!section) return;
    requested.current = { id: section.id, until: performance.now() + 1400 };
    state.select(section.blocks[0].id);
    frame.current?.contentWindow?.postMessage({ type: "jump", offset, anchor: preview.sectionAnchors[section.id] || "intro" }, location.origin);
  }

  function openKnowledgeGraph() {
    frame.current?.contentWindow?.postMessage({ type: "open-knowledge-graph" }, location.origin);
  }

  function sendLesson() {
    // 已答回显尚在加载时先不发送课件，避免 iframe 先以空回显渲染；请求结束（成功或失败）后补发。
    if (assessmentPendingRef.current) return;
    // Forward the complete validated delivery, including its scoped Word
    // website URL and independent confirmed narration/video blocks.
    frame.current?.contentWindow?.postMessage({
      type: "lesson-data", preview, courseId: lesson.course.id, scene, version: lesson.version,
      allowAssessmentSubmit: assessmentEnabledRef.current,
      assessmentState: assessmentEnabledRef.current ? assessmentStateRef.current : {},
    }, location.origin);
  }

  async function answerAssessment(data: AssessmentMessage) {
    const requestId = typeof data.requestId === "string" && data.requestId.length > 0 && data.requestId.length <= 160 ? data.requestId : "";
    if (!requestId) return;
    const reply = (payload: Record<string, unknown>) => {
      frame.current?.contentWindow?.postMessage({ type: "assessment-result", requestId, ...payload }, location.origin);
    };
    if (!hasServerGraded) { reply({ ok: false, error: "当前页面未开启自测提交。" }); return; }
    const { questionId, selectedIndex, clientEventId } = data;
    if (typeof questionId !== "string" || !serverGradedIds.includes(questionId)) {
      reply({ ok: false, error: "题目不属于当前课程版本。" }); return;
    }
    if (typeof selectedIndex !== "number" || !Number.isInteger(selectedIndex) || selectedIndex < 0) {
      reply({ ok: false, error: "所选选项无效，请重新选择。" }); return;
    }
    if (typeof clientEventId !== "string" || !/^[A-Za-z0-9._:-]{8,128}$/.test(clientEventId)) {
      reply({ ok: false, error: "作答请求无效，请刷新后重试。" }); return;
    }
    try {
      // 后端请求体 extra=forbid：只发送 version/question_id/selected_index/client_event_id；
      // CSRF 令牌由 api() 统一附带，Idempotency-Key 与 client_event_id 绑定以便安全重试。
      const result = await api<AssessmentSubmissionResult>(path("/assessments/submissions"), {
        method: "POST",
        body: JSON.stringify({
          version: lesson.version, question_id: questionId, selected_index: selectedIndex, client_event_id: clientEventId,
        }),
        headers: { "Idempotency-Key": clientEventId },
      });
      reply({
        ok: true,
        result: {
          questionId: result.question_id, sectionId: result.section_id, knowledgePoint: result.knowledge_point,
          attemptNo: result.attempt_no, selectedIndex: result.selected_index, isCorrect: result.is_correct,
          explanation: result.explanation, submittedAt: result.submitted_at,
        },
      });
      // 提交成功后让已答回显缓存失效；再次进入同一课时时以服务端最新回显挂载播放器。
      void queryClient.invalidateQueries({ queryKey: ["assessments", "me", lesson.course.id, scene, lesson.version] });
    } catch (error) {
      reply({ ok: false, error: error instanceof Error && error.message ? error.message : "作答提交失败，请稍后重试。" });
    }
  }

  useEffect(() => {
    const handle = (event: MessageEvent) => {
      if (event.origin !== location.origin || event.source !== frame.current?.contentWindow || event.data?.source !== "jinke-published-lesson") return;
      if (event.data.type === "ready") sendLesson();
      if (event.data.type === "knowledge-graph") {
        setHasKnowledgeGraph(event.data.available === true);
        return;
      }
      if (event.data.type === "open-experiment-lab") {
        const ret = `${window.location.pathname}${window.location.search}`;
        const query = new URLSearchParams({
          course_id: lesson.course.id,
          scene,
          version: lesson.version,
          portal: "student",
          return: ret,
        });
        window.location.assign(`/lab/?${query.toString()}`);
        return;
      }
      if (event.data.type === "practice" && mounted.current) {
        const { qid, selected } = event.data;
        if (typeof qid === "string" && /^(?:class:\d+:\d+|site:(quick|static|form|summary|check|lda|git|target|triage|source|role|measure|fill|factor|shap|judge|outlier|cycle|audit|diagnose|finder):[0-9]{1,3})$/.test(qid)
          && Array.isArray(selected) && selected.length > 0 && selected.length <= 10 && selected.every(i => Number.isInteger(i) && i >= 0 && i < 10)) {
          record({ scope: `course:${lesson.course.id}:${lesson.version}`, scene, qid, selected });
        }
        return;
      }
      if (event.data.type === "mounted") {
        mounted.current = true;
        if (initialized.current) jump(useClassroom.getState().current || first.blocks[0].id, initialOffset.current);
      }
      if ((event.data.type === "position" || event.data.type === "reading-window") && mounted.current && initialized.current && typeof event.data.anchor === "string") {
        const section = sectionFor(event.data.anchor);
        if (!section) return;
        const target = requested.current;
        if (target && target.id !== section.id && performance.now() < target.until) return;
        requested.current = null;
        if (event.data.type === "reading-window") reading.observe(section.id, event.data);
        if (useClassroom.getState().current !== section.blocks[0].id) useClassroom.getState().next(section.blocks[0].id);
      }
      if (event.data.type === "assessment-submit") void answerAssessment(event.data as AssessmentMessage);
    };
    window.addEventListener("message", handle);
    return () => window.removeEventListener("message", handle);
  }, [lesson, scene, progress.isSuccess, record]);

  useEffect(() => {
    setHasKnowledgeGraph(false);
  }, [lesson.course.id, lesson.version, scene]);

  useEffect(() => {
    // 回显查询结束（或课件版本切换）后补发 lesson-data；若 iframe 尚未就绪，其 ready 消息会再次触发。
    if (!assessments.isLoading) sendLesson();
  }, [assessments.isLoading, lesson.version, scene]);

  useEffect(() => {
    if (!progress.isSuccess || progress.isFetching || initialized.current) return;
    initialized.current = true;
    const candidate = entryBlock || resumeSave.restoredResume || progress.data?.resume;
    const initial = lesson.sections.flatMap(section => section.blocks).find(block => block.id === candidate)?.id || first.blocks[0].id;
    state.setLesson(JSON.stringify([...key, lesson.version]), initial);
    state.select(initial);
    const section = lesson.sections.find(s => s.blocks.some(b => b.id === initial));
    initialOffset.current = entryBlock || !section ? 0 : reading.restore(section.id);
    if (mounted.current) jump(initial, initialOffset.current);
    // A graph/outline deep link wins once. Reload then follows the new bookmark.
    if (fromGraph) navigate({ hash: "", search: window.location.search }, { replace: true, state: locationState });
  }, [progress.isSuccess, progress.isFetching, progress.data?.resume, lesson.version, entryBlock]);

  useEffect(() => () => useClassroom.getState().leave(), []);

  const unread = lesson.sections.find(s => !read.has(s.id));
  const nextUnread = lesson.sections.slice(lesson.sections.indexOf(current) + 1).find(s => !read.has(s.id)) ?? unread;
  return <div className="published-classroom aiz-classroom" style={{ "--tutor-width": `${tutorWidth.value}px` } as CSSProperties}>
    <div className="published-classroom-bar">
      <Link state={locationState} to={`/kecheng/${encodeURIComponent(lesson.course.id)}?scene=${encodeURIComponent(scene)}&version=${encodeURIComponent(lesson.version)}`} className="published-back-btn"><ArrowLeft size={16} /><span>课程概览</span></Link>
      <strong title={lesson.course.title}>{lesson.course.title}</strong>
      {formatMinuteTime(lesson.course.publishedAt) && (
        <span className="published-reading-time">
          发布于 {formatMinuteTime(lesson.course.publishedAt)}
        </span>
      )}
      <select className="published-reading-location" aria-label="跳转到小节" title={current.title}
        value={current.id} disabled={!ready} onChange={event => jump(event.target.value)}>
        {lesson.sections.map((section, index) => <option key={section.id} value={section.id}>
          {resumeSave.pending.has(section.id) ? "◷ " : read.has(section.id) ? "✓ " : ""}{index + 1}. {section.title}
        </option>)}
      </select>
      <button type="button" className="published-progress-info" onClick={() => setShowInfo(!showInfo)} aria-expanded={showInfo} aria-controls="reading-details" title="点击查看自动记录规则和本节阅读情况">
        <span className="published-reading-count">{read.size} / {lesson.sections.length} 节已读</span>
        <span className="published-sync" role="status">{resumeSave.status}</span>
      </button>
      {completed && nextUnread ? <Button size="sm" variant="outline" onClick={() => jump(nextUnread.id)} title={nextUnread.title}>下一未读节</Button> :
        <Button size="sm" variant="outline" disabled={!ready || completed} onClick={() => resumeSave.markRead(current.id)}>
          <Check size={15} />{completed ? "全章已读" : "标记本节已读"}
        </Button>}
      <Button size="icon-sm" variant="ghost" className="published-tutor-btn" aria-label="打开智能助教" title="打开智能助教" onClick={() => state.showAssistant(true)}><MessageCircle /></Button>
      {hasKnowledgeGraph && (
        <button type="button" className="published-kg-btn" onClick={openKnowledgeGraph} aria-label="打开知识图谱" title="打开本章知识图谱">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
            <circle cx="6" cy="6" r="2.2" />
            <circle cx="18" cy="7" r="2.2" />
            <circle cx="12" cy="18" r="2.2" />
            <path d="M8 7l8 0M7 8l4 8M17 9l-4 7" />
          </svg>
          <span>知识图谱</span>
        </button>
      )}
    </div>
    {hasServerGraded && assessments.error && <p className="published-reading-error" role="alert">自测作答记录加载失败，不影响继续阅读；如提交失败请稍后重试。</p>}
    {progress.error && <ErrorView error={progress.error} retry={() => void progress.refetch()} />}
    <div id="reading-details" className="published-details" hidden={!showInfo}>
      <strong>{completed ? "本节已读" : reading.active ? `自动记录中 · 本节已浏览 ${reading.coverage}%` : "在正文内点击或滚动，开始记录"}</strong>
      <span>前台阅读满 8 秒，浏览至少 75% 并读到末段后自动标记。掌握情况另计。节内位置保存在本机。</span>
      <button type="button" onClick={() => setShowInfo(false)}>收起</button>
    </div>
    {reading.storageError && !resumeSave.memoryOnly && <p className="published-reading-error" role="alert">本机无法保存节内位置，联网时仍会同步小节。</p>}
    {resumeSave.error && <p className="published-reading-error" role="alert">{resumeSave.error} <button onClick={() => void resumeSave.retry()}>{resumeSave.conflict ? "使用当前位置" : "重试保存"}</button></p>}
    {resumeSave.conflict && <div className="published-details"><button type="button" disabled={progress.isFetching || !progress.data} onClick={() => {
      resumeSave.keepCloud();
      if (progress.data?.resume) jump(progress.data.resume);
    }}>保留云端位置</button></div>}
    <iframe ref={frame} className="published-classroom-frame" title={`${lesson.course.title}互动教材`} src="/portal-assets/published-lesson.html?v=20261223-jupyter-lab" onLoad={sendLesson} />
    <Suspense fallback={null}><Tutor lesson={lesson} onCitation={jump} /></Suspense>
    <ReadingBar reading={lessonReading} className={"langdu-tiao published-langdu" + (state.assistant ? " cebian-dakai" : "")} />
  </div>;
}
