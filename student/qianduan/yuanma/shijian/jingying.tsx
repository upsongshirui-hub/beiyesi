import { DecisionDesk } from "./gongzuotai";
import { CafeBrief } from "./jiaojie";
import { useDraft, useDraftKey } from "./caogao";
import { VizView } from "./tubiao";
import { useQueryClient } from "@tanstack/react-query";
import { Handoff, useNote } from "./changnei";
import { NextStage, TrackBack } from "./zhuxian";
import { ArrowRight, BookOpen, Check, ChevronRight, Landmark, Store } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { toast } from "sonner";
import { SkeletonPage } from "@/gongxiang/sheji/zujian";
import { WalletButton } from "./qianbao";
import { ReceiptView, Archive } from "./huizhi";
import { exchange, kg, money, useMarket, type Mode, type Plan, type Preview, type Snapshot, type Term } from "./shichang";
import "./jingying.css";

export type Action = (path: "settle" | "review" | "retry" | "role", data: object) => Promise<void>;
const defaultPlan: Plan = { beans: 20000, fresh: 1000, price: 18, shifts: 2, forecast: 1000, reason: "" };

export default function MarketPage({ mode }: { mode: Mode }) {
  const query = useMarket(mode);
  const client = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [archive, setArchive] = useState(()=>new URLSearchParams(location.search).get("archive")==="1");
  const [leave, setLeave] = useState(false);
  const { state } = useLocation();
  const note = useNote("shift");
  const s = query.data;
  useEffect(() => { window.scrollTo(0, 0); }, [s?.current.round_no, s?.current.status, archive]);
  const back = mode==="trial"?<TrackBack code="trial"/>:<Link className="sj-back" replace to="/shijian?view=cafe&section=free">← 栖木咖啡 / 自由经营</Link>;
  if (!s) return <div className="jj-desk">{back}{query.isPending ? <SkeletonPage cards={2} label="正在核对本轮账本"/> :
    <p role="alert">{query.error?.message} <button className="bx-btn" onClick={() => void query.refetch()}>重试</button></p>}</div>;
  const { current, market, term } = s;
  const trial = mode === "trial";
  const stats=<dl className="jj-stats">
    <div><dt>门店现金</dt><dd>{money(market.cash)}</dd></div>
    <div><dt>可用授信 · 非现金</dt><dd>{money(market.credit)}</dd></div>
    <div><dt>豆价 <small>小镇币 / 公斤</small></dt><dd>{money(market.price)}</dd></div>
    <div><dt>期初存豆 <small>公斤</small></dt><dd>{kg(market.stock)}</dd></div>
  </dl>;
  const action: Action = async (path, data) => {
    if (busy) return;
    setBusy(true);
    try {
      await client.cancelQueries({ queryKey: query.key });
      const body = path === "role" ? data : {mode, round_no: current.round_no, ...data};
      const next = await exchange<Snapshot>(path, body);
      client.setQueryData(query.key, next);
      void client.invalidateQueries({queryKey: ["town-market"], refetchType: "none"});
      setLeave(false);
      if (path === "settle"&&mode==="solo"&&next.wallet.balance>s.wallet.balance) toast.success(`本周工资已入个人钱包 +${next.wallet.balance-s.wallet.balance} 小镇币`);
      if (path === "review") toast.success("本轮证据与修正计划已归档");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "提交失败，请重试");
      void query.refetch();
    } finally { setBusy(false); }
  };
  return <div className="jj-desk">
    <div className="jj-nav">{back}<WalletButton wallet={s.wallet}/>
      <button className="sj-link" onClick={() => setArchive(!archive)}><BookOpen size={16}/>{archive ? "回到本轮" : `认知档案 · ${s.history.length}`}</button>
      {!trial && term && <button className="sj-link" aria-expanded={leave} onClick={() => setLeave(!leave)}>任期与卸任</button>}
    </div>
    {leave && term && <section className="jj-paper jj-term"><TermLine term={term}/>
      <p>卸任后个人余额不变，库存、现金、债务和已封存的单据保留在门店。</p>
      <div><button className="bx-btn" onClick={() => setLeave(false)}>继续任职</button> <button className="bx-btn" disabled={busy} onClick={() => void action("role", {role:null})}>确认卸任</button></div>
    </section>}
    {archive ? <Archive snapshot={s}/> : <>
      <header className="jj-title">
        <div><small>E-01　/　{trial ? "门店经营经理 · 试营业独立账" : "单人经营 · 正式账本"}</small>
          <h1>栖木咖啡<span>第 {current.state.week} 轮</span></h1>
          <p>{current.date_start} 至 {current.date_end}　·　{current.config.total_rounds} 轮制</p></div>
        {trial&&current.status==="open"&&stats}
        <img src="/portal-assets/homepage/assets/tunnel/card-07-town.svg" alt=""/>
      </header>
      {trial && current.status !== "open" && <Handoff note={note}/>}
      {current.status === "open" ? <>
        {!trial&&stats}
        <div className="jj-section zy-balance"><span>经营贷本金 <b>{money(market.principal??0)}</b>　利息 {money(market.interest??0)}　·　本周到期 <b>{money(170000+market.arrears+(market.payable??0)+(market.principal??0)+(market.interest??0))}</b>（含前欠 {money(market.arrears)}、应付豆款 {money(market.payable??0)}）</span>
          {!trial&&term&&<Link className="sj-link" replace to="/shijian?view=bank">办理经营贷 · 小镇银行 →</Link>}</div>
        <DecisionDesk code={trial?"trial":undefined} history={()=>setArchive(true)} busy={busy}>
        {!trial && !term ? <section className="jj-paper jj-welcome">
          <img src="/xiaozhen/static/assets/placeholder-portrait.svg" alt="林晓"/>
          <div><h2>接手栖木咖啡</h2><p>你负责订豆、备料、排班和定价。老顾根据订单调整下轮豆价，银行根据回款调整额度。卸任不清账。店长周薪 30 小镇币从已付租薪中代发，租薪不足时按实付整币结算。</p>
            <div className="jj-actions"><button className="bx-btn" data-kind="primary" disabled={busy} onClick={() => void action("role", {role:"咖啡店店长"})}><Store size={16}/>担任店长</button>
            <Link replace to="/shijian?view=trial" state={state} className="sj-link">先试玩三轮 <ChevronRight size={15}/></Link></div>
          </div></section> : <Decision key={current.round_no} snapshot={s} busy={busy} action={action}/>}
        </DecisionDesk>
      </> : <ReceiptView key={current.round_no} entry={current} action={action} busy={busy} trial={trial} onArchive={() => setArchive(true)}/>}
      {trial && current.status==="closed" && current.state.review && current.state.week===current.config.total_rounds && <NextStage code="trial"/>}
    </>}
  </div>;
}

export function TermLine({ term }: { term: Term }) {
  return <p>自 {new Date(term.started_at).toLocaleDateString("zh-CN")} 起 · 决策 {term.decisions} 次 · 营收 {money(term.revenue)} · 利润 {money(term.profit)} · 欠付 {term.defaults} 次</p>;
}

function Decision({snapshot:s, action, busy}: {snapshot:Snapshot; action:Action; busy:boolean}) {
  const note = useNote("shift");
  const key=useDraftKey(`${s.mode}:${s.current.round_no}:${s.current.date_start}`);
  const [plan,setPlan]=useDraft<Plan>(key,defaultPlan);
  const [expected,setExpected]=useDraft(key+":prediction",{strategy:"",demand:"",sold:"",profit:"",cash:""});
  const [estimate, setEstimate] = useState<Preview>();
  const [retry, setRetry] = useState(0);
  const [failed, setFailed] = useState(false);
  const {beans, fresh, price, shifts, deferred} = plan;
  const {mode, market, current: { round_no, state }} = s;
  const loan_revision=state.loan?.revision??0;
  const predict=mode==="trial" && state.week===1 && !plan.hypothesis;
  useEffect(() => {
    if(predict) return;
    const controller = new AbortController();
    setFailed(false);
    setEstimate(undefined);
    const timer = setTimeout(() => {
      const decision = {...defaultPlan, beans, fresh, price, shifts, deferred,hypothesis:plan.hypothesis};
      exchange<Preview>("preview", {mode, round_no, decision,loan_revision}, controller.signal)
        .then(v => { if (!controller.signal.aborted) setEstimate(v); })
        .catch(() => { if (!controller.signal.aborted) setFailed(true); });
    }, 140);
    return () => { controller.abort(); clearTimeout(timer); };
  }, [beans, fresh, price, shifts, mode, round_no, retry, loan_revision, predict,deferred,plan.hypothesis]);
  const slider = (key: "beans" | "fresh" | "shifts" | "price", title:string, min:number, max:number, step:number, unit:string) =>
    <label className="jj-slider"><span>{title}</span><output>{key === "beans" ? kg(plan[key]) : plan[key]} <small>{unit}</small></output>
      <input type="range" aria-label={title} min={min} max={max} step={step} value={plan[key]}
        onChange={e => setPlan({...plan, [key]:e.target.valueAsNumber,...(key==="price"?{report_no:undefined}:{})})}/></label>;
  if(predict)return <section className="jj-paper zy-assume"><div className="zy-mentor"><img className="cn-portrait" alt="林晓" src="/xiaozhen/static/assets/placeholder-portrait.svg"/><h2>林晓：隔壁降价了，18 降到 17，真能多赚钱吗？</h2></div>
    <p>先做判断，再看计算。若备料 1,000 杯，排两班最多做 1,000 杯，每杯原料 6、固定租薪 10,000，降价后对比原价，以下四项会怎么变？</p>
    <div className="zy-fields">{([['strategy','你准备怎么做'],['demand','市场需求'],['sold','实际销量'],['profit','经营利润'],['cash','期末现金']] as const).map(([k,label])=><label key={k}>{label}<select aria-label={label} value={expected[k]} onChange={e=>setExpected({...expected,[k]:e.target.value})}><option value="">请选择</option>{(k==='strategy'?['降价','维持','提价','先调查']:['升','平','降']).map(v=><option key={v}>{v}</option>)}</select></label>)}</div>
    <button className="bx-btn" data-kind="primary" disabled={Object.values(expected).some(v=>!v)} onClick={()=>setPlan({...plan,hypothesis:expected,price:expected.strategy==="降价"?17:expected.strategy==="提价"?19:18})}>记录初判，开始试算</button></section>;
  const short = estimate && estimate.target > estimate.limit;
  const prior = s.history.at(-1)?.state;
  return <form className="jj-columns" onSubmit={e => { e.preventDefault(); if (estimate && plan.reason.trim().length >= 2) void action("settle", {decision:plan,loan_revision}); }}>
    <section className="jj-paper">
      <div className="jj-section"><h2>本轮经营单</h2><button type="button" className="sj-link" onClick={() => setPlan({...defaultPlan,hypothesis:plan.hypothesis})}>恢复默认</button></div>
      {mode==="trial"&&<CafeBrief use={text=>{if(plan.reason.includes(text))return;
        if(plan.reason.length+text.length+1>180){toast.error("请先精简预期依据，当前内容会保留。");return;}
        setPlan({...plan,reason:(plan.reason+" "+text).trim()});}}/>}
      {plan.hypothesis&&<p>初判 · {plan.hypothesis.strategy}：需求{plan.hypothesis.demand}、实售{plan.hypothesis.sold}、利润{plan.hypothesis.profit}、现金{plan.hypothesis.cash}。与下方同条件价格表核对。</p>}
      <p>每杯耗豆 20 克，鲜料和包装 5 小镇币。豆子可结转，鲜料当周报废。</p>
      {mode==="solo"&&state.week>1&&state.week<16&&<div className="jj-replay">
        <label><input type="checkbox" disabled={!!(market.arrears||market.overdue)} checked={!!deferred} onChange={e=>setPlan({...plan,deferred:e.target.checked})}/> 向老顾申请一周赊购</label>
        <p>{market.arrears||market.overdue?"老顾：还有逾期款，请先清偿。":"老顾：核对上周履约后可赊实际验收豆款的一半。下周末优先偿还，鲜料仍须现付。试算不会生成应付。"}</p></div>}
      <div className="jj-sliders">
        {slider("beans", "采购咖啡豆", 0, 30000, 20, "公斤")}
        {slider("fresh", "鲜料份数", 0, 1500, 1, "份")}
        {slider("shifts", "排班", 1, 3, 1, "班")}
        {slider("price", "每杯售价", 14, 24, 1, "小镇币")}
      </div>
      <div className="jj-estimate" aria-live="polite">
        <div className="jj-section"><strong>试算 · 未下单</strong><small>库存不足时按比例配给</small></div>
        {estimate ? <>
          <p>采购 {money(estimate.cost)} / 可用 {money(estimate.funds)}　·　需垫款 {money(estimate.advance)}</p>
          <p>班次产能 {estimate.capacity} 杯　·　租薪 {money(estimate.fixed)}　·　可备 <b>{estimate.ready} 杯</b></p>
          {short && <p className="jj-risk">资金只够 {estimate.limit} 杯，已压缩到 {kg(estimate.beans)} 公斤豆、{estimate.fresh} 份鲜料。</p>}
          {!short && (estimate.beans < beans || estimate.fresh < fresh) && <p className="jj-risk">按可用资金限购 {kg(estimate.beans)} 公斤豆、{estimate.fresh} 份鲜料。</p>}
        </> : failed ? <button className="sj-link" type="button" onClick={() => setRetry(retry+1)}>试算未返回，点击重试</button> : <p>正在核算资金…</p>}
      </div>
      {estimate?.scenarios&&<details className="zy-price" open={mode==="trial"}><summary>调价对照 · 只变售价，不记账</summary>
        <VizView viz={{kind:"lines",title:"需求、实售与产能 · 杯",x:estimate.scenarios.map(r=>String(r.price)),series:[{name:"需求",values:estimate.scenarios.map(r=>r.demand)},{name:"实售",values:estimate.scenarios.map(r=>r.sold)},{name:"实收备料",values:estimate.scenarios.map(r=>r.material)},{name:"产能",values:estimate.scenarios.map(()=>estimate.capacity)}]}}/>
        <VizView viz={{kind:"table",columns:["售价","需求","实售","单位贡献","保本杯数","营收","采购现付","利润","期末现金","覆盖倍数","下轮授信"],rows:estimate.scenarios.filter(r=>[18,17,price].includes(r.price)).map(r=>[r.price,r.demand,r.sold,money(r.contribution),r.breakeven,money(r.revenue),money(r.cost),money(r.profit),money(r.cash),r.coverage,money(r.credit)])}}/>
        <p>假定需求价格弹性为 −1.5，需求＝1,000 ×（售价 ÷ 18）⁻¹·⁵，销量不得超过实收备料和排班产能。</p>
        <p>单位贡献按本周报价和每杯原料估算，保本量＝固定租薪 ÷ 单位贡献，向上取整。实际利润还受库存成本、报废和利息影响。试着只增备料、只加班，再同时调整两者。</p>
      </details>}
      {!!estimate?.migration?.length&&<details className="zy-inset"><summary>换个市场验证 · 同时解除两个瓶颈</summary>
        <p>教学副本，供给增至 90 公斤。备料从 1,000 增至 1,100 杯，多排一班需再付 800。先想想每种情况下，降价能否提高利润。</p>
        <VizView viz={{kind:"table",columns:["调整","售价","销量","利润","期末现金"],rows:estimate.migration}}/>
        <p>只加备料仍受排班限制；只加班会提高保本量。两者同时增加后，比较同一方案内的价格差，再比较不同方案间的利润。</p></details>}
    </section>
    <div className="jj-aside">
      <section className="jj-paper jj-news">
        <div className="jj-section"><h2>港口来信</h2><small>同行与银行 · 规则代理</small></div>
        <div className="jj-message"><img src="/xiaozhen/static/assets/placeholder-portrait.svg" alt="老顾"/>
          <p><b>老顾</b>　这周有 {kg(market.supply)} 公斤现货。{state.week === 1 ? "同行接了笔团购，准备加单。" : `上轮港口余 ${kg(prior?.result.remaining ?? 0)} 公斤，安全库存是 10 公斤。`}{s.npcs.laogu.advice}</p></div>
        <div className="jj-message"><Landmark size={21}/><p>何明远：{state.week>1&&prior&&`上周覆盖 ${prior.result.coverage} 倍，核定本周免息额度 ${money(market.credit)}。`}本周到期 {money(170000 + market.arrears+(market.payable??0)+(market.principal??0)+(market.interest??0))}，含前期欠款 {money(market.arrears)}。周转款本周免息，周末归还。</p></div>
        <details><summary>代理如何决策？</summary><p>同行按豆价反向调整订单，首轮另购 10 公斤。消费者会根据售价调整购买量。银行按经营现金流与到期款之比核定下期额度。代理行为不计入你的评价。</p></details>
      </section>
      <section className="jj-paper jj-predict">
        <small>允许本地存储时本标签自动留稿。{mode==="solo"?"提交将正式结算，生成采购、借还款与工资凭证，不可撤销。":"提交只封存本次试营业，不写正式账本。"}</small>
        {s.report&&<div className="jj-replay"><b>商业分析师 · D-01 第 {s.report.number} 份</b><p>{s.report.source} · {new Date(s.report.closed).toLocaleString("zh-CN")} 封存 · 本周营收预测 {s.report.forecast}。{s.report.note}</p><button className="sj-link" type="button" onClick={()=>setPlan({...plan,report_no:s.report!.number,forecast:Math.min(1500,Math.round(s.report!.forecast/plan.price))})}>按当前售价引用为预计销量（不改采购）</button></div>}
        {plan.report_no&&<p>已引用第 {plan.report_no} 份，按售价 {price} 换算为 {plan.forecast} 杯（上限 1,500）。手动改价或改预计销量后将取消引用。</p>}
        <h2>先写下你的判断</h2>
        <label>预计售出（杯）<input type="number" min="0" max="1500" required value={Number.isNaN(plan.forecast) ? "" : plan.forecast}
          onChange={e => setPlan({...plan, report_no:undefined,forecast:e.target.valueAsNumber})}/></label>
        {mode === "trial" && <Handoff note={note} value={plan.reason} update={reason=>setPlan({...plan,reason})}/>}
        <textarea required minLength={2} maxLength={180} rows={2} aria-label="预期依据" placeholder="哪条线索支持你的判断？" value={plan.reason} onChange={e => setPlan({...plan, reason:e.target.value})}/>
        <button type="submit" className="bx-btn" data-kind="primary" data-size="lg" disabled={!estimate || plan.reason.trim().length < 2 || busy || !Number.isInteger(plan.forecast)}>
          {busy ? "正在结算…" : "提交本轮决策"} <ArrowRight size={16}/></button>
        <small><Check size={12}/>{mode === "trial" ? "仅封存试营业，不动正式账本。" : "正式结算后原单不可改，未提款申请失效。"}</small>
      </section>
    </div>
  </form>;
}
