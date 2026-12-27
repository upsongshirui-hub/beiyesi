import { DecisionDesk } from "./gongzuotai";
import { useDraftKey, useDraft, stored, store } from "./caogao";
import { TellerBrief } from "./jiaojie";
import { practiceRead } from "./chuangkou";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, BookOpen } from "lucide-react";
import { useContext, useState, useEffect, useCallback, type FormEvent } from "react";
import { Handoff, useNote } from "./changnei";
import { DepthLine, depths, PythonCell, RunRecord, Verdict, type Course, type Run } from "./shendu";
import { VizView } from "./tubiao";
import { InitialSource, NextStage, TrackBack } from "./zhuxian";
import { useSession } from "@/yingyong/huihua";
import { PriceLever } from "./changjing";
import { WalletButton } from "./qianbao";
import { evidenceTime, exchange, kg, money } from "./shichang";
import type { Wallet } from "./shuju";

export const labs = [
  { code:"E-02", title:"供应商报价决策", discipline:"管理学", engine:"sim", building:"warehouse", role:"采购与供应链经理",
    intro:"用补货和报价平衡断供损失与仓储成本。", goal:"缺单不超过 5 公斤、余量不超过 20 公斤，且现金非负。" },
  { code:"E-03", title:"信贷审批与额度", discipline:"金融", engine:"case", building:"bank", role:"银行信贷经理",
    intro:"核验真实流水，测算额度与客流下降的影响。", goal:"覆盖倍数算对至小数点后两位，档位与分档规则一致。" },
  { code:"E-04", title:"三店竞争定价", discipline:"营销", engine:"sim", building:"grocery", role:"商圈经济研究员",
    intro:"调价、排班，追踪顾客转店和放弃购买的去向。", goal:"售出至少 800 杯，备料与销量之差不超过 150 杯。" },
  { code:"D-03", title:"算法定价与公平", discipline:"数据分析", engine:"data", building:"academy", role:"商业分析师",
    intro:"按时段和天气定价，检验限价如何改变收入与客流。", goal:"模拟转店人数不超过潜在人数的 20%。第三轮还须遵守 30% 波动上限。" },
] as const;

type Lab = (typeof labs)[number];
type PriceState = {course?:Course;run?:Run;hypothesis?:string;verdict?:string;code:"D-03"; case:{source:string; sensitive?:number|null; slots:string[]; weathers:string[]; heat:number[][]; prices:Record<string,number>};
  choice?:{prices:Record<string,number>; ethics?:string[]}; result?:{concerns?:string[];passed:boolean; revenue:number; cups:number; lost:number; baseline:number; by_slot:{slot:string; sold:number; switched:number}[]}};
const comments = ["大雨天最需要咖啡，为什么反而涨价？", "老顾客和新客，应该付不同的价格吗？", "赶时间的顾客就应该多付钱吗？"];
type State = {week:number; reward?:number; qualified?:boolean; reason?:string} & (
  PriceState |
  {code:"E-02"; case:{stock:number; cash:number; orders:number[]; previous:number; suggested:number; missing:number};
    choice?:{quote:number; quantity:number; contract:boolean};
    result?:{passed:boolean; orders:number[]; allocations:number[]; sold:number; income:number; purchase:number; storage:number; penalty:number; flow:number; next:{cash:number;stock:number;missing:number}}} |
  {code:"E-03"; case:{source:string; previous_credit?:number; sold?:number; arrears?:number; revenue:number; cost:number; fixed:number; due:number; cash:number; price:number; stock:number};
    choice?:{ratio:number; credit:number};
    result?:{passed:boolean; standard:number; capacity:number; ratio:number; flow:number; stress:number}} |
  {code:"E-04"; case:{source:string; rivals?:number[];expected?:number[]; last_sales?:number[]; last_prices?:number[]}; choice?:{price:number; portions:number; shifts:number};
    result?:{passed:boolean; first:number[]; sales:number[]; left:number; matrix:number[][]; profit:number; baseline:number}}
);
type RecordView = {round_no:number; date_end:string; state:State; closed_at?:string};
type LabView = {current:RecordView; history:RecordView[]; wallet:Wallet};

function Briefing({s}: {s:State}) {
  if (s.code === "D-03") return <>
    <h2>{["设计动态价格", "听取消费者意见", "加入价格波动上限"][s.week - 1]}</h2>
    <p>需求来源：{evidenceTime(s.case.source)}。按教学权重拆为 6 个时段、3 种天气，并非逐小时实测。保持同一客群，与固定售价 18 对照。</p>
    <p>{s.case.sensitive == null ? "普通和价格敏感顾客各占一半。" : `按你的分群，用“仅促销”占比 ${(100*s.case.sensitive).toFixed(1)}% 作为价格敏感客群的教学估计。`}低价吸引新增消费，高价流失按转店处理。{s.week === 3 && "新规要求最高价不超过最低价的 1.3 倍。"}</p>
  </>;
  if (s.code === "E-02") return <>
    <h2>港口仓储 · 老顾商行</h2>
    <p>现存 {s.case.stock} 公斤，现金 {s.case.cash}。上期挂牌 {s.case.previous}，三店订量 {s.case.orders.join(" / ")} 公斤。</p>
    <p>现货成本 40 / 公斤；锁价 38，至少订 50 公斤。期末每公斤仓储费 1，缺单每公斤赔 4。三家代理店会随报价升高减少订量。</p>
    <div className="jj-estimate"><strong>建议报价 {s.case.suggested}</strong><p>40 × 1.25 ＋ 10 − 余量 {s.case.stock} ＋ 缺单 {s.case.missing}。每轮最多调 15，限 30–80。</p></div>
  </>;
  if (s.code === "E-03") return <>
    <h2>经营贷卷宗</h2><p>取证来源：{evidenceTime(s.case.source)}。仅供模拟签批，不会改动原店额度。</p>
    {s.case.previous_credit&&<p className="jj-replay">何明远：上轮你批了 {s.case.previous_credit}，本期客户能售出 {s.case.sold} 杯，欠付 {money(s.case.arrears??0)}。核对是否因压缩授信而缺料。</p>}
    {([['销售实收',s.case.revenue],['采购付款',s.case.cost],['实付租金与工资',s.case.fixed],['到期款',s.case.due],['期末现金',s.case.cash],['下周豆价',s.case.price]] as const).map(([k,v]) =>
      <div key={k} className="jj-line"><span>{k}</span><b>{money(v)}</b></div>)}
    <p>按经营现金流 ÷ 到期款计算。未取整倍数达到 1.10、1.00、0.80 分别给 5,000、3,000、1,800，否则给 1,000。</p>
  </>;
  return <><h2>{evidenceTime(s.case.source)}</h2>
    <p>你负责广场店。海滩店和码头店由代理经营，本轮分别卖 {(s.case.rivals ?? [19,17]).join("、")} 小镇币，可供应 1,050、1,100 杯。</p>
    {s.case.expected&&<p className="jj-replay">上轮预测海滩店 / 码头店：{s.case.expected.join(" / ")}，实际 {s.case.rivals?.join(" / ")}。对照销量和调价上限，分析误差。</p>}
    {s.case.last_sales && <div className="jj-estimate"><strong>对手如何调价？</strong>
      <p>上轮海滩店和码头店售价分别为 {s.case.last_prices?.join("、")}，售出 {s.case.last_sales.join("、")} 杯。售罄涨 1，售出不足 85% 降 1，否则不变。最多偏离初价 1 小镇币。</p></div>}
    <p>本地客、游客和早班客预算分别为 18、21、24。顾客按预算、偏好和价格敏感度选择，也可不买；遇到缺货最多转店一次。</p>
    <p>每份备料 6 小镇币，未售完不退。每班方案对应不同产能和租薪，三轮客群不变，方便比较决策。</p></>;
}

function Choices({s}: {s:State}) {
  if (s.code === "E-02") return <>
    <label>补货量（公斤）<input required type="number" name="quantity" min={0} max={80} defaultValue={Math.min(50, Math.floor(s.case.cash / 40))}/></label>
    <label>进货方式<select name="contract"><option value="spot">现货</option><option value="fixed">锁价合同</option></select></label>
    <label>新挂牌价<input required type="number" name="quote" min={Math.max(30,s.case.previous-15)} max={Math.min(80,s.case.previous+15)} defaultValue={s.case.suggested}/></label>
  </>;
  if (s.code === "E-03") return <>
    <label>手算覆盖倍数<input required name="ratio" type="number" min={-100} max={100} step="0.01" placeholder="0.00"/></label>
    <label>批复额度<select name="credit" required defaultValue=""><option value="" disabled>选择档位</option>{[5000,3000,1800,1000].map(c => <option key={c}>{c}</option>)}</select></label>
  </>;
  return <>
    {s.code==="E-04"&&s.week<3&&<div className="zy-fields"><label>预计下轮海滩店价<input type="number" required name="beach" min={18} max={20} defaultValue={s.case.rivals?.[0]??19}/></label>
      <label>预计下轮码头店价<input type="number" required name="pier" min={16} max={18} defaultValue={s.case.rivals?.[1]??17}/></label></div>}
    <label>广场店售价<input required type="number" name="price" min={16} max={20} defaultValue={18}/></label>
    <label>备料份数<input required type="number" name="portions" min={500} max={1500} defaultValue={1000}/></label>
    <label>排班<select name="shifts" defaultValue="2"><option value="1">一班 · 800 杯 / 9,200</option><option value="2">两班 · 1,000 杯 / 10,000</option><option value="3">三班 · 1,200 杯 / 10,800</option></select></label>
  </>;
}

function LabResult({s}: {s:State}) {
  const stores = ["广场", "海滩", "码头", "不买"];
  return <div className="jj-lab-result">
    <h2>{s.result?.passed ? "本轮达标" : "本轮未达标"}</h2><p>我的判断：{s.reason}</p>
    {s.code === "D-03" && s.result && s.choice && <>
      {s.course&&<p>委托 {s.course.cycle} · {depths[s.course.depth]}</p>}
      {s.hypothesis&&<p>原假设：{s.hypothesis}</p>}
      {s.run&&<RunRecord proof={s.run} verdict={s.verdict}/>}
      <p>出售 {s.result.cups} 杯，收入 {s.result.revenue} 小镇币。比静态定价 18 的 {s.result.baseline} 小镇币{s.result.revenue >= s.result.baseline ? "增加" : "减少"} {Math.abs(s.result.revenue - s.result.baseline)}，转店 {s.result.lost} 人。</p>
      <table className="sj-table"><thead><tr><th>时段</th><th>销量</th><th>转店率</th></tr></thead><tbody>
        {s.result.by_slot.map(row=><tr key={row.slot}><th>{row.slot}</th><td>{row.sold}</td><td>{(100*row.switched/Math.max(1,row.sold+row.switched)).toFixed(1)}%</td></tr>)}</tbody></table>
      {s.result.concerns&&<section className="jj-replay"><b>苏晴 · 消费者意见复核</b>{s.result.concerns.map(t=><p key={t}>{t}</p>)}</section>}
      <details><summary>封存价格与伦理判断</summary>
        {s.case.slots.map(slot=><p key={slot}>{slot}：{s.case.weathers.map(w=>`${w} ${s.choice?.prices[`${slot}|${w}`]}`).join(" / ")}</p>)}
        {s.choice.ethics?.map((answer,i)=><p key={i}>{comments[i]} · {answer}</p>)}
      </details></>}
    {s.code === "E-02" && s.result && s.choice && <>
      <p>{s.choice.contract ? "锁价" : "现货"}补货 {s.choice.quantity} 公斤，报价 {s.choice.quote}。三店订量 {s.result.orders.join(" / ")} 公斤，实配 {s.result.allocations.map(kg).join(" / ")} 公斤。</p>
      <p>回款 {s.result.income} − 采购 {s.result.purchase} − 仓储 {s.result.storage} − 赔付 {s.result.penalty} ＝ 净现金流 <b>{s.result.flow}</b>。</p>
      <p>期末现金 {s.result.next.cash}，结存 {s.result.next.stock} 公斤，未满足 {s.result.next.missing} 公斤。</p>
    </>}
    {s.code === "E-03" && s.result && s.choice && <>
      <p>你的测算 {s.choice.ratio} 倍，批复 {s.choice.credit}。按原始单据：{money(s.result.flow)} ÷ {money(s.case.due)} ＝ <b>{s.result.ratio} 倍</b>，规则额度 {s.result.standard}。</p>
      <p>授信回执：按你的批复、门店现金与 {kg(s.case.stock)} 公斤存豆，下期资金最多支持 {s.result.capacity} 杯（计划上限 1,500）。</p>
      <p>若客流下降 15% 且支出不变，经营现金流为 {money(s.result.stress)}。</p>
    </>}
    {s.code === "E-04" && s.result && s.choice && <>
      <p>售价 {s.choice.price}，备 {s.choice.portions} 份，{s.choice.shifts} 班。售出 {s.result.sales[0]} 杯，利润 {s.result.profit}。若仅把售价改为 18，能卖 {s.result.baseline} 杯。</p>
      <table className="sj-table"><caption>首选 ↓ ／ 最终去向 →</caption><thead><tr><th>人数</th>{stores.map(k=><th key={k}>{k}</th>)}</tr></thead><tbody>
        {s.result.matrix.map((row,i)=><tr key={i}><th>{stores[i]}</th>{row.map((n,j)=><td key={j}>{n}</td>)}</tr>)}
        <tr><th>总计</th>{[...s.result.sales, s.result.left].map((n,i)=><td key={i}>{n}</td>)}</tr></tbody></table>
      <p>未购买共 {s.result.left} 人，含主动放弃 {s.result.first[3]} 人和转店仍未买到的 {s.result.left-s.result.first[3]} 人。</p>
    </>}
    {s.qualified !== undefined && <p><b>{s.qualified ? "三轮达标，已记录岗位能力证据。" : "本局未达标，可再试一局。"}</b></p>}
  </div>;
}

function GridPractice({s, number, send, busy}: {s:PriceState & {week:number}; number:number; busy:boolean;
  send:(choice:object, reason:string,model?:ModelInput)=>void}) {
  const key=useDraftKey(`prices:${number}`);
  const [initial,predict]=useDraft(key+":initial","");
  const [ethics, setEthics] = useDraft(key+":ethics",["", "", ""]);
  const estimate = useCallback((prices: Record<string,number>) => exchange<{revenue:number; cups:number}>("lab/D-03",
    {step:"preview",round_no:number,choice:{prices}}), [number]);
  return <section className="jj-paper jj-grid-practice">
    {s.week === 2 && <div className="jj-predict"><h2>先判断三条模拟反馈</h2>{comments.map((comment,i)=><label key={i}>{comment}
      <select value={ethics[i]} onChange={e=>setEthics(ethics.map((v,k)=> k === i ? e.target.value : v))}>
        <option value="" disabled>请选择</option><option>合理</option><option>需审查</option>
      </select></label>)}</div>}
    {s.course?.depth==="basic"&&!initial?<section className="jj-replay zy-pre">
      <strong>调价前，先判断哪种变化更可能发生</strong>
      <div className="jj-choices">{["高峰提价能增收","雨天降价能留客","统一价格更稳妥"].map(h=><button type="button" key={h} onClick={()=>predict(h)}>{h}</button>)}</div>
    </section>:s.course&&s.course.depth!=="basic"?<PriceModel s={s} number={number} draft={key} busy={busy} ready={s.week!==2||!ethics.includes("")}
      submit={(prices,reason,model)=>send({prices,...(s.week===2?{ethics}:{})},reason,model)}/>:<>{initial&&<p><b>事前判断：</b>{initial}。拖动价格，观察预计销量和收入，再说明你的判断有没有改变。</p>}<PriceLever draft={key} scene={{slots:s.case.slots, weathers:s.case.weathers, demand_heatmap:s.case.heat, price_grid:s.case.prices,
      policy_cap:s.week === 3 ? .3 : undefined}} estimate={estimate} locked={busy} busy={busy || (s.week === 2 && ethics.includes(""))}
      submit={(prices, reason)=>send({prices, ...(s.week === 2 ? {ethics} : {})}, reason, s.course?{hypothesis:initial}:undefined)} /></>}
  </section>;
}

export default function PracticeLab({lab}: {lab:Lab}) {
  const {user} = useSession();
  const client = useQueryClient();
  const source=useContext(InitialSource);
  const depth=source.code===lab.code?source.depth:undefined;
  const key = ["town-lab", user?.id, lab.code,depth];
  const path = `lab/${lab.code}`;
  const query = useQuery({queryKey:key, gcTime:0, queryFn:({signal})=>exchange<LabView>(path, {depth}, signal),...practiceRead});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [archive, setArchive] = useState(false);
  const note = useNote("risk");
  const data = query.data;
  const draft=useDraftKey(`single:${lab.code}:${data?.current.round_no}`);
  const [basis, setBasis] = useState("");
  useEffect(()=>{setBasis(stored(draft+":basis")??"");},[draft]);
  function saveBasis(text:string){setBasis(text);store(draft+":basis",text);}
  function restore(node:HTMLFormElement|null){
    if(!node||!data||data.current.closed_at)return;
    for(const control of node.querySelectorAll<HTMLInputElement|HTMLSelectElement>("input[name],select[name]")){
      const raw=stored(draft+":"+control.name);
      if(raw!==null)control.value=raw;
    }
  }
  useEffect(()=>{window.scrollTo(0,0);}, [data?.current.round_no, data?.current.closed_at, archive]);
  function submit(e:FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!data || busy) return;
    const form = new FormData(e.currentTarget);
    const choice = Object.fromEntries(Array.from(form).filter(([name])=>name !== "reason").map(([k,v])=>[k,k === "contract" ? v === "fixed" : Number(v)]));
    void send(choice, String(form.get("reason") ?? ""));
  }
  async function send(choice:object, reason:string,model?:ModelInput) {
    if (!data || busy) return;
    setBusy(true); setError("");
    try {
      await client.cancelQueries({ queryKey:key });
      const next = await exchange<LabView>(path, {round_no:data.current.round_no, step:data.current.closed_at ? "next" : "seal", choice, reason,...model});
      client.setQueryData(key, next);
      setBasis("");store(draft+":basis",null);
      void client.invalidateQueries({queryKey:["town-market"], refetchType:"none"});
    } catch (err) { setError(err instanceof Error ? err.message : "提交失败"); void query.refetch(); }
    finally { setBusy(false); }
  }
  const s = data?.current.state;
  return <div className="jj-desk">
    <div className="jj-nav"><TrackBack code={lab.code}/>
      <WalletButton wallet={data?.wallet}/>
      <button className="sj-link" onClick={()=>setArchive(!archive)}><BookOpen size={16}/>{archive ? "回到本轮" : `认知档案 · ${data?.history.length ?? 0}`}</button></div>
    <header className="jj-title"><div><small>{lab.code}　/　{lab.role} · 三轮决策</small>
      <h1>{lab.title}</h1><p>{s && `第 ${s.week} / 3 轮　·　`}不写入正式市场</p></div>
      {s?.code==="E-03"&&!s.result&&!archive&&<div className="gw-bank"><span>客户期末现金 <b>{money(s.case.cash)}</b></span><span>本期到期款 <b>{money(s.case.due)}</b></span></div>}
      <img src="/portal-assets/homepage/assets/tunnel/card-07-town.svg" data-building={lab.building} alt=""/></header>
    {s?.code==="D-03"&&s.course&&<DepthLine course={s.course} stage={1}/>}
    <DecisionDesk code={s?.code==="E-03"&&!s.result&&!archive?s.code:undefined} history={()=>setArchive(true)} busy={busy}>
    {error && <p role="alert" className="jj-risk">{error}</p>}
    {!s ? query.error ? <p role="alert">{query.error.message}
      <button className="sj-link" onClick={()=>void query.refetch()}>重新读取实验单</button></p> : <p>正在读取实验单…</p> : archive ? <div className="jj-archive">
      {!data?.history.length && <p>封存后，决策记录会保存到这里。</p>}
      {data?.history.slice().reverse().map(r => <details className="jj-paper" key={r.round_no}><summary>{r.state.code==="D-03"&&r.state.course&&`委托 ${r.state.course.cycle} · ${depths[r.state.course.depth]} · `}{r.date_end} · 第 {r.state.week} 轮 · {r.state.result?.passed ? "达标" : "未达标"}</summary>
        <div className="jj-columns"><div className="jj-paper"><Briefing s={r.state}/></div><LabResult s={r.state}/></div></details>)}
    </div> : <div className={s.code === "D-03" && !s.result ? "jj-dynamic" : "jj-columns"}>
      <div className="jj-aside"><section className="jj-paper"><Briefing s={s}/>{s.code==="E-03"&&<TellerBrief/>}</section>
        <section className="jj-paper jj-news"><h2>本轮目标</h2><p>{lab.goal}</p><p>三轮中两轮达标，成绩写入实训档案。其余角色按规则代理。</p></section></div>
      {s.code === "D-03" && !s.result && data ? <GridPractice key={data.current.round_no} s={s} number={data.current.round_no} busy={busy} send={send}/> :
      <form className="jj-paper jj-predict" ref={restore} onChange={e=>{
        const target=e.target as EventTarget;
        if((target instanceof HTMLInputElement||target instanceof HTMLSelectElement)&&target.name)store(draft+":"+target.name,target.value);
      }} onSubmit={submit} key={`${data?.current.round_no}:${!!s.result}`}>
        {s.code==="E-03" && <Handoff note={note} value={basis} update={s.result?undefined:saveBasis}/>}
        {s.result ? <LabResult s={s}/> : <><h2>我的决策</h2><Choices s={s}/>
          <textarea aria-label="判断依据" value={basis} onChange={e=>saveBasis(e.target.value)} placeholder="用本轮数据说明你的选择" name="reason" required minLength={2} maxLength={180} rows={3}/></>}
        <button className="bx-btn" data-kind={s.result && s.week===3 ? "ghost" : "primary"} data-size="lg" disabled={busy}>{s.result ? (s.week === 3 ? "重做本环" : "进入下一轮") : "提交并核对"}<ArrowRight size={15}/></button>
      </form>}
    </div>}
    </DecisionDesk>
    {!archive && s?.week===3 && s.result && <NextStage code={lab.code}/>}
  </div>;
}

type ModelInput={hypothesis:string;verdict?:string;stress?:number};
type PricingRun={run:Run;revenue:number;cups:number;lost:number;baseline:number;comparison:{stress:{revenue:number;lost:number}}};
function PriceModel({s,number,draft,busy,ready,submit}:{s:PriceState&{week:number};number:number;draft:string;busy:boolean;ready:boolean;
  submit:(prices:Record<string,number>,reason:string,model:ModelInput)=>void}){
  const {slots,weathers,heat}=s.case;
  const [hypothesis,predict]=useDraft(draft+":hypothesis",s.run?.hypothesis??"");
  const [verdict,decide]=useDraft(draft+":verdict","");
  const [reason,write]=useDraft(draft+":reason","");
  const saved=Array.isArray(s.run?.params.prices)?s.run.params.prices:undefined;
  const [prices,setPrices]=useDraft(draft+":matrix",saved?Object.fromEntries(slots.flatMap((slot,i)=>weathers.map((w,j)=>[`${slot}|${w}`,saved[i][j]]))):s.case.prices);
  const [stress,adjust]=useDraft(draft+":stress",typeof s.run?.params.stress==="number"?s.run.params.stress:70);
  const [base,setBase]=useDraft(draft+":base",18);
  const [strategy,choose]=useDraft(draft+":strategy",0);
  const [delta,shift]=useDraft(draft+":delta",1);
  const [error,warn]=useState("");
  const [computing,wait]=useState(false);
  const [result,display]=useState<PricingRun>();
  const editing=s.course?.depth==="python";
  const disabled=busy||computing;
  const matrix=slots.map(t=>weathers.map(w=>prices[`${t}|${w}`]));
  const plan=slots.map((_,i)=>weathers.map((_,j)=>strategy===0?s.case.prices[`${slots[i]}|${weathers[j]}`]:base+((strategy===1?[1,4].includes(i):j>0)?delta:0)));
  function invalidate(){display(undefined);decide("");warn("");}
  async function run(rows:number[][],share:number){
    const grid=Object.fromEntries(slots.flatMap((t,i)=>weathers.map((w,j)=>[`${t}|${w}`,rows[i][j]])));
    invalidate();wait(true);
    try{
      const test=await exchange<PricingRun>("lab/D-03",{step:"run",round_no:number,choice:{prices:grid},stress:share,hypothesis});
      setPrices(grid);adjust(share);display(test);
    }catch(e){warn((e as Error).message);}finally{wait(false);}
  }
  return <section className="zy-analysis sd-grid">
    <h2>统一售价 18 与分时定价，哪种更合适？</h2>
    {!hypothesis?<div className="jj-choices zy-pre">{["高峰提价能增收","雨天降价能留客","统一价格更稳妥"].map(h=><button type="button" key={h} onClick={()=>predict(h)}>{h}</button>)}</div>:<>
      {s.run&&!result&&<small>已恢复上次对照：{s.run.summary} 请核对参数并重新运行后再提交。</small>}
      <p>事前假设：{hypothesis}。价格限 12–28，比较同一需求下的营收、转店与敏感客群变化。</p>
      <div className="sd-model"><div>
      {editing?<PythonCell draft={draft} busy={disabled} onEdit={invalidate} initial={{prices:matrix,stress}}
        hint="prices 依次填清晨、早高峰、午间、下午、晚高峰、夜间六组，每组三项为晴、小雨、大雨。stress 为压力情景中价格敏感者占比（0–100 整数）。"
        command="result = price_test(heat, sensitive, prices, stress)" run={v=>void run(v.prices as number[][],v.stress as number)}/>:<div className="zy-fields">
          <label>定价模型<select aria-label="定价模型" disabled={disabled} value={strategy} onChange={e=>{invalidate();choose(+e.target.value);}}><option value="0">{s.week===1?"统一售价 18":"沿用上轮价格"}</option><option value="1">早晚高峰差价</option><option value="2">雨天差价</option></select></label>
          {strategy!==0&&<><label>平时售价 · {base}<input type="range" min={15} max={23} value={base} disabled={disabled} onChange={e=>{invalidate();setBase(+e.target.value);}}/></label>
            <label>差价 · {delta}<input type="range" min={-3} max={5} value={delta} disabled={disabled} onChange={e=>{invalidate();shift(+e.target.value);}}/></label></>}
          <label>敏感客群占比 · {stress}%<input type="range" min={0} max={100} value={stress} disabled={disabled} onChange={e=>{invalidate();adjust(+e.target.value);}}/></label>
          <button type="button" className="bx-btn" data-kind="primary" disabled={disabled} onClick={()=>void run(plan,stress)}>运行定价对照</button>
        </div>}
      {error&&<p role="alert" className="jj-risk">{error}</p>}
      </div><VizView viz={{kind:"table",title:editing?"基准需求 / 最近有效售价":"基准需求 / 计划售价",columns:["时段",...weathers],
        rows:slots.map((t,i)=>[t,...weathers.map((_,j)=>`${heat[i][j]} / ${(editing?matrix:plan)[i][j]}`)])}}/></div>
      {result&&<><RunRecord proof={result.run}/>
        <VizView viz={{kind:"bars",title:"仅改变敏感客群占比 · 收入对照",items:[{label:"统一价",value:result.baseline},{label:"本轮定价",value:result.revenue},{label:"压力情景",value:result.comparison.stress.revenue}]}}/>
        <p>本轮预计售出 {result.cups} 杯，转店 {result.lost} 人；压力情景转店 {result.comparison.stress.lost} 人。情景不替代本轮结算。</p>
        <div className="zy-fields"><Verdict value={verdict} set={decide}/></div></>}
      <label>定价理由（至少 15 字）<textarea aria-label="定价理由" rows={3} value={reason} onChange={e=>write(e.target.value)} maxLength={180} disabled={disabled}/></label>
      <button type="button" className="bx-btn" data-kind="primary" disabled={!result||!verdict||!ready||disabled||reason.trim().length<15}
        onClick={()=>submit(prices,reason,{hypothesis,verdict,stress})}>提交价格表</button>
    </>}
  </section>;
}
