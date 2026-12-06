import { ArrowLeft, ArrowRight, ArrowUpRight, BookOpen, Check, ChevronRight, Focus, Maximize2, MessageSquare, Minus, Plus, RotateCcw, Route, Search, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { createPath, Link, useLocation, useSearchParams } from "react-router-dom";
import katex from "katex";
import "katex/dist/katex.min.css";
import { api, ApiError, post } from "@/gongxiang/jiekou/qingqiu";
import { EmptyView, ErrorView, Loading } from "@/gongxiang/jichu/fankui";
import { useScope } from "@/xueshengduan/shuju/kecheng";
import { useSession } from "@/yingyong/huihua";
import { AcademyNav } from "./daohang";
import { relationTypes, useAcademy, type Concept, type Edge, type Graph, type RelationType, type Source } from "./shuju";
import "./yangshi.css";

const SOURCES: Record<Source, string> = { book: "馆藏图书", extension: "课外拓展", dialogue: "对话沉淀", course: "本课知识" };
const TYPES = Object.keys(relationTypes) as RelationType[];
type Mastery = Record<string, "review" | "mastered">;
type Level = "intro" | "standard" | "advanced";

/* ------------------------------------------------------------ helpers */
const typeOf = (edge: Edge): RelationType => edge.type ?? "related";
const sizeOf = (node: Concept) => 13 + (node.importance ?? 2) * 1.6;
const cardHeight = 48;
const mapPadding = 22;

function layoutCourse(nodes: Concept[], width: number, height: number) {
  const usable = Math.max(1, width - mapPadding * 2);
  const capacity = Math.max(1, Math.floor(usable / (width < 520 ? 143 : 177)));
  const columns = Math.max(1, Math.min(capacity, nodes.length, Math.ceil(Math.sqrt(nodes.length * width / height))));
  const rows = Math.ceil(nodes.length / columns);
  const columnWidth = usable / columns;
  const toolbarHeight = 40;
  const plotHeight = Math.max(height, rows * 94 + mapPadding * 2 + toolbarHeight);
  const rowHeight = (plotHeight - mapPadding * 2 - toolbarHeight) / Math.max(1, rows);
  return {
    nodes: nodes.map((node, index) => {
      const row = Math.floor(index / columns);
      const count = Math.min(columns, nodes.length - row * columns);
      const column = index % columns;
      const stagger = rows > 1 && columns > 1 ? ((column + row) % 2 ? 1 : -1) * 14 : 0;
      return { ...node, x: mapPadding + ((columns - count) / 2 + column + .5) * columnWidth,
        y: mapPadding + (row + .5) * rowHeight + stagger };
    }),
    width,
    height: plotHeight,
    cardWidth: Math.max(54, Math.min(212, columnWidth - 16)),
  };
}

function labelWidth(name: string, limit: number) {
  const measured = Array.from(name).reduce((width, letter) => width + (/^[\x00-\x7f]$/.test(letter) ? 8 : 15), 0);
  return Math.min(limit, Math.max(68, measured + 26));
}

function groupName(edge: Edge, id: string) {
  const forward = edge.start === id;
  switch (typeOf(edge)) {
    case "prerequisite": return forward ? "后续" : "先修";
    case "derives": return forward ? "可以推出" : "由它推出";
    case "applies": return forward ? "应用于" : "解释它的理论";
    case "contrast": return "对照辨析";
    case "extends": return "延伸到";
    default: return "相关";
  }
}
const ORDER = ["先修", "由它推出", "可以推出", "后续", "对照辨析", "应用于", "解释它的理论", "延伸到", "相关"];
/** 掌握标记存服务端（跨设备），本地存一份缓存以便离线和首屏立即显示。 */
function useMastery(key: string, scope: string | null) {
  const [value, setValue] = useState<Mastery>(() => { try { return JSON.parse(localStorage.getItem(key) || "{}"); } catch { return {}; } });
  const [practiced, setPracticed] = useState<string[]>([]);
  useEffect(() => { try { setValue(JSON.parse(localStorage.getItem(key) || "{}")); } catch { setValue({}); } }, [key]);
  useEffect(() => {
    if (!scope) return;
    let live = true;
    api<{ marks: Mastery; practiced: string[] }>("/xueyuan/marks?scope=" + encodeURIComponent(scope)).then(r => {
      if (!live) return;
      setPracticed(r.practiced);
      setValue(local => {
        const merged = { ...local, ...r.marks };
        try { localStorage.setItem(key, JSON.stringify(merged)); } catch { /* 忽略 */ }
        return merged;
      });
    }).catch(() => { /* 离线时沿用本地缓存 */ });
    return () => { live = false; };
  }, [key, scope]);
  function mark(id: string, state: "review" | "mastered" | null) {
    setValue(previous => {
      const next = { ...previous };
      if (state) next[id] = state; else delete next[id];
      try { localStorage.setItem(key, JSON.stringify(next)); } catch { /* 隐私模式下只保留在本页 */ }
      return next;
    });
    if (scope) void post("/xueyuan/marks?scope=" + encodeURIComponent(scope), { concept: id, state }, "PUT").catch(() => {});
  }
  return [value, mark, practiced] as const;
}

function RelatedCourses({ concept }: { concept: string }) {
  type Match = { course_id: string; title: string; version: string; scene: string; point: string; name: string };
  const query = useAcademy<Match[]>("/xueyuan/graph/nodes/" + encodeURIComponent(concept) + "/courses");
  if (query.error) return null;
  return <section className="xy-atlas-section"><h3>在我的课程中</h3>
    {query.isPending ? <p className="xy-atlas-quiet">正在查找课程…</p> : !query.data.length ? <p className="xy-atlas-quiet">你已加入的课程暂未涉及此概念。</p> :
      query.data.map(m => <Link key={m.course_id + m.point} className="xy-atlas-link"
        to={"/kecheng/" + encodeURIComponent(m.course_id) + "/tupu?" + new URLSearchParams({ scene: m.scene, version: m.version, node: m.point })}>
        <b>{m.title}</b><small>{m.name}</small><ArrowUpRight size={14} /></Link>)}
  </section>;
}

function Exercise({ node }: { node: Concept }) {
  const [picked, setPicked] = useState<number | null>(null);
  useEffect(() => setPicked(null), [node.id]);
  if (!node.question) return null;
  const choices = node.choices ?? [];
  const right = picked !== null && picked === node.answer;
  return <section className="xy-atlas-think"><span>想一想 · 每次一题，可跳过</span><p>{node.question}</p>
    {choices.length > 0 && node.answer != null ? <>
      <div className="xy-atlas-choices">{choices.map((c, i) => <button key={c} type="button" aria-pressed={picked === i}
        data-result={picked === i ? (right ? "right" : "wrong") : undefined} onClick={() => setPicked(i)}>{c}</button>)}</div>
      {picked !== null && <p className="xy-atlas-feedback" data-right={right}>{right ? node.feedback || "答对了。" : "再想想：" + node.hint}</p>}
    </> : node.hint && <details><summary>查看思路</summary><p>{node.hint}</p></details>}
  </section>;
}

function Levels({ node }: { node: Concept }) {
  const [level, setLevel] = useState<Level>("standard");
  const text = { intro: node.levels?.intro, standard: node.explanation, advanced: node.levels?.advanced };
  const has = (["intro", "standard", "advanced"] as Level[]).filter(l => text[l]);
  return <section className="xy-atlas-section">
    {has.length > 1 && <div className="xy-atlas-levels" role="tablist" aria-label="解释深度">
      {has.map(l => <button key={l} role="tab" aria-selected={level === l} onClick={() => setLevel(l)}>{{ intro: "入门", standard: "标准", advanced: "进阶" }[l]}</button>)}</div>}
    <p className="xy-atlas-body">{text[level] || node.explanation}</p>
    {node.formula && level !== "intro" && <div className="xy-atlas-formula" dangerouslySetInnerHTML={{
      __html: katex.renderToString(node.formula, { throwOnError: false, trust: false }),
    }} />}
  </section>;
}

/** 机制示意图：按共享概念标识选择，课程知识点经 shared / extension 复用。 */
function MiniDiagram({ node }: { node: Concept }) {
  if (/供需均衡|供需平衡|市场均衡|均衡价格/.test(node.name)) return <figure className="xy-atlas-figure">
    <svg viewBox="0 0 300 175" role="img" aria-label="需求线与供给线相交于均衡点，价格二十，数量六十">
      <path className="axis" d="M38 145 H278 M38 145 V16" />
      <path className="a" d="M72 35 L241 130" /><path className="b" d="M72 130 L241 35" />
      <path className="axis" strokeDasharray="4 4" d="M38 82.5 H156.5 V145" />
      <circle cx="156.5" cy="82.5" r="4" fill="currentColor" />
      <text x="164" y="76">E</text><text x="26" y="22">价格 P</text><text x="242" y="164">数量 Q</text>
      <text x="236" y="144">需求</text><text x="237" y="29">供给</text>
      <text x="19" y="86">20</text><text x="150" y="162">60</text>
    </svg><figcaption>示例：需求量 100 − 2P，供给量 20 + 2P。</figcaption>
  </figure>;
  const key = [node.id, node.shared, node.extension].find(k => k && ["utility", "prospect", "transaction"].includes(k));
  if (key === "utility") return <figure className="xy-atlas-figure"><svg viewBox="0 0 300 130" role="img" aria-label="总效用上升、边际效用下降">
    <path className="axis" d="M34 110 H290 M34 110 V10" /><path className="a" d="M34 110 C90 44 160 26 284 18" /><path className="b" d="M34 30 C96 62 164 90 284 104" />
    <text x="284" y="13" textAnchor="end" className="ta">总效用 TU</text><text x="284" y="96" textAnchor="end" className="tb">边际效用 MU</text><text x="160" y="126" textAnchor="middle">消费数量 Q</text></svg>
    <figcaption>TU 仍在上升，MU 逐步下降</figcaption></figure>;
  if (key === "prospect") return <figure className="xy-atlas-figure"><svg viewBox="0 0 300 140" role="img" aria-label="价值函数在损失一侧更陡">
    <path className="axis" d="M10 70 H290 M150 8 V132" /><path className="a" d="M150 70 C186 40 232 30 286 26" /><path className="c" d="M150 70 C126 110 82 122 14 128" />
    <text x="154" y="18">价值</text><text x="286" y="84" textAnchor="end">收益</text><text x="14" y="62">损失</text><text x="154" y="84" className="tb">参照点</text></svg>
    <figcaption>损失一侧更陡：损失厌恶</figcaption></figure>;
  if (key === "transaction") return <figure className="xy-atlas-figure"><svg viewBox="0 0 300 112" role="img" aria-label="外购与自制的总成本比较">
    <text x="4" y="31">外购</text><rect x="44" y="18" width="118" height="18" rx="3" className="fa" /><rect x="162" y="18" width="74" height="18" rx="3" className="fb" />
    <text x="4" y="73">自制</text><rect x="44" y="60" width="150" height="18" rx="3" className="fa" /><rect x="194" y="60" width="38" height="18" rx="3" className="fc" />
    <text x="44" y="104" className="ta">■ 生产</text><text x="110" y="104" className="tb">■ 交易成本</text><text x="196" y="104" className="tc">■ 组织成本</text></svg>
    <figcaption>比较总成本，而不只是报价</figcaption></figure>;
  return null;
}

/** 无向最短路径，用于“学习路径”逐步说明。 */
function findPath(edges: Edge[], from: string, to: string) {
  const previous = new Map<string, { node: string; edge: Edge } | null>([[from, null]]);
  const queue = [from];
  while (queue.length) {
    const current = queue.shift()!;
    if (current === to) break;
    for (const e of edges) {
      const other = e.start === current ? e.end : e.end === current ? e.start : null;
      if (other && !previous.has(other)) { previous.set(other, { node: current, edge: e }); queue.push(other); }
    }
  }
  if (!previous.has(to)) return null;
  const steps: { from: string; to: string; edge: Edge }[] = [];
  for (let at = to; previous.get(at); at = previous.get(at)!.node) steps.unshift({ from: previous.get(at)!.node, to: at, edge: previous.get(at)!.edge });
  return steps;
}

/* ------------------------------------------------------------ page */
/** 学科图谱与各门课程图谱共用组件；按图谱身份重新挂载，避免筛选、路径等状态跨图残留。 */
export default function GraphPage({ course = false }: { course?: boolean }) {
  const { id, scene } = useScope();
  return <Atlas key={course ? "course:" + id + ":" + scene : "library"} course={course} />;
}

function Atlas({ course }: { course: boolean }) {
  const ctx = useScope();
  const { user } = useSession();
  const location = useLocation();
  const [params, setParams] = useSearchParams();
  const query = useAcademy<Graph>(course ? ctx.path("/graph") : "/xueyuan/graph", true, course ? 15000 : false);
  const [indexOpen, setIndexOpen] = useState(() => !course || !window.matchMedia("(max-width: 900px)").matches);
  const [readerOpen, setReaderOpen] = useState(() => params.has("node"));
  const [adding, setAdding] = useState(false);
  const [saving, setSaving] = useState(false);
  const [term, setTerm] = useState("");
  const [draft, setDraft] = useState<{ explanation: string; formula: string; origin: string } | null>(null);
  const [saveError, setSaveError] = useState("");
  const [overview, setOverview] = useState(course || !params.get("node"));
  const [zoom, setZoom] = useState(1);
  const [search, setSearch] = useState("");
  const [hiddenTypes, setHiddenTypes] = useState<RelationType[]>([]);
  const [hiddenSources, setHiddenSources] = useState<Source[]>([]);
  const [reviewFilter, setReviewFilter] = useState<"all" | "review" | "mastered">("all");
  const [edgeKey, setEdgeKey] = useState<string | null>(null);
  const [trail, setTrail] = useState<string[]>([]);
  const [hover, setHover] = useState<{ id: string; x: number; y: number } | null>(null);
  const [route, setRoute] = useState<{ from: string; to: string } | null>(null);
  const [courseSize, setCourseSize] = useState({ width: 760, height: 550 });
  const reader = useRef<HTMLElement>(null);
  const canvas = useRef<HTMLElement>(null);
  const courseScroll = useRef<HTMLDivElement>(null);
  const version = query.data?.version;
  const [mastery, mark, practiced] = useMastery(JSON.stringify(["academy-mastery", user?.id, ctx.id, version]),
    course ? (version ? `course:${ctx.id}:${version}` : null) : "library");
  const requested = params.get("node");
  const graphReady = !!query.data && !query.error;

  useEffect(() => {
    reader.current?.scrollTo({ top: 0 });
  }, [requested, edgeKey, readerOpen]);
  useEffect(() => {
    if (!course || !readerOpen) return;
    const closeReader = (event: KeyboardEvent) => {
      if (event.key === "Escape") setReaderOpen(false);
    };
    document.addEventListener("keydown", closeReader);
    return () => document.removeEventListener("keydown", closeReader);
  }, [course, readerOpen]);
  useEffect(() => {
    const scroller = courseScroll.current;
    if (!course || !graphReady || !scroller) return;
    const measure = () => {
      const width = Math.max(1, scroller.clientWidth), height = Math.max(1, scroller.clientHeight);
      setCourseSize(previous => previous.width === width && previous.height === height ? previous : { width, height });
    };
    const observer = new ResizeObserver(measure);
    observer.observe(scroller);
    measure();
    return () => observer.disconnect();
  }, [course, graphReady]);
  useEffect(() => {
    if (course && params.has("version") && query.error instanceof ApiError && query.error.status === 409) {
      const next = new URLSearchParams(params);
      next.delete("version");
      setParams(next, { replace: true, state: location.state });
    }
  }, [course, params, query.error, setParams, location.state]);
  useEffect(() => {
    if (!requested) return;
    if (!course) setOverview(false);
    setTrail(t => t[t.length - 1] === requested ? t : [...t.filter(x => x !== requested), requested].slice(-6));
  }, [requested, course]);
  useEffect(() => {
    if (course && requested && query.data && !query.data.nodes.some(node => node.id === requested)) {
      setReaderOpen(false);
    }
  }, [course, requested, query.data]);

  const data = query.data;
  const anchor = params.get("anchor");
  const view = useMemo(() => {
    if (!data) return null;
    const visible = data.nodes.filter(n => !course || n.source === "course");
    const byId = new Map(visible.map(n => [n.id, n]));
    const edges = data.edges.filter(e => byId.has(e.start) && byId.has(e.end) && !hiddenTypes.includes(typeOf(e)) && !hiddenSources.includes(e.source));
    const focus = byId.get(requested ?? "") ?? visible.find(n => anchor && n.anchor === anchor)
      ?? visible.find(n => n.source === "course") ?? visible[0];
    const related = new Set(focus ? [focus.id] : []);
    for (const edge of edges) {
      if (edge.start === focus?.id) related.add(edge.end);
      if (edge.end === focus?.id) related.add(edge.start);
    }
    const plotted = course && !overview && !route ? visible.filter(n => related.has(n.id)) : visible;
    const layout = course ? layoutCourse(plotted, courseSize.width, courseSize.height) : null;
    for (const node of layout?.nodes ?? []) byId.set(node.id, node);
    return { nodes: visible, byId, edges, layout };
  }, [data, course, hiddenTypes, hiddenSources, courseSize, overview, requested, anchor, route]);
  const selected = view?.byId.get(requested ?? "") ?? view?.nodes.find(n => anchor && n.anchor === anchor)
    ?? (course ? view?.nodes.find(n => n.source === "course") : undefined) ?? view?.nodes[0];
  const courseX = selected?.x, courseY = selected?.y;
  useEffect(() => {
    const scroller = courseScroll.current;
    if (course && scroller && (requested || anchor) && courseX !== undefined && courseY !== undefined) {
      scroller.scrollTo({ left: courseX * zoom - scroller.clientWidth / 2,
        top: courseY * zoom - scroller.clientHeight / 2 });
    }
  }, [course, courseX, courseY, zoom, requested, anchor]);

  if (query.isPending) return <Loading />;
  if (query.error || !data || !view) return <div className="ye-rongqi xy-page">
    <Link to={course ? "/wode" : "/xueyuan/tupu"} className="fanhu-lianjie">← {course ? "我的课程" : "学科知识图谱"}</Link>
    <ErrorView error={query.error ?? new Error("图谱暂不可用。")} retry={() => void query.refetch()} /></div>;

  const { nodes, byId, edges, layout } = view;
  const edge = edgeKey ? edges.find(e => e.start + "→" + e.end === edgeKey) : undefined;
  const distance = new Map<string, number>();
  if (selected) {
    distance.set(selected.id, 0);
    for (let d = 1; d <= 2; d++) for (const e of edges) {
      const a = distance.get(e.start), b = distance.get(e.end);
      if (a === d - 1 && b === undefined) distance.set(e.end, d);
      if (b === d - 1 && a === undefined) distance.set(e.start, d);
    }
  }
  const courseNodes = nodes.filter(n => n.source === "course").sort((a, b) => (a.section || "").localeCompare(b.section || "", "zh", { numeric: true }));
  const fields = [...new Set(nodes.map(n => n.field).filter(Boolean))] as string[];
  const steps = route && byId.has(route.from) && byId.has(route.to) ? findPath(edges, route.from, route.to) : null;
  const pathEdges = new Set(steps?.map(st => st.edge) ?? []);
  const pathNodes = new Set(steps?.flatMap(st => [st.from, st.to]) ?? (route ? [route.from] : []));

  /* 视口：课程图始终完整呈现；学科图在聚焦时把当前词移到中心。 */
  const pad = { x: 130, y: 80 };
  const extent = nodes.length ? {
    left: Math.min(...nodes.map(n => n.x)) - pad.x, top: Math.min(...nodes.map(n => n.y)) - pad.y,
    width: Math.max(...nodes.map(n => n.x)) - Math.min(...nodes.map(n => n.x)) + pad.x * 2,
    height: Math.max(...nodes.map(n => n.y)) - Math.min(...nodes.map(n => n.y)) + pad.y * 2,
  } : { left: -430, top: -330, width: 860, height: 660 };
  const fit = overview || course || !!route;
  const vw = (fit ? Math.max(extent.width, 600) : 860) / zoom, vh = (fit ? Math.max(extent.height, 440) : 660) / zoom;
  const vx = fit ? extent.left + (extent.width - vw) / 2 : -vw / 2, vy = fit ? extent.top + (extent.height - vh) / 2 : -vh / 2;
  const shift = fit || !selected ? "translate(0px,0px)" : `translate(${-selected.x}px,${-selected.y}px)`;

  function choose(id: string) {
    if (course && window.matchMedia("(max-width: 900px)").matches) {
      setIndexOpen(false);
    }
    setReaderOpen(true);
    setEdgeKey(null);
    setRoute(null);
    if (!course) {
      setOverview(false);
      setZoom(1);
    }
    const next = new URLSearchParams(params);
    next.set("node", id);
    next.delete("anchor");
    setParams(next, { replace: true, state: location.state });
  }

  const returnPath = location.state?.academyOrigin;
  const validOrigin = !course && typeof returnPath === "string" && /^\/kecheng\/[^/?#]+\/tupu\?/.test(returnPath);
  const courseParams = new URLSearchParams({ scene: ctx.scene });
  if (version) courseParams.set("version", version);
  const courseRoot = "/kecheng/" + encodeURIComponent(ctx.id);
  const readingAnchor = selected?.anchor || anchor;
  const reading = courseRoot + "/ketang?" + courseParams + (readingAnchor ? "#" + encodeURIComponent(readingAnchor) : "");
  const masteredCount = courseNodes.filter(n => mastery[n.id] === "mastered").length;
  const reviewList = courseNodes.filter(n => reviewFilter === "all" || (reviewFilter === "mastered" ? mastery[n.id] === "mastered" : mastery[n.id] !== "mastered"));
  const directory = (course ? reviewList : nodes).filter(n => n.name.includes(search.trim()));
  const nextReview = (() => {
    const i = courseNodes.findIndex(n => n.id === selected?.id);
    return courseNodes.slice(i + 1).find(n => mastery[n.id] !== "mastered") ?? courseNodes.find(n => n.id !== selected?.id && mastery[n.id] !== "mastered");
  })();

  /* ---------------- canvas ---------------- */
  const svg = !selected ? <EmptyView title={data.nodes.length ? "当前筛选下没有知识点" : course ? "本课暂无可展示的知识点" : "暂无已发布的知识图谱"}
    description={data.nodes.length ? "调整左侧筛选，继续查看网络。" : course ? "这份课件暂未识别到带出处的概念。你可以返回课件阅读，或添加个人知识点。" : "馆藏发布后，可在此探索知识联系。"} /> :
    <svg viewBox={(layout ? [0, 0, layout.width, layout.height] : [vx, vy, vw, vh]).join(" ")}
      style={layout ? { width: layout.width * zoom, height: layout.height * zoom } : undefined}
      aria-label="知识关系图。点击知识点查看详解，点击连线查看关系。"
      onPointerLeave={() => setHover(null)}>
      <defs>{TYPES.map(t => <marker key={t} id={"xy-arrow-" + t} className={"xy-mk " + t} viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse"><path d="M0,1 L9,5 L0,9 z" /></marker>)}
        <marker id="xy-arrow-dim" className="xy-mk dim" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="5.5" markerHeight="5.5" orient="auto-start-reverse"><path d="M0,1 L9,5 L0,9 z" /></marker></defs>
      <g className="xy-network" style={{ transform: shift }}>
        {!course && overview && fields.map(f => {
          const group = nodes.filter(n => n.field === f);
          const cx = group.reduce((s, n) => s + n.x, 0) / group.length, top = Math.min(...group.map(n => n.y));
          return <text key={f} className="xy-field-label" x={cx} y={top - 46} textAnchor="middle">{f}</text>;
        })}
        {edges.filter(e => !layout || overview || route || e.start === selected.id || e.end === selected.id).map((e, i) => {
          const a = byId.get(e.start)!, b = byId.get(e.end)!;
          const t = typeOf(e), hot = (!course || readerOpen || !overview) && (e.start === selected.id || e.end === selected.id), chosen = edge === e;
          const far = route ? !pathEdges.has(e) : !fit && Math.max(distance.get(e.start) ?? 9, distance.get(e.end) ?? 9) > 2;
          const dx = b.x - a.x, dy = b.y - a.y, len = Math.hypot(dx, dy) || 1, ux = dx / len, uy = dy / len;
          const ta = Math.min(a.name.length * sizeOf(a) * .52 + 10, len / 3), tb = Math.min(b.name.length * sizeOf(b) * .52 + 12, len / 3);
          const edgeInset = (node: Concept) => layout ?
            Math.min(labelWidth(node.name, layout.cardWidth) / 2 / Math.abs(ux), cardHeight / 2 / Math.abs(uy), len / 2) : 0;
          const sa = edgeInset(a), sb = edgeInset(b);
          const x1 = a.x + ux * (layout ? sa : ta), y1 = a.y + uy * (layout ? sa : Math.min(ta, 18));
          const x2 = b.x - ux * (layout ? sb : tb), y2 = b.y - uy * (layout ? sb : Math.min(tb, 20));
          const bend = (i % 2 ? 1 : -1) * (layout ? Math.min(31, Math.hypot(x2 - x1, y2 - y1) / 5) : Math.min(26, len / 6));
          const mx = (x1 + x2) / 2 + uy * bend, my = (y1 + y2) / 2 - ux * bend;
          const d = `M ${x1} ${y1} Q ${mx} ${my} ${x2} ${y2}`, lit = route ? pathEdges.has(e) : hot || chosen || fit;
          const marker = `url(#xy-arrow-${lit ? t : "dim"})`;
          return <g key={e.start + "→" + e.end} className={"xy-rel " + t + (lit ? " lit" : "") + (hot ? " hot" : "") + (chosen ? " chosen" : "") + (far ? " far" : "") + (pathEdges.has(e) ? " on-path" : "") + " src-" + e.source}>
            <path className="xy-rel-line" d={d} markerEnd={!course || relationTypes[t].directed ? marker : undefined} markerStart={!course && !relationTypes[t].directed ? marker : undefined} />
            {e.source === "dialogue" && <circle className="xy-rel-dialogue" cx={(x1 + x2) / 2 + uy * bend / 2} cy={(y1 + y2) / 2 - ux * bend / 2} r="4.5" />}
            {(!layout && (route ? pathEdges.has(e) : hot || chosen)) && <text className="xy-rel-label" x={(x1 + x2) / 2 + uy * bend / 2} y={(y1 + y2) / 2 - ux * bend / 2 - 9} textAnchor="middle">{e.label || relationTypes[t].name}</text>}
            <path className="xy-rel-hit" d={d} role="button" tabIndex={-1} aria-label={a.name + " " + relationTypes[t].name + " " + b.name}
              onClick={() => { setEdgeKey(e.start + "→" + e.end); setReaderOpen(true); }} />
          </g>;
        })}
        {(layout?.nodes ?? nodes).map((n, index) => {
          const d = distance.get(n.id), focus = route ? n.id === route.from || n.id === route.to
            : n.id === selected.id && (!course || readerOpen);
          const near = route ? pathNodes.has(n.id) : d === 1, far = route ? !pathNodes.has(n.id) : !fit && (d === undefined || d > 2);
          const size = focus ? 27 : near ? sizeOf(n) + 3 : sizeOf(n);
          const width = n.name.length * size;
          const cardWidth = layout ? labelWidth(n.name, layout.cardWidth) : 0;
          const state = mastery[n.id];
          return <g key={n.id} style={{ animationDelay: Math.min(index * 14, 420) + "ms" }}
            className={"xy-node" + (focus ? " focus" : "") + (near ? " near" : "") + (far ? " far" : "") + " src-" + n.source + (state ? " " + state : "") + (practiced.includes(n.id) ? " practiced" : "")}
            role="button" tabIndex={0} aria-pressed={focus} aria-label={n.name}
            onClick={() => choose(n.id)} onKeyDown={ev => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); choose(n.id); } }}
            onPointerEnter={ev => { const r = canvas.current?.getBoundingClientRect(); if (r) setHover({ id: n.id, x: ev.clientX - r.left, y: ev.clientY - r.top }); }}
            onPointerLeave={() => setHover(null)}>
            {layout ? <>
              <title>{n.name}</title>
              <rect className="xy-course-node" x={n.x - cardWidth / 2} y={n.y - cardHeight / 2}
                width={cardWidth} height={cardHeight} rx={20} />
              <foreignObject x={n.x - cardWidth / 2 + 8} y={n.y - cardHeight / 2 + 2}
                width={cardWidth - 16} height={cardHeight - 4} aria-hidden="true">
                <div className="xy-course-node-label">
                  <small>{n.personal ? "个人补充" : ""}
                    {state === "mastered" && <Check size={13} />}
                    {practiced.includes(n.id) && <BookOpen size={13}><title>在实践中用过</title></BookOpen>}
                  </small>
                  <span>{n.name}</span>
                </div>
              </foreignObject>
            </> : <>
            {focus && <rect className="xy-node-halo" x={n.x - width / 2 - 18} y={n.y - size * .95} width={width + 36} height={size * 1.9} rx={size * .95} />}
            <text x={n.x} y={n.y} textAnchor="middle" dominantBaseline="central" style={{ fontSize: size }}>{n.name}</text>
            {n.section && <text className="xy-node-sec" x={n.x} y={n.y - size * .95 - 4} textAnchor="middle">{n.section}</text>}
            {state === "mastered" && <circle className="xy-node-done" cx={n.x + width / 2 + 9} cy={n.y - size * .35} r="5" />}
            {practiced.includes(n.id) && <rect className="xy-node-practiced" x={n.x - width / 2 - 15} y={n.y - size * .35 - 4} width="7" height="7" rx="1.5"
              transform={`rotate(45 ${n.x - width / 2 - 11.5} ${n.y - size * .35 - .5})`}><title>在实践中用过</title></rect>}
            </>}
          </g>;
        })}
      </g>
    </svg>;

  /* ---------------- reader ---------------- */
  let readerBody: ReactNode = <><h2>知识点详解</h2><p className="xy-atlas-quiet">选择知识点，阅读解释、例子与思考题。</p></>;
  if (route) {
    readerBody = <div className="xy-relcard">
      <span className="xy-eyebrow">学习路径</span>
      <div className="xy-route-pick">
        <label>从<select value={route.from} onChange={e => setRoute({ ...route, from: e.target.value })}>{nodes.map(n => <option key={n.id} value={n.id}>{n.name}</option>)}</select></label>
        <label>到<select value={route.to} onChange={e => setRoute({ ...route, to: e.target.value })}>{nodes.map(n => <option key={n.id} value={n.id}>{n.name}</option>)}</select></label>
      </div>
      {route.from === route.to ? <p className="xy-atlas-quiet">请选择两个不同的知识点。</p> : steps ? <>
        <p className="xy-relcard-reading">共 {steps.length} 步。每一步说明为什么从这里走到那里。</p>
        <ol className="xy-route">{steps.map((st, i) => { const t = relationTypes[typeOf(st.edge)];
          return <li key={i}><i>{i + 1}</i><div><p><button onClick={() => { setRoute(null); choose(st.from); }}>{byId.get(st.from)!.name}</button>
            <em className={typeOf(st.edge)}>{st.edge.start === st.from ? t.name : "← " + t.name}</em>
            <button onClick={() => { setRoute(null); choose(st.to); }}>{byId.get(st.to)!.name}</button></p>
            <small>{st.edge.explanation || st.edge.label}</small></div></li>; })}</ol>
      </> : <p className="xy-atlas-quiet">当前筛选下两点之间没有连通的路径，可以打开更多关系类型。</p>}
      <button type="button" className="xy-atlas-close" onClick={() => setRoute(null)}><X size={14} />结束路径</button>
    </div>;
  } else if (edge) {
    const a = byId.get(edge.start)!, b = byId.get(edge.end)!, t = relationTypes[typeOf(edge)];
    readerBody = <div className="xy-relcard">
      <span className="xy-eyebrow">关系卡</span>
      <div className="xy-relcard-ends"><button onClick={() => choose(a.id)}>{a.name}</button><em className={typeOf(edge)}>{t.directed ? "→" : "↔"} {t.name}</em><button onClick={() => choose(b.id)}>{b.name}</button></div>
      <p className="xy-relcard-reading">{t.reading}{edge.label && edge.label !== t.name && " · " + edge.label}</p>
      <p className="xy-atlas-body">{edge.explanation || "这条联系的说明将随资料发布补充。"}</p>
      <div className="xy-atlas-tags"><span data-source={edge.source}>来源：{SOURCES[edge.source]}{edge.source === "dialogue" && " · 已审核"}</span></div>
      <section className="xy-atlas-hint"><b>怎么读这条线</b>{t.directed ? `先理解「${a.name}」，再看「${b.name}」。` : `把「${a.name}」与「${b.name}」并排比较：相同点是什么？哪个条件不同？`}</section>
      <button type="button" className="xy-atlas-close" onClick={() => setEdgeKey(null)}><X size={14} />回到知识点</button>
    </div>;
  } else if (selected) {
    const related = edges.filter(e => e.start === selected.id || e.end === selected.id);
    const groups = ORDER.map(g => [g, related.filter(e => groupName(e, selected.id) === g)] as const).filter(([, list]) => list.length);
    const item = (e: Edge) => { const o = byId.get(e.start === selected.id ? e.end : e.start)!;
      return <button key={e.start + e.end} className={"xy-atlas-rel " + typeOf(e)} onClick={() => choose(o.id)}>
        <b>{o.name}</b><small>{e.label}</small><em data-source={e.source}>{SOURCES[e.source]}</em>{e.explanation && <p>{e.explanation}</p>}</button>; };
    readerBody = <>
      <div className="xy-atlas-head">
        <span className="xy-eyebrow">{course ? (selected.section ? "本课 · " + selected.section : "本课") : (selected.field || SOURCES[selected.source])}</span>
        <h2>{selected.name}</h2>{selected.english && <p className="xy-atlas-en">{selected.english}</p>}
        <div className="xy-atlas-tags">
          {course && <span>{selected.personal ? "个人补充" : "课件提取"}</span>}
          {!course && !!selected.importance && <span>重要度 {"●".repeat(selected.importance)}{"○".repeat(3 - selected.importance)}</span>}
          {mastery[selected.id] === "mastered" && <span data-source="course">已掌握</span>}
          {practiced.includes(selected.id) && <Link className="xy-atlas-practiced" to="/shijian" state={{ fromStudentPage: createPath(location) }}>在经管实验中用过 ↗</Link>}
        </div>
        {selected.summary && <p className="xy-atlas-summary">{selected.summary}</p>}
      </div>
      <Levels node={selected} />
      <MiniDiagram node={selected} />
      {selected.conditions && <section className="xy-atlas-section"><h3>适用条件</h3><p className="xy-atlas-body">{selected.conditions}</p></section>}
      {selected.illustration && <section className="xy-atlas-example"><span>用一个例子理解</span><p>{selected.illustration}</p></section>}
      {selected.misconception && <section className="xy-atlas-warn"><span>容易混淆</span><p>{selected.misconception}</p></section>}
      {course && !!selected.evidence?.length && <section className="xy-atlas-section"><h3>课件出处</h3>
        {selected.evidence.map((ev, i) => <Link key={ev.anchor || i} className="xy-atlas-anchor" to={ev.anchor ? courseRoot + "/ketang?" + courseParams + "#" + encodeURIComponent(ev.anchor) : reading}><BookOpen size={15} /><span>{ev.title}<small>{ev.location}</small></span><ChevronRight size={14} /></Link>)}</section>}
      <Exercise node={selected} />
      {groups.map(([g, list]) => <section key={g} className="xy-atlas-section"><h3>{g}<small>{list.length}</small></h3>{list.map(item)}</section>)}
      {!!selected.perspectives?.length && <section className="xy-atlas-section"><h3>学者怎么看</h3>
        {selected.perspectives.map(p => <Link key={p.scholar} className="xy-atlas-voice" to={"/xueyuan/xuezhe/" + encodeURIComponent(p.scholar) + "?question=" + encodeURIComponent("请讲讲「" + selected.name + "」")}>
          <b>{p.name}</b><p>{p.view}</p><span>去讨论 <ArrowRight size={12} /></span></Link>)}</section>}
      {!course && !!selected.evidence?.length && <section className="xy-atlas-section"><h3>出处</h3>
        {selected.evidence.map((ev, index) => <Link key={ev.title + index} className="xy-atlas-anchor" to={ev.location === "经管实验室" ?
          "/shijian" : "/xueyuan/tushuguan?book=" + encodeURIComponent(ev.title) + "&tab=map"}
          state={ev.location === "经管实验室" ? { fromStudentPage: createPath(location) } : undefined}>
          <BookOpen size={15} /><span>{ev.title}<small>{ev.location === "经管实验室" ? "经管实验" : ev.location}</small></span><ChevronRight size={14} /></Link>)}</section>}
      {!course && <RelatedCourses concept={selected.id} />}
      <div className="xy-atlas-actions">
        {course && <>
          <div className="xy-atlas-mastery" role="group" aria-label="复习标记">
            <button aria-pressed={mastery[selected.id] === "mastered"} onClick={() => mark(selected.id, mastery[selected.id] === "mastered" ? null : "mastered")}><Check size={14} />已掌握</button>
            <button aria-pressed={mastery[selected.id] === "review"} onClick={() => mark(selected.id, mastery[selected.id] === "review" ? null : "review")}><RotateCcw size={13} />待复习</button>
          </div>
          {nextReview && <button className="xy-atlas-next" onClick={() => choose(nextReview.id)}>复习下一个：{nextReview.section} {nextReview.name}<ArrowRight size={14} /></button>}
          <Link className="xy-primary-link" to={reading}><span>回到本节阅读</span><ArrowUpRight size={15} /></Link>
        </>}
        {!course && selected.perspectives?.[0] && <Link className="xy-primary-link" to={"/xueyuan/xuezhe/" + encodeURIComponent(selected.perspectives[0].scholar) + "?question=" + encodeURIComponent("请讲讲「" + selected.name + "」")}>
          <span><MessageSquare size={14} />请{selected.perspectives[0].name}讲解</span><ArrowUpRight size={15} /></Link>}
      </div>
    </>;
  }

  const hovered = hover && byId.get(hover.id);
  return <div className={"ye-rongqi xy-page xy-atlas-page" + (course ? " is-course" : "")}>
    <div className="xy-page-top">
      <Link className="fanhu-lianjie" to={validOrigin ? returnPath : course ? courseRoot + "?" + courseParams : "/"}>
        <ArrowLeft size={15} />{validOrigin ? "返回出发时的课程图谱" : course ? "课程概览" : "学习首页"}</Link>
      {!course ? <AcademyNav /> : data.example && <span className="xy-version">示例图谱</span>}
    </div>
    <header className="xy-atlas-title">
      <div><span className="xy-eyebrow">{course ? data.title : "贝叶斯学苑空间 · 共享知识体系"}</span>
        <h1>{course ? "课程知识图谱" : "学科知识图谱"}</h1>
        {!course && <p>概念来自馆藏图书、课外拓展与学者对话的沉淀。线的样子，说明它们是什么关系。</p>}</div>
      {course ? <div className="xy-atlas-progress" style={{ ["--p" as string]: courseNodes.length ? masteredCount / courseNodes.length : 0 }}>
        <span><b>{masteredCount}</b>/{courseNodes.length}</span><small>已掌握</small></div>
        : <div className="xy-map-summary"><strong>{nodes.length}</strong><span>知识点</span><i /><strong>{edges.length}</strong><span>条联系</span></div>}
    </header>
    <div className="xy-atlas-controls">
      <button aria-controls="xy-atlas-index" aria-expanded={indexOpen} onClick={() => setIndexOpen(!indexOpen)}>{indexOpen ? "收起目录" : "展开目录"}</button>
      {course && <button aria-expanded={adding} onClick={() => { setAdding(!adding); setSaveError(""); }}><Plus size={15} />添加知识点</button>}
    </div>
    {course && adding && <form className="xy-point-form" onSubmit={async event => {
      event.preventDefault();
      setSaving(true);
      setSaveError("");
      try {
        if (!draft) {
          const result = await api<{ existing_id: string } | { explanation: string; formula: string; origin: string }>(
            ctx.path("/graph/point-draft"), { method: "POST", body: JSON.stringify({ name: term, anchor: selected?.anchor || anchor }) });
          if ("existing_id" in result) { choose(result.existing_id); setAdding(false); }
          else setDraft(result);
          return;
        }
        const result = await api<{ id: string }>(ctx.path("/graph/points"), {
          method: "POST",
          body: JSON.stringify({ name: term, explanation: draft.explanation,
            formula: draft.formula, anchor: selected?.anchor || anchor }),
        });
        await query.refetch();
        choose(result.id);
        setReaderOpen(true);
        setAdding(false);
        setDraft(null);
        setTerm("");
      } catch (error) {
        setSaveError(error instanceof Error ? error.message : "知识点保存失败。");
      } finally {
        setSaving(false);
      }
    }}>
      <p>个人补充 · 仅自己可见{selected?.anchor ? " · 关联「" + selected.name + "」" : ""}</p>
      <label>知识点名称<input required maxLength={36} placeholder="例如：边际效用" value={term} disabled={saving} onChange={e => { setTerm(e.target.value); setDraft(null); setSaveError(""); }} /></label>
      {draft && <section aria-live="polite"><small>{draft.origin} · 确认后加入个人图谱</small><p>{draft.explanation}</p></section>}
      {saveError && <p role="alert">{saveError}</p>}
      <button disabled={saving || !term.trim()}>{saving ? "处理中…" : draft ? "确认添加" : "生成讲解"}</button>
    </form>}
    <div className="xy-atlas" data-index-open={indexOpen} data-reader-open={readerOpen}>
      <aside id="xy-atlas-index" className="xy-atlas-index" hidden={!indexOpen}>
        <label className="xy-searchbox"><Search size={14} /><input aria-label="查找知识点" placeholder="查找知识点" value={search}
          onChange={e => setSearch(e.target.value)} onKeyDown={e => { if (e.key === "Enter" && directory[0]) choose(directory[0].id); }} /></label>
        {course ? <>
          <h4>本课知识点</h4>
          <div className="xy-atlas-seg small" role="group" aria-label="复习筛选">
            {([["all", "全部"], ["review", "待复习"], ["mastered", "已掌握"]] as const).map(([k, v]) => <button key={k} aria-pressed={reviewFilter === k} onClick={() => setReviewFilter(k)}>{v}</button>)}</div>
          <div className="xy-atlas-list">{directory.length ? directory.map(n => <button key={n.id} className="xy-atlas-item" aria-pressed={readerOpen && n.id === selected?.id} onClick={() => choose(n.id)}>
            <i>{n.section}</i><span>{n.name}</span><em data-state={mastery[n.id] ?? "none"} aria-label={mastery[n.id] === "mastered" ? "已掌握" : mastery[n.id] === "review" ? "待复习" : "未标记"} /></button>)
            : <p className="xy-atlas-quiet">没有符合条件的知识点。</p>}</div>
        </> : <>
          <h4>关系类型</h4>
          <div className="xy-atlas-filters">{TYPES.filter(t => data.edges.some(e => typeOf(e) === t)).map(t => <label key={t}>
            <input type="checkbox" checked={!hiddenTypes.includes(t)} onChange={e => setHiddenTypes(p => e.target.checked ? p.filter(x => x !== t) : [...p, t])} />
            <svg width="30" height="10" aria-hidden="true" className={"xy-legend " + t}><line x1="1" y1="5" x2={relationTypes[t].directed ? 23 : 29} y2="5" />{relationTypes[t].directed && <path d="M22 1.5 L29 5 L22 8.5 z" />}</svg>
            {relationTypes[t].name}<em>{data.edges.filter(e => typeOf(e) === t).length}</em></label>)}</div>
          <h4>知识来源 <small>只影响连线</small></h4>
          <div className="xy-atlas-filters">{(["book", "extension", "dialogue"] as Source[]).filter(s => data.edges.some(e => e.source === s)).map(s => <label key={s}>
            <input type="checkbox" checked={!hiddenSources.includes(s)} onChange={e => setHiddenSources(p => e.target.checked ? p.filter(x => x !== s) : [...p, s])} />
            <span className={"xy-src-dot " + s} />{SOURCES[s]}<em>{data.edges.filter(e => e.source === s).length}</em></label>)}</div>
          <h4>知识目录</h4>
          <div className="xy-atlas-list">{directory.map(n => <button key={n.id} className="xy-atlas-item" aria-pressed={n.id === selected?.id} onClick={() => choose(n.id)}>
            <span>{n.name}</span>{n.id === selected?.id && <ChevronRight size={13} />}</button>)}</div>
        </>}
        <p className="xy-index-footer">{course ? "知识点来自当前发布的课件" : data.example ? "示例网络 · 教学导读" : "共享馆藏"}</p>
      </aside>
      <section className="xy-atlas-canvas" ref={canvas} aria-label="知识关系">
        {!course && trail.length > 1 && <nav className="xy-atlas-trail" aria-label="浏览足迹">{trail.map((id, i) => byId.get(id) &&
          <span key={id}>{i > 0 && <ChevronRight size={11} />}<button aria-current={id === selected?.id} onClick={() => choose(id)}>{byId.get(id)!.name}</button></span>)}</nav>}
        {course ? <div className="xy-course-map" ref={courseScroll}>{svg}</div> : svg}
        {hovered && hovered.summary && <div className="xy-atlas-tip" style={{ left: hover!.x + 14, top: hover!.y + 14 }}><b>{hovered.name}</b>{hovered.summary}</div>}
        {!!nodes.length && <div className="xy-map-toolbar">
          <button aria-label="缩小" disabled={zoom <= .7} onClick={() => setZoom(v => Math.max(.7, v - .2))}><Minus size={15} /></button>
          <button aria-label="放大" disabled={zoom >= 1.8} onClick={() => setZoom(v => Math.min(1.8, v + .2))}><Plus size={15} /></button>
          <i /><button aria-pressed={overview && (!course || !route)} onClick={() => {
            setOverview(true);
            if (course) {
              setRoute(null);
              courseScroll.current?.scrollTo({ left: 0, top: 0 });
            }
            setZoom(1);
          }}><Maximize2 size={14} />全图</button>
            <button aria-pressed={!overview && !route} onClick={() => { setOverview(false); setRoute(null); setZoom(1); }}><Focus size={14} />聚焦</button>
            <button aria-pressed={!!route} disabled={course && nodes.length < 2} onClick={() => {
              setEdgeKey(null); setReaderOpen(!route);
              setRoute(route ? null : { from: selected?.id ?? nodes[0].id, to: nodes.find(n => n.id !== selected?.id && !distance.has(n.id))?.id ?? nodes[nodes.length - 1].id });
            }}><Route size={14} />学习路径</button>
        </div>}
        <div className="xy-atlas-key" aria-hidden="true">{course ? "点知识点看课件出处 · 点线看关系" : "点词居中 · 点线看关系 · 悬停预览"}</div>
      </section>
      <aside id="xy-atlas-reader" className="xy-atlas-reader" hidden={!readerOpen} ref={reader} aria-live="polite"
        data-side={course && !route && !edge && selected && selected.x > courseSize.width * .64 ? "left" : undefined}>
        <button className="xy-atlas-reader-close" aria-label="关闭讲解" onClick={() => setReaderOpen(false)}><X size={18} /></button>
        {readerBody}
      </aside>
    </div>
  </div>;
}
