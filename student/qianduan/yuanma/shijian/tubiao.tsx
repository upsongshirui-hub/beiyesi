/** 实践场的图表与插画：统一的 Viz 渲染器，加上经营报告、集市成交等专用图。纯 SVG，跟随主题变量。 */
import type { MarketResult, SimReport, Viz } from "./shuju";

const fmt = (v: number) => Math.abs(v) >= 1000 ? v.toLocaleString("zh-CN", { maximumFractionDigits: 0 }) : String(Math.round(v * 10) / 10);

export function VizView({ viz }: { viz: Viz }) {
  if (viz.kind === "stats") return <dl className="sj-stats">{viz.items.map(([k, v]) => <div key={k}><dt>{k}</dt><dd className="bx-num">{v}</dd></div>)}</dl>;
  if (viz.kind === "table") return <figure className="sj-viz"><figcaption>{viz.title}</figcaption>
    <div className="sj-table-wrap"><table className="sj-table"><thead><tr>{viz.columns.map(c => <th key={c} scope="col">{c}</th>)}</tr></thead>
      <tbody>{viz.rows.map((r, i) => <tr key={i} data-total={String(r[0]) === "合计" || undefined}>{r.map((c, j) => <td key={j} className={j ? "bx-num" : ""}>{c}</td>)}</tr>)}</tbody></table></div></figure>;
  if (viz.kind === "bars" || viz.kind === "hist") {
    const max = Math.max(1, ...viz.items.map(i => i.value));
    return <figure className="sj-viz"><figcaption>{viz.title}{viz.unit && <small>单位：{viz.unit}</small>}</figcaption>
      <div className={"sj-bars" + (viz.kind === "hist" ? " hist" : "")} role="img" aria-label={viz.items.map(i => `${i.label} ${i.value}`).join("，")}>
        {viz.items.map((it, i) => <div key={it.label} className="sj-bar" data-hl={it.hl || undefined}>
          <span className="sj-bar-v bx-num">{fmt(it.value)}</span>
          <i style={{ height: `${Math.max(2, it.value / max * 100)}%`, animationDelay: i * 50 + "ms" }} />
          <span className="sj-bar-l">{it.label}</span></div>)}
      </div></figure>;
  }
  if (viz.kind === "lines") return <LineChart viz={viz} />;
  return null;
}

function LineChart({ viz }: { viz: Extract<Viz, { kind: "lines" }> }) {
  const W = 520, H = 200, P = { l: 36, r: 12, t: 12, b: 26 };
  const all = viz.series.flatMap(s => s.values), max = Math.max(...all), min = Math.min(0, ...all);
  const x = (i: number) => P.l + i * (W - P.l - P.r) / Math.max(1, viz.x.length - 1);
  const y = (v: number) => P.t + (1 - (v - min) / (max - min || 1)) * (H - P.t - P.b);
  const colors = ["var(--bx-brand)", "var(--bx-copper)", "var(--bx-info)"];
  return <figure className="sj-viz"><figcaption>{viz.title}<span className="sj-legend">{viz.series.map((s, i) =>
    <span key={s.name}><i style={{ background: colors[i] }} />{s.name}</span>)}</span></figcaption>
    <svg viewBox={`0 0 ${W} ${H}`} className="sj-line" role="img" aria-label={viz.series.map(s => `${s.name}：${s.values.join("、")}`).join("；")}>
      {[0, .25, .5, .75, 1].map(k => { const v = min + (max - min) * k; return <g key={k}><line x1={P.l} x2={W - P.r} y1={y(v)} y2={y(v)} className="sj-grid" />
        <text x={P.l - 6} y={y(v)} textAnchor="end" dominantBaseline="middle" className="sj-axis">{fmt(v)}</text></g>; })}
      {viz.x.map((l, i) => <text key={l + i} x={x(i)} y={H - 8} textAnchor="middle" className="sj-axis">{l}</text>)}
      {viz.series.map((s, si) => <g key={s.name}>
        <polyline pathLength={1} className="sj-draw" points={s.values.map((v, i) => `${x(i)},${y(v)}`).join(" ")} fill="none" stroke={colors[si]} strokeWidth="2.4" strokeLinejoin="round" />
        {s.values.map((v, i) => <circle key={i} cx={x(i)} cy={y(v)} r="3" fill={colors[si]}><title>{`${s.name} ${viz.x[i]}：${v}`}</title></circle>)}
      </g>)}
    </svg></figure>;
}

/** 经营报告：季度利润条 + 销量拆解（发散条）。 */
export function ProfitHistory({ rounds }: { rounds: SimReport[] }) {
  if (!rounds.length) return null;
  const max = Math.max(10, ...rounds.map(r => Math.abs(r.profit)));
  const mixed = rounds.some(r => r.profit < 0);
  return <div className="sj-profit" data-mixed={mixed || undefined} role="img" aria-label={rounds.map(r => `第${r.quarter}季度 利润${r.profit}万元`).join("，")}>
    {rounds.map(r => <div key={r.quarter} className="sj-profit-col" data-neg={r.profit < 0 || undefined}>
      <div className="sj-profit-track"><i style={{ height: `${Math.abs(r.profit) / max * (mixed ? 50 : 100)}%` }} /></div>
      <b className="bx-num">{r.profit > 0 ? "+" : ""}{r.profit}</b><span>Q{r.quarter}</span></div>)}
  </div>;
}

export function Decomposition({ parts }: { parts: SimReport["parts"] }) {
  const max = Math.max(5, ...parts.map(p => Math.abs(p.value)));
  return <div className="sj-decomp">{parts.map(p => <div key={p.label} className="sj-decomp-row">
    <span>{p.label}</span>
    <div className="sj-decomp-track"><i data-neg={p.value < 0 || undefined} style={{ width: `${Math.abs(p.value) / max * 50}%` }} /></div>
    <b className="bx-num" data-neg={p.value < 0 || undefined}>{p.value > 0 ? "+" : ""}{p.value}%</b></div>)}</div>;
}

export function CostStack({ costs, revenue }: { costs: Record<string, number>; revenue: number }) {
  const entries = Object.entries(costs).filter(([, v]) => v > 0);
  const total = Math.max(revenue, entries.reduce((s, [, v]) => s + v, 0)) || 1;
  const tones = ["#8a5a35", "#b9875a", "#3f6b55", "#7d9b8a", "#3d5a78", "#a3a08a", "#c9b38d"];
  return <div className="sj-stack">
    <div className="sj-stack-bar" role="img" aria-label={entries.map(([k, v]) => `${k}${v}万元`).join("，")}>
      {entries.map(([k, v], i) => <i key={k} style={{ width: `${v / total * 100}%`, background: tones[i % tones.length] }} title={`${k} ${v} 万元`} />)}
    </div>
    <div className="sj-stack-legend">{entries.map(([k, v], i) => <span key={k}><i style={{ background: tones[i % tones.length] }} />{k} <b className="bx-num">{v}</b></span>)}</div>
  </div>;
}

/** 集市：供求阶梯 + 成交价散点。 */
export function MarketChart({ result, history = [] }: { result?: MarketResult; history?: { round: number; mean: number | null; trades: MarketResult["trades"] }[] }) {
  const W = 560, H = 230, P = { l: 34, r: 14, t: 14, b: 24 };
  const rounds = [...history.filter(h => !result || h.round !== result.round), ...(result ? [{ round: result.round, mean: result.mean, trades: result.trades }] : [])];
  const prices = rounds.flatMap(r => r.trades.map(t => t.price));
  const eq = result?.eq;
  const lo = Math.min(40, ...prices) - 5, hi = Math.max(140, ...prices) + 5;
  const y = (v: number) => P.t + (1 - (v - lo) / (hi - lo)) * (H - P.t - P.b);
  const totalW = W - P.l - P.r, per = totalW / Math.max(1, rounds.length);
  return <svg viewBox={`0 0 ${W} ${H}`} className="sj-market" role="img" aria-label={rounds.map(r => `第${r.round}轮成交均价${r.mean ?? "无"}元`).join("，")}>
    {eq && <rect x={P.l} width={totalW} y={y(eq.high)} height={Math.max(2, y(eq.low) - y(eq.high))} className="sj-eq-band" />}
    {eq && <text x={W - P.r} y={y(eq.high) - 4} textAnchor="end" className="sj-axis">理论均衡 {eq.low}–{eq.high} 元</text>}
    {[lo + 5, (lo + hi) / 2, hi - 5].map(v => <text key={v} x={P.l - 6} y={y(v)} textAnchor="end" dominantBaseline="middle" className="sj-axis">{Math.round(v)}</text>)}
    {rounds.map((r, ri) => {
      const x0 = P.l + ri * per;
      return <g key={r.round}>
        {ri > 0 && <line x1={x0} x2={x0} y1={P.t} y2={H - P.b} className="sj-grid" />}
        <text x={x0 + per / 2} y={H - 6} textAnchor="middle" className="sj-axis">第 {r.round} 轮</text>
        {r.trades.map((t, i) => <circle key={i} cx={x0 + 10 + (i + .5) * (per - 20) / Math.max(1, r.trades.length)} cy={y(t.price)} r={t.me ? 6 : 4}
          className={"sj-trade" + (t.me ? " me" : "")} style={{ animationDelay: i * 60 + "ms" }}><title>{`成交价 ${t.price} 元${t.me ? "（你）" : ""}`}</title></circle>)}
        {r.mean && <line x1={x0 + 8} x2={x0 + per - 8} y1={y(r.mean)} y2={y(r.mean)} className="sj-mean" />}
      </g>;
    })}
  </svg>;
}

export function SupplyDemand({ demand, supply, ceiling, mark }: { demand: number[]; supply: number[]; ceiling?: number | null; mark?: { role: string; value: number } }) {
  const W = 300, H = 200, P = 26, n = Math.max(demand.length, supply.length);
  const all = [...demand, ...supply], lo = Math.min(...all) - 10, hi = Math.max(...all) + 10;
  const x = (q: number) => P + q * (W - 2 * P) / n, y = (v: number) => P / 2 + (1 - (v - lo) / (hi - lo)) * (H - P * 1.5);
  const step = (vals: number[]) => vals.map((v, i) => `${x(i)},${y(v)} ${x(i + 1)},${y(v)}`).join(" ");
  return <svg viewBox={`0 0 ${W} ${H}`} className="sj-sd" role="img" aria-label="供求阶梯图">
    <polyline points={step(demand)} className="sj-demand" /><polyline points={step(supply)} className="sj-supply" />
    {ceiling && <><line x1={P} x2={W - P / 2} y1={y(ceiling)} y2={y(ceiling)} className="sj-ceiling" /><text x={W - P / 2} y={y(ceiling) - 4} textAnchor="end" className="sj-axis">上限 {ceiling}</text></>}
    {mark && <line x1={P} x2={W - P / 2} y1={y(mark.value)} y2={y(mark.value)} className="sj-mycard" />}
    <text x={x(.3)} y={y(demand[0]) - 6} className="sj-axis">需求（保留价）</text>
    <text x={x(.3)} y={y(supply[0]) + 14} className="sj-axis">供给（成本）</text>
  </svg>;
}

/** 封面插画：按实践形式区分，不依赖外部图片。 */
export function Cover({ kind }: { kind: string }) {
  if (kind === "sim") return <svg viewBox="0 0 320 150" className="sj-cover" aria-hidden="true">
    <path d="M0 118 Q80 96 160 112 T320 104 V150 H0Z" className="c-ground" />
    {[40, 110, 180, 250].map((x, i) => <g key={x} transform={`translate(${x} ${70 - (i % 2) * 6})`} className="c-shop" style={{ animationDelay: i * 120 + "ms" }}>
      <rect width="46" height="40" rx="5" /><rect className="c-awn" x="-4" y="-8" width="54" height="12" rx="3" /><rect className="c-door" x="17" y="18" width="12" height="22" rx="2" />
    </g>)}
    <polyline className="c-trend" points="20,40 70,46 120,30 170,36 220,18 300,22" pathLength={1} />
  </svg>;
  if (kind === "data") return <svg viewBox="0 0 320 150" className="sj-cover" aria-hidden="true">
    <g className="c-grid">{Array.from({ length: 9 }, (_, i) => <line key={i} x1={i * 40} x2={i * 40} y1="0" y2="150" />)}{Array.from({ length: 5 }, (_, i) => <line key={i} y1={i * 36} y2={i * 36} x1="0" x2="320" />)}</g>
    {[18, 30, 26, 52, 44, 70, 96].map((h, i) => <rect key={i} className="c-bar" x={150 + i * 22} y={130 - h} width="14" height={h} rx="2" style={{ animationDelay: i * 60 + "ms" }} />)}
    <polyline className="c-trend" points="16,110 50,96 84,102 118,70 140,78" pathLength={1} />
  </svg>;
  if (kind === "ledger") return <svg viewBox="0 0 320 150" className="sj-cover" aria-hidden="true">
    {[0, 1, 2].map(i => <g key={i} transform={`translate(${70 + i * 22} ${22 + i * 10}) rotate(${-6 + i * 4})`} className="c-paper">
      <rect width="150" height="96" rx="4" />{[22, 38, 54, 70].map(yy => <line key={yy} x1="16" x2="134" y1={yy} y2={yy} />)}
    </g>)}
    <circle className="c-stamp" cx="230" cy="96" r="22" /><text x="230" y="100" textAnchor="middle" className="c-stamp-t">已核</text>
    <text x="22" y="138" className="c-eq">借 = 贷</text>
  </svg>;
  if (kind === "market") return <svg viewBox="0 0 320 150" className="sj-cover" aria-hidden="true">
    <polyline className="c-demand" points="30,24 90,24 90,48 150,48 150,70 210,70 210,98 270,98 270,122" />
    <polyline className="c-supply" points="30,128 90,128 90,104 150,104 150,80 210,80 210,52 270,52 270,30" />
    <line className="c-eq-line" x1="20" x2="300" y1="75" y2="75" />
    {[[60, 60], [105, 88], [130, 70], [168, 78], [190, 73], [230, 76], [250, 74]].map(([x, yy], i) =>
      <circle key={i} className="c-dot" cx={x} cy={yy} r="4.5" style={{ animationDelay: i * 90 + "ms" }} />)}
  </svg>;
  return <svg viewBox="0 0 320 150" className="sj-cover" aria-hidden="true">
    {[[160, 40, "平台"], [70, 110, "商家"], [250, 110, "骑手"]].map(([x, yy, t]) => <g key={String(t)}><circle className="c-node" cx={x} cy={yy} r="24" /><text x={x} y={Number(yy) + 4} textAnchor="middle" className="c-node-t">{t}</text></g>)}
    <path className="c-link" d="M140 56 L90 94 M180 56 L230 94 M94 110 H226" />
  </svg>;
}
