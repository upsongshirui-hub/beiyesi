import { useDraft } from "./caogao";
/** 实践场景渲染器：剧情、概念题、计算、复盘、经营决策、凭证、交易、数据操作、价格拨杆。每种场景只负责收集作答，判定在服务端。 */
import { ChevronDown, Minus, Plus, Send } from "lucide-react";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { CountUp } from "@/gongxiang/sheji/zujian";
import { actOn, type ActResult, type MarketResult, type Role, type SceneView, type SimReport } from "./shuju";
import { CostStack, Decomposition, MarketChart, ProfitHistory, SupplyDemand, VizView } from "./tubiao";

export type SceneProps = { scene: SceneView; roles: Record<string, Role>; busy: boolean; locked: boolean;
  attemptId: string; submit: (payload: Record<string, unknown>) => void; lastResult: ActResult | null };

/* ---------------------------------------------------------------- 对白 */
export function Lines({ scene, roles }: { scene: SceneView; roles: Record<string, Role> }) {
  if (!scene.lines.length) return null;
  return <div className="sj-lines">{scene.lines.map((l, i) => {
    const r = roles[l.role] ?? { name: l.role, title: "", tone: "#7b8478" };
    const narrator = l.role === "narrator";
    return <div key={i} className={"sj-line" + (narrator ? " narrator" : "")} style={{ animationDelay: i * 260 + "ms" }}>
      {!narrator && <span className="sj-avatar" style={{ ["--tone" as string]: r.tone }} aria-hidden="true">{r.name.slice(0, 1)}</span>}
      <div>{!narrator && <b>{r.name}<small>{r.title}</small></b>}<p>{l.text}</p></div>
    </div>;
  })}</div>;
}
const afterLines = (scene: SceneView) => ({ animationDelay: Math.min(scene.lines.length * 260 + 120, 1400) + "ms" });

/* ---------------------------------------------------------------- 剧情抉择 */
export function StoryScene({ scene, busy, locked, submit }: SceneProps) {
  const [picked, setPicked] = useState<string | null>(null);
  useEffect(() => setPicked(null), [scene.id]);
  const choices = scene.choices ?? [];
  if (!choices.length) return <div className="sj-actions" style={afterLines(scene)}>
    <button className="bx-btn" data-kind="primary" data-size="lg" disabled={busy || locked} onClick={() => submit({})}>继续</button></div>;
  if (choices.length === 1) return <div className="sj-actions" style={afterLines(scene)}>
    <button className="bx-btn" data-kind="primary" data-size="lg" disabled={busy || locked} onClick={() => submit({ choice: choices[0].id })}>{choices[0].label}</button></div>;
  return <div className="sj-choices" role="group" aria-label="你的选择" style={afterLines(scene)}>
    {choices.map((c, i) => <button key={c.id} type="button" className="sj-choice" disabled={busy || locked}
      data-state={picked ? (picked === c.id ? "picked" : "faded") : undefined} style={{ animationDelay: i * 80 + "ms" }}
      onClick={() => { setPicked(c.id); submit({ choice: c.id }); }}>
      <span className="sj-choice-key" aria-hidden="true">{String.fromCharCode(65 + i)}</span>
      <span className="sj-choice-body"><b>{c.label}</b>{c.desc && <small>{c.desc}</small>}</span>
      {c.tag && <span className="bx-chip" data-tone="copper">{c.tag}</span>}
    </button>)}
  </div>;
}

/* ---------------------------------------------------------------- 概念题 / 读图题 */
export function QuizScene({ scene, busy, locked, submit, lastResult }: SceneProps) {
  const [picked, setPicked] = useState<number | null>(null);
  const [wrong, setWrong] = useState<number[]>([]);
  useEffect(() => { setPicked(null); setWrong([]); }, [scene.id]);
  useEffect(() => { if (lastResult?.retry && picked !== null) setWrong(w => [...w, picked]); }, [lastResult]); // eslint-disable-line react-hooks/exhaustive-deps
  return <div className="sj-task" style={afterLines(scene)}>
    {scene.viz?.map((v, i) => <VizView key={i} viz={v} />)}
    <p className="sj-question">{scene.question}</p>
    <div className="sj-options">{(scene.options as string[]).map((o, i) => <button key={o} type="button" className="sj-option"
      data-state={wrong.includes(i) ? "wrong" : picked === i ? "picked" : undefined} disabled={busy || locked || wrong.includes(i)}
      onClick={() => { setPicked(i); submit({ answer: i }); }}><span>{String.fromCharCode(65 + i)}</span>{o}</button>)}</div>
  </div>;
}

/* ---------------------------------------------------------------- 计算题 */
export function NumericScene({ scene, busy, locked, submit, lastResult }: SceneProps) {
  const [value, setValue] = useState("");
  const [shake, setShake] = useState(0);
  useEffect(() => setValue(""), [scene.id]);
  useEffect(() => { if (lastResult?.retry) setShake(s => s + 1); }, [lastResult]);
  return <form className="sj-task" style={afterLines(scene)} onSubmit={e => { e.preventDefault(); if (value.trim()) submit({ value }); }}>
    {scene.viz?.map((v, i) => <VizView key={i} viz={v} />)}
    {scene.table && <VizView viz={scene.table} />}
    <p className="sj-question">{scene.prompt}</p>
    <div className="sj-numeric" key={shake} data-shake={shake > 0 || undefined}>
      <input className="bx-input bx-num" inputMode="decimal" value={value} onChange={e => setValue(e.target.value)} aria-label="你的答案"
        placeholder={scene.placeholder || "输入数字"} disabled={busy || locked} aria-invalid={!!lastResult?.retry || undefined} />
      {scene.unit && <span>{scene.unit}</span>}
      <button className="bx-btn" data-kind="primary" disabled={busy || locked || !value.trim()}>检查结果</button>
    </div>
  </form>;
}

/* ---------------------------------------------------------------- 复盘写作 */
export function ReflectScene({ scene, busy, locked, submit }: SceneProps) {
  const [text, setText] = useState(scene.text ?? "");
  const min = scene.min ?? 30, n = text.trim().length;
  return <form className="sj-task" style={afterLines(scene)} onSubmit={e => { e.preventDefault(); if (n >= min) submit({ text }); }}>
    <p className="sj-question">{scene.prompt}</p>
    <textarea className="bx-textarea sj-reflect" rows={6} value={text} onChange={e => setText(e.target.value)} maxLength={2000}
      aria-label="你的复盘" placeholder="写下你的判断、依据和它成立的条件…" disabled={busy || locked} />
    <div className="sj-reflect-foot"><div className="bx-meter" style={{ ["--v" as string]: Math.min(1, n / min) }}><i /></div>
      <span className="bx-num">{n}/{min} 字</span>
      <button className="bx-btn" data-kind="primary" disabled={busy || locked || n < min}><Send size={14} />提交复盘</button></div>
  </form>;
}

/* ---------------------------------------------------------------- 经营决策 */
export function SimScene({ scene, busy, locked, submit, attemptId }: SceneProps) {
  const fields = scene.fields ?? [];
  const [values, setValues] = useState<Record<string, number>>(() => ({ ...(scene.last ?? {}) }));
  const [reason, setReason] = useState("");
  const [preview, setPreview] = useState<{ cups: number; revenue: number; profit: number } | null>(null);
  const [showAssume, setShowAssume] = useState(false);
  useEffect(() => { setValues({ ...(scene.last ?? {}) }); setReason(""); }, [scene.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const key = JSON.stringify(values);
  useEffect(() => {
    if (locked) return;
    const t = window.setTimeout(() => {
      actOn(attemptId, scene.id, { ...values, preview: true }).then(r => setPreview(r.result.detail?.preview ?? null)).catch(() => setPreview(null));
    }, 380);
    return () => window.clearTimeout(t);
  }, [key, scene.id, locked]); // eslint-disable-line react-hooks/exhaustive-deps
  const history = (scene.history ?? []) as SimReport[];
  const minReason = scene.reason_min ?? 15;
  return <form className="sj-sim" style={afterLines(scene)} onSubmit={e => { e.preventDefault(); if (reason.trim().length >= minReason) submit({ ...values, reason }); }}>
    <div className="sj-sim-head"><span className="bx-chip" data-tone="brand">第 {scene.round} / {scene.rounds} 季度</span>
      <span>对手杯均价 <b className="bx-num">{scene.rival}</b> 元</span><span>咖啡豆 <b className="bx-num">{scene.bean}</b> 元/杯</span>
      <button type="button" className="sj-link" onClick={() => setShowAssume(!showAssume)} aria-expanded={showAssume}>模型假设<ChevronDown size={13} /></button></div>
    {showAssume && <ul className="sj-assume-list">{scene.assumptions?.map(a => <li key={a}>{a}</li>)}</ul>}
    <div className="sj-sim-grid">
      <div className="sj-fields">{fields.map(f => {
        const v = values[f.key] ?? f.min;
        const lastStores = scene.last?.stores ?? 1;
        const min = f.key === "stores" ? Math.max(f.min, lastStores - 1) : f.min, max = f.key === "stores" ? Math.min(f.max, lastStores + 1) : f.max;
        const p = (v - min) / ((max - min) || 1) * 100;
        return <label key={f.key} className="sj-field">
          <span className="sj-field-top"><b>{f.label}</b><span className="sj-field-v bx-num">{v}<small>{f.unit}</small></span>
            {scene.last && v !== scene.last[f.key] && <small className="sj-field-was">上季 {scene.last[f.key]}</small>}</span>
          <span className="sj-field-ctl">
            <button type="button" className="bx-icon-btn" aria-label={"减少" + f.label} disabled={locked || v <= min} onClick={() => setValues({ ...values, [f.key]: Math.max(min, v - f.step) })}><Minus size={14} /></button>
            <input type="range" className="bx-range" min={min} max={max} step={f.step} value={v} disabled={locked} style={{ ["--p" as string]: p + "%" }}
              onChange={e => setValues({ ...values, [f.key]: Number(e.target.value) })} aria-valuetext={v + f.unit} />
            <button type="button" className="bx-icon-btn" aria-label={"增加" + f.label} disabled={locked || v >= max} onClick={() => setValues({ ...values, [f.key]: Math.min(max, v + f.step) })}><Plus size={14} /></button>
          </span>
          {f.help && <small className="sj-field-help">{f.help}</small>}
        </label>;
      })}</div>
      <div className="sj-sim-side">
        <div className="sj-forecast" data-neg={(preview?.profit ?? 0) < 0 || undefined} aria-live="polite">
          <span>按当前决策预估（不含随机事件）</span>
          <div><small>销量</small><b><CountUp value={preview?.cups ?? 0} /></b><small>杯</small></div>
          <div><small>营收</small><b><CountUp value={preview?.revenue ?? 0} digits={1} /></b><small>万元</small></div>
          <div className="sj-forecast-profit"><small>净利润</small><b><CountUp value={preview?.profit ?? 0} digits={1} /></b><small>万元</small></div>
        </div>
        {!!history.length && <div className="sj-sim-history"><span>历季利润（万元）</span><ProfitHistory rounds={history} /></div>}
      </div>
    </div>
    <label className="bx-label sj-reason">决策理由（至少 {minReason} 字，复盘时会和结果对照）
      <textarea className="bx-textarea" rows={2} value={reason} onChange={e => setReason(e.target.value)} maxLength={300} disabled={locked}
        placeholder="例如：对手降价后，我把价格降到 24 元，因为弹性约为 −1.5，降价能换回更多销量…" /></label>
    <div className="sj-actions"><span className="sj-count bx-num">{reason.trim().length}/{minReason}</span>
      <button className="bx-btn" data-kind="primary" data-size="lg" disabled={busy || locked || reason.trim().length < minReason}>提交本季决策</button></div>
  </form>;
}

export function QuarterReport({ report }: { report: SimReport }) {
  return <div className="sj-report">
    <div className="sj-report-kpis">
      <div><small>销量</small><b><CountUp value={report.cups} /></b><span>杯 · 单店 {report.per_store.toLocaleString()}</span></div>
      <div><small>营收</small><b><CountUp value={report.revenue} digits={1} /></b><span>万元</span></div>
      <div data-neg={report.profit < 0 || undefined}><small>净利润</small><b><CountUp value={report.profit} digits={1} /></b><span>万元 · 利润率 {report.margin}%</span></div>
    </div>
    <h4>成本构成（万元）</h4><CostStack costs={report.costs} revenue={report.revenue} />
    <h4>单店销量变化拆解（其他条件不变）</h4><Decomposition parts={report.parts} />
  </div>;
}

/* ---------------------------------------------------------------- 凭证编制 */
type Line = { account: string; side: "debit" | "credit"; amount: string };
export function LedgerScene({ scene, busy, locked, submit, lastResult }: SceneProps) {
  const blank = (): Line[] => [{ account: "", side: "debit", amount: "" }, { account: "", side: "credit", amount: "" }];
  const [lines, setLines] = useState<Line[]>(blank);
  const [shake, setShake] = useState(0);
  useEffect(() => setLines(blank()), [scene.id]);
  useEffect(() => { if (lastResult?.retry) setShake(s => s + 1); }, [lastResult]);
  const num = (s: string) => Number(s.replace(/,/g, "")) || 0;
  const dr = lines.filter(l => l.side === "debit").reduce((s, l) => s + num(l.amount), 0);
  const cr = lines.filter(l => l.side === "credit").reduce((s, l) => s + num(l.amount), 0);
  const balanced = dr > 0 && dr === cr;
  const groups = useMemo(() => {
    const g = new Map<string, string[]>();
    for (const a of scene.accounts ?? []) g.set(a.element, [...(g.get(a.element) ?? []), a.name]);
    return [...g];
  }, [scene.accounts]);
  const set = (i: number, patch: Partial<Line>) => setLines(lines.map((l, j) => j === i ? { ...l, ...patch } : l));
  const doc = scene.doc!;
  return <div className="sj-ledger" style={afterLines(scene)}>
    <article className="sj-voucher" aria-label="原始凭证">
      <header><span>{doc.title}</span><b>{doc.no}</b></header>
      <h4>{scene.voucher_title}</h4>
      <dl>{doc.items.map(([k, v]) => <div key={k}><dt>{k}</dt><dd className="bx-num">{v}</dd></div>)}</dl>
      <footer>{doc.issuer}<span className="sj-stamp">{doc.stamp}</span></footer>
    </article>
    <form className="sj-entry" key={shake} data-shake={shake > 0 || undefined}
      onSubmit={e => { e.preventDefault(); if (balanced) submit({ lines: lines.filter(l => l.account).map(l => ({ ...l, amount: num(l.amount) })) }); }}>
      <div className="sj-entry-head"><span>记账凭证</span><span>借 / 贷</span><span>金额（元）</span></div>
      {lines.map((l, i) => <div key={i} className="sj-entry-row" data-side={l.side}>
        <select className="bx-select" value={l.account} onChange={e => set(i, { account: e.target.value })} aria-label={`第 ${i + 1} 行科目`} disabled={locked}>
          <option value="">选择科目</option>
          {groups.map(([el, names]) => <optgroup key={el} label={el}>{names.map(n => <option key={n} value={n}>{n}</option>)}</optgroup>)}
        </select>
        <div className="sj-side-toggle" role="radiogroup" aria-label={`第 ${i + 1} 行方向`}>
          {(["debit", "credit"] as const).map(s => <button key={s} type="button" role="radio" aria-checked={l.side === s} disabled={locked} onClick={() => set(i, { side: s })}>{s === "debit" ? "借" : "贷"}</button>)}
        </div>
        <input className="bx-input bx-num" inputMode="numeric" value={l.amount} placeholder="0" disabled={locked} aria-label={`第 ${i + 1} 行金额`}
          onChange={e => set(i, { amount: e.target.value.replace(/[^\d,]/g, "") })} />
        <button type="button" className="bx-icon-btn" aria-label="删除这一行" disabled={locked || lines.length <= 2} onClick={() => setLines(lines.filter((_, j) => j !== i))}><Minus size={14} /></button>
      </div>)}
      <button type="button" className="sj-link" disabled={locked || lines.length >= 6} onClick={() => setLines([...lines, { account: "", side: "debit", amount: "" }])}><Plus size={13} />添加一行</button>
      <div className="sj-balance" data-ok={balanced || undefined}>
        <span>借方合计 <b className="bx-num">{dr.toLocaleString()}</b></span><span className="sj-balance-eq">{balanced ? "=" : "≠"}</span>
        <span>贷方合计 <b className="bx-num">{cr.toLocaleString()}</b></span>
        <button className="bx-btn" data-kind="primary" disabled={busy || locked || !balanced}>过账</button>
      </div>
    </form>
    {!!scene.journal?.length && <details className="sj-journal"><summary>已过账 {scene.journal.length} 张凭证 · 试算平衡表</summary>
      <ol>{scene.journal.map(j => <li key={j.no}><b>{j.no}</b>{j.title}<span>{j.lines.map(([a, s, v]) => `${s === "debit" ? "借" : "贷"} ${a} ${v}`).join("；")}</span></li>)}</ol>
      {scene.trial && <VizView viz={scene.trial} />}</details>}
  </div>;
}

export function Equation({ vars }: { vars: Record<string, number> }) {
  return <div className="sj-equation" role="img" aria-label={`资产 ${vars.assets} 万元，等于负债 ${vars.liabilities} 万元加所有者权益 ${vars.equity} 万元`}>
    <div><small>资产</small><b><CountUp value={vars.assets ?? 0} digits={2} /></b></div><span>=</span>
    <div><small>负债</small><b><CountUp value={vars.liabilities ?? 0} digits={2} /></b></div><span>+</span>
    <div><small>所有者权益</small><b><CountUp value={vars.equity ?? 0} digits={2} /></b></div>
  </div>;
}

/* ---------------------------------------------------------------- 集市交易 */
export function MarketScene({ scene, busy, locked, submit }: SceneProps) {
  const card = scene.card!;
  const [quote, setQuote] = useState(card.role === "buyer" ? card.value - 20 : card.value + 20);
  const [flipped, setFlipped] = useState(false);
  useEffect(() => { setQuote(card.role === "buyer" ? card.value - 20 : card.value + 20); setFlipped(false); const t = window.setTimeout(() => setFlipped(true), 500); return () => window.clearTimeout(t); }, [scene.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const losing = card.role === "buyer" ? quote > card.value : quote < card.value;
  const history = (scene.history ?? []) as { round: number; mean: number | null; efficiency: number; trades: MarketResult["trades"] }[];
  return <form className="sj-market-scene" style={afterLines(scene)} onSubmit={e => { e.preventDefault(); submit({ quote }); }}>
    <div className={"sj-rolecard" + (flipped ? " flipped" : "")} data-role={card.role}>
      <div className="sj-rolecard-in">
        <div className="front" aria-hidden={flipped}>身份卡</div>
        <div className="back"><small>第 {scene.round} 轮 · 你的身份</small><b>{card.role === "buyer" ? "买家" : "卖家"}</b>
          <span>{card.role === "buyer" ? "最多愿意出" : "成本"}<em className="bx-num">{card.value}</em>元 / 箱</span></div>
      </div>
    </div>
    <div className="sj-quote">
      {(scene.rule?.ceiling || scene.rule?.tax) ? <p className="sj-rule">本轮新规则：{scene.rule.ceiling ? `每箱最高 ${scene.rule.ceiling} 元` : `每成交一箱收 ${scene.rule.tax} 元交易税（由卖家缴纳）`}</p> : null}
      <label className="bx-label">你的{card.role === "buyer" ? "出价" : "要价"}
        <span className="sj-quote-v bx-num" data-bad={losing || undefined}>{quote}<small>元</small></span>
        <input type="range" className="bx-range" min={1} max={200} value={quote} style={{ ["--p" as string]: quote / 2 + "%" }} disabled={locked}
          onChange={e => setQuote(Number(e.target.value))} aria-valuetext={quote + "元"} /></label>
      <p className="sj-quote-hint" data-bad={losing || undefined}>{losing ? (card.role === "buyer" ? "出价高于你的保留价：成交就会亏钱。" : "要价低于你的成本：成交就会亏钱。")
        : card.role === "buyer" ? `若成交，你的收益 = ${card.value} − 成交价。` : `若成交，你的收益 = 成交价 − ${card.value}${scene.rule?.tax ? " − 税" : ""}。`}</p>
      <button className="bx-btn" data-kind="primary" data-size="lg" disabled={busy || locked}>报价，开市</button>
    </div>
    {!!history.length && <div className="sj-market-history"><span>前几轮的成交价</span><MarketChart history={history} /></div>}
  </form>;
}

export function MarketReport({ result }: { result: MarketResult }) {
  return <div className="sj-report">
    <div className="sj-report-kpis">
      <div><small>成交笔数</small><b><CountUp value={result.count} /></b><span>理论均衡 {result.eq.q} 笔</span></div>
      <div><small>成交均价</small><b>{result.mean ?? "—"}</b><span>均衡 {result.eq.low}–{result.eq.high} 元</span></div>
      <div><small>市场效率</small><b><CountUp value={result.efficiency} digits={1} /></b><span>%</span></div>
      <div data-neg={result.profit < 0 || undefined}><small>你的收益</small><b>{result.profit}</b><span>元</span></div>
    </div>
    <div className="sj-market-charts"><MarketChart result={result} /><SupplyDemand demand={result.demand} supply={result.supply} ceiling={result.ceiling}
      mark={{ role: result.role, value: result.value }} /></div>
  </div>;
}

/* ---------------------------------------------------------------- 数据操作（引导模式） */
export function LabScene({ scene, busy, locked, submit }: SceneProps) {
  const options = (scene.options ?? []) as { id: string; label: string; desc: string; code: string }[];
  const [open, setOpen] = useState<string | null>(null);
  return <div className="sj-task" style={afterLines(scene)}>
    {scene.viz?.map((v, i) => <VizView key={i} viz={v} />)}
    <p className="sj-question">选择一种处理方式。系统会在服务端运行对应的代码，并展示结果。</p>
    <div className="sj-lab-options">{options.map((o, i) => <div key={o.id} className="sj-lab-option">
      <button type="button" className="sj-choice" disabled={busy || locked} onClick={() => submit({ choice: o.id })}>
        <span className="sj-choice-key">{String.fromCharCode(65 + i)}</span><span className="sj-choice-body"><b>{o.label}</b>{o.desc && <small>{o.desc}</small>}</span></button>
      {o.code && <button type="button" className="sj-link" aria-expanded={open === o.id} onClick={() => setOpen(open === o.id ? null : o.id)}>对应代码<ChevronDown size={12} /></button>}
      {open === o.id && <pre className="sj-code"><code>{o.code}</code></pre>}
    </div>)}</div>
  </div>;
}

/* ---------------------------------------------------------------- 价格拨杆（算法定价） */
type PriceTable = Record<string, number>;
type PriceEstimate = { revenue: number; cups: number };

export function PriceLeverScene({ scene, busy, locked, submit, attemptId }: SceneProps) {
  const estimate = useMemo(() => async (prices: PriceTable) => {
    const response = await actOn(attemptId, scene.id, { prices, preview: true });
    return response.result.detail?.preview ?? null;
  }, [attemptId, scene.id]);
  return <PriceLever key={scene.id} scene={scene} busy={busy} locked={locked} estimate={estimate}
    submit={(prices, reason) => submit({prices, reason})} />;
}

export function PriceLever({ scene, busy, locked, estimate, submit, draft="" }: {
  draft?:string;
  scene: Pick<SceneView, "slots" | "weathers" | "price_min" | "price_max" | "policy_cap" | "price_grid" | "prompt" | "demand_heatmap">;
  busy: boolean; locked: boolean; estimate: (prices: PriceTable) => Promise<PriceEstimate | null>;
  submit: (prices: PriceTable, reason: string) => void;
}) {
  const slots = scene.slots ?? [];
  const weathers = scene.weathers ?? [];
  const min = scene.price_min ?? 12, max = scene.price_max ?? 28;
  const cap = scene.policy_cap;
  const [grid, setGrid] = useDraft<Record<string,number>>(draft,{...(scene.price_grid??{})});
  const [reason, setReason] = useDraft(draft?draft+":reason":"","");
  const [preview, setPreview] = useState<PriceEstimate | null>(null);
  const [failed, setFailed] = useState(false);
  const values = Object.values(grid);
  const exceeds = cap !== undefined && Math.max(...values) > Math.min(...values) * (1 + cap) + 1e-8;
  useEffect(() => {
    setPreview(null); setFailed(false);
    if (locked || exceeds || !Object.keys(grid).length) return;
    let live = true;
    const t = window.setTimeout(() => {
      estimate(grid).then(r => { if (live) setPreview(r); }).catch(() => { if (live) setFailed(true); });
    }, 250);
    return () => { live = false; window.clearTimeout(t); };
  }, [grid, estimate, exceeds, locked]);
  const slotKey = (s: string, w: string) => s + "|" + w;
  const filled = slots.length * weathers.length > 0
    && slots.every(s => weathers.every(w => grid[slotKey(s, w)] !== undefined));
  return <form className="sj-lever" onSubmit={e => {
    e.preventDefault();
    if (filled && !exceeds && reason.trim().length >= 15) submit(grid, reason);
  }}>
    <p className="sj-question">{scene.prompt ?? "为每个时段 × 天气组合设定一杯价格，提交前可反复试算。"}</p>
    {!!scene.demand_heatmap?.length && <table className="sj-table sj-lever-heat">
      <caption>基准需求热度（颜色越深需求越高）</caption>
      <thead><tr><th scope="col">需求</th>{weathers.map(w => <th key={w} scope="col">{w}</th>)}</tr></thead>
      <tbody>{scene.demand_heatmap.map((row, i) => {
        const hi = Math.max(1, ...(scene.demand_heatmap?.flat() ?? []));
        return <tr key={slots[i]}><th scope="row">{slots[i]}</th>{row.map((v, j) =>
          <td key={j} style={{ background: `color-mix(in srgb, var(--bx-copper) ${Math.round(v / hi * 55)}%, transparent)` }}>{v}</td>)}</tr>;
      })}</tbody>
    </table>}
    <div className="sj-lever-grid">
      {slots.map(s => <div key={s} className="sj-lever-slot">
        <b>{s}</b>
        {weathers.map(w => {
          const k = slotKey(s, w), v = grid[k];
          return <label key={w} className="sj-lever-cell">
            <small>{w}</small>
            <input type="range" className="bx-range" min={min} max={max} step={1} value={v ?? Math.round((min + max) / 2)}
              disabled={locked} style={{ ["--p" as string]: ((v ?? (min + max) / 2) - min) / ((max - min) || 1) * 100 + "%" }}
              onChange={e => setGrid({ ...grid, [k]: Number(e.target.value) })}
              aria-label={`${s}·${w} 价格`} />
            <span className="bx-num">{v ?? Math.round((min + max) / 2)}<em>小镇币</em></span>
          </label>;
        })}
      </div>)}
    </div>
    {cap !== undefined && <p className={exceeds ? "jj-risk" : "sj-rule"}>政策约束：最高价不超过最低价的 {Math.round((1 + cap) * 100)}%。{exceeds && "请缩小价格差后再提交。"}</p>}
    <div className="sj-lever-preview" aria-live="polite">
      {preview ? <><span>试算 · 未封存</span>
      <div><small>预计总收入</small><b><CountUp value={preview?.revenue ?? 0} /></b><small>小镇币</small></div>
      <div><small>预计总销量</small><b><CountUp value={preview?.cups ?? 0} /></b><small>杯</small></div></> : <span>{exceeds ? "价格超出政策限制" : failed ? "试算暂不可用，请调整后重试" : "正在试算…"}</span>}
    </div>
    <label className="bx-label sj-reason">定价理由（至少 15 字，复盘时对照模拟结果）
      <textarea className="bx-textarea" rows={2} value={reason} onChange={e => setReason(e.target.value)} maxLength={180} disabled={locked} /></label>
    <div className="sj-actions"><span className="sj-count bx-num">{reason.trim().length}/15</span>
      <button className="bx-btn" data-kind="primary" data-size="lg" disabled={busy || locked || exceeds || !filled || reason.trim().length < 15}>提交价格表</button></div>
  </form>;
}

export function sceneFor(type: string): ((p: SceneProps) => ReactNode) | null {
  switch (type) {
    case "story": return StoryScene;
    case "quiz": case "chart": return QuizScene;
    case "numeric": case "numeric_view": case "numeric_trial": return NumericScene;
    case "reflect": return ReflectScene;
    case "sim": return SimScene;
    case "ledger": return LedgerScene;
    case "market": return MarketScene;
    case "lab": return LabScene;
    case "price-lever": return PriceLeverScene;
    default: return null;
  }
}
