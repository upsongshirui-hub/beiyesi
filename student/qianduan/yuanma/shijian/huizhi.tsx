import { useDraft, useDraftKey } from "./caogao";
import { ArrowRight, CheckCircle2, RotateCcw } from "lucide-react";
import { delta, kg, money, type Choice, type Evidence, type Receipt, type Sealed, type Snapshot } from "./shichang";
import type { Action } from "./jingying";

const sources: Record<Evidence, string> = { order: "采购单", sales: "销售小票", quote: "港口库存单", bank: "授信回执" };
const causes: Record<string, string> = { beans: "计划缺豆", fresh: "计划缺料", funds: "资金不足", supply: "港口配给", capacity: "排班不足" };
const choices: Choice[] = ["credit", "price", "beans"];
const multiplier = (ratio: number) => ratio.toFixed(4).replace(/(\.\d\d)0+$/, "$1").replace(/(\.\d{3})0$/, "$1");

function EvidencePanel({ state }: { state: Sealed }) {
  const {opening:o, result:r, decision:d} = state;
  const next = r.next;
  const lost = Object.entries(r.lost).filter(([, count]) => count).map(([k,n]) => `${causes[k]} ${n} 杯`).join("、");
  return <div className="jj-docs">
    <details open><summary>为什么下轮报价 {money(next.price)}？</summary>
      <p>本店有效订量 {kg(r.beans)} 公斤，同行 {kg(r.peers)} 公斤。总供给 {kg(o.supply)} 公斤，实际交付 {kg(r.allocated + r.peer_filled)} 公斤，剩 {kg(r.remaining)} 公斤。</p>
      <p>补货成本 {money(o.replacement)} × 1.25 ＋（安全库存 10 − 余量 {kg(r.remaining)} ＋ 缺单 {kg(r.unfilled)}）。在 30–80 内，单轮最多变动 15，取到分。</p>
    </details>
    <details><summary>采购单 · 现付 {money(r.cost)} 小镇币</summary>
      <p>原订 {kg(d.beans)} 公斤豆、{d.fresh} 份鲜料。可用 {money(o.cash)} ＋ {money(o.credit)}，优先凑齐整杯材料，资金最多支持 {r.limit} 杯（最多计划 1,500 杯）。</p>
      {!!r.payable&&<p>本周验收豆款 {money(r.beans_cost)}，赊购 {money(r.payable)} 计入应付而非现金流出。</p>}
      {!!o.payable&&<p>上周豆款到期 {money(o.payable)}，已向老顾偿付 {money(r.supplier_paid??0)}，逾期 {money(next.overdue??0)}。</p>}
      <p>实收 {kg(r.allocated)} 公斤 × {money(o.price)} ＋ {r.fresh} 份 × 5。期末存豆 {kg(next.stock)} 公斤，账面 {money(next.book)}，鲜料报废 {r.fresh - r.sold} 份。</p>
    </details>
    <details><summary>销售小票 · 实售 {r.sold} / 需求 {r.demand} 杯</summary>
      <p>按 1,000 ×（售价 {d.price} ÷ 18）⁻¹·⁵ 估算需求。{lost ? `未成交：${lost}。` : "本轮需求全部满足。"}</p>
      <p>实收 {money(r.revenue)}，减采购现付 {money(r.cost)}、已付租薪 {money(r.paid_fixed)}，经营现金流 {money(r.flow)}。按耗用豆成本、全部鲜料、应付租薪和应计利息核算，净利润 {money(r.profit)}。</p>
    </details>
    <details><summary>授信回执 · {multiplier(r.coverage)} 倍 → {money(next.credit)} 额度</summary>
      <p>经营现金流 {money(r.flow)} ÷ 到期款 {money(r.due)}。实际支付 {money(r.paid)}，另归还周转 {money(r.repaid)}，下轮待补欠款 {money(next.arrears)}。</p>
      <p>覆盖倍数达到 1.10、1.00、0.80 分别给 5,000、3,000、1,800，低于 0.80 给 1,000。按未取整值分档，按时还款不保证额度不降。</p>
    </details>
    <details><summary>门店流水 · 期末现金 {money(next.cash)}</summary>
      <div className="jj-line"><span>期初现金（提款前）</span><b>{money(o.cash-(o.principal??0))}</b></div>
      {state.receipts.map(item => <div className="jj-line" key={item.memo}><span>{item.memo}</span><b>{delta(item.amount)}</b></div>)}
      <div className="jj-line"><b>期末现金</b><b>{money(next.cash)}</b></div>
    </details>
  </div>;
}

function Replay({state, selected, choose}: {state: Sealed; selected: Choice | null; choose?:(c:Choice) => void}) {
  const replay = selected && state.comparisons[selected];
  return <div className="jj-replay">
    <div className="jj-section"><h2>只改一个变量</h2><small>对照重放 · 不记账</small></div>
    <div className="jj-choices">{choices.map(k => {
      const v = state.comparisons[k].value;
      return <button type="button" key={k} aria-pressed={selected === k} onClick={() => choose?.(k)} disabled={!choose}>
        {k === "credit" ? `额度 ${money(v)}` : k === "beans" ? `订豆 ${kg(v)} kg` : `售价 ${v}`}</button>;
    })}</div>
    {replay ? <div aria-live="polite">
      <p>同样的市场下，卖出 <b>{replay.sold}</b> 杯，现金流 <b>{money(replay.flow)}</b>，比原单 <strong>{delta(replay.flow - state.result.flow)}</strong>。</p>
      <p>下轮豆价 {money(replay.quote)}，额度 {money(replay.credit)}。</p>
    </div> : <p>选一项，比较同一轮的销量和现金流。</p>}
  </div>;
}

function Summary({entry}: {entry: Receipt}) {
  const {result:r, decision:d, opening:o} = entry.state;
  return <section className="jj-paper">
    <div className="jj-section"><h2>第 {entry.state.week} 轮结算</h2><small><CheckCircle2 size={14}/>已封存 {new Date(entry.closed_at).toLocaleTimeString("zh-CN")}</small></div>
    <p>预期 {d.forecast} 杯 · {d.reason}</p>
    {entry.state.reference&&<p>已采用 D-01 第 {entry.state.reference.number} 份（{entry.state.reference.source} · {new Date(entry.state.reference.closed).toLocaleString("zh-CN")} 封存）：预测营收 {entry.state.reference.forecast} ÷ 售价 {entry.state.reference.price}，按整杯、上限 1,500 折算 {entry.state.reference.cups} 杯。采购由店长另定。</p>}
    <dl className="jj-stats jj-results">
      <div><dt>实际售出</dt><dd>{r.sold} <small>杯</small></dd></div>
      <div><dt>经营现金流</dt><dd>{money(r.flow)}</dd></div>
      <div><dt>下轮豆价</dt><dd>{money(r.next.price)} <small>{delta(r.next.price - o.price)}</small></dd></div>
      <div><dt>下轮额度</dt><dd>{money(r.next.credit)}</dd></div>
    </dl>
    <p className={r.lost.funds || r.next.arrears ? "jj-risk" : ""}>
      {r.sold === d.forecast ? "实际销量符合预期。" : `实际比预期${r.sold > d.forecast ? "多" : "少"} ${Math.abs(r.sold - d.forecast)} 杯。`}
      {r.lost.funds > 0 && `其中因资金上限未满足的需求有 ${r.lost.funds} 杯，并非需求下降。`}
      {r.next.arrears > 0 && `本轮欠付 ${money(r.next.arrears)}，计入下轮到期款。`}
    </p>
    <p>本周利润 <b>{money(r.profit)}</b> · 实付到期款 {money(r.paid)} · 期末现金 <b>{money(r.next.cash)}</b>。与提款前相比，现金变化 {delta(r.next.cash-o.cash+(o.principal??0))}。</p>
    {d.hypothesis&&<p>初判：{d.hypothesis.strategy} · 需求{d.hypothesis.demand}、实售{d.hypothesis.sold}、利润{d.hypothesis.profit}、现金{d.hypothesis.cash}。本单实际需求 {r.demand}，成交 {r.sold}。{r.demand>r.sold?"先区分缺料、配给、现金和产能。":"本次需求已满足。"}</p>}
    {entry.state.payroll&&<p>个人回执：工资 {entry.state.payroll.salary}（已含在租薪中），活期转存利息 {entry.state.payroll.interest}。不计入门店收入。</p>}
    {o.principal&&<p>凭证 loan-{entry.round_no} · 收到借款 {money(o.principal)}，应计利息 {money(o.interest??0)}，到期金额已含本息。</p>}
    <EvidencePanel state={entry.state}/>
  </section>;
}

export function ReceiptView({entry, action, busy, trial, onArchive}: {entry:Receipt; action:Action; busy:boolean; trial:boolean; onArchive:()=>void}) {
  const {state} = entry;
  const draft=useDraftKey(`review:${trial}:${entry.round_no}:${entry.closed_at}`);
  const [comparison, choose] = useDraft<Choice | null>(draft+":comparison",state.review?.comparison ?? null);
  const [evidence, setEvidence] = useDraft<Evidence[]>(draft+":evidence",[]);
  const [note, setNote] = useDraft(draft,"");
  const final = state.week === entry.config.total_rounds;
  return <div className="jj-columns">
    <Summary entry={entry}/>
    <div className="jj-aside">
      <section className="jj-paper"><Replay state={state} selected={comparison} choose={choose}/></section>
      {state.review ? <section className="jj-paper jj-predict">
        <h2>{trial ? "三轮试玩已完成" : "本期经营已结束"}</h2>
        <p>复盘已保存在个人认知档案。</p>
        <button className="bx-btn" data-kind="primary" onClick={onArchive}>查看认知档案</button>
        {trial && <button className="bx-btn" disabled={busy} onClick={() => void action("retry", {})}><RotateCcw size={15}/>重做本环 · 不重复发奖</button>}
      </section> : <form className="jj-paper jj-predict" onSubmit={e => {e.preventDefault(); void action("review", {comparison, evidence, note});}}>
        <h2>用证据修正判断</h2><p>选择至少两张单据，再写下修正计划。</p>
        <div className="jj-checks">{(Object.keys(sources) as Evidence[]).map(key => <label key={key}>
          <input type="checkbox" checked={evidence.includes(key)} onChange={e => setEvidence(e.target.checked ? [...evidence, key] : evidence.filter(k => k !== key))}/>{sources[key]}</label>)}</div>
        <textarea rows={3} aria-label="修正计划" placeholder="哪项数据改变了判断？下一次准备怎么做？" maxLength={300} value={note} onChange={e=>setNote(e.target.value)}/>
        <button className="bx-btn" data-kind="primary" data-size="lg" disabled={busy || !comparison || evidence.length < 2 || note.trim().length < 2}>
          {final ? "完成复盘并归档" : "归档并进入下一轮"}<ArrowRight size={16}/></button>
      </form>}
    </div>
  </div>;
}

export function Archive({snapshot:s}: {snapshot:Snapshot}) {
  return <div className="jj-archive">
    <h1>认知档案</h1><p>{s.mode === "trial" ? "试玩" : "正式经营"} · 按经营日期倒序排列，点击查看封存时的单据。</p>
    {s.mode==="solo"&&s.history.length>0&&<section className="jj-paper"><div className="jj-section"><h2>经营月报 · 每四周一期</h2><button className="sj-link" type="button" onClick={()=>window.print()}>打印月报</button></div>
      {Array.from({length:Math.ceil(s.history.length/4)},(_,i)=>{
        const rows=s.history.slice(i*4,i*4+4).map(r=>r.state);
        const last=rows.at(-1)!.result.next;
        const sum=(fn:(r:Sealed)=>number)=>money(rows.reduce((n,r)=>n+fn(r),0));
        return <article className="jj-replay" key={i}><b>第 {i+1} 月 · {rows.length} 周{rows.length<4?"（未满月）":""}</b>
          <p>利润表　营收 {sum(r=>r.result.revenue)} · 应计贷款利息 {sum(r=>r.opening.interest??0)} · 净利润 {sum(r=>r.result.profit)}</p>
          <p>现金流　经营净流入 {sum(r=>r.result.flow)} · 实际提款 {sum(r=>r.opening.principal??0)} · 偿付到期款 {sum(r=>r.result.paid)} · 现金变动 {sum(r=>r.receipts.reduce((v,e)=>v+e.amount,0))}</p>
          <p>期末　现金 {money(last.cash)} · 存豆账面值 {money(last.book)} · 应付豆款 {money(last.payable??0)} · 其他欠付 {money(last.arrears)}。授信和未提款计划不入账。</p></article>;
      })}</section>}
    {!s.history.length && <section className="jj-paper">本局尚未封轮。提交第一笔决策后，这里会保留你的预期和经营结果。</section>}
    {[...s.history].reverse().map(entry => {
      const {review, result:r} = entry.state;
      return <details key={entry.round_no} className="jj-paper"><summary>{entry.date_end}　·　第 {entry.state.week} 轮　·　售出 {r.sold} 杯　·　现金流 {money(r.flow)}</summary>
        <div className="jj-columns"><Summary entry={entry}/><div className="jj-aside">{review ? <>
          <Replay state={entry.state} selected={review.comparison}/>
          <h2>我的修正</h2><p>{review.evidence.map(k => sources[k]).join("、")} · {review.note}</p>
        </> : <p>等待本轮复盘</p>}</div></div>
      </details>;
    })}
    {!!s.term_history.length && <section className="jj-paper"><h2>历次任期报告</h2>
      {s.term_history.map((t,i) => <p key={i}>{new Date(t.started_at).toLocaleString("zh-CN")} 起 · 决策 {t.decisions} 次 · 营收 {money(t.revenue)} · 利润 {money(t.profit)} · 欠付 {t.defaults} 次</p>)}
    </section>}
  </div>;
}
