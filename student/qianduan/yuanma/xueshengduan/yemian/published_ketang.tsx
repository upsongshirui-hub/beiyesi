import { formatMinuteTime } from "@/gongxiang/jichu/shijian";
import { Button } from "@/gongxiang/jichu/anniu";
import { ErrorView } from "@/gongxiang/jichu/fankui";
import { api } from "@/gongxiang/jiekou/qingqiu";
import { readHash } from "@/gongxiang/jiekou/dizhi";
import type { Lesson } from "@/gongxiang/kecheng/xieyi";
import { useResumeSave } from "@/xueshengduan/shuju/weizhi";
import type { useLesson } from "@/xueshengduan/shuju/kecheng";
import type { Progress } from "@/xueshengduan/shuju/leixing";
import { useClassroom } from "@/xueshengduan/xuexi/ketang";
import { useAiWidth } from "@/ai_zhujiao/kuandu";
import { ReadingBar, useLessonReading } from "@/ai_zhujiao/langdu";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Check, MessageCircle } from "lucide-react";
import { lazy, Suspense, useEffect, useRef, useState, type CSSProperties } from "react";
import { Link } from "react-router-dom";

const Tutor = lazy(() => import("@/ai_zhujiao/ketang"));

export default function PublishedClassroom({ lesson, context }: {
  lesson: Lesson;
  context: ReturnType<typeof useLesson>;
}) {
  const preview = lesson.interactive!;
  const { progress, scene, path, key } = context;
  const queryClient = useQueryClient();
  const frame = useRef<HTMLIFrameElement>(null);
  const mounted = useRef(false);
  const state = useClassroom();
  const tutorWidth = useAiWidth();
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState("");
  const first = lesson.sections[0];
  const fromGraph = readHash(window.location.hash);
  const entryBlock = lesson.sections.flatMap(section => section.blocks).find(block => block.id === fromGraph)?.id;
  const lessonReading = useLessonReading({
    frame,
    resolve: (readerId) => {
      const match = /^lesson-block-(\d+)/.exec(readerId);
      const anchor = match ? preview.blocks[Number(match[1])]?.block_id : undefined;
      return typeof anchor === "string" ? sectionFor(anchor).blocks[0]?.id : undefined;
    },
    onFocusBlock: jump,
    blocked: state.video ? "正在播放视频" : "",
    onLessonClick: () => useClassroom.getState().showAssistant(false),
  });
  const current = lesson.sections.find(section => section.blocks.some(block => block.id === state.current)) || first;
  const ready = progress.isSuccess && state.lessonKey === JSON.stringify([...key, lesson.version]);
  const resumeSave = useResumeSave(path("/progress"), lesson.version, state.current, ready);

  function sectionFor(anchor: string) {
    const exact = lesson.sections.find(section => preview.sectionAnchors[section.id] === anchor);
    if (exact) return exact;
    const position = preview.blocks.findIndex(block => block.block_id === anchor);
    if (position < 0) return first;
    let selected = first;
    let best = -1;
    for (const section of lesson.sections) {
      const at = preview.blocks.findIndex(block => block.block_id === preview.sectionAnchors[section.id]);
      if (at <= position && at >= best && at >= 0) { selected = section; best = at; }
    }
    return selected;
  }

  function jump(sectionId: string) {
    const section = lesson.sections.find(value => value.id === sectionId || value.blocks.some(block => block.id === sectionId));
    if (!section) return;
    state.select(section.blocks[0].id);
    frame.current?.contentWindow?.postMessage({ type: "jump", anchor: preview.sectionAnchors[section.id] || "intro" }, location.origin);
  }

  function sendLesson() {
    // Forward the complete validated delivery, including its scoped Word
    // website URL and independent confirmed narration/video blocks.
    frame.current?.contentWindow?.postMessage({
      type: "lesson-data", preview, courseId: lesson.course.id, scene, version: lesson.version,
    }, location.origin);
  }

  useEffect(() => {
    const handle = (event: MessageEvent) => {
      if (event.origin !== location.origin || event.source !== frame.current?.contentWindow || event.data?.source !== "jinke-published-lesson") return;
      if (event.data.type === "ready") sendLesson();
      if (event.data.type === "mounted") {
        mounted.current = true;
        const resume = entryBlock || resumeSave.restoredResume || progress.data?.resume || first.blocks[0].id;
        jump(resume);
      }
      if (event.data.type === "position" && mounted.current && typeof event.data.anchor === "string") {
        const section = sectionFor(event.data.anchor);
        useClassroom.getState().next(section.blocks[0].id);
      }
    };
    window.addEventListener("message", handle);
    return () => window.removeEventListener("message", handle);
  }, [lesson, scene, progress.data?.resume, resumeSave.restoredResume, entryBlock]);

  useEffect(() => {
    if (!progress.isSuccess) return;
    const candidate = entryBlock || resumeSave.restoredResume || progress.data?.resume;
    const initial = lesson.sections.flatMap(section => section.blocks).find(block => block.id === candidate)?.id || first.blocks[0].id;
    state.setLesson(JSON.stringify([...key, lesson.version]), initial);
    if (mounted.current) jump(initial);
  }, [progress.isSuccess, progress.data?.resume, lesson.version, entryBlock]);

  useEffect(() => () => useClassroom.getState().leave(), []);

  async function markRead() {
    if (saving || progress.data?.completed.includes(current.id)) return;
    setSaving(true);
    setSaveError("");
    try {
      const updated = await api<Progress>(path("/progress"), {
        method: "POST",
        body: JSON.stringify({ version: lesson.version, completed: current.id }),
        headers: { "Idempotency-Key": crypto.randomUUID() },
      });
      queryClient.setQueryData(["progress", ...key, lesson.version], updated);
      void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
    } catch (error) {
      setSaveError(error instanceof Error ? error.message : "阅读进度保存失败，请重试。");
    } finally {
      setSaving(false);
    }
  }

  return <div className="published-classroom aiz-classroom" style={{ "--tutor-width": `${tutorWidth.value}px` } as CSSProperties}>
    <div className="published-classroom-bar">
      <Link to={`/kecheng/${encodeURIComponent(lesson.course.id)}?scene=${encodeURIComponent(scene)}`} className="fanhu-lianjie"><ArrowLeft size={16} />课程概览</Link>
      <Link className="fanhu-lianjie" to={context.link("tupu") + "&anchor=" + encodeURIComponent(state.current || current.blocks[0]?.id || "")}>本节知识图谱</Link>
      <strong title={lesson.course.title}>{lesson.course.title}</strong>
      {formatMinuteTime(lesson.course.publishedAt) && (
        <span className="published-reading-time">
          发布于 {formatMinuteTime(lesson.course.publishedAt)}
        </span>
      )}
      <span className="published-reading-location">{current.title}</span>
      <span className="published-reading-count">{progress.data?.completed.length || 0} / {lesson.sections.length} 节已读</span>
      <Button size="sm" variant="outline" disabled={saving || !progress.isSuccess || progress.data?.completed.includes(current.id)} onClick={() => void markRead()}>
        <Check size={15} />{progress.data?.completed.includes(current.id) ? "本节已读" : saving ? "正在保存" : "标记本节已读"}
      </Button>
      <Button size="icon-sm" variant="ghost" aria-label="打开学习助教" title="打开学习助教" onClick={() => state.showAssistant(true)}><MessageCircle /></Button>
    </div>
    {progress.error && <ErrorView error={progress.error} retry={() => void progress.refetch()} />}
    {(saveError || resumeSave.error) && <p className="published-reading-error" role="alert">{saveError || resumeSave.error}</p>}
    <iframe ref={frame} className="published-classroom-frame" title={`${lesson.course.title}互动教材`} src="/portal-assets/published-lesson.html" onLoad={sendLesson} />
    <Suspense fallback={null}><Tutor lesson={lesson} onCitation={jump} /></Suspense>
    <ReadingBar reading={lessonReading} className={"langdu-tiao published-langdu" + (state.assistant ? " cebian-dakai" : "")} />
  </div>;
}
