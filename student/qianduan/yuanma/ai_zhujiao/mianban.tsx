import { Button } from "@/gongxiang/jichu/anniu";
import { Textarea } from "@/gongxiang/jichu/duohang_shuru";
import { useTextDraft } from "@/gongxiang/jichu/caogao";
import { prefersReducedMotion } from "@/gongxiang/jichu/dongxiao";
import type { Lesson } from "@/gongxiang/kecheng/xieyi";
import { useTutorConfiguration } from "@/zhujiao/peizhi";
import { useTutorCharacter } from "@/zhujiao/pianhao";
import type { TutorMood } from "@/zhujiao/xingxiang";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowDown, ArrowUp, Captions, Mic, MicOff,
  Minus, MoveHorizontal, Quote, Settings2, Square, X,
} from "lucide-react";
import { useEffect, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";
import { toast } from "sonner";
import { askAi, fetchStatus, type AiRequest } from "./jiekou";
import { useAiPreferences } from "./pianhao";
import { useAiWidth } from "./kuandu";
import { SettingsPanel } from "./shezhi";
import { useSpeech } from "./shengyin";
import { historyOf, MessageView, type AiMessage } from "./xiaoxi";
import { SelectionAsk } from "./xuanqu";
import { useIdleLife, useTeacherAction, VirtualTeacher } from "./xingxiang";
import { useVoiceInput } from "./yuyin_shuru";

export type AiHost = {
  course: string;
  scene: string;
  draftScope: string;
  open: boolean;
  current: string;
  celebration: number;
  onOpen: () => void;
  onClose: () => void;
  /** 点击课件正文时收起侧栏。 */
  onDismissCourse?: () => void;
  onInteract: () => void;
  onRead: () => void;
  onBusyChange: (busy: boolean) => void;
};

const starters = ["帮我梳理这份课件", "这段内容可以怎么理解？", "举个容易理解的例子"];

export default function AiTeacherPanel({ lesson, host, onCitation }: {
  lesson: Lesson;
  host: AiHost;
  onCitation: (blockId: string) => void;
}) {
  const { accountScope } = useTutorConfiguration();
  const { character } = useTutorCharacter();
  const width = useAiWidth();
  const prefs = useAiPreferences();
  const status = useQuery({ queryKey: ["ai-zhujiao-status"], queryFn: fetchStatus, staleTime: 300_000, retry: 1 });
  const speech = useSpeech(prefs, character);
  const draft = useTextDraft("jinke-ai-zhujiao-draft:v1:" + JSON.stringify([accountScope, host.draftScope]), 3000);
  const [messages, setMessages] = useState<AiMessage[]>([]);
  const [busy, setBusy] = useState(false);
  const [mood, setMood] = useState<TutorMood>("idle");
  const [action, play] = useTeacherAction();
  const [settings, setSettings] = useState(false);
  const [selection, setSelection] = useState("");
  const [atBottom, setAtBottom] = useState(true);
  const [greeted, setGreeted] = useState(false);
  const control = useRef<AbortController | null>(null);
  const scroll = useRef<HTMLDivElement>(null);
  const panel = useRef<HTMLElement>(null);
  const follow = useRef(true);
  const celebrated = useRef(host.celebration);
  const mounted = useRef(true);
  const voice = useVoiceInput((text, final) => {
    draft.write(text.slice(0, 3000));
    if (final) panel.current?.querySelector("textarea")?.focus();
  });
  const llmReady = status.data?.llm.ready !== false;

  useIdleLife(mood, busy, play);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; control.current?.abort(); host.onBusyChange(false); };
  }, []);
  // 选中的语音不可用（例如管理员关闭）时回到浏览器语音。
  useEffect(() => {
    const option = status.data?.tts.find((item) => item.id === prefs.speech);
    if (option && !option.available) prefs.update({ speech: "browser" });
  }, [status.data, prefs.speech]);
  useEffect(() => {
    if (celebrated.current === host.celebration) return;
    celebrated.current = host.celebration;
    if (host.celebration > 0 && !control.current) { setMood("celebrating"); play("hop"); }
  }, [host.celebration]);
  useEffect(() => {
    if (busy || speech.speaking || !["encouraging", "celebrating", "curious"].includes(mood)) return;
    const timer = setTimeout(() => setMood("idle"), 4500);
    return () => clearTimeout(timer);
  }, [mood, busy, speech.speaking]);
  useEffect(() => {
    if (speech.speaking) setMood("explaining");
    else if (mood === "explaining" && !busy) setMood("encouraging");
  }, [speech.speaking]);
  useEffect(() => {
    if (!host.open) return;
    if (!greeted) { setGreeted(true); play("wave"); }
    const frame = requestAnimationFrame(() => panel.current?.focus({ preventScroll: true }));
    return () => cancelAnimationFrame(frame);
  }, [host.open]);
  useEffect(() => {
    if (follow.current) scroll.current?.scrollTo({ top: scroll.current.scrollHeight });
  }, [messages, busy]);
  // 阅读位置只用于新问题的指代定位；滚动或切换小节不取消在途回答，也不清空对话。
  // 点击课件正文（不是选中文字、不是按钮）时收起侧栏；已发布课件在 iframe 内由朗读桥通知。
  useEffect(() => {
    if (!host.open || !host.onDismissCourse) return;
    const dismiss = (event: MouseEvent) => {
      const target = event.target;
      if (!(target instanceof Element) || !target.closest(".ketang-zhu,.ketang-mulu")) return;
      if (target.closest("button,a,input,select,textarea,.aiz-xuanqu") || window.getSelection()?.toString().trim()) return;
      host.onDismissCourse?.();
    };
    document.addEventListener("click", dismiss);
    return () => document.removeEventListener("click", dismiss);
  }, [host.open, host.onDismissCourse]);

  function citation(blockId: string) {
    play("point");
    // 让被引用的课件内容获得完整可视空间，再执行定位高亮。
    host.onDismissCourse?.();
    onCitation(blockId);
    requestAnimationFrame(() => {
      const element = document.getElementById(blockId);
      if (!element) return;
      element.classList.remove("aiz-gaoliang");
      void element.offsetWidth;
      element.classList.add("aiz-gaoliang");
      setTimeout(() => element.classList.remove("aiz-gaoliang"), 2400);
    });
  }

  function read(message: AiMessage) {
    if (speech.active === message.id) { speech.stop(); return; }
    host.onRead();
    play("nod");
    speech.speak(message.id, message.text + (message.extension ? "\n课外拓展：" + message.extension : ""));
  }

  async function send(text: string, previous?: AiRequest) {
    const prompt = text.trim();
    if (!prompt || prompt.length > 3000 || control.current) return;
    if (!llmReady) { toast.error("AI 助教尚未配置大模型，请联系老师或管理员。"); return; }
    speech.stop();
    const request: AiRequest = previous || {
      message: prompt, version: lesson.version, currentBlock: host.current || lesson.sections[0].blocks[0].id, mode: "auto",
      selection: selection || undefined, history: historyOf(messages, lesson.version),
    };
    const controller = new AbortController();
    control.current = controller;
    const id = crypto.randomUUID();
    follow.current = true;
    if (!previous) {
      if (prompt === draft.text.trim()) draft.write("");
      setSelection("");
    }
    setMessages((old) => [
      ...old,
      ...(previous ? [] : [{ id: crypto.randomUUID(), role: "user" as const, mode: request.mode, text: prompt, selection: request.selection, citations: [], followups: [] }]),
      { id, role: "assistant", mode: request.mode, text: "", citations: [], followups: [], partial: true, request },
    ]);
    setBusy(true);
    setMood("thinking");
    play("lean");
    // 只有真正发送问题时才暂停课件朗读，避免点击输入框就打断学习。
    host.onInteract();
    host.onBusyChange(true);
    const update = (change: (message: AiMessage) => AiMessage) =>
      setMessages((old) => old.map((message) => message.id === id ? change(message) : message));
    const collected = { text: "", extension: "", done: false };
    try {
      await askAi(host.course, host.scene, request, (event) => {
        if (!mounted.current || controller.signal.aborted) return;
        if (event.type === "meta" && event.mood) setMood(event.mood as TutorMood);
        if (event.type === "delta") { setMood("explaining"); collected.text += event.text; update((m) => ({ ...m, text: m.text + event.text })); }
        if (event.type === "extension") collected.extension = event.text;
        if (event.type === "extension") update((m) => ({ ...m, extension: event.text }));
        if (event.type === "citation" && lesson.sections.some((s) => s.blocks.some((b) => b.id === event.blockId)))
          update((m) => ({ ...m, citations: [...m.citations, { blockId: event.blockId, label: event.label, quote: event.quote }] }));
        if (event.type === "followups") update((m) => ({ ...m, followups: event.items }));
        if (event.type === "refusal") { setMood("curious"); play("tilt"); update((m) => ({ ...m, text: event.message, refused: true, partial: false })); }
        if (event.type === "done") { setMood("encouraging"); play("nod"); collected.done = true; update((m) => ({ ...m, partial: false })); }
      }, controller.signal);
    } catch (error) {
      const stopped = controller.signal.aborted;
      if (mounted.current) {
        setMood(stopped ? "idle" : "curious");
        const message = error instanceof Error ? error.message : "助教暂时不可用。";
        const friendly = /密钥|鉴权|余额|尚未配置|服务配置/.test(message)
          ? "AI 助教服务配置异常，请联系管理员。"
          : /超时/.test(message)
            ? "AI 回复超时，已保留当前问题，请稍后重试。"
            : /连接|网络|fetch|Failed/i.test(message)
              ? "网络连接不稳定，已保留当前问题，可以稍后重试。"
              : /权限|登录|不存在|开放/i.test(message)
                ? "当前课件暂时无法使用 AI 助教，请返回课程后重试。"
                : "助教暂时无法完成回答，可以稍后重试。";
        update((m) => ({ ...m, partial: false, error: !stopped, text: m.text || (stopped ? "已停止本次回复。" : friendly) }));
        if (!stopped) toast.error(friendly);
      }
    } finally {
      control.current = null;
      if (mounted.current) {
        setBusy(false);
        update((m) => ({ ...m, partial: false }));
      }
      host.onBusyChange(false);
    }
    if (mounted.current && collected.done && collected.text && prefs.autoRead)
      read({ id, role: "assistant", mode: request.mode, text: collected.text, extension: collected.extension, citations: [], followups: [] });
  }

  function askAboutSelection(text: string) {
    setSelection(text.slice(0, 1200));
    host.onOpen();
    play("point");
    requestAnimationFrame(() => panel.current?.querySelector("textarea")?.focus());
  }

  const selectionAsk = <SelectionAsk onAsk={askAboutSelection} />;

  function resize(event: ReactPointerEvent<HTMLDivElement>) {
    if (event.button !== 0) return;
    const handle = event.currentTarget;
    const container = handle.closest<HTMLElement>(".ketang-buju, .published-classroom");
    const startX = event.clientX;
    const startWidth = width.value;
    handle.setPointerCapture(event.pointerId);
    const end = () => {
      handle.removeEventListener("pointermove", moveNative);
      handle.removeEventListener("pointerup", end);
      handle.removeEventListener("pointercancel", end);
      width.select(Number(handle.dataset.width || startWidth));
      delete handle.dataset.width;
    };
    const moveNative = (next: PointerEvent) => {
      const value = width.clamp(startWidth + startX - next.clientX);
      container?.style.setProperty("--tutor-width", value + "px");
      handle.dataset.width = String(value);
    };
    handle.addEventListener("pointermove", moveNative);
    handle.addEventListener("pointerup", end, { once: true });
    handle.addEventListener("pointercancel", end, { once: true });
  }

  if (!host.open) return (
    <>
      {selectionAsk}
      <button type="button" className="zhujiao-huanqi aiz-huanqi" id="ketang-zhujiao-rukou" aria-expanded={false}
        aria-label="展开贝叶斯助教对话" onClick={() => { host.onOpen(); }}>
        <span>{speech.speaking ? "正在讲解，点我查看" : busy ? "正在整理回答…" : mood === "celebrating" ? "本节阅读已记录" : "有问题？问贝叶斯助教"}</span>
        <VirtualTeacher mood={mood} action={action} size="large" character={character} bubble={speech.speaking && prefs.subtitles ? speech.subtitle : undefined} />
      </button>
    </>
  );

  return (
    <>
      {selectionAsk}
      <aside ref={panel} tabIndex={-1} aria-labelledby="aiz-title"
        className="zhujiao-mianban aiz-mianban"
        onKeyDown={(event) => {
          if (event.key === "Escape" && !event.nativeEvent.isComposing) { event.preventDefault(); host.onClose(); }
        }}>
        <div className="aiz-kuandu-bing" role="separator" aria-orientation="vertical" aria-label="拖动调整助教宽度"
          aria-valuemin={320} aria-valuemax={640} aria-valuenow={width.value} tabIndex={0}
          onPointerDown={resize}
          onKeyDown={(event) => {
            if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
            event.preventDefault();
            width.select(width.value + (event.key === "ArrowLeft" ? 20 : -20));
          }} />
        <div className="aiz-tou">
          <div className="aiz-wutai">
            <VirtualTeacher mood={mood} action={action} size={messages.length ? "medium" : "large"} character={character} />
          </div>
          <div className="aiz-mingpai">
            <h2 id="aiz-title">贝叶斯助教</h2>
            <span><i data-state={busy ? "busy" : speech.speaking ? "speaking" : llmReady ? "ready" : "off"} />
              {speech.speaking ? "正在讲解…" : busy ? "正在思考…" : !llmReady ? "暂未连接" : "在线"}</span>
            <div className="aiz-gongju">
              <Button variant="ghost" size="icon-sm" aria-label="助教设置" aria-pressed={settings} onClick={() => setSettings(!settings)}><Settings2 /></Button>
              <Button variant="ghost" size="icon-sm" aria-label={width.wide ? "恢复标准宽度" : "加宽对话"} aria-pressed={width.wide} onClick={width.toggle}><MoveHorizontal /></Button>
              <Button variant="ghost" size="icon-sm" aria-label="收起对话" title="收起，老师回到右下角" onClick={host.onClose}><Minus /></Button>
            </div>
          </div>
        </div>
        {speech.speaking && prefs.subtitles && speech.subtitle && (
          <p className="aiz-zimu" aria-live="polite"><Captions size={14} />{speech.subtitle}
            <button type="button" aria-label="停止讲解" onClick={speech.stop}><Square size={12} /></button></p>
        )}
        {settings ? (
          <div className="duihua-gundong"><SettingsPanel status={status.data} onPreview={() =>
            speech.speak("aiz-preview", "同学你好，我是贝叶斯助教。有不懂的地方，随时问我。")} /></div>
        ) : (
          <>
            <div className="duihua-gundong" ref={scroll} role="log" aria-label="与贝叶斯助教的对话" aria-live="off" aria-busy={busy}
              onScroll={() => {
                const el = scroll.current;
                if (!el) return;
                follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 55;
                setAtBottom(follow.current);
              }}>
              {!messages.length ? (
                <div className="zhujiao-huanying">
                  <h3>同学你好</h3>
                  {!llmReady && <p className="aiz-tishi" role="alert">管理员尚未配置大模型，暂时只能使用朗读功能。</p>}
                  <div className="zhujiao-jianyi">
                    {starters.map((text) => (
                      <button key={text} type="button" disabled={busy} onClick={() => void send(text)}>{text}<ArrowUp size={14} /></button>
                    ))}
                  </div>
                </div>
              ) : messages.map((message, index) => (
                <MessageView key={message.id} message={message} last={index === messages.length - 1} busy={busy}
                  reading={speech.active === message.id} onCitation={citation} onRead={() => read(message)}
                  onRetry={() => message.request && void send(message.request.message, message.request)}
                  onFollowup={(text) => void send(text)} />
              ))}
            </div>
            {!atBottom && (
              <Button className="xin-xiaoxi" size="sm" variant="outline" onClick={() => {
                follow.current = true;
                scroll.current?.scrollTo({ top: scroll.current.scrollHeight, behavior: prefersReducedMotion() ? "instant" : "smooth" });
              }}>回到最新消息<ArrowDown data-icon="inline-end" /></Button>
            )}
            <div className="zhujiao-shuru">
              {selection && (
                <div className="daifasong-kuaizhao aiz-daifasong">
                  <Quote size={13} /><span title={selection}>针对选中内容：{selection}</span>
                  <Button size="icon-sm" variant="ghost" aria-label="移除选中内容" onClick={() => setSelection("")}><X /></Button>
                </div>
              )}
              <form onSubmit={(event) => { event.preventDefault(); void send(draft.text); }}>
                <Textarea aria-label="向贝叶斯助教提问" placeholder={voice.listening ? "正在听你说…" : "想问什么，直接说…"}
                  value={draft.text} maxLength={3000}
                  onChange={(event) => draft.write(event.target.value)}
                  onFocus={() => { if (speech.active) speech.stop(); }}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                      event.preventDefault();
                      void send(draft.text);
                    }
                  }} />
                <div className="hang fenli">
                  <span>{voice.error || "Enter 发送 · Shift + Enter 换行"}</span>
                  <div className="aiz-anniu">
                    {voice.supported && (
                      <Button type="button" size="icon-sm" variant={voice.listening ? "default" : "ghost"}
                        aria-label={voice.listening ? "结束语音输入" : "语音提问"} onClick={() => voice.listening ? voice.stop() : (speech.stop(), voice.start())}>
                        {voice.listening ? <MicOff /> : <Mic />}
                      </Button>
                    )}
                    {busy ? (
                      <Button type="button" size="icon-sm" aria-label="停止回复" onClick={() => control.current?.abort()}><Square /></Button>
                    ) : (
                      <Button type="submit" size="icon-sm" aria-label="发送问题" disabled={!draft.text.trim()}><ArrowUp /></Button>
                    )}
                  </div>
                </div>
              </form>
              {draft.error && <small role="alert">{draft.error}</small>}
            </div>
          </>
        )}
      </aside>
    </>
  );
}
