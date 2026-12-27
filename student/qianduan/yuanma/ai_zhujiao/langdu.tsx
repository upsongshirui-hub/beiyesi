import { Button } from "@/gongxiang/jichu/anniu";
import { prefersReducedMotion } from "@/gongxiang/jichu/dongxiao";
import { useTutorCharacter } from "@/zhujiao/pianhao";
import { ChevronDown, ChevronLeft, ChevronRight, Headphones, Pause, Play, Volume2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type RefObject } from "react";
import { toast } from "sonner";
import { createSpeaker } from "./langdian";
import { useAiPreferences } from "./pianhao";
import { useTutorVoice } from "@/zhujiao/yuyin";

export type ReaderParagraph = { id: string; text: string; blockId: string };
type ReaderBlock = { id: string; text: string; paragraphs: { id: string; text: string }[] };

type Options = {
  /** 已发布互动课件的 iframe；不传则使用 React 渲染的正文块。 */
  frame?: RefObject<HTMLIFrameElement | null>;
  fallback?: { id: string; text: string }[];
  /** 把 iframe 中的块 id 映射为课件块 id，用于助教定位与进度记录。 */
  resolve?: (readerBlockId: string) => string | undefined;
  onFocusBlock?: (blockId: string) => void;
  /** 观看视频、运行代码等可视化操作期间为 true，朗读会暂停。 */
  blocked?: string;
  /** 学生点击课件正文（非操作控件）时调用，用于收起助教侧栏。 */
  onLessonClick?: () => void;
};

const STATE_IDLE = { ready: false, playing: false, index: 0, position: 0, title: "", blocked: "" };

/**
 * 教材课文朗读。
 *
 * - 按“段”朗读，段与页面元素一一对应，滚动或翻页都不会中断；
 * - 学生点课件里的任意段落即可从那里开始听；
 * - 观看视频、运行代码等操作时自动暂停，之后可手动继续。
 */
export function useLessonReading({ frame, fallback, resolve, onFocusBlock, blocked, onLessonClick }: Options) {
  const prefs = useAiPreferences();
  const { character } = useTutorCharacter();
  const [state, setState] = useState(STATE_IDLE);
  const blocksRef = useRef<ReaderBlock[]>([]);
  const paragraphsRef = useRef<ReaderParagraph[]>([]);
  const indexRef = useRef(0);
  const stopRef = useRef<(() => void) | null>(null);
  const playingRef = useRef(false);
  const playRequest = useRef(0);
  const measureWait = useRef<((blocks: ReaderBlock[]) => void) | null>(null);
  const blockedRef = useRef("");
  const speaker = useMemo(() => createSpeaker(prefs, character), [prefs.speech, prefs.rate, character]);
  const resolver = useRef(resolve);
  resolver.current = resolve;
  const focus = useRef(onFocusBlock);
  focus.current = onFocusBlock;
  const lessonClick = useRef(onLessonClick);
  lessonClick.current = onLessonClick;
  const owner = useTutorVoice((voice) => voice.owner);

  const post = useCallback((type: string, detail: Record<string, unknown> = {}) => {
    frame?.current?.contentWindow?.postMessage({ type, ...detail }, location.origin);
  }, [frame]);

  const apply = useCallback((blocks: ReaderBlock[]) => {
    blocksRef.current = blocks;
    paragraphsRef.current = blocks.flatMap((block) =>
      (block.paragraphs?.length ? block.paragraphs : [{ id: block.id, text: block.text }])
        .map((paragraph) => ({ id: paragraph.id, text: paragraph.text, blockId: block.id })));
  }, []);

  const measure = useCallback(() => {
    if (!frame) {
      apply((fallback || []).filter((block) => block.text).map((block) => ({
        id: block.id, text: block.text, paragraphs: [{ id: block.id, text: block.text }],
      })));
      return Promise.resolve();
    }
    return new Promise<void>((done) => {
      measureWait.current = () => done();
      post("read-request", { requestId: "manual" });
      // 课件尚未就绪时给出兜底，避免按钮一直没有反应。
      setTimeout(() => { if (measureWait.current) { const wait = measureWait.current; measureWait.current = null; wait(blocksRef.current); done(); } }, 1200);
    });
  }, [apply, fallback, frame, post]);

  const setPlaying = useCallback((playing: boolean) => {
    playingRef.current = playing;
    setState((current) => ({ ...current, ready: true, playing }));
    post("read-state", { playing });
  }, [post]);

  const finish = useCallback(() => {
    stopRef.current = null;
    setPlaying(false);
    post("read-clear");
    toast.success("本章教材已朗读完毕，可以继续实验与练习。");
  }, [post, setPlaying]);

  const playFrom = useCallback((index: number) => {
    const paragraphs = paragraphsRef.current;
    if (!paragraphs.length) { setPlaying(false); return; }
    if (index >= paragraphs.length) { finish(); return; }
    const target = Math.max(0, index);
    indexRef.current = target;
    if (!playingRef.current) { playingRef.current = true; post("read-state", { playing: true }); }
    const paragraph = paragraphs[target];
    const section = blocksRef.current.findIndex((block) => block.id === paragraph.blockId);
    setState((current) => ({
      ...current, ready: true, playing: true, index: target, position: Math.max(0, section),
      title: paragraph.text.length > 34 ? paragraph.text.slice(0, 34) + "…" : paragraph.text,
    }));
    post("read-mark", { readerId: paragraph.id });
    stopRef.current = speaker.speak(paragraph.text, {
      owner: "lesson",
      limit: 110,
      nextText: paragraphs[target + 1]?.text,
      onEnd: () => playFrom(target + 1),
      onFallback: () => toast.message("在线语音暂不可用，已改用浏览器语音继续朗读。"),
      onError: () => {
        setPlaying(false);
        toast.error("朗读暂不可用，请检查设备声音；教材仍可继续阅读。");
      },
    });
  }, [finish, post, setPlaying, speaker]);

  const play = useCallback(async (index?: number) => {
    if (blocked) {
      setState((current) => ({ ...current, blocked: `${blocked}，请完成当前操作后继续朗读` }));
      return;
    }
    const request = ++playRequest.current;
    blockedRef.current = "";
    if (!paragraphsRef.current.length) await measure();
    if (request !== playRequest.current) return;
    speaker.resetFallback();
    playFrom(index ?? indexRef.current);
  }, [blocked, measure, playFrom, speaker]);

  const pause = useCallback(() => {
    playRequest.current++;
    stopRef.current?.();
    stopRef.current = null;
    setPlaying(false);
  }, [setPlaying]);

  /** 可视化操作打断朗读：暂停并显示原因，学生可从当前段落继续。 */
  const interrupt = useCallback((reason: string) => {
    if (!playingRef.current) return;
    pause();
    setState((current) => ({ ...current, blocked: reason + "，朗读已暂停，点继续从本段接着听" }));
  }, [pause]);

  const toggle = useCallback(() => {
    if (playingRef.current) pause();
    else void play();
  }, [pause, play]);

  const goTo = useCallback((index: number) => {
    if (playingRef.current) playFrom(index);
    else {
      const target = Math.min(Math.max(0, paragraphsRef.current.length - 1), Math.max(0, index));
      indexRef.current = target;
      const blockId = paragraphsRef.current[target]?.blockId;
      const position = Math.max(0, blocksRef.current.findIndex(block => block.id === blockId));
      setState(current => ({ ...current, index: target, position }));
    }
  }, [playFrom]);

  const stepBlock = useCallback((offset: number) => {
    const blocks = blocksRef.current;
    if (!blocks.length) return;
    const currentBlockId = paragraphsRef.current[indexRef.current]?.blockId;
    const position = Math.max(0, blocks.findIndex((block) => block.id === currentBlockId));
    const next = Math.min(blocks.length - 1, Math.max(0, position + offset));
    const index = blocks.slice(0, next).reduce((sum, block) => sum + Math.max(1, block.paragraphs.length), 0);
    if (playingRef.current) playFrom(index);
    else goTo(index);
    const target = blocks[next]?.id;
    if (target) focus.current?.(resolver.current?.(target) || target);
  }, [goTo, playFrom]);

  const pickById = useCallback((readerId: string) => {
    const index = paragraphsRef.current.findIndex((paragraph) => paragraph.id === readerId);
    if (index < 0) return false;
    void play(index);
    // iframe 内已经定位到学生点击的段落，再跳一次小节会把它滚回开头。
    if (!frame) focus.current?.(resolver.current?.(readerId) || readerId);
    return true;
  }, [frame, play]);

  // React 渲染的正文（互动预览）：学生点任意一段，就从那一段开始读。
  useEffect(() => {
    if (frame) return;
    const root = document.querySelector(".ketang-zhu");
    if (!root) return;
    const handle = (event: Event) => {
      const target = event.target instanceof Element ? event.target.closest("[id]") : null;
      if (!target || target.closest("button, a, input, select, textarea, .ketang-mulu")) return;
      if (window.getSelection()?.toString().trim()) return;
      if (!paragraphsRef.current.some((paragraph) => paragraph.id === target.id)) return;
      event.preventDefault();
      pickById(target.id);
    };
    root.addEventListener("click", handle, true);
    return () => root.removeEventListener("click", handle, true);
  }, [frame, pickById]);

  // 课件内的段落数据（首次挂载与重新测量）、点击某段、以及阅读位置。
  useEffect(() => {
    if (!frame) {
      apply((fallback || []).filter((block) => block.text).map((block) => ({
        id: block.id, text: block.text, paragraphs: [{ id: block.id, text: block.text }],
      })));
      setState((current) => ({ ...current, ready: true }));
      return;
    }
    const handle = (event: MessageEvent) => {
      if (event.origin !== location.origin || event.source !== frame.current?.contentWindow) return;
      const data = event.data as Record<string, unknown>;
      if (data?.source !== "jinke-lesson-reader") return;
      if (data.type === "read-blocks") {
        apply((data.blocks as ReaderBlock[]) || []);
        setState((current) => ({ ...current, ready: true }));
        measureWait.current?.(blocksRef.current);
        measureWait.current = null;
        return;
      }
      if (data.type === "read-pick" && typeof data.readerId === "string") {
        pickById(data.readerId);
        return;
      }
      if (data.type === "read-activity" && typeof data.reason === "string") {
        interrupt(data.reason);
        return;
      }
      if (data.type === "lesson-click") {
        lessonClick.current?.();
        return;
      }
      if (data.type === "read-position" && typeof data.readerId === "string" && !playingRef.current) {
        const index = paragraphsRef.current.findIndex((paragraph) => paragraph.id === data.readerId);
        if (index >= 0) goTo(index);
      }
    };
    window.addEventListener("message", handle);
    return () => window.removeEventListener("message", handle);
  }, [apply, fallback, frame, pickById, interrupt, goTo]);

  // 观看视频、运行代码等操作时暂停；如果是朗读途中被打断，把原因显示出来。
  useEffect(() => {
    if (blocked && playingRef.current) {
      pause();
      blockedRef.current = blocked;
    }
    setState((current) => ({ ...current, blocked: blocked && !playingRef.current ? (blockedRef.current || blocked) : "" }));
    if (!blocked) blockedRef.current = "";
  }, [blocked, pause]);

  // 智能助教开始回答或讲解（其他朗读接管声音）时，教材朗读暂停而不是“假装还在播放”。
  useEffect(() => {
    if (playingRef.current && owner !== null && owner !== "lesson") {
      stopRef.current = null;
      setPlaying(false);
      setState((current) => ({ ...current, blocked: "智能助教正在讲解你的问题，教材朗读已暂停" }));
    }
  }, [owner, setPlaying]);

  useEffect(() => {
    setPlaying(false);
    return () => {
      playRequest.current++;
      speaker.stop();
      stopRef.current = null;
      playingRef.current = false;
      post("read-clear");
    };
  }, [post, setPlaying, speaker]);

  const paragraphCount = paragraphsRef.current.length;
  return {
    ready: state.ready, playing: state.playing, index: state.index, total: paragraphCount,
    blockPosition: state.position, blockTotal: blocksRef.current.length, title: state.title,
    blockedReason: state.blocked,
    play: (index?: number) => { setState((current) => ({ ...current, blocked: "" })); void play(index); },
    pause, toggle, interrupt,
    next: () => goTo(indexRef.current + 1),
    prev: () => goTo(indexRef.current - 1),
    nextBlock: () => stepBlock(1),
    prevBlock: () => stepBlock(-1),
    startHere: () => void play(state.index),
    paragraphCount,
  };
}

export type LessonReading = ReturnType<typeof useLessonReading>;

/** 教材朗读条：位置与原有朗读条一致（底部居中），随助教面板展开自动让位。 */
export function ReadingBar({ reading, className }: { reading: LessonReading; className?: string }) {
  const prefs = useAiPreferences();
  const [collapsed, setCollapsed] = useState(false);
  const canPlay = reading.ready && reading.paragraphCount > 0;
  if (collapsed) {
    return (
      <button
        type="button"
        className={"langdu-fubiao" + (reading.playing ? " is-playing" : "")}
        onClick={() => setCollapsed(false)}
        aria-label="展开教材朗读浮窗"
        title={reading.playing ? "正在朗读，点击展开朗读条" : "展开教材朗读条"}
      >
        <Headphones size={20} />
        {reading.playing && <span className="langdu-fubiao-bo" aria-hidden="true" />}
      </button>
    );
  }
  return (
    <div className={className}>
      <Button
        variant={reading.playing ? "secondary" : "default"}
        size="icon"
        disabled={!canPlay}
        onClick={() => (reading.playing ? reading.pause() : reading.play())}
        aria-label={reading.playing ? "暂停教材朗读" : "开始教材朗读"}
      >
        {reading.playing ? <Pause /> : <Play />}
      </Button>
      <div className="langdu-zhuangtai">
        <strong>
          <Headphones size={14} />
          {reading.playing ? "正在朗读：" : "教材朗读 · "}
          {reading.title || "点击正文即可朗读"}
        </strong>
        <small>
          {reading.playing
            ? "可以随时滚动或翻页，朗读不会中断；点课件中的任意一段，就从那里开始听"
            : reading.blockedReason || "点课件里的任意一段，就从那段开始听"}
        </small>
      </div>
      <div className="langdu-duanluo">
        <Button variant="ghost" size="icon-sm" aria-label="上一段" disabled={!canPlay || reading.index <= 0} onClick={reading.prev}>
          <ChevronLeft />
        </Button>
        <span>段落 {Math.min(reading.index + 1, Math.max(1, reading.paragraphCount))} / {reading.paragraphCount || 0}</span>
        <Button variant="ghost" size="icon-sm" aria-label="下一段" disabled={!canPlay || reading.index >= reading.paragraphCount - 1} onClick={reading.next}>
          <ChevronRight />
        </Button>
      </div>
      <div className="langdu-duanluo">
        <Button variant="ghost" size="icon-sm" aria-label="上一节" disabled={!canPlay || reading.blockPosition <= 0} onClick={reading.prevBlock}>
          <ChevronLeft />
        </Button>
        <span>小节 {Math.min(reading.blockPosition + 1, Math.max(1, reading.blockTotal))} / {reading.blockTotal || 0}</span>
        <Button variant="ghost" size="icon-sm" aria-label="下一节" disabled={!canPlay || reading.blockPosition >= reading.blockTotal - 1} onClick={reading.nextBlock}>
          <ChevronRight />
        </Button>
      </div>
      <Button variant="outline" size="sm" disabled={!canPlay} onClick={reading.startHere} title="从你正在看的这一段落开始朗读">
        从这里开始听
      </Button>
      <label className="yusu">
        <Volume2 size={16} />
        <select aria-label="朗读语速" value={prefs.rate} onChange={(event) => prefs.update({ rate: Number(event.target.value) })}>
          {[0.75, 1, 1.25, 1.5].map((rate) => <option key={rate} value={rate}>{rate}×</option>)}
        </select>
      </label>
      <Button
        variant="ghost"
        size="sm"
        className="langdu-shouqi"
        onClick={() => setCollapsed(true)}
        aria-label="收起朗读浮窗"
        title="收起为圆形浮标"
      >
        <ChevronDown size={15} />
        <span>收起</span>
      </Button>
      <span className="sr-only" aria-live="polite">
        {reading.playing ? `正在朗读第 ${reading.index + 1} 段，共 ${reading.paragraphCount} 段` : ""}
      </span>
      {!canPlay && <small className="langdu-dengdai">{reading.ready ? "本节暂无可朗读的文字。" : "正在准备课文…"}</small>}
      <span hidden={!prefersReducedMotion()} />
    </div>
  );
}
