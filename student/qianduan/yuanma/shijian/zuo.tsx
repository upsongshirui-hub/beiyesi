import { inTown, useTownWindow } from "./chuangkou";
import { ArrowLeft, ArrowRight, Compass, Lightbulb, Map as MapIcon, MessageCircleQuestion, Send, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { useQueryClient } from "@tanstack/react-query";
import { ErrorView } from "@/gongxiang/jichu/fankui";
import { api } from "@/gongxiang/jiekou/qingqiu";
import { prefersReducedMotion } from "@/gongxiang/jichu/dongxiao";
import { CountUp, Delta, Sheet, SkeletonPage } from "@/gongxiang/sheji/zujian";
import { Equation, Lines, MarketReport, QuarterReport, sceneFor } from "./changjing";
import { StoryMapView } from "./ditu";
import { actOn, askCoach, askHint, packageLabel, startAttempt, usePractice, type ActResult, type AttemptView, type Brief } from "./shuju";
import { VizView } from "./tubiao";
import { WalletButton } from "./qianbao";
import { useMarket } from "./shichang";
import "./yangshi.css";

type Pending = { result: ActResult; next: AttemptView };

export default function PracticePlay() {
  useTownWindow();
  const { id = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const brief = usePractice<Brief>("/shijian/packages/" + encodeURIComponent(id));
  const [view, setView] = useState<AttemptView | null>(null);
  const [error, setError] = useState<Error | null>(null);
  const [pending, setPending] = useState<Pending | null>(null);
  const [retry, setRetry] = useState<ActResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [mapOpen, setMapOpen] = useState(false);
  const economy = useMarket();
  const [changes, setChanges] = useState<Record<string, number>>({});
  const continueRef = useRef<HTMLButtonElement>(null);
  const stageRef = useRef<HTMLDivElement>(null);
  const attemptId = params.get("attempt");

  useEffect(() => {
    let live = true;
    const load = attemptId
      ? api<AttemptView>("/shijian/attempts/" + attemptId)
      : startAttempt(id, {});
    load.then(v => {
      if (!live) return;
      if (v.attempt.status === "finished") { navigate(`/shijian/fupan/${v.attempt.id}`, { replace: true }); return; }
      setView(v);
      if (!attemptId) setParams({ attempt: v.attempt.id }, { replace: true });
    }).catch(e => live && setError(e));
    return () => { live = false; };
  }, [id, attemptId]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { if (pending) continueRef.current?.focus(); }, [pending]);
  // 换幕后把焦点交给新场景标题，键盘与读屏用户不会掉回页面顶部。
  const sceneId = view?.scene.id;
  const firstScene = useRef(true);
  useEffect(() => {
    if (!sceneId) return;
    if (firstScene.current) { firstScene.current = false; return; }
    document.getElementById("sj-scene-title")?.focus({ preventScroll: true });
  }, [sceneId]);

  async function submit(payload: Record<string, unknown>) {
    if (!view || busy || pending) return;
    setBusy(true);
    try {
      const res = await actOn(view.attempt.id, view.scene.id, payload);
      setChanges(res.result.changes);
      if (res.result.retry) { setRetry(res.result); setView(res); return; }
      setRetry(null);
      const showFeedback = res.result.feedback || res.result.detail?.report || res.result.detail?.result || res.result.detail?.viz;
      if (showFeedback) setPending({ result: res.result, next: res });
      else advance(res);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "提交失败，请重试。");
    } finally { setBusy(false); }
  }

  function advance(next: AttemptView) {
    setPending(null);
    setRetry(null);
    if (next.attempt.status === "finished") {
      void qc.invalidateQueries({ queryKey: ["practice"] });
      navigate(`/shijian/fupan/${next.attempt.id}`, {replace:inTown});
      return;
    }
    setView(next);
    stageRef.current?.scrollIntoView({ behavior: prefersReducedMotion() ? "auto" : "smooth", block: "start" });
  }

  async function hint() {
    if (!view) return;
    try { const r = await askHint(view.attempt.id, view.scene.id); setView(r); }
    catch (e) { toast.error(e instanceof Error ? e.message : "暂时无法给出提示。"); }
  }

  if (error) return <div className="ye-rongqi sj-page"><Link replace={inTown} to={"/shijian/" + id} className="sj-back"><ArrowLeft size={15} />返回简报</Link><ErrorView error={error} /></div>;
  if (!view || brief.isPending) return <SkeletonPage cards={2} label="正在进入实践" />;
  if (brief.error) return <div className="ye-rongqi sj-page"><ErrorView error={brief.error} retry={() => void brief.refetch()} /></div>;

  const b = brief.data;
  const scene = view.scene;
  const Scene = sceneFor(scene.type);
  const chapters = b.chapters;
  const chapterIndex = chapters.findIndex(c => c.id === scene.chapter);
  const conceptName = (cid: string | null | undefined) => b.concepts.find(c => c.id === cid)?.name ?? b.prerequisites.find(c => c.id === cid)?.name ?? cid ?? "";
  const vars = Object.entries(b.vars).filter(([k]) => k !== "errors" || (view.vars[k] ?? 0) > 0);
  const feedback = pending?.result.feedback ?? retry?.feedback;
  const detail = pending?.result.detail;
  const hintsLeft = scene.hints - scene.hints_used;
  const hud = pending?.next.vars ?? view.vars; // 结果一到就更新状态栏，不必等”继续”
  const wallet = pending?.next.wallet ?? view.wallet ?? economy.data?.wallet;
  return <div className="sj-play" data-engine={b.engine}>
    <header className="sj-play-top">
      <Link replace={inTown} to={"/shijian/" + id} className="bx-icon-btn" aria-label="返回任务简报"><ArrowLeft size={17} /></Link>
      <WalletButton wallet={wallet} />
      <div className="sj-play-title"><small>{packageLabel(b, b.form)}</small><b>{b.title}</b></div>
      <ol className="sj-rail" aria-label="章节进度">{chapters.map((c, i) => <li key={c.id} data-state={i < chapterIndex ? "done" : i === chapterIndex ? "now" : "todo"}>
        <i style={i === chapterIndex ? { ["--v" as string]: view.attempt.progress.percent / 100 } : undefined} /><span>{c.title}</span></li>)}</ol>
      <div className="sj-hud" aria-label="经营状态" aria-live="polite">{vars.map(([k, m]) => <div key={k} className="sj-hud-item" data-key={k}>
        <small>{m.label}</small>
        <b><CountUp value={hud[k] ?? 0} digits={Number.isInteger(hud[k] ?? 0) ? 0 : 1} /><em>{m.unit}</em></b>
        {m.max && <span className="sj-hud-bar"><i style={{ width: `${Math.min(100, (hud[k] ?? 0) / m.max * 100)}%` }} /></span>}
        {!!changes[k] && <Delta key={JSON.stringify(changes) + k} value={changes[k]} good={m.good} />}
      </div>)}</div>
      <button type="button" className="bx-btn" data-kind="ghost" onClick={() => setMapOpen(true)}><MapIcon size={15} />故事地图</button>
    </header>

    <div className="sj-play-body">
      <main className="sj-stage" ref={stageRef}>
        <section key={scene.id} className="sj-scene" data-type={scene.type} aria-labelledby="sj-scene-title">
          <header className="sj-scene-head">
            <span className="sj-scene-chapter">{chapters[chapterIndex]?.title}</span>
            <h1 id="sj-scene-title" tabIndex={-1}>{scene.title}</h1>
          </header>
          <Lines scene={scene} roles={b.roles} />
          {Scene ? <Scene scene={scene} roles={b.roles} busy={busy} locked={!!pending} attemptId={view.attempt.id} submit={p => void submit(p)} lastResult={retry} />
            : <p>这一幕暂不支持在当前版本中显示。</p>}
          {feedback && <div className={"sj-feedback" + (pending ? " final" : "")} data-tone={feedback.tone} role="status">
            <div className="sj-feedback-head"><span className="sj-feedback-mark" aria-hidden="true" /><b>{feedback.title}</b>
              {feedback.concept && <Link target={inTown ? "_blank" : undefined} rel="noopener" className="bx-chip" data-tone="copper" to={"/xueyuan/tupu?node=" + encodeURIComponent(feedback.concept)}>{conceptName(feedback.concept)} ↗</Link>}</div>
            {feedback.text && <p>{feedback.text}</p>}
          </div>}
          {detail?.report && <QuarterReport report={detail.report} />}
          {detail?.report?.notes?.slice(1).map(n => <p key={n} className="sj-note">{n}</p>)}
          {detail?.result && <MarketReport result={detail.result} />}
          {detail?.viz?.map((v, i) => <VizView key={i} viz={v} />)}
          {pending && <div className="sj-continue">
            <button ref={continueRef} className="bx-btn" data-kind="primary" data-size="lg" onClick={() => advance(pending.next)}>
              {pending.next.attempt.status === "finished" ? "查看复盘" : "继续：" + pending.next.scene.title}<ArrowRight size={16} /></button></div>}
        </section>
      </main>

      <aside className="sj-side" aria-label="资料与提示">
        {b.engine === "ledger" && <section className="sj-side-block"><h2>会计恒等式（万元）</h2><Equation vars={hud} /></section>}
        {scene.concept && <section className="sj-side-block"><h2>这一步用到的概念</h2>
          <Link target={inTown ? "_blank" : undefined} rel="noopener" className="sj-concept" to={"/xueyuan/tupu?node=" + encodeURIComponent(scene.concept)}><Compass size={15} /><b>{conceptName(scene.concept)}</b><span>在图谱中查看 ↗</span></Link></section>}
        {scene.hints > 0 && <section className="sj-side-block"><h2>提示阶梯</h2>
          <ol className="sj-hints">{scene.hint_texts.map((h, i) => <li key={i} className="bx-toast-pop"><span>{["方向", "方法", "示例"][i] ?? "提示"}</span>{h}</li>)}</ol>
          <button type="button" className="bx-btn" data-size="sm" disabled={hintsLeft <= 0 || !!pending} onClick={() => void hint()}>
            <Lightbulb size={13} />{hintsLeft > 0 ? `要一个提示（还有 ${hintsLeft} 条）` : "提示已全部给出"}</button>
          {view.attempt.hint_limit > 0 && <p className="sj-fine">本次作业提示上限 {view.attempt.hint_limit} 次，已用 {view.attempt.hint_count} 次。</p>}
        </section>}
        <Coach attemptId={view.attempt.id} scene={scene.id} />
        {!!view.log.length && <section className="sj-side-block"><h2>你的足迹</h2>
          <ol className="bx-timeline sj-trail">{view.log.slice(-6).reverse().map((e, i) => <li key={i} data-tone={e.tone === "good" ? "good" : e.tone === "bad" ? "bad" : e.tone === "warn" ? "warn" : undefined}>
            <b>{e.title}</b>{e.label && <span>{e.label}</span>}</li>)}</ol></section>}
      </aside>
    </div>

    <Sheet open={mapOpen} onClose={() => setMapOpen(false)} title="故事地图">
      <header className="sj-sheet-head"><h2>故事地图</h2><button className="bx-icon-btn" onClick={() => setMapOpen(false)} aria-label="关闭"><X size={16} /></button></header>
      <div className="sj-sheet-body"><StoryMapView map={b.map} visited={view.visited} current={scene.id} choices={view.choices} compact />
        <p className="sj-fine">已走过 {new Set(view.visited).size} 幕。实线是你走过的路，虚线是没有选择的分支。</p></div>
    </Sheet>


  </div>;
}

function Coach({ attemptId, scene }: { attemptId: string; scene: string }) {
  const [q, setQ] = useState("");
  const [items, setItems] = useState<{ q: string; a: string; level: string }[]>([]);
  const [busy, setBusy] = useState(false);
  useEffect(() => setItems([]), [scene]);
  async function ask() {
    if (q.trim().length < 2 || busy) return;
    setBusy(true);
    const question = q.trim();
    setQ("");
    try { const r = await askCoach(attemptId, scene, question); setItems(list => [...list, { q: question, a: r.reply, level: r.level }]); }
    catch (e) { toast.error(e instanceof Error ? e.message : "教练暂时不可用。"); }
    finally { setBusy(false); }
  }
  return <section className="sj-side-block sj-coach"><h2><MessageCircleQuestion size={14} />实践教练</h2>
    <p className="sj-fine">教练只给方向和方法，不替你给出答案。</p>
    {items.map((it, i) => <div key={i} className="sj-coach-turn"><p className="me">{it.q}</p><p className="them bx-toast-pop"><span className="bx-chip" data-tone="brand">{it.level}</span>{it.a}</p></div>)}
    {busy && <div className="bx-skeleton" style={{ height: 48 }} />}
    <form onSubmit={e => { e.preventDefault(); void ask(); }} className="sj-coach-form">
      <input className="bx-input" value={q} onChange={e => setQ(e.target.value)} maxLength={600} placeholder="卡在哪里了？" aria-label="向实践教练提问" />
      <button className="bx-icon-btn" aria-label="发送" disabled={busy || q.trim().length < 2}><Send size={15} /></button>
    </form>
  </section>;
}
