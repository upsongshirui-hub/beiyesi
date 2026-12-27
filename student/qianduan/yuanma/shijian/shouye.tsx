import { useSession } from "@/yingyong/huihua";
import { ArrowLeft, BookOpen } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { toast } from "sonner";
import { ErrorView } from "@/gongxiang/jichu/fankui";
import { ScoreRing, SkeletonPage } from "@/gongxiang/sheji/zujian";
import { StoryMapView } from "./ditu";
import { Cover } from "./tubiao";
import {
  startAttempt, usePractice, ENGINE_ICON, packageLabel, rubricLabels,
  type Brief, type Catalog,
} from "./shuju";
import PracticeLab, { labs } from "./danxiang";
import TopicPage, { topics } from "./zhuanti";
import MarketPage from "./jingying";
import StudyLog from "./dangan";
import { SceneTask } from "./gangwei";
import { inTown, townMapEvent, useTownWindow } from "./chuangkou";
import { activeRecords, href, PracticeGate, trackOf, Project, TrackCards, tracks, useProgress } from "./zhuxian";
import { WalletButton } from "./qianbao";
import "./yangshi.css";

export default function PracticeHome() {
  useTownWindow();
  const location = useLocation();
  const view = new URLSearchParams(location.search).get("view");
  useEffect(() => {
    window.scrollTo(0, 0);
    if (inTown && !view) window.parent.postMessage({type:"town-close"}, window.location.origin);
  }, [view]);
  if (!inTown) return <TownFrame initialView={view}/>;
  if (!view) return null;
  if (view === "shift" || view === "risk") return <SceneTask key={view} code={view}/>;
  if (view === "solo") return <MarketPage key={view} mode={view}/>;
  const track=trackOf(view);
  if(track){
    const lab=labs.find(item=>item.code===view);
    const topic=topics.find(item=>item.code===view);
    return <PracticeGate key={track.id} track={track} code={view}>
      {view==="trial"?<MarketPage mode="trial"/>:lab?<PracticeLab key={view} lab={lab}/>:topic?<TopicPage key={view} topic={topic}/>:null}
    </PracticeGate>;
  }
  if (view === "progress") return <StudyLog/>;
  return <PracticeHall view={view}/>;
}

function TownFrame({initialView}:{initialView:string|null}) {
  const { user } = useSession();
  const { state, key } = useLocation();
  const previousEntry = useRef({ key, initialView });
  const previous: unknown = state?.fromStudentPage;
  const returnTo = typeof previous === "string" && /^\/(?![/\\])/.test(previous)
    && !/^\/shijian(?:[/?#]|$)/i.test(previous) ? previous : null;
  const studentId = (user?.studentNumber || user?.loginName || user?.id || "").trim();
  const studentName = (user?.name || "学苑新生").trim();
  const initialSrc = useRef<string | null>(null);
  if (initialSrc.current === null) {
    const params = new URLSearchParams();
    if (studentId) params.set("xh", studentId);
    if (studentName) params.set("name", studentName);
    params.set("embed", "1");
    params.set("back", returnTo ? "prev" : "home");
    initialSrc.current = "/xiaozhen/?" + params.toString();
  }
  const frame = useRef<HTMLIFrameElement>(null);
  const pendingView = useRef(initialView);
  const navigate = useNavigate();
  useEffect(() => {
    function showMap() {
      pendingView.current = null;
      frame.current?.contentWindow?.postMessage({type:"town-show-map"}, window.location.origin);
    }
    // 旧版导航重选同一路由只会变更历史键。不要把首屏深链清理当作重选。
    const last = previousEntry.current;
    previousEntry.current = { key, initialView };
    if (last.key !== key && !last.initialView && !initialView) showMap();
    function receive(event: MessageEvent) {
      if (event.origin !== window.location.origin || event.source !== frame.current?.contentWindow) return;
      if (event.data?.type === "town-return" || (event.data?.source === "xiaozhen" && event.data?.type === "return")) {
        navigate(returnTo ?? "/", {replace:true});
        return;
      }
      if (event.data?.type === "town-ready") {
        frame.current?.contentWindow?.postMessage({type:"town-init", previous:!!returnTo, view:pendingView.current}, window.location.origin);
        pendingView.current = null;
        if (initialView) navigate("/shijian", {state, replace:true});
      }
    }
    window.addEventListener("message", receive);
    window.addEventListener(townMapEvent, showMap);
    return () => {
      window.removeEventListener("message", receive);
      window.removeEventListener(townMapEvent, showMap);
    };
  }, [navigate, returnTo, initialView, state, key]);
  return <div className="xz-town-shell">
    <iframe ref={frame} className="xz-town-frame" title="经管实验" src={initialSrc.current} />
  </div>;
}

function PracticeHall({view}:{view:string|null}) {
  const catalog = usePractice<Catalog>("/shijian/packages");
  const project = tracks.find(t=>t.id===view);
  // 五条主线不依赖旧课程包服务；即使课包暂缺仍能继续经营。
  const data = catalog.data ?? {items:[], planned:[], resume:null};
  return <>
    {catalog.error && (!project || project.id === "digital") && <p className="sj-fine" role="alert">
      原课程包暂未载入，个人实训仍可使用。<button className="sj-link" onClick={()=>void catalog.refetch()}>重新载入</button>
    </p>}
    {project ? <Project key={project.id} track={project} catalog={data}/> : <Hall catalog={data}/>}
  </>;
}

function Hall({catalog:c}:{catalog:Catalog}) {
  const progress = useProgress();
  const pending = c.items.flatMap(it => it.assignments.filter(a => !a.done));
  return <div className="jj-desk jj-hall">
    <header className="jj-section">
      <div><h1>实验大厅</h1><p>职业中心 · 先了解岗位，确认后进入独立实训。关闭浮窗即可继续逛小镇。</p></div>
      <div className="jj-nav">
        <WalletButton wallet={progress.data?.wallet}/>
        {progress.data && <Link replace className="sj-link" to={href("progress")}><BookOpen size={16}/>我的学习档案</Link>}
      </div>
    </header>
    {c.resume && <Link replace to={`/shijian/${c.resume.package}/zuo?attempt=${c.resume.id}`} className="sj-link">
      继续作答 · {c.resume.title}（{c.resume.progress.percent}%）→</Link>}
    {!!pending.length && <section className="sj-assigned"><h2><BookOpen size={16}/>待完成作业</h2>
      <div className="sj-assigned-list">{pending.map(a=><Link replace key={a.id} to={`/shijian/${a.package}`} className="sj-assigned-item">
        <span>{a.title || c.items.find(it=>it.id===a.package)?.title}</span>
        {a.due_at && <small>{new Date(a.due_at).toLocaleDateString("zh-CN")} 截止</small>}
      </Link>)}</div></section>}
    {progress.isPending ? <p>正在读取个人进度…</p> : progress.error ? <section className="jj-paper jj-extra">
      <p role="alert">{progress.error.message} <button className="sj-link" onClick={()=>void progress.refetch()}>重试</button></p>
      {c.items.map(it=><Link replace className="sj-link" to={`/shijian/${it.id}`} key={it.id}>{it.title} →</Link>)}
    </section> : <TrackCards records={activeRecords(progress.data)}/>}
  </div>;
}

export function PracticeBrief() {
  useTownWindow();
  const { id = "" } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const brief = usePractice<Brief>("/shijian/packages/" + encodeURIComponent(id));

  const [starting, setStarting] = useState(false);
  async function start(assignment_id?: string | null, restart = false) {
    if (starting || !brief.data) return;
    if (restart && !window.confirm("重新开始将结束当前未完成的作答。确定继续？")) return;
    setStarting(true);
    try {
      const v = await startAttempt(brief.data.id, { assignment_id, restart });
      navigate(`/shijian/${brief.data.id}/zuo?attempt=${v.attempt.id}`, {replace:inTown});
    } catch (e) {
      setStarting(false);
      toast.error(e instanceof Error ? e.message : "暂时无法开始，请重试。");
    }
  }

  if (brief.isPending) return <SkeletonPage cards={2} label="正在加载简报" />;
  if (brief.error) return (
    <div className="ye-rongqi sj-page">
      <Link replace={inTown} to="/shijian?view=digital" className="sj-back"><ArrowLeft size={15} />返回数据分析</Link>
      <ErrorView error={brief.error} retry={() => void brief.refetch()} />
    </div>
  );

  const b = brief.data;
  const active = b.attempts.find(a => a.status === "active" && !a.assignment_id);
  const completed = b.attempts.find(a => a.status === "finished");
  const best = b.attempts.reduce<number | null>((m, a) => a.score !== null ? Math.max(m ?? 0, a.score) : m, null);
  const assignments = b.assignments.filter(a => !a.done && !b.attempts.some(r => r.assignment_id === a.id && r.status === "finished"));

  return (
    <div className="ye-rongqi sj-page">
      <Link replace={inTown} to="/shijian?view=digital" className="sj-back"><ArrowLeft size={15} />返回数据分析</Link>

      <div className="sj-brief-hero">
        <div className="sj-brief-art" data-cover={b.cover}>
          <Cover kind={b.cover} />
        </div>
        <div className="sj-brief-main">
          <span className="sj-kicker">{packageLabel(b, ENGINE_ICON[b.engine] ?? b.engine)}</span>
          <h1>{b.title}</h1>
          <p className="sj-brief-sum">{b.summary}</p>
          <dl className="sj-brief-facts">
            <div><dt>时长</dt><dd>{b.minutes} 分钟</dd></div>
            <div><dt>参与人数</dt><dd>{b.people}</dd></div>
            <div><dt>场景幕数</dt><dd>{b.scenes} 幕</dd></div>
            <div><dt>可能结局</dt><dd>{b.endings} 种</dd></div>
          </dl>

          {!!assignments.length && assignments.map(a => (
            <div key={a.id} className="sj-brief-task">
              <BookOpen size={18} />
              <div>
                <b>{a.title}</b>
                <span>{a.note}{a.due_at ? ` · ${new Date(a.due_at).toLocaleDateString("zh-CN")} 截止` : ""}</span>
              </div>
              <button className="sj-link" disabled={starting} onClick={() => void start(a.id)}>进入作业</button>
            </div>
          ))}

          <div className="sj-brief-actions">
            {active
              ? <button className="bx-btn" data-kind="primary" data-size="lg"
                  disabled={starting} onClick={() => void start()}>继续上次作答</button>
              : <button className="bx-btn" data-kind="primary" data-size="lg"
                  disabled={starting} onClick={() => void start()}>开始实验</button>}
            {active && (
              <button className="bx-btn" data-size="lg"
                disabled={starting} onClick={() => void start(active.assignment_id, true)}>重新开始</button>
            )}
            {completed && <Link replace={inTown} className="sj-link" to={`/shijian/fupan/${completed.id}`}>查看最近复盘</Link>}
            {best !== null && (
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <ScoreRing value={best} size={48} />
                <span className="sj-fine">历史最高分</span>
              </div>
            )}
          </div>
        </div>
      </div>

      <div className="sj-brief-grid">
        <div className="bx-panel sj-brief-block">
          <h2>前置概念</h2>
          {b.prerequisites.length
            ? <ul className="sj-brief-prereq">{b.prerequisites.map(c => (
                <li key={c.id} data-on={c.mastered || undefined}>
                  <span aria-hidden="true">{c.mastered ? "✓" : ""}</span>
                  <Link target={inTown ? "_blank" : undefined} rel="noopener" to={`/xueyuan/tupu?node=${encodeURIComponent(c.id)}`}>{c.name}</Link>
                  <small>{c.mastered ? "已掌握" : "建议先了解"}</small>
                </li>
              ))}</ul>
            : <p className="sj-fine">本实验无前置要求，直接开始即可。</p>}
          <h3>将要用到的概念</h3>
          <div className="sj-chips">
            {b.concepts.map(c => (
              <Link target={inTown ? "_blank" : undefined} rel="noopener" key={c.id} to={`/xueyuan/tupu?node=${encodeURIComponent(c.id)}`}
                className="bx-chip" data-tone={c.mastered ? "good" : undefined}>{c.name}</Link>
            ))}
          </div>
        </div>

        <div className="bx-panel sj-brief-block">
          <h2>评分维度</h2>
          <div className="sj-rubric">
            {Object.entries(b.rubric).map(([k, w]) => (
              <div key={k}>
                <span>{rubricLabels[k] ?? k}</span>
                <div className="bx-meter" style={{ ["--v" as string]: w }}><i /></div>
                <b>{Math.round(w * 100)}%</b>
              </div>
            ))}
          </div>
          <h3>登场角色</h3>
          <ul className="sj-cast">
            {Object.entries(b.roles).map(([id, r]) => (
              <li key={id}>
                <span className="sj-avatar" style={{ ["--tone" as string]: r.tone }}>{r.name.slice(0, 1)}</span>
                <b>{r.name}</b>
                <small>{r.title}</small>
              </li>
            ))}
          </ul>
        </div>
      </div>

      {b.assumptions.length > 0 && (
        <details className="bx-panel sj-assume">
          <summary>模型假设（共 {b.assumptions.length} 条）</summary>
          <ul>{b.assumptions.map(a => <li key={a}>{a}</li>)}</ul>
        </details>
      )}

      <div className="bx-panel sj-brief-map">
        <div className="sj-brief-map-head">
          <h2>故事地图</h2>
          <p>虚线节点表示你还没有走到；根据不同选择，路径会分叉通向不同结局。</p>
        </div>
        <StoryMapView map={b.map} visited={[]} />
      </div>
    </div>
  );
}
