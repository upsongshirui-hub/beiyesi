import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowDown, Calculator, Check, ChevronLeft, ChevronRight, ClipboardList, Files, NotebookText, X } from "lucide-react";
import { Portrait, SceneSwitch } from "./changnei";
import { activeRecords, counts, href, offices, statuses, trackOf, useProgress } from "./zhuxian";
import "./gongzuotai.css";

// 只在两岗的决策单上展开工作台。进度、题目和账务始终取自课程目录与当前业务单。
const notes:Record<string,[string,string,string]> = {
  trial:["先固定排班和备料，只改一元售价。顾客想买，柜台就一定做得出来吗？","产能约束与边际贡献","实售不超过需求、可用原料和班次产能中的最小值。多卖一杯带来的贡献是售价减去单位变动成本。"],
  "S2-A":["把三种饮品放在相同涨幅下比。少卖几杯，不一定意味着收入更低。","需求弧弹性","用销量变化除以平均销量，再除以价格变化占平均价格的比例。先比较绝对值，再看单杯贡献。"],
  "S2-B":["即便一张券也不发，节庆也会带来顾客。先找不投放的基线，再分预算。","增量回报","用新增销量乘单杯贡献，再扣渠道费用。比较下一笔预算带来的回报，而非渠道总销售额。"],
  "S2-C":["扩建划算和下个月还得起钱，是两件事。找出最缺钱的那一期。","净现值与流动性","未来净现金流折现后减去初始投资得到净现值。即使它为正，期中也可能需要额外周转。"],
  "S2-D":["沿付款凭证核对库存。买入的豆子还没用完，能全算本期费用吗？","权责发生制","借贷合计相等只是第一步。还本减少负债和现金，不是当期费用；赊购先形成应付。"],
  "E-03":["先查原始收付款，再算覆盖倍数。临界值附近别用四舍五入后的数选档。","偿债覆盖倍数","销售实收减采购付款和实付租薪，所得经营现金流再除以本期到期款。期末现金不能直接替代经营现金流。"],
  "S3-A":["剔除一次性回款，再模拟原料涨价。减额之后，客户还能备足货吗？","压力测试","先只改一个条件，核对现金流与备货上限；再叠加冲击，判断风险是否被限贷进一步放大。"],
  "S3-D":["两份不同编号的申请，可能用的是同一张仓单。先看原件，再估值。","质押率与汇率敞口","先剔除重复或金额不符的凭证，再按合格价值和折扣试算。外币回款按不利汇率复核。"],
  "S3-B":["收紧放款会影响商户下一期的回款。对照三期路径，不要只看首期风险。","信贷传导时滞","利率、可贷资金和违约风险并非同步变化。保持其他条件相同，比较准备策略变化前后的路径。"],
};

function ScratchCalculator(){
  const [left,setLeft]=useState("");
  const [right,setRight]=useState("");
  const [op,setOp]=useState("−");
  const a=Number(left), b=Number(right);
  const result=op==="+"?a+b:op==="−"?a-b:op==="×"?a*b:a/b;
  const ready=left!==""&&right!==""&&Number.isFinite(result);
  return <details className="gw-calculator"><summary><Calculator size={16}/>计算器</summary>
    <div><input aria-label="第一个数" type="number" step="any" value={left} onChange={e=>setLeft(e.target.value)}/>
      <select aria-label="运算符" value={op} onChange={e=>setOp(e.target.value)}>{["+","−","×","÷"].map(v=><option key={v}>{v}</option>)}</select>
      <input aria-label="第二个数" type="number" step="any" value={right} onChange={e=>setRight(e.target.value)}/></div>
    <output>{ready?`= ${Number(result.toPrecision(12))}`:!left||!right?"输入两个数试算":op==="÷"&&!b?"除数不能为零":"超出计算范围"}</output>
    <div><button type="button" className="sj-link" disabled={!ready} onClick={()=>{setLeft(String(result));setRight("");}}>沿用结果</button>
      <button type="button" className="sj-link" onClick={()=>{setLeft("");setRight("");}}>清空</button></div>
  </details>;
}

type Props={code?:string;history:()=>void;busy:boolean;children:ReactNode};
type Side="steps"|"help";
const labels={steps:"实训进度",help:"工作助手"};
export function DecisionDesk({code,children,...props}:Props){
  const track=code&&trackOf(code);
  if(!track||!code||!notes[code])return <>{children}</>;
  return <Workplace key={code} track={track} code={code} {...props}>{children}</Workplace>;
}

function Workplace({track,code,history,busy,children}:Props & {code:string;track:NonNullable<ReturnType<typeof trackOf>>}){
  const go=useNavigate();
  const progress=useProgress();
  const records=activeRecords(progress.data);
  const {done}=counts(track,records);
  const index=track.stages.findIndex(([k])=>k===code);
  const office=offices[track.id];
  const [hint,concept,lesson]=notes[code];
  const [fold,setFold]=useState({steps:false,help:false});
  const [drawer,setDrawer]=useState<Side>();
  const [wide,setWide]=useState(()=>matchMedia("(min-width: 980px)").matches);
  const dialog=useRef<HTMLDialogElement>(null);
  const center=useRef<HTMLDivElement>(null);
  useEffect(()=>{
    const media=matchMedia("(min-width: 980px)");
    const resize=()=>{setWide(media.matches);setDrawer(undefined);};
    media.addEventListener("change",resize);
    return ()=>media.removeEventListener("change",resize);
  },[]);
  useEffect(()=>{if(drawer)dialog.current?.showModal();},[drawer]);
  const panels={
    steps:<div className="gw-stages" inert={busy}>
      {progress.data?<small>完成 {done} / {track.stages.length} 章</small>:progress.error?<button type="button" className="sj-link" onClick={()=>void progress.refetch()}>重新读取进度</button>:<small>核对进度中…</small>}
      <ol>{track.stages.map(([k,title],i)=>{
        const r=records[k],active=k===code,started=!!progress.data?.resume?.[k];
        const status=active?"当前章节":started?"进行中":r?statuses[r.status]:progress.data?"未开始":"";
        return <li key={k}><Link replace to={href(k)} aria-current={active?"step":undefined}
          onClick={active?e=>{e.preventDefault();dialog.current?.close();center.current?.scrollIntoView();}:undefined}>
          <span>{!started&&r?.status==="passed"?<Check size={14}/>:i+1}</span><b>{title}</b><small>{status}</small>
        </Link></li>;
      })}</ol>
    </div>,
    help:<div className="gw-advice">
      <div><Portrait id={office.npc}/><b>{office.mentor}的建议</b></div><p>{hint}</p>
      <h3>专业知识</h3><b>{concept}</b><p>{lesson}</p>
      <h3>工具箱</h3><ScratchCalculator/>
      <button type="button" className="sj-link" disabled={busy} onClick={history}><Files size={16}/>历史单据</button>
    </div>,
  };
  function rail(side:Side){
    const left=side==="steps", Icon=left?ClipboardList:NotebookText;
    const Arrow=left===fold[side]?ChevronRight:ChevronLeft;
    return <aside className="gw-rail" data-side={side} data-fold={fold[side]} aria-label={labels[side]}>
      <button type="button" aria-expanded={!fold[side]} aria-label={(fold[side]?"展开":"收起")+labels[side]} onClick={()=>setFold({...fold,[side]:!fold[side]})}>
        <Icon size={17}/><b>{labels[side]}</b><Arrow size={16}/>
      </button>
      <div hidden={fold[side]}>{panels[side]}</div>
    </aside>;
  }
  function toDecision(){
    const target=center.current?.querySelector<HTMLElement>(".zy-pre, .jj-predict, .zy-assume");
    target?.scrollIntoView({block:"start"});
    target?.querySelector<HTMLElement>("input:not(:disabled),select:not(:disabled),textarea,.jj-choices button")?.focus({preventScroll:true});
  }
  return <div className="gw-layout" data-code={code}>
    <div inert={busy}><SceneSwitch id={track.id} count={done} total={track.stages.length} section="main"
      change={section=>go(`${href(track.id)}&section=${section}`,{replace:true})}/></div>
    <div className="gw-mobile">
      <button className="sj-link" type="button" onClick={()=>setDrawer("steps")}><ClipboardList size={16}/>实训进度</button>
      <button className="sj-link" type="button" onClick={()=>setDrawer("help")}><NotebookText size={16}/>工作助手</button>
    </div>
    {drawer&&<dialog className="gw-dialog" ref={dialog} aria-modal="true" aria-label={labels[drawer]} onClose={()=>setDrawer(undefined)}>
      <div className="jj-section"><h2>{labels[drawer]}</h2><button type="button" aria-label="收起侧栏" className="sj-link" onClick={()=>dialog.current?.close()}><X size={19}/></button></div>
      {panels[drawer]}
    </dialog>}
    <div className="gw-columns">
      {wide&&rail("steps")}
      <div className="gw-main" ref={center}>{children}</div>
      {wide&&rail("help")}
    </div>
    <footer className="gw-task"><strong>当前任务</strong><span>{track.stages[index][2]}</span>
      <button className="sj-link" type="button" onClick={toDecision}>到决策区 <ArrowDown size={14}/></button>
    </footer>
  </div>;
}
