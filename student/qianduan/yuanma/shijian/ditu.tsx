/** 故事地图：把声明式的场景图画成一条“分叉的河”。走过的路是实线，没走的分支是虚线，结局在最右侧展开。 */
import { useMemo, useState } from "react";
import type { StoryMap } from "./shuju";

const TYPE_LABEL: Record<string, string> = { story: "剧情", quiz: "概念题", numeric: "计算", numeric_view: "计算", numeric_trial: "计算",
  reflect: "复盘", sim: "经营决策", ledger: "凭证", market: "交易", lab: "数据操作", chart: "读图", end: "结局" };

export function layout(map: StoryMap) {
  const start = map.nodes[0]?.id;
  const depth = new Map<string, number>([[start, 0]]);
  const queue = [start];
  while (queue.length) {
    const id = queue.shift()!;
    for (const e of map.edges) if (e.start === id && !depth.has(e.end)) { depth.set(e.end, depth.get(id)! + 1); queue.push(e.end); }
  }
  // 结局节点放在最后一列
  const maxDepth = Math.max(...depth.values());
  for (const n of map.nodes) if (n.ending) depth.set(n.id, maxDepth);
  const columns = new Map<number, string[]>();
  for (const n of map.nodes) { const d = depth.get(n.id) ?? maxDepth; columns.set(d, [...(columns.get(d) ?? []), n.id]); }
  const pos = new Map<string, { x: number; y: number }>();
  const GAP_X = 92, GAP_Y = 64;
  for (const [d, ids] of columns) ids.forEach((id, i) => pos.set(id, { x: 40 + d * GAP_X, y: 70 + (i - (ids.length - 1) / 2) * GAP_Y }));
  const ys = [...pos.values()].map(p => p.y);
  const top = Math.min(...ys) - 50, bottom = Math.max(...ys) + 50;
  return { pos, depth, width: 80 + maxDepth * GAP_X + 240, top, height: bottom - top };
}

export function StoryMapView({ map, visited, current, choices = [], ending, compact = false, onPick }: {
  map: StoryMap; visited: string[]; current?: string; choices?: { scene: string; choice: string }[]; ending?: string;
  compact?: boolean; onPick?: (id: string) => void;
}) {
  const { pos, width, top, height } = useMemo(() => layout(map), [map]);
  const [hover, setHover] = useState<string | null>(null);
  const seen = new Set(visited);
  const taken = new Set<string>();
  for (let i = 1; i < visited.length; i++) taken.add(visited[i - 1] + ">" + visited[i]);
  const picked = new Set(choices.map(c => c.scene + ":" + c.choice));
  const endNode = map.nodes.find(n => n.ending);
  const endPos = endNode ? pos.get(endNode.id)! : { x: width - 120, y: 70 };
  // 章节色带：按章节内节点的横向范围
  const bands = map.chapters.map((c, i) => {
    const xs = map.nodes.filter(n => n.chapter === c.id).map(n => pos.get(n.id)!.x);
    return xs.length ? { ...c, x0: Math.min(...xs) - 34, x1: Math.max(...xs) + 34, i } : null;
  }).filter(Boolean) as { id: string; title: string; x0: number; x1: number; i: number }[];
  bands.sort((a, b) => a.x0 - b.x0);
  for (let i = 1; i < bands.length; i++) if (bands[i].x0 < bands[i - 1].x1 + 8) {
    const mid = (bands[i].x0 + bands[i - 1].x1) / 2;
    bands[i - 1].x1 = mid - 4; bands[i].x0 = mid + 4;
  }
  const nodeById = new Map(map.nodes.map(n => [n.id, n]));
  return <div className={"sj-map" + (compact ? " compact" : "")}>
    <svg viewBox={`0 ${top - 30} ${width} ${height + 60}`} style={{ minWidth: compact ? 0 : width * .85 }} role="img"
      aria-label={`故事地图：共 ${map.nodes.length} 幕，已走过 ${seen.size} 幕`}>
      {bands.map(b => <g key={b.id} className="sj-map-band" data-alt={b.i % 2 || undefined}>
        <rect x={b.x0} y={top - 26} width={b.x1 - b.x0} height={height + 50} rx="14" />
        <text x={b.x0 + 12} y={top - 8}>{b.title}</text></g>)}
      {map.edges.map(e => {
        const a = pos.get(e.start), b = pos.get(e.end);
        if (!a || !b) return null;
        const walked = taken.has(e.start + ">" + e.end) || (e.choice ? picked.has(e.start + ":" + e.choice) && seen.has(e.end) : false);
        const back = b.x <= a.x;
        const mx = (a.x + b.x) / 2, d = back ? `M ${a.x} ${a.y} C ${a.x + 40} ${a.y - 70}, ${b.x - 40} ${b.y - 70}, ${b.x} ${b.y}` :
          `M ${a.x} ${a.y} C ${mx} ${a.y}, ${mx} ${b.y}, ${b.x} ${b.y}`;
        return <g key={e.start + e.end + (e.choice ?? "")} className={"sj-map-edge" + (walked ? " walked" : "") + (e.label ? " branch" : "")}>
          <path d={d} pathLength={1} />
          {e.label && !compact && (hover === e.start || walked) && <text x={mx} y={(a.y + b.y) / 2 - 6} textAnchor="middle">{e.label}</text>}
        </g>;
      })}
      {map.nodes.map(n => {
        const p = pos.get(n.id)!, isCurrent = n.id === current, done = seen.has(n.id) && !isCurrent;
        return <g key={n.id} className={"sj-map-node t-" + n.type + (done ? " done" : "") + (isCurrent ? " current" : "") + (seen.has(n.id) ? "" : " unseen")}
          transform={`translate(${p.x} ${p.y})`} onPointerEnter={() => setHover(n.id)} onPointerLeave={() => setHover(null)}
          onClick={onPick && seen.has(n.id) ? () => onPick(n.id) : undefined}>
          {isCurrent && <circle className="sj-map-pulse" r="15" />}
          {n.type === "story" ? <rect x="-8" y="-8" width="16" height="16" rx="4" /> : <circle r={n.ending ? 9 : 7} />}
          {(!compact || isCurrent || hover === n.id) && <text y="26" textAnchor="middle">{seen.has(n.id) || !compact ? n.title.slice(0, 9) : "？"}</text>}
          <title>{`${TYPE_LABEL[n.type] ?? n.type} · ${seen.has(n.id) ? n.title : "尚未到达"}`}</title>
        </g>;
      })}
      {map.endings.map((e, i) => {
        const y = endPos.y + (i - (map.endings.length - 1) / 2) * 34, x = endPos.x + 96;
        const reached = e.id === ending;
        return <g key={e.id} className={"sj-map-ending tone-" + e.tone + (reached ? " reached" : "")}>
          <path d={`M ${endPos.x + 10} ${endPos.y} C ${endPos.x + 50} ${endPos.y}, ${x - 50} ${y}, ${x - 12} ${y}`} />
          <rect x={x - 7} y={y - 7} width="14" height="14" transform={`rotate(45 ${x} ${y})`} />
          <text x={x + 14} y={y + 4}>{reached || !compact ? e.title : "未知结局"}</text>
        </g>;
      })}
    </svg>
    {!compact && <div className="sj-map-legend"><span><i className="l-walked" />走过的路</span><span><i className="l-branch" />没有走的分支</span>
      <span><i className="l-story" />剧情抉择</span><span><i className="l-task" />任务与检查</span><span><i className="l-end" />结局</span></div>}
    {nodeById.size === 0 && <p>暂无地图。</p>}
  </div>;
}
