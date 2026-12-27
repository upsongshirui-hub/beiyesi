import { ArrowRight, ArrowUpRight, BookOpen, Check, ChevronDown, ClipboardCopy, Copy, History, Mic, MicOff, Pin, Plus, Quote, RefreshCw, Scale, Send, Sparkles, Square, Volume2, VolumeX, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { EmptyView, ErrorView } from "@/gongxiang/jichu/fankui";
import { useTextDraft } from "@/gongxiang/jichu/caogao";
import { prefersReducedMotion } from "@/gongxiang/jichu/dongxiao";
import { api, post } from "@/gongxiang/jiekou/qingqiu";
import { Sheet, SkeletonPage } from "@/gongxiang/sheji/zujian";
import { useVoiceInput } from "@/ai_zhujiao/yuyin_shuru";
import { playTutorVoice, stopTutorVoice, useTutorVoice } from "@/zhujiao/yuyin";
import { useSession } from "@/yingyong/huihua";
import { useQueryClient } from "@tanstack/react-query";
import { AcademyNav } from "./daohang";
import { portraitSource } from "./tupian";
import { academyAssetUrl, streamChat, useAcademy, type ChatMode, type ClassResource, type RecentSession, type Reply, type Scholar, type Session } from "./shuju";
import "./yangshi.css";
import "./huiketing.css";

const MODES: { id: ChatMode; name: string; hint: string }[] = [
  { id: "free", name: "自由对话", hint: "从你关心的问题或身边的例子开始。" },
  { id: "socratic", name: "苏格拉底式追问", hint: "学者每轮只问一个问题，引导你自己得出结论。" },
  { id: "debate", name: "辩论", hint: "你为一个主张辩护，学者从反面检验，最后由你修订。" },
];
type Trace = { sources: { title: string; location: string; kind: string }[]; stage: "retrieving" | "composing" | "checking" | "done" };
type Message = {
  id: string; role: "student" | "scholar" | "system"; text: string; reply?: Reply;
  status?: "streaming" | "stopped" | "error" | "done"; trace?: Trace; question?: string;
};
type Thread = { messages: Message[]; pinned: string[]; loaded: boolean };
const uid = () => Math.random().toString(36).slice(2, 10);
const emptyThread = (): Thread => ({ messages: [], pinned: [], loaded: false });

function Portrait({ scholar, className = "" }: { scholar: Pick<Scholar, "name" | "portrait" | "portrait_asset_id">; className?: string }) {
  const src = portraitSource(scholar);
  return src ? <img className={className} src={src} alt={scholar.name + "肖像"} /> :
    <span className={"xy-hk-monogram " + className} aria-hidden="true">{scholar.name.slice(0, 1)}</span>;
}

/** 平滑打字：服务端分片到达的节奏不均匀，这里按固定速度把已到达的文字“写”出来。 */
function useTypewriter(target: string, active: boolean) {
  const [shown, setShown] = useState(active ? "" : target);
  const ref = useRef(shown);
  useEffect(() => {
    if (!active || prefersReducedMotion()) { ref.current = target; setShown(target); return; }
    let frame = 0, last = performance.now();
    const step = (t: number) => {
      const behind = target.length - ref.current.length;
      if (behind > 0) {
        const speed = Math.max(28, behind * 3.2); // 落后越多写得越快，避免越拖越长
        const n = Math.max(1, Math.floor(((t - last) / 1000) * speed));
        if (n >= 1) { ref.current = target.slice(0, ref.current.length + n); setShown(ref.current); last = t; }
      } else last = t;
      frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [target, active]);
  return shown;
}

function Chooser() {
  const query = useAcademy<Scholar[]>("/xueyuan/scholars");
  if (query.isPending) return <SkeletonPage cards={3} label="正在载入学者" />;
  if (query.error) return <ErrorView error={query.error} retry={() => void query.refetch()} />;
  if (!query.data.length) return <EmptyView title="暂无已发布的学者" description="学者档案发布后，可以从这里进入会客厅。" />;
  return <div className="xy-hk-chooser">
    {query.data.slice(0, 9).map(s => <Link key={s.slug} to={"/xueyuan/xuezhe/" + encodeURIComponent(s.slug)} className="xy-hk-choice">
      <span className="xy-hk-choice-art"><Portrait scholar={s} /></span>
      <span><strong>{s.name}</strong><small>{s.field}</small><em>{s.question}</em></span><ArrowRight size={15} />
    </Link>)}
  </div>;
}

export default function Study() {
  const { slug } = useParams();
  const [params] = useSearchParams();
  const resourceId = params.get("class_resource_id") ?? "";
  if (!slug) return <div className="ye-rongqi xy-page">
    <div className="xy-page-top"><Link className="fanhu-lianjie" to="/xueyuan/xuezhe">← 经济学家画廊</Link><AcademyNav /></div>
    <header className="xy-hk-intro"><span className="xy-eyebrow">智商博学学苑空间 · 会客厅</span><h1>今天，想和谁讨论？</h1>
        <p>依据已入库的著作和导读，讨论三位学者的分析方法。</p></header>
    <Chooser />
  </div>;
  return <Salon key={slug + ":" + resourceId} slug={slug} resourceId={resourceId} />;
}

function fromStored(session: Session): Thread {
  return {
    loaded: true, pinned: session.board?.pinned ?? [],
    messages: session.messages.map(m => ({ id: m.id, role: m.role, text: m.text, reply: m.reply, status: "done" as const })),
  };
}

function Salon({ slug, resourceId }: { slug: string; resourceId: string }) {
  const [params] = useSearchParams();
  const { user } = useSession();
  const qc = useQueryClient();
  const query = useAcademy<Scholar>("/xueyuan/scholars/" + encodeURIComponent(slug));
  const resourceQuery = useAcademy<ClassResource>("/xueyuan/class-resources/" + encodeURIComponent(resourceId), !!resourceId);
  const resource = resourceQuery.data;
  const contextReady = !resourceId || resource?.scholar?.slug === slug;
  const [mode, setMode] = useState<ChatMode>((params.get("mode") as ChatMode) || "free");
  const [threads, setThreads] = useState<Record<ChatMode, Thread>>({ free: emptyThread(), socratic: emptyThread(), debate: emptyThread() });
  const [busy, setBusy] = useState(false);
  const [autoRead, setAutoRead] = useState(false);
  const [listening, setListening] = useState(false);
  const [history, setHistory] = useState(false);
  const draftKey = ["academy-question", user?.tenantId, user?.id, slug, mode];
  const draft = useTextDraft(JSON.stringify(resourceId ? [...draftKey, resourceId] : draftKey), 3000, mode === "free" ? params.get("question") || "" : "");
  const sessionPath = "/xueyuan/scholars/" + encodeURIComponent(slug) + "/session";
  const sessionParams = "?" + new URLSearchParams(resourceId ? { mode, class_resource_id: resourceId } : { mode });
  const flow = useRef<HTMLDivElement>(null);
  const controller = useRef<AbortController | null>(null);
  const stick = useRef(true);
  const speaking = useTutorVoice(s => s.speaking && !!s.owner?.startsWith("academy-"));
  const voiceInput = useVoiceInput((text) => draft.write(text.slice(0, 3000)));
  const scholar = query.data;
  const thread = threads[mode];
  const stage = busy ? "thinking" : speaking ? "speaking" : listening || voiceInput.listening ? "listening" : "idle";

  const update = useCallback((target: ChatMode, change: (t: Thread) => Thread) => {
    setThreads(previous => ({ ...previous, [target]: change(previous[target]) }));
  }, []);

  useEffect(() => () => { stopTutorVoice(); controller.current?.abort(); }, []);
  // 只有用户停在底部时才自动跟随滚动，向上翻阅时不打扰。
  useEffect(() => {
    const el = flow.current;
    if (el && stick.current) el.scrollTo({ top: el.scrollHeight, behavior: prefersReducedMotion() ? "auto" : "smooth" });
  });
  // 载入存档：每种模式各一条会话。没有存档时请学者开场。
  useEffect(() => {
    if (!scholar || !contextReady || thread.loaded) return;
    let cancelled = false;
    api<Session>(sessionPath + sessionParams).then(session => {
      if (cancelled) return;
      update(mode, () => fromStored(session));
      if (!session.messages.length) void ask("", { opening: true, target: mode });
    }).catch(() => { if (!cancelled) update(mode, t => ({ ...t, loaded: true })); });
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scholar, contextReady, mode, thread.loaded, sessionPath, sessionParams]);

  function speak(id: string, text: string) {
    if (!scholar) return;
    playTutorVoice({ owner: "academy-" + id, text, rate: scholar.voice?.rate ?? 1, character: scholar.voice?.character ?? "male" });
  }

  async function ask(text: string, options: { opening?: boolean; regenerate?: boolean; target?: ChatMode } = {}) {
    const target = options.target ?? mode;
    const message = text.trim();
    if (busy || (!options.opening && !message)) return;
    const id = uid();
    stick.current = true;
    update(target, t => {
      let messages = t.messages;
      if (options.regenerate) {
        const last = messages.length - 1;
        if (messages[last]?.role === "scholar") messages = messages.slice(0, last);
      } else if (!options.opening) messages = [...messages, { id: uid(), role: "student", text: message }];
      return { ...t, messages: [...messages, { id, role: "scholar", text: "", status: "streaming", question: message, trace: { sources: [], stage: "retrieving" } }] };
    });
    if (!options.opening && !options.regenerate && draft.text.trim() === message) draft.write("");
    setBusy(true);
    stopTutorVoice();
    const abort = new AbortController();
    controller.current = abort;
    const patch = (change: (m: Message) => Message) =>
      update(target, t => ({ ...t, messages: t.messages.map(m => m.id === id ? change(m) : m) }));
    try {
      await streamChat(slug, { mode: target, message, regenerate: options.regenerate, class_resource_id: resourceId || undefined }, event => {
        if (event.type === "status") patch(m => ({ ...m, trace: { sources: event.sources ?? m.trace?.sources ?? [], stage: event.stage } }));
        else if (event.type === "delta") patch(m => ({ ...m, text: m.text + event.text }));
        else if (event.type === "reply") {
          patch(m => ({ ...m, text: event.reply.text, reply: event.reply, status: "done", trace: { sources: m.trace?.sources ?? [], stage: "done" } }));
          if (autoRead) speak(id, event.reply.text);
        } else if (event.type === "error") patch(m => ({ ...m, status: "error", text: m.text || event.message, trace: { sources: m.trace?.sources ?? [], stage: "done" } }));
      }, abort.signal);
      void qc.invalidateQueries({ queryKey: ["academy"], predicate: q => String(q.queryKey[3] ?? "").startsWith("/xueyuan/sessions") });
    } catch (error) {
      if (abort.signal.aborted) patch(m => ({ ...m, status: "stopped", trace: { sources: m.trace?.sources ?? [], stage: "done" } }));
      else patch(m => ({ ...m, status: "error", text: m.text || (error instanceof Error ? error.message : "学者暂时无法回应。") }));
    } finally { setBusy(false); controller.current = null; }
  }

  function stop() { controller.current?.abort(); }

  function pin(text: string) {
    const next = thread.pinned.includes(text) ? thread.pinned : [...thread.pinned, text];
    update(mode, t => ({ ...t, pinned: next }));
    void post(sessionPath + "/board" + sessionParams, { pinned: next }, "PUT").catch(() => {});
    toast.success("已收入思路板");
  }
  async function restart() {
    controller.current?.abort();
    try { await api(sessionPath + sessionParams, { method: "DELETE" }); }
    catch { /* 没有存档时忽略 */ }
    update(mode, () => ({ ...emptyThread(), loaded: true }));
    void ask("", { opening: true, target: mode });
  }
  if (query.isPending || (resourceId && resourceQuery.isPending)) return <SkeletonPage cards={3} label="正在请学者入座" />;
  if (!contextReady) return <div className="ye-rongqi xy-page">
    <Link className="fanhu-lianjie" to="/geren/banji">← 我的班级</Link>
    <ErrorView error={resourceQuery.error ?? new Error("这位学者未加入本次班级讨论。")} retry={() => void resourceQuery.refetch()} />
  </div>;
  if (query.error || !scholar) return <div className="ye-rongqi xy-page"><ErrorView error={query.error ?? new Error("学者资料尚未发布。")} retry={() => void query.refetch()} /></div>;

  const replies = thread.messages.filter(m => m.reply).map(m => m.reply!);
  const concepts = [...new Map(Object.values(threads).flatMap(t => t.messages.flatMap(m => m.reply?.concepts ?? [])).map(c => [c.id, c])).values()];
  const step = Math.max(0, ...replies.map(r => r.step ?? 0));
  const claims = [...new Set([...replies.map(r => r.claim).filter(Boolean) as string[], ...thread.pinned])];
  const studentClaims = thread.messages.filter(m => m.role === "student").map(m => m.text);
  const counters = replies.map(r => r.counter).filter(Boolean) as string[];
  const revised = [...replies].reverse().find(r => r.stance === "revise")?.claim;
  const lastScholar = [...thread.messages].reverse().find(m => m.role === "scholar");
  const followups = lastScholar?.status === "done" ? lastScholar.reply?.followups ?? [] : [];
  const era = scholar.era ?? [];
  const turns = studentClaims.length;

  function exportNotes() {
    const lines = [`与${scholar!.name}的讨论（${MODES.find(m => m.id === mode)!.name}）`, "", "论点：", ...claims.map(c => "· " + c),
      "", "涉及概念：" + concepts.map(c => c.name).join("、")];
    void navigator.clipboard?.writeText(lines.join("\n")).then(() => toast.success("思路板已复制，可粘贴到笔记"));
  }

  return <div className="ye-rongqi xy-page xy-salon" style={{ ["--xy-accent" as string]: scholar.accent || "#8a5a35" }}>
    <div className="xy-page-top"><Link className="fanhu-lianjie"
      to={resource ? "/geren/banji/" + encodeURIComponent(resource.classroom_id) : "/xueyuan/xuezhe"}>
      {resource ? "← 返回班级" : "← 经济学家画廊"}</Link><AcademyNav /></div>
    {resource && <section className="xy-class-context" aria-label="班级讨论">
      <strong>{resource.book ? "班级阅读 · " + resource.book.title : "班级讨论"}</strong>
      {resource.question && <><p>{resource.question}</p><button className="xy-quiet-link" type="button"
        onClick={() => draft.write(resource.question)}>用老师的问题开场</button></>}
      {resource.book?.pdf_asset_id && <a className="xy-quiet-link" href={academyAssetUrl(resource.book.pdf_asset_id)}
        target="_blank" rel="noopener">阅读 PDF <ArrowUpRight size={14} /></a>}
    </section>}
    <div className="xy-salon-grid">
      <aside className="xy-salon-dossier" aria-label="学者档案">
        <div className="xy-salon-stage" data-state={stage}>
          <Portrait scholar={scholar} />
          <span className="xy-salon-glow" aria-hidden="true" />
          <button type="button" className={"xy-salon-voice" + (autoRead ? " on" : "")} aria-pressed={autoRead}
            onClick={() => { setAutoRead(!autoRead); if (autoRead) stopTutorVoice(); }} title={scholar.voice?.label || "合成音色"}>
            {autoRead ? <Volume2 size={14} /> : <VolumeX size={14} />}{autoRead ? "朗读开" : "朗读关"}</button>
          <span className="xy-salon-state" role="status">
            <span className="xy-salon-wave" aria-hidden="true"><i /><i /><i /><i /></span>
            {{ idle: "在书房里", listening: "在听你说", thinking: "翻阅著作中", speaking: "正在讲述" }[stage]}
          </span>
        </div>
        <div className="xy-salon-name"><h1>{scholar.name}</h1><p>{scholar.years}{scholar.years && " · "}{scholar.field}</p>
          {scholar.portrait_credit && <p className="xy-salon-fine">{scholar.portrait_credit}</p>}
          <span className="xy-salon-badge">AI 教学模拟 · 依据著作作答</span></div>
        {!!scholar.moves?.length && <section className="xy-salon-card"><h2>他怎样思考</h2>
          <div className="xy-salon-moves">{scholar.moves.map(m => <span key={m} data-used={replies.some(r => r.moves.includes(m)) || undefined}>{m}</span>)}</div>
          {scholar.style && <p>{scholar.style}</p>}</section>}
        {!!era.length && <section className="xy-salon-card"><h2>他写作时的世界</h2>
          <ol className="xy-salon-era">{era.map(e => <li key={e.year} className={e.key ? "key" : undefined}>
            <b>{e.year}</b><span>{e.label}</span></li>)}</ol>
          {scholar.cutoff && <p className="xy-salon-fine">{scholar.cutoff} 年后的材料以平台补充标注。</p>}</section>}
        <section className="xy-salon-card"><h2>资料范围 · 即检索范围</h2>
          {(scholar.sources?.length ? scholar.sources : (scholar.works ?? [scholar.work]).map(t => ({ level: "A" as const, title: t, scope: "" }))).map(s =>
            <Link key={s.title} to={"/xueyuan/tushuguan?book=" + encodeURIComponent(s.title)} className="xy-salon-source">
              <i data-level={s.level}>{s.level}</i><span>{s.title}</span><small>{s.scope}</small></Link>)}
          <p className="xy-salon-fine">A 原著、B 本人其他可引用；C 只作背景。</p></section>
      </aside>

      <section className="xy-salon-talk" aria-label={"与" + scholar.name + "对话"}>
        <header className="xy-salon-head">
          <div><span className="xy-eyebrow">学者会客厅</span><h2>与{scholar.name}对话</h2></div>
          <div className="xy3-head-tools">
            <div className="xy-salon-modes" role="tablist" aria-label="对话模式">
              {MODES.map(m => <button key={m.id} role="tab" aria-selected={mode === m.id} disabled={busy && mode !== m.id}
                onClick={() => setMode(m.id)}>{m.name}{threads[m.id].messages.some(x => x.role === "student") && <i className="xy3-dot" aria-label="有存档" />}</button>)}
            </div>
            <button type="button" className="bx-icon-btn" onClick={() => setHistory(true)} aria-label="会话历史" title="会话历史"><History size={16} /></button>
            <button type="button" className="bx-icon-btn" onClick={() => void restart()} disabled={busy || !turns} aria-label="开始新对话" title="开始新对话"><Plus size={16} /></button>
          </div>
          <p>{MODES.find(m => m.id === mode)!.hint}{turns ? ` 已讨论 ${turns} 轮，记录会自动保存。` : ""}</p>
        </header>
        <div className="xy-salon-flow" ref={flow} role="log" aria-live="polite" aria-busy={busy}
          onScroll={e => { const el = e.currentTarget; stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80; }}>
          {!thread.loaded && <div className="xy3-flow-skel"><div className="bx-skeleton" style={{ height: 90, width: "70%" }} /><div className="bx-skeleton" style={{ height: 40, width: "40%", marginLeft: "auto" }} /></div>}
          {thread.messages.map((m, i) => m.role === "student" ? <div key={m.id} className="xy-salon-me"><p>{m.text}</p></div> :
            m.role === "system" ? <div key={m.id} className="xy-salon-system">{m.text}</div> :
            <Letter key={m.id} scholar={scholar} message={m} speaking={speaking} last={i === thread.messages.length - 1}
              busy={busy} onStop={stop}
              onRegenerate={() => { const q = m.question ?? thread.messages[i - 1]?.text ?? ""; void ask(q, { regenerate: true, opening: !q }); }}
              onRead={() => speaking ? stopTutorVoice() : speak(m.id, m.text)} onPin={pin}
              onAsk={(text) => draft.write(text)} />)}
        </div>
        <footer className="xy-salon-compose">
          {!!followups.length && !busy && <div className="xy-salon-follow"><Sparkles size={13} />
            {followups.map(f => <button key={f} type="button" onClick={() => void ask(f)}>{f}</button>)}</div>}
          <form onSubmit={e => { e.preventDefault(); if (busy) stop(); else void ask(draft.text); }}>
            <textarea aria-label="向学者提问" maxLength={3000} value={draft.text}
              placeholder={mode === "debate" ? "写下你的主张，以及一个理由…" : mode === "socratic" ? "回答他的问题，说说你的理由…" : "写下问题，或带入你正在学的例子…"}
              onFocus={() => setListening(true)} onBlur={() => setListening(false)}
              onChange={e => draft.write(e.target.value)}
              onKeyDown={e => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); if (!busy) void ask(draft.text); } }} />
            <div className="xy-salon-tools">
              <span>{voiceInput.error || draft.error || (busy ? "正在作答，可随时停止" : "Enter 发送 · Shift+Enter 换行")}</span>
              {voiceInput.supported && <button type="button" className="xy-salon-icon" aria-label={voiceInput.listening ? "结束语音输入" : "语音提问"}
                onClick={() => voiceInput.listening ? voiceInput.stop() : (stopTutorVoice(), voiceInput.start())}>{voiceInput.listening ? <MicOff size={16} /> : <Mic size={16} />}</button>}
              {busy ? <button className="xy-salon-send xy3-stop" type="submit"><Square size={12} />停止</button>
                : <button className="xy-salon-send" disabled={!draft.text.trim()}><Send size={14} />发送</button>}
            </div>
          </form>
          <p className="xy-salon-fine">回答依据学者资料检索生成，逐字引语、教学转述与平台补充分别标注；不代表学者本人。{scholar.voice?.label && "朗读为" + scholar.voice.label + "。"}</p>
        </footer>
      </section>

      <aside className="xy-salon-board" aria-label="思路板">
        <header><h2>思路板</h2><button type="button" onClick={exportNotes} disabled={!claims.length} title="复制为笔记" aria-label="复制为笔记"><ClipboardCopy size={14} /></button></header>
        {mode === "socratic" && <section className="xy-board-block"><h3>追问进度</h3>
          <ol className="xy-board-steps">{["澄清问题", "找出条件", "自己下结论"].map((s, i) =>
            <li key={s} data-state={step > i + 1 || (step === 3 && i === 2) ? "done" : step === i + 1 ? "now" : "todo"}><i>{step > i + 1 || (step === 3 && i === 2) ? <Check size={11} /> : i + 1}</i>{s}</li>)}</ol>
        </section>}
        {mode === "debate" && <section className="xy-board-block"><h3><Scale size={13} />论证天平</h3>
          <div className="xy-board-scale" data-tilt={counters.length > studentClaims.length ? "con" : studentClaims.length > counters.length ? "pro" : "even"}>
            <div><b>我的主张</b>{studentClaims.length ? studentClaims.map(c => <p key={c}>{c}</p>) : <p className="xy-board-empty">先提出一个主张</p>}</div>
            <div><b>反方检验</b>{counters.length ? counters.map(c => <p key={c}>{c}</p>) : <p className="xy-board-empty">等待学者回应</p>}</div>
          </div>
          {revised && <div className="xy-board-revised"><b>修订后的主张</b><p>{revised}</p></div>}
        </section>}
        <section className="xy-board-block"><h3><Pin size={13} />{mode === "debate" ? "成立条件" : "论点与条件"}</h3>
          {claims.length ? <ul className="xy-board-claims">{claims.map(c => <li key={c} className="bx-toast-pop">{c}
            {replies.find(r => r.claim === c)?.condition && <small>条件：{replies.find(r => r.claim === c)!.condition}</small>}</li>)}</ul>
            : <p className="xy-board-empty">讨论中出现的论点会汇集在这里；也可以把回答“收入思路板”。</p>}
        </section>
        <section className="xy-board-block"><h3>涉及的概念</h3>
          {concepts.length ? <div className="xy-board-concepts">{concepts.map(c =>
            <Link key={c.id} to={"/xueyuan/tupu?node=" + encodeURIComponent(c.id)}>{c.name}<ArrowUpRight size={12} /></Link>)}</div>
            : <p className="xy-board-empty">回答涉及的概念可直接进入知识图谱。</p>}
        </section>
      </aside>
    </div>
    <HistorySheet open={history} onClose={() => setHistory(false)} />
  </div>;
}

const STAGES: { key: Trace["stage"]; label: string }[] = [
  { key: "retrieving", label: "检索资料" }, { key: "composing", label: "按他的方式组织回答" }, { key: "done", label: "校验引语与出处" },
];

function Letter({ scholar, message, speaking, last, busy, onStop, onRegenerate, onRead, onPin, onAsk }: {
  scholar: Scholar; message: Message; speaking: boolean; last: boolean; busy: boolean; onStop: () => void; onRegenerate: () => void;
  onRead: () => void; onPin: (text: string) => void; onAsk: (text: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [traceOpen, setTraceOpen] = useState(false);
  const streaming = message.status === "streaming";
  const text = useTypewriter(message.text, streaming);
  const reply = message.reply;
  const trace = message.trace;
  const stageIndex = trace ? STAGES.findIndex(s => s.key === trace.stage) : 2;
  return <article className="xy-letter" data-status={message.status}>
    <span className="xy-salon-avatar"><Portrait scholar={scholar} /></span>
    <div className="xy-letter-paper">
      {trace && <div className="xy3-trace" data-open={traceOpen || streaming}>
        <button type="button" className="xy3-trace-head" aria-expanded={traceOpen || streaming} onClick={() => setTraceOpen(!traceOpen)} disabled={streaming}>
          {streaming ? <span className="xy3-spin" aria-hidden="true" /> : <BookOpen size={13} />}
          <span>{streaming ? STAGES[Math.max(0, stageIndex)].label + "…" : `作答过程 · 参阅 ${trace.sources.length} 处资料`}</span>
          {!streaming && <ChevronDown size={13} />}
        </button>
        {(traceOpen || streaming) && <div className="xy3-trace-body">
          <ol className="xy3-stages">{STAGES.map((s, i) => <li key={s.key} data-state={i < stageIndex || (!streaming && i <= stageIndex) ? "done" : i === stageIndex ? "now" : "todo"}>{s.label}</li>)}</ol>
          {!!trace.sources.length && <ul className="xy3-trace-sources">{trace.sources.map((s, i) =>
            <li key={s.title + s.location + i} style={{ animationDelay: i * 70 + "ms" }}><i>{s.kind}</i>{s.title}<small>{s.location}</small></li>)}</ul>}
          {!!reply?.moves.length && <p className="xy3-trace-moves">用到的思维动作：{reply.moves.join("、")}</p>}
        </div>}
      </div>}
      {!!reply?.moves.length && <div className="xy-letter-moves">{reply.moves.map(m => <span key={m}>{m}</span>)}</div>}
      <p className="xy-letter-text">{text}{streaming && <span className="bx-caret" aria-hidden="true" />}
        {streaming && !message.text && <span className="xy3-wait">正在翻阅{scholar.sources?.[0]?.title || scholar.work}</span>}</p>
      {message.status === "stopped" && <p className="xy3-flag">已停止生成，以上为已写出的部分。</p>}
      {message.status === "error" && <p className="xy3-flag" data-tone="bad">回答未完成。可以重新生成，或换个问法再问。</p>}
      {reply?.quote && <figure className="xy3-quote">
        <Quote size={16} aria-hidden="true" />
        <blockquote>{reply.quote.text}</blockquote>
        <figcaption><span className="bx-chip" data-tone="copper">逐字引语 · 已核对原文</span><span>{reply.quote.source}</span>
          <Link to={"/xueyuan/tushuguan?book=" + encodeURIComponent(reply.quote.source.split("》")[0] + "》") + "&tab=excerpt"}>查看原文 <ArrowUpRight size={12} /></Link></figcaption>
      </figure>}
      {reply?.note && <p className="xy-letter-note">{reply.note}</p>}
      {!!reply?.sources.length && <div className="xy-letter-sources">
        <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}><BookOpen size={13} />依据 {reply.sources.length} 处<ChevronDown size={13} /></button>
        {open && <div className="xy3-cites">{reply.sources.map(s => <Link key={s.title + s.location} className="xy3-cite"
          to={"/xueyuan/tushuguan?book=" + encodeURIComponent(s.title) + "&tab=map"}>
          <i data-kind={s.kind}>{s.kind}</i><b>{s.title}</b><small>{s.location}</small><ArrowUpRight size={12} /></Link>)}</div>}
      </div>}
      {!!reply?.concepts.length && <div className="xy-letter-concepts">{reply.concepts.map(c =>
        <Link key={c.id} to={"/xueyuan/tupu?node=" + encodeURIComponent(c.id)}>{c.name}<ArrowUpRight size={11} /></Link>)}</div>}
      <footer className="xy-letter-actions">
        {reply?.example && <span className="xy-letter-tag">示例回合</span>}
        {streaming ? <button type="button" onClick={onStop}><Square size={12} />停止</button> : <>
          <button type="button" onClick={onRead} disabled={!message.text}>{speaking ? <Square size={12} /> : <Volume2 size={13} />}{speaking ? "停止朗读" : "朗读"}</button>
          <button type="button" onClick={() => void navigator.clipboard?.writeText(message.text).then(() => toast.success("已复制"))}><Copy size={12} />复制</button>
          {reply && (reply.claim || reply.text) && <button type="button" onClick={() => onPin(reply.claim || reply.text.slice(0, 60) + "…")}><Pin size={13} />收入思路板</button>}
          {reply?.condition && <button type="button" onClick={() => onAsk("如果“" + reply.condition + "”不成立呢？")}>追问条件</button>}
          {last && !busy && <button type="button" onClick={onRegenerate}><RefreshCw size={12} />重新生成</button>}
        </>}
      </footer>
    </div>
  </article>;
}

function HistorySheet({ open, onClose }: { open: boolean; onClose: () => void }) {
  const query = useAcademy<RecentSession[]>("/xueyuan/sessions?limit=20", open);
  const navigate = useNavigate();
  const modeName = (m: ChatMode) => MODES.find(x => x.id === m)?.name ?? m;
  return <Sheet open={open} onClose={onClose} title="会话历史">
    <header className="xy3-sheet-head"><div><h2>会话历史</h2><p>每位学者、每种模式各保存一段讨论。</p></div>
      <button type="button" className="bx-icon-btn" onClick={onClose} aria-label="关闭"><X size={16} /></button></header>
    <div className="xy3-history">
      {query.isPending ? [0, 1, 2].map(i => <div key={i} className="bx-skeleton" style={{ height: 68 }} />) :
        !query.data?.length ? <p className="xy-board-empty">还没有保存的讨论。提出第一个问题后，这里会出现记录。</p> :
          query.data.map(s => <button key={s.slug + s.mode} type="button" className="xy3-history-item"
            onClick={() => { onClose(); navigate("/xueyuan/xuezhe/" + encodeURIComponent(s.slug) + "?mode=" + s.mode); }}>
            <span className="xy-salon-avatar"><Portrait scholar={s} /></span>
            <span><b>{s.name}<em>{modeName(s.mode)} · {s.turns} 轮</em></b><small>{s.last}</small>
              <time>{new Date(s.updated_at).toLocaleString("zh-CN", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" })}</time></span>
          </button>)}
    </div>
  </Sheet>;
}
