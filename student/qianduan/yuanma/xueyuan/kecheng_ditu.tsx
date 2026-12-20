import { useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type KeyboardEvent } from "react";
import { BookOpen, Check, Focus, Maximize2, Minus, Network, Plus, Route, Waypoints } from "lucide-react";
import { relationTypes, type Concept, type Edge } from "./shuju";
import { courseBranches, mindLayout, networkLayout, type Point, type Vertex } from "./tupu_buju";

type Props = {
  nodes: Concept[]; edges: Edge[]; selected: Concept; title?: string; active: boolean;
  mastery: Record<string, "review" | "mastered">; practiced: string[];
  edge?: Edge; choose: (id: string) => void; onEdge: (e: Edge) => void;
  path: string[] | null; pathEdges: Set<Edge>; onPath: () => void;
  mind: boolean; onMode: (mind: boolean) => void;
};
const tint = (color: string) => ({ "--branch": color } as CSSProperties);
const enter = (event: KeyboardEvent, action: () => void) => {
  if (event.key === "Enter" || event.key === " ") { event.preventDefault(); action(); }
};
function curve(a: Point, b: Point) {
  const dx = (b.x - a.x) * .48;
  return `M${a.x},${a.y} C${a.x + dx},${a.y} ${b.x - dx},${b.y} ${b.x},${b.y}`;
}
function connection(a: Vertex, b: Vertex, path: boolean) {
  const dx = b.x - a.x, dy = b.y - a.y, len = Math.hypot(dx, dy) || 1;
  const ux = dx / len, uy = dy / len;
  if (path) {
    const bend = Math.min(96, Math.abs(dy) * .67);
    return `M${a.x + a.r},${a.y} C${a.x + bend},${a.y} ${b.x + bend},${b.y} ${b.x + b.r + 3},${b.y}`;
  }
  return `M${a.x + ux * (a.r + 2)},${a.y + uy * (a.r + 2)} L${b.x - ux * (b.r + 4)},${b.y - uy * (b.r + 4)}`;
}

export function CourseMap({ nodes, edges, title, selected, active, mastery, practiced, choose, edge, onEdge, path, pathEdges, onPath, mind, onMode }: Props) {
  const [expanded, setExpanded] = useState(() => new Set<string>());
  const [overview, setOverview] = useState(false);
  const [zoom, setZoom] = useState(1);
  const [hover, setHover] = useState<string | null>(null);
  const [size, setSize] = useState({ width: 860, height: 520 });
  const scroll = useRef<HTMLDivElement>(null);
  const anchor = useRef<{ id: string; offset: number } | null>(null);
  const showMind = mind && !path;
  const groups = useMemo(() => courseBranches(nodes), [nodes]);
  const expandable = groups.filter(g => g.nodes.length > 2);
  const allOpen = expandable.every(g => expanded.has(g.id));
  const current = active ? selected.id : undefined;
  const hub = overview || path ? undefined : selected.id;
  const tree = useMemo(() => showMind ? mindLayout(groups, current, expanded, size) : null, [showMind, groups, current, expanded, size]);
  const graph = useMemo(() => !showMind ? networkLayout(nodes, edges, size, hub, path ?? undefined) : null, [showMind, nodes, edges, size, hub, path]);
  const scale = (width: number, height: number) => ({ width: width * zoom, height: height * zoom });
  const change = (mode: boolean, full = false) => {
    setHover(null); setOverview(full); setZoom(1); onMode(mode);
    scroll.current?.scrollTo(0, 0);
  };
  useLayoutEffect(() => {
    const el = scroll.current;
    if (!el) return;
    const measure = () => {
      const width = Math.max(264, el.clientWidth), height = Math.max(280, el.clientHeight);
      setSize(prev => prev.width === width && prev.height === height ? prev : { width, height });
    };
    const observer = new ResizeObserver(measure);
    observer.observe(el); measure();
    return () => observer.disconnect();
  }, []);
  const target = tree ? tree.limbs.flatMap(b => b.leaves).find(l => l.node.id === current) : graph?.byId.get(path?.[0] || hub || current || "");
  const x = target?.x ?? size.width / 2, y = target?.y;
  useLayoutEffect(() => {
    const el = scroll.current;
    if (!el) return;
    if (anchor.current && tree) {
      const { id, offset } = anchor.current;
      const branch = tree.limbs.find(g => g.id === id);
      if (branch) el.scrollTop = branch.y * zoom - offset;
      anchor.current = null;
      return;
    }
    el.scrollLeft = x * zoom - el.clientWidth / 2;
    if (path) el.scrollTop = 0;
    else if (y !== undefined && (!tree || y * zoom < el.scrollTop + 18 || y * zoom > el.scrollTop + el.clientHeight - 18)) {
      el.scrollTop = y * zoom - el.clientHeight / 2;
    }
  }, [x, y, current, tree, zoom, overview, path, size]);
  function status(n: Concept) {
    if (n.wrongCount) return `${n.wrongCount} 题待订正`;
    if (mastery[n.id] === "review") return "待复习";
    if (mastery[n.id] === "mastered") return "已掌握";
    if (practiced.includes(n.id)) return "在实践中用过";
    return n.personal ? "个人补充" : "";
  }
  function badge(n: Concept) {
    if (n.wrongCount) return <em className="xy-map-wrong">{n.wrongCount}</em>;
    if (mastery[n.id] === "mastered") return <Check size={13} />;
    if (mastery[n.id] === "review") return <i className="xy-map-review" />;
    if (practiced.includes(n.id)) return <BookOpen size={12} />;
    return null;
  }
  const nodeTitle = (n: Concept) => [n.name, status(n), n.summary].filter(Boolean).join(" · ");
  const select = (id: string) => { setHover(null); if (!showMind) setOverview(false); choose(id); };
  const chapter = title?.match(/^(第\s*[\d一二三四五六七八九十百]+\s*章)\s*(.+)/);
  const activeId = hover || (overview ? current : hub);
  return <>
    <div className="xy-map-head">
      <div className="xy-map-switch" role="group" aria-label="图示模式">
        <button type="button" aria-pressed={showMind} onClick={() => change(true)}><Network size={15} />思维导图</button>
        <button type="button" aria-pressed={!showMind} onClick={() => change(false)}><Waypoints size={16} />知识图谱</button>
      </div>
      {showMind ? !!expandable.length && <button type="button" className="xy-map-action" onClick={() => {
        setExpanded(allOpen ? new Set() : new Set(expandable.map(g => g.id)));
        scroll.current?.scrollTo(0, 0);
      }}>{allOpen ? "收起分支" : "全部展开"}</button> : !path && <button type="button" className="xy-map-action" aria-pressed={overview} onClick={() => change(false, !overview)}>
        {overview ? <><Focus size={14} />聚焦</> : <><Maximize2 size={14} />全图</>}
      </button>}
    </div>
    <div className="xy-course-map" ref={scroll}>
      {tree && <svg className="xy-mind" style={scale(tree.width, tree.height)} viewBox={`0 0 ${tree.width} ${tree.height}`} aria-label="思维导图，选择小节展开，点知识点查看讲解">
        {tree.limbs.map(l => {
          const dir = l.direction;
          const inside = l.x - dir * l.width / 2, outside = l.x + dir * l.width / 2;
          const from = { x: tree.root.x + dir * (tree.root.width / 2 - 8), y: tree.root.y };
          const trunk = inside - 13;
          const toggle = () => {
            if (l.nodes.length <= 2) return;
            anchor.current = { id: l.id, offset: l.y * zoom - (scroll.current?.scrollTop ?? 0) };
            setExpanded(prev => { const next = new Set(prev); if (next.has(l.id)) next.delete(l.id); else next.add(l.id); return next; });
          };
          const count = l.nodes.length - l.leaves.length;
          return <g key={l.id} style={tint(l.color)}>
            <path className="xy-mind-stem" d={tree.compact ? `M${tree.root.x},${tree.root.y} H${trunk + 12} q-12 0 -12 12 V${l.y - 12} q0 12 12 12 H${inside}` : curve(from, { x: inside, y: l.y })} />
            {l.leaves.map(({ x, y, node: n, width }) => <g key={n.id}>
              <path d={curve({ x: outside, y: l.y }, { x, y })} className="xy-mind-twig" />
              <foreignObject x={dir > 0 ? x - 6 : x - width} y={y - 17} width={width + 6} height={34}>
                <button type="button" className="xy-mind-leaf xy-node" data-left={dir < 0} aria-pressed={n.id === current} aria-label={n.name}
                  title={nodeTitle(n)} onClick={() => select(n.id)}><i /><span>{n.name}</span>{badge(n)}</button>
              </foreignObject>
            </g>)}
            <foreignObject x={l.x - l.width / 2 - 13} y={l.y - 34} width={l.width + 26} height={68}>
              <button type="button" className="xy-mind-section" data-left={dir < 0} disabled={l.nodes.length <= 2} title={l.title}
                aria-label={`${l.title}，${l.nodes.length} 个知识点`} aria-expanded={l.open} onClick={toggle}>
                <span>{l.title.split(/[：:]/)[0] || l.title}</span>{l.nodes.length > 2 && <b>{l.open ? "−" : `+${count}`}</b>}
              </button>
            </foreignObject>
          </g>;
        })}
        <foreignObject x={tree.root.x - tree.root.width / 2} y={tree.root.y - 43} width={tree.root.width} height={86}>
          <div className="xy-mind-root" title={title}>{chapter && <small>{chapter[1]}</small>}<strong>{chapter?.[2] || title || "本课知识"}</strong></div>
        </foreignObject>
      </svg>}
      {graph && <svg className="xy-connections" style={scale(graph.width, graph.height)} viewBox={`0 0 ${graph.width} ${graph.height}`} aria-label="知识图谱，点圆形节点查看讲解，点连线查看关系">
        <defs><marker id="xy-graph-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0 L10 5 L0 10z" fill="#497963" /></marker></defs>
        {graph.links.filter(e => !path || pathEdges.has(e)).map(e => {
          const a = graph.byId.get(e.start)!, b = graph.byId.get(e.end)!;
          const t = e.type ?? "related", type = relationTypes[t];
          const hot = a.node.id === activeId || b.node.id === activeId;
          const d = connection(a, b, !!path);
          return <g className={`xy-rel lit ${t}${hot ? " hot" : ""}${e === edge ? " chosen" : ""}${path ? " on-path" : ""}`} key={`${e.start}→${e.end}:${t}`}>
            <path className="xy-rel-line" d={d} markerEnd={type.directed ? "url(#xy-graph-arrow)" : undefined} />
            {!path && <path className="xy-rel-hit" d={d} role="button" tabIndex={-1} aria-label={`${a.node.name} ${type.name} ${b.node.name}`} onClick={() => onEdge(e)}>
              <title>{a.node.name} · {e.label || type.name} · {b.node.name}</title>
            </path>}
          </g>;
        })}
        {graph.points.map(({ node: n, x, y, r, label, color }, i) => {
          const main = hub === n.id, picked = main || current === n.id || !!path;
          return <g key={n.id} className={"xy-node" + (picked ? " focus" : "")} style={tint(color)} role="button" tabIndex={0} aria-label={n.name} aria-pressed={picked}
            transform={`translate(${x} ${y})`} onClick={() => select(n.id)} onKeyDown={ev => enter(ev, () => select(n.id))}
            onPointerEnter={() => setHover(n.id)} onPointerLeave={() => setHover(null)} onFocus={() => setHover(n.id)} onBlur={() => setHover(null)}>
            <title>{nodeTitle(n)}</title>
            <circle className="xy-orbit" r={r + 5} />
            <circle className="xy-course-node" r={r} />
            {path && <text className="xy-step" textAnchor="middle" dominantBaseline="central">{i + 1}</text>}
            {status(n) && <foreignObject x={r * .55 - 3} y={-r - 6} width={24} height={19} className="xy-graph-badge">{badge(n)}</foreignObject>}
            <foreignObject x={-label / 2} y={r + 5} width={label} height={22} aria-hidden="true"><div className="xy-orbit-name">{n.name}</div></foreignObject>
          </g>;
        })}
      </svg>}
    </div>
    <div className="xy-map-foot">
      <div className="xy-map-toolbar">
        <button type="button" aria-label="缩小" disabled={zoom <= .6} onClick={() => setZoom(v => Math.max(.6, v - .2))}><Minus size={15} /></button>
        <button type="button" aria-label="复位缩放" onClick={() => { setZoom(1); scroll.current?.scrollTo(0, 0); }}>{Math.round(zoom * 100)}%</button>
        <button type="button" aria-label="放大" disabled={zoom >= 2} onClick={() => setZoom(v => Math.min(2, v + .2))}><Plus size={15} /></button>
        <i /><button type="button" aria-pressed={!!path} disabled={nodes.length < 2} onClick={() => { setZoom(1); setHover(null); onPath(); }}><Route size={14} />学习路径</button>
      </div>
      {graph && !path && <div className="xy-orbit-key">{graph.fields.map(item => <span key={item.name} style={tint(item.color)}>{item.name}</span>)}</div>}
      {tree && <span className="xy-mind-key">{expandable.length > 0 && "点小节展开分支 · "}点知识点看讲解</span>}
    </div>
  </>;
}
