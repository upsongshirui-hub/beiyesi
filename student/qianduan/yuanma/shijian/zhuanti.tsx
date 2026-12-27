import { DecisionDesk } from "./gongzuotai";
import { useDraftKey, useDraft } from "./caogao";
import { depths, isDepth, DepthPicker, DepthLine, Verdict, RunRecord, type Run, type Depth, type Course } from "./shendu";
import { scriptText, AnalysisDesk, AnalysisResult, businessFields, type Analysis, type MatrixTest } from "./fenxi";
import { practiceRead } from "./chuangkou";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useSession } from "@/yingyong/huihua";
import { useState, useEffect, useContext, type FormEvent } from "react";
import { Link, useLocation } from "react-router-dom";
import { InitialSource, NextStage, TrackBack } from "./zhuxian";
import { ArrowRight, BookOpen, Printer } from "lucide-react";
import { evidenceTime, exchange } from "./shichang";
import { VizView } from "./tubiao";
import { WalletButton } from "./qianbao";
import type { Wallet } from "./shuju";

export const topics = [
  ["S2-A","三款饮品定价","微观经济","sim","cafe","给拿铁、美式和单品调价，检验弧弹性。"],
  ["S2-B","促销预算与归因","营销","sim","grocery","分配 200 小镇币，剔除节庆自然增长后算回报。"],
  ["S2-C","融资扩建决策","金融","case","bank","比较三种融资方式，看悲观情形下的现金缺口。"],
  ["S2-D","会计月结与三表","会计","ledger","accounting","按凭证编制借贷科目，核对利润、资产和现金流。"],
  ["S3-A","经营贷卷宗审批","金融","case","bank","从原始收付款推算授信，核对风险敞口。"],
  ["S3-B","货币政策推演","宏观经济","sim","institute","调整利率与储备策略，追踪三期滞后效应。"],
  ["S3-D","供应链融资","金融","case","accounting","核验质押凭证，给出折扣率并检验回款风险。"],
  ["S4-A","供应商运营","管理学","sim","warehouse","核算经济订货量，权衡安全库存与交期。"],
  ["S4-B","国际贸易 · 商队","国际贸易","sim","caravan","比较路线、汇率、保险费和账期折现。"],
  ["S5-A","补贴与税率沙盘","宏观经济","sim","solar_office","游客增加时，谁获得补贴、谁承担成本？"],
  ["S5-B","政策路径对比","宏观经济","data","observatory","让两组从同一起点出发，比较销量与利润差。"],
  ["D-01","消费数据挖掘","数据分析","data","academy","给 240 位模拟顾客分群，对照算法的判断。"],
  ["D-02","平台经济与抽佣","平台经济","data","grocery","调节平台佣金，寻找商户与平台的利益平衡。"],
  ["D-04","经济仪表盘","数据分析","data","observatory","选择经营指标，检验相关性并打印分析报告。"],
].map(([code,title,discipline,engine,building,intro])=>({code,title,discipline,engine,building,intro}));
export type Topic = typeof topics[number];
type Field = { key:string; label:string; min:number; max:number; step:number; value:number; options?:string[] };
type Table = {headings:string[];rows:(number|string)[][]};
type Decision = Record<string,number>;
type Sheet=Table & {title:string;note:string};
type Archive = {course?:Course;run?:Run;verdict?:string;hypothesis?:string;links?:string[];frozen?:string;recipe?:string;fields?:Field[];number:number; closed:string; source:string; choice:Decision; reason:string; review?:string; reward?:number;
  outcome?:string; result:Table & {evidence?:Sheet;transmission?:Sheet;analysis?:Analysis; estimate:string; finding:string; passed:boolean; correlations?:(number|null)[][]}};
type Packet = Table & {course?:Course;run?:Run;scope?:string;recipe?:string; frozen:string; status:"open"|"closed"; number:number; wallet:Wallet; fields:Field[]; history:Archive[]; source:string;
  revenue?:[number,number][]; lesson:string; goal:string; question:string; links:string[]};

function DataTable({data}:{data:Table}) {
  const [offset,setOffset]=useState(0);
  return <div className="jj-table"><VizView viz={{kind:"table",columns:data.headings, rows:data.rows.slice(offset,offset+12)}}/>
    {data.rows.length>12 && <div className="jj-section"><button type="button" className="sj-link" disabled={!offset} onClick={()=>setOffset(offset-12)}>上一页</button>
      <small>{offset+1}–{Math.min(data.rows.length,offset+12)} / {data.rows.length}</small>
      <button type="button" className="sj-link" disabled={offset+12>=data.rows.length} onClick={()=>setOffset(offset+12)}>下一页</button></div>}</div>;
}

function Correlations({labels, grid,method}:{method?:number;labels:string[]; grid:(number|null)[][]}) {
  return <figure className="sj-viz jj-corr"><figcaption>相关性矩阵 · {method?"Spearman ρ":"Pearson r"}</figcaption>
    <table><thead><tr><th scope="col">指标</th>{labels.map(x=><th key={x} scope="col">{x}</th>)}</tr></thead>
      <tbody>{grid.map((row,i)=><tr key={labels[i]}><th scope="row">{labels[i]}</th>{row.map((v,j)=>{
        const color = v===null ? undefined : `rgba(${v<0?"192,109,42":"39,111,86"},${Math.abs(v)*.28})`;
        return <td key={labels[j]} style={{backgroundColor:color}}>{v===null?"—":v.toFixed(2)}</td>;
      })}</tr>)}</tbody>
    </table><small>绿色为正，棕色为负。无变异用 — 表示。</small>
  </figure>;
}

const assumptions:Record<string,string[]>={
  "S2-A":["拿铁最敏感","美式最敏感","单品最敏感"],
  "S2-B":["券带来主要增量","可能是节庆自然客流","需先剔除老客重复购买"],
  "S2-C":["自有留存更稳","银行分期更稳","供应商账期更稳"],
  "S2-D":["差额主要来自存货","差额主要来自还款","差额主要来自赊购"],
  "S3-A":["建议足额","建议减额","先复核现金流"],
  "S3-D":["首要风险是重复质押","首要风险是汇率","首要风险是回款延迟"],
  "S3-B":["紧缩后风险即刻下降","风险可能滞后上升","风险不变"],
  "S4-A":["现货更稳","远期节约成本","先查缺货成本"],
  "S4-B":["短途更划算","长途减损更多","保险决定净收益"],
  "S5-A":["补贴更利于消费","税率主导客流","融资成本更重要"],
  "S5-B":["居民净受益","门店承压","财政可能净支出"],
  "D-01":["营收接近上周","趋势比持平更准","可能有隔周波动"],
  "D-02":["提佣会提高收入","提佣可能挤出商户","客群规模更重要"],
  "D-04":["价格与销量反向","价格与销量同向","售罄会掩盖相关性"],
};
function Trends({data,code,d}:{data:Packet;code:string;d:Decision}) {
  const [period,choose]=useState(0);
  const [grain,aggregate]=useState(1);
  if(code==="D-01" && data.revenue){
    const weeks=data.revenue.slice(-d.window);
    const bins=weeks.filter((_,i)=>i%grain===0).map((_,i)=>weeks.slice(i*grain,(i+1)*grain));
    const series=bins.map(rows=>rows.reduce((s,r)=>s+r[1],0)/rows.length);
    const average=series.reduce((s,x)=>s+x,0)/series.length;
    return <><label>探索粒度　<select value={grain} onChange={e=>aggregate(+e.target.value)}><option value="1">每周</option><option value="2">两周一组取均值</option></select></label>
      <VizView viz={{kind:"lines",title:"历史销售额 · 按轮次",x:bins.map(rows=>rows.map(r=>r[0]).join("–")),series:[{name:"销售额",values:series}]}}/>
      <p>组均值的平均 {average.toFixed(2)}，组间标准差 {Math.sqrt(series.reduce((s,x)=>s+(x-average)**2,0)/series.length).toFixed(2)}，范围 {Math.min(...series).toFixed(2)}–{Math.max(...series).toFixed(2)}。仅作探索，末组按实际周数，模型始终按周预测。</p></>;
  }
  if(code==="S2-A" && data.headings.length>4) return <VizView viz={{kind:"lines",title:"历史销量 · 杯",x:data.headings.slice(3),series:data.rows.map(row=>({name:String(row[0]),values:row.slice(3).map(Number)}))}}/>;
  if(code==="D-02") return <VizView viz={{kind:"lines",title:"佣金率 % · 各曲线峰值归一为 100",x:data.rows.map(r=>Number(r[0])%5===0?String(r[0]):""),series:[1,2,3].map(i=>({name:data.headings[i], values:data.rows.map(r=>100*Number(r[i])/Math.max(...data.rows.map(x=>Number(x[i]))))}))}}/>;
  if(data.headings[0]!=="轮次" || data.rows.length<2) return null;
  const series=code==="D-04"?[d.m0+1,d.m1+1,d.m2+1]:[2];
  const grid=data.status==="closed" && data.history[0]?.result.correlations;
  return <div className={code==="D-04"?"jj-graphs":""}>
    {Array.from(new Set(series)).map(i=><VizView key={i} viz={{kind:"lines",title:data.headings[i]+" · 按轮次",
      x:data.rows.map(r=>String(r[0])),series:[{name:data.headings[i], values:data.rows.map(r=>Number(r[i]))}]}}/>)}
    {code==="D-04"&&<div className="zy-inset"><label>追溯异常周　<select aria-label="追溯异常周" value={period} onChange={e=>choose(+e.target.value)}>{data.rows.map((r,i)=><option value={i} key={i}>第 {r[0]} 周</option>)}</select></label>
      {series.map((col,i)=><p key={i}>{data.headings[col]}：{data.rows[period][col]}{period>0&&`，较前周变化 ${(Number(data.rows[period][col])-Number(data.rows[period-1][col])).toFixed(2)}`}</p>)}<small>仅筛选核对周，不更改全样本相关矩阵。</small></div>}
    {grid && <Correlations method={d.method} labels={series.map(i=>data.headings[i])} grid={grid}/>}
  </div>;
}

function BusinessTools({code,d,rows,change}:{code:string;d:Decision;rows:Table["rows"];change:(v:Decision)=>void}) {
  if(code==="S2-B"){
    const used=d.voucher+d.leaflet+d.school;
    return <section className="zy-inset sd-budget"><h2>分配营销预算</h2>
      <p>可用 200 · {Number.isFinite(used)?used>200?`超支 ${used-200}`:`剩余 ${200-used}`:"请填完三项"} 小镇币</p>
      <progress value={Number.isFinite(used)?Math.max(0,Math.min(200,used)):0} max={200} aria-label="已用营销预算"/>
      <div className="jj-choices">{[[120,40,40],[50,100,50],[40,40,120]].map(([voucher,leaflet,school],i)=><button type="button" key={i}
        onClick={()=>change({...d,voucher,leaflet,school})}>{["会员优先","集市优先","联名优先"][i]}</button>)}</div>
      <small>任选起点，再用滑块调整。对照新增订单与每多投入 10 的回报，别把节庆客流算作投放效果。</small>
    </section>;
  }
  if(code==="S3-D")return <section className="sd-docs"><h2>选择送审原件</h2><p>先核对购销两端的金额与质押登记，同一应收不得重复融资。</p>
    {rows.map(([id,claim,due,used],i)=><button type="button" key={id} aria-pressed={i===d.doc} onClick={()=>change({...d,doc:i})}>
      <b>凭证 {id}</b><span>应收 {claim} · 对方应付 {due}</span><small>已质押：{used}</small></button>)}
  </section>;
  if(code==="S4-B")return <section className="zy-inset sd-trade"><h2>从港口到交割</h2>
    <ol><li><b>装船</b><p>{d.trade?"交接给客户，运价减 15%":"承运人接货并承担风险"}</p></li>
      <li><b>{d.route?"远路 · 2 轮":"近路 · 1 轮"}</b><p>{d.trade?"货损由买方承担":d.insured?"承运人投保":"承运人自担货损"}</p></li>
      <li><b>{d.term?"30 天后收款":"当场收款"}</b><p>{d.currency&&d.term?(d.hedge?"锁汇支付 1% 成本":"浮动汇率敞口"):"无外币账期敞口"}</p></li></ol>
    <small>显示顺利到货的计划。实际遇险可能延误；本次不会提前披露到期汇率。</small></section>;
  return null;
}

function EvidenceSheet({value}:{value:Sheet}) {
  return <section className="zy-inset"><VizView viz={{kind:"table",title:value.title,columns:value.headings,rows:value.rows}}/><p>{value.note}</p></section>;
}

function Report({entry,fields}:{entry:Archive;fields:Field[]}) {
  return <div className="jj-report"><small>第 {entry.number} 次 · {entry.source} · 已封存 {new Date(entry.closed).toLocaleString("zh-CN")}</small>
    {entry.course&&<strong>委托 {entry.course.cycle} · {depths[entry.course.depth]}</strong>}
    {entry.run&&<RunRecord proof={entry.run} verdict={entry.verdict}/>}
    <h2>{entry.result.passed?"本次达标":"还需复核"}</h2><p>我的判断：{entry.reason}</p>
    {entry.hypothesis&&<p>试算前的假设：{entry.hypothesis}。对照结果，哪些假设需要推翻？</p>}
    {entry.result.headings[0]==="路径"&&<VizView viz={{kind:"lines",title:"政策对照 · 成交量",x:["首期","第二期"],series:["A","B"].map(label=>({name:label==="A"?"提交政策":"不干预",values:entry.result.rows.filter(r=>r[0]===label).map(r=>Number(r[2]))}))}}/>}
    <details><summary>查看决策单</summary>{(entry.fields??fields).filter(f=>entry.choice[f.key]!==undefined).map(f=><div key={f.key} className="jj-line"><span>{f.label}</span><b>{f.options?.[entry.choice[f.key]]??entry.choice[f.key]}</b></div>)}</details>
    {!(entry.course?.depth==="basic"&&entry.result.analysis)&&<DataTable data={entry.result}/>}<p>{entry.result.finding}</p>
    {entry.links&&<details><summary>回查引用与冻结时间</summary><small>{entry.frozen&&new Date(entry.frozen).toLocaleString("zh-CN")}</small>{entry.links.map(s=><p key={s}>{evidenceTime(s)}</p>)}</details>}
    {entry.result.evidence&&<EvidenceSheet value={entry.result.evidence}/>}
    {entry.result.transmission&&<EvidenceSheet value={entry.result.transmission}/>}
    {entry.recipe&&<details className="zy-analysis"><summary>本次封存的 Python 与原始输入</summary><pre>{scriptText(entry.recipe,entry.choice)}</pre></details>}
    {entry.result.analysis&&<AnalysisResult a={entry.result.analysis} basic={entry.course?.depth==="basic"}/> }
    {entry.outcome && <p className="jj-replay">{entry.outcome}</p>}
    {entry.review&&<p><b>我的修正：</b>{entry.review}</p>}
  </div>;
}

function Worksheet({topic,data,apply}:{topic:Topic;data:Packet;apply:(v:Packet)=>void}) {
  const draft=useDraftKey(`${topic.code}:${data.number}:${data.frozen}:${data.status}`);
  const mode=data.course?.depth;
  const modeled=mode==="professional"||mode==="python";
  const {state}=useLocation();
  const requested=topic.code==="D-01"&&isDepth(state?.retakeDepth)&&state.retakeCycle===data.course?.cycle?state.retakeDepth:undefined;
  const [nextMode,pick]=useState<Depth>(requested??mode??"basic");
  const [dirty,mark]=useDraft(draft+":dirty",false);
  const [proof,record]=useState<Run|undefined>(dirty?undefined:data.run);
  const [verdict,decide]=useDraft(draft+":verdict","");
  const [matrix,setMatrix]=useState<MatrixTest>();
  const [d,change,clear]=useDraft<Decision>(draft+":"+data.fields.map(f=>f.key).join(","),Object.fromEntries(data.fields.map(f=>{
    const saved=data.run?.params[f.key];
    return [f.key,typeof saved==="number"?saved:f.value];
  })));
  const [hypothesis,predict]=useDraft(draft+":hypothesis",data.run?.hypothesis??"");
  const [dataset,chooseData]=useState("auto");
  const [text,write,clearText]=useDraft(draft+":text","");
  const [sheet,setSheet]=useState<Sheet>();
  const [channel,setChannel]=useState<Sheet>();
  const [analysis,setAnalysis]=useState<Analysis>();
  const [comparison,compare]=useState<(string|number)[][]>();
  const blocked=modeled&&(!proof||!verdict);
  const [estimate,show]=useState("");
  const [error,warn]=useState("");
  const [busy,wait]=useState(false);
  const [archive,toggle]=useState(false);
  const open=data.status==="open";
  const current=data.history[0];
  const next=!open && !!current.review;
  const restart=next&&topic.code==="D-01";
  const [retake,reopen]=useState(restart&&!!requested);
  const path=`work/${topic.code}`;
  useEffect(()=>{
    if(restart&&retake)document.querySelector(".sd-retake")?.scrollIntoView({block:"start"});
  },[restart,retake]);
  useEffect(()=>{
    if(!open||!hypothesis||(modeled&&!proof))return;
    const ac=new AbortController();
    show("");setAnalysis(undefined);setSheet(undefined);setChannel(undefined);compare(undefined);
    const t=setTimeout(()=>void exchange<{estimate:string;analysis?:Analysis;dashboard?:MatrixTest;evidence?:Sheet;transmission?:Sheet;comparison?:(string|number)[][]}>(path,{step:"preview",number:data.number,choice:d},ac.signal)
      .then(r=>{if(!ac.signal.aborted){show(r.estimate);setMatrix(r.dashboard);setAnalysis(r.analysis);setSheet(r.evidence);setChannel(r.transmission);compare(r.comparison);warn("");}})
      .catch(e=>{if(!ac.signal.aborted) warn(e.message);}),225);
    return ()=>{clearTimeout(t);ac.abort();};
  },[d,open,path,data.number,modeled,proof,hypothesis]);
  function invalidate(){
    mark(true);record(undefined);decide("");show("");setAnalysis(undefined);setMatrix(undefined);warn("");
  }
  async function calculate(choice:Decision){
    if(busy)return;
    invalidate();wait(true);
    try{
      const result=await exchange<{run:Run}>(path,{step:"run",number:data.number,hypothesis,choice});
      change(choice);record(result.run);mark(false);
    }catch(e){warn((e as Error).message);}finally{wait(false);}
  }
  async function submit(event:FormEvent) {
    event.preventDefault(); if((restart&&!retake)||busy||(open&&(blocked||!estimate||!hypothesis)))return;
    wait(true); warn("");
    try {
      const packet=await exchange<Packet>(path,{step:open?"seal":next?"next":"review",number:data.number,choice:open?d:{},reason:text,hypothesis:open?hypothesis:"",verdict:open&&modeled?verdict:undefined,depth:next&&topic.code==="D-01"?nextMode:undefined,dataset:next?dataset:"auto"});
      clear();clearText();apply(packet); window.scrollTo(0,0);
    } catch(e) {warn((e as Error).message);} finally {wait(false);}
  }
  function update(key:string,value:number){
    warn("");show("");
    const next={...d,[key]:value};
    if(topic.code==="S4-B"){
      if(next.trade)next.insured=0;
      if(!(next.currency&&next.term))next.hedge=0;
    }
    change(next);
  }
  return <div className="jj-desk jj-work">
    <div className="jj-nav"><TrackBack code={topic.code}/><WalletButton wallet={data.wallet}/>
      <Link replace className="sj-link" to="/shijian?view=progress" state={state}>我的学习档案</Link>
      <button className="sj-link" onClick={()=>toggle(!archive)}><BookOpen size={15}/>{archive?"返回本轮":`认知档案 · ${data.history.length}`}</button>
      {!open&&<button className="sj-link" onClick={()=>window.print()}><Printer size={15}/>打印 / 存为 PDF</button>}
    </div>
    <header className="jj-title"><div><small>{topic.code}　/　{topic.discipline} · 项目决策</small><h1>{topic.title}</h1><p>第 {data.number} 次　·　不写入正式市场</p></div><img src="/portal-assets/homepage/assets/tunnel/card-07-town.svg" data-building={topic.building} alt=""/></header>
    {data.course&&<DepthLine course={data.course} stage={topic.code==="D-01"?0:2}/>}
    <DecisionDesk code={open&&!archive?topic.code:undefined} history={()=>{toggle(true);window.scrollTo(0,0);}} busy={busy}>
    {archive?<section className="jj-archive">{!data.history.length&&<p>提交决策后，可以在这里回看原始判断和修正计划。</p>}
      {data.history.map(h=><details className="jj-paper" key={h.number}><summary>第 {h.number} 次 · {h.course&&`${depths[h.course.depth]} · `}{h.review?(h.result.passed?"已达标":"建议重练"):"待复盘"} · {h.source} · {Object.entries(h.choice).slice(0,2).map(([k,v])=>{const f=(h.fields??data.fields).find(it=>it.key===k);return `${f?.label??k} ${f?.options?.[v]??v}`;}).join(" / ")}</summary><Report entry={h} fields={data.fields}/></details>)}</section>:
      <div className={open?"jj-columns":"jj-archive"}>
        <section className="jj-paper jj-report"><h2>{data.question}</h2><small>资料基线：{data.source} · {data.scope} {new Date(data.frozen).toLocaleString("zh-CN")} 固定</small><details open={!mode}><summary>方法与口径</summary><p>{data.lesson}</p></details>
          <p className="jj-replay"><b>达标条件：</b>{data.goal}</p>
          {mode&&data.links.length>1?<details><summary>本案引用与实绩口径 · {data.links.length} 条</summary>{data.links.map(x=><p key={x}>{evidenceTime(x)}</p>)}</details>:data.links.map(x=><p className="jj-replay" key={x}>{evidenceTime(x)}</p>)}
          {!mode&&<Trends data={data} code={topic.code} d={open?d:current.choice}/>}
          {open&&!hypothesis&&<section className="jj-replay zy-pre"><strong>先选一个待验证的假设</strong><p>选完才试算，不按初判给分。请在判断依据中解释证据与局限。</p>
          <div className="jj-choices">{assumptions[topic.code].map(h=><button type="button" key={h} onClick={()=>predict(h)}>{h}</button>)}</div></section>}
          {open&&hypothesis&&<p><b>事前假设：</b>{hypothesis}。保留初判，再用数据检验。</p>}
          {open&&hypothesis&&mode&&<AnalysisDesk d={d} fields={data.fields} mode={mode} change={change} proof={proof} code={topic.code}
            run={v=>void calculate(v)} draft={draft} busy={busy} invalidate={invalidate}/>}
          {open&&mode&&error&&<p className="jj-risk" role="alert">{error}</p>}
          {mode&&<Trends data={data} code={topic.code} d={open?d:current.choice}/>}
          {open&&matrix&&<VizView viz={{kind:"table",title:"检验窗口与全期基准 · — 表示无变异",columns:["对照指标","本次检验","全期 Pearson"],
            rows:[1,2].map(i=>[data.headings[d["m"+i]+1],matrix.correlations[0][i]?.toFixed(3)??"—",matrix.baseline[0][i]?.toFixed(3)??"—"])}}/>}
          {analysis&&<div className="zy-analysis"><AnalysisResult a={analysis} basic={mode==="basic"}/></div>}
          {open&&hypothesis&&<BusinessTools code={topic.code} rows={data.rows} d={d} change={value=>{show("");change(value);}}/>}
          {sheet&&topic.code==="S4-A"&&<VizView viz={{kind:"lines",title:"交货窗口 · 哪一期会断供？（公斤）",x:sheet.rows.map(r=>String(r[0])),series:[{name:"到货",values:sheet.rows.map(r=>Number(r[2]))},{name:"欠交",values:sheet.rows.map(r=>Number(r[4]))},{name:"结存",values:sheet.rows.map(r=>Number(r[5]))}]}}/>}
          {comparison&&topic.code==="S2-C"&&<VizView viz={{kind:"bars",title:"前四期最大现金缺口 · 计划不入账",items:comparison.map(r=>({label:String(r[0]),value:Number(r[2])}))}}/>}
          {comparison&&topic.code==="S3-B"&&<VizView viz={{kind:"lines",title:"支行风险路径 %",x:["首期","第二期","第三期"],series:[{name:"风险代理",values:comparison.slice(0,3).map(r=>Number(r[5]))}]}}/>}
          {comparison&&topic.code==="S5-A"&&<VizView viz={{kind:"table",title:"管理处试跑 · 同一游客冲击",columns:["期次","销量","实付","补贴","税收","财政净收","利润","额度"],rows:comparison}}/>}
          {sheet&&<EvidenceSheet value={sheet}/>}
          {channel&&<EvidenceSheet value={channel}/>}
          {open&&topic.code==="S3-D"&&hypothesis?null:mode?<details><summary>查看原始数据 · {data.rows.length} 行</summary><DataTable data={data}/></details>:topic.code!=="S2-D"||!open?<DataTable data={data}/>:<p>请在「我的决策」中逐笔配对借贷科目。现付、赊购和利息要分别核验。</p>}
        </section>
        <form className="jj-paper jj-predict" onSubmit={submit}>
          {open?<><h2>{mode?"向苏晴提交判断":"我的决策"}</h2>
          {mode&&<p>{!hypothesis?"先提出假设，再用资料验证。":modeled&&!proof?"先运行模型对照，再提交本次结论。":modeled?"用运行结果说明你的判断，不按文字关键词打分。":"根据图中变化作出业务判断，不用写代码。"}</p>}
          {modeled&&proof&&<Verdict value={verdict} set={decide}/>}
          {topic.code==="S3-D"&&<p>送审：{data.rows[d.doc][0]}。在原件区选择要核准的单据。</p>}
          {topic.code==="S2-D"?<div className="zy-pairs">{data.rows.map(([name,value],i)=><fieldset key={i}><legend>凭证 {i+1} · {name}　{value}</legend>
            <div className="zy-fields">{data.fields.slice(i*2,i*2+2).map((field,k)=><label key={field.key}>{k?"贷方":"借方"}<select aria-label={field.label} value={d[field.key]} onChange={e=>update(field.key,+e.target.value)}>{field.options?.map((t,j)=><option value={j} key={t}>{t}</option>)}</select></label>)}</div></fieldset>)}</div>:data.fields.filter(f=>(!mode||businessFields.includes(f.key))&&!(topic.code==="S3-D"&&f.key==="doc")).map(f=>{
            const range=(!f.options && f.max<=200 && f.step>=.5);
            return f.options?<label key={f.key}>{f.label}<select value={d[f.key]} disabled={topic.code==="S4-B"&&((f.key==="insured"&&!!d.trade)||(f.key==="hedge"&&!(d.currency&&d.term)))} onChange={e=>update(f.key,Number(e.target.value))}>
              {f.options.map((x,i)=><option key={x} value={i}>{x}</option>)}</select></label>:
              <div key={f.key}><label>{f.label}<input required type="number" step={f.step} min={f.min} max={f.max} value={Number.isFinite(d[f.key])?d[f.key]:""} onChange={e=>update(f.key,e.target.valueAsNumber)}/></label>
                {range && <input aria-label={f.label+"滑块"} className="jj-knob" type="range" step={f.step} min={f.min} max={f.max} value={Number.isFinite(d[f.key])?d[f.key]:f.min} onChange={e=>update(f.key,e.target.valueAsNumber)}/>}</div>;
          })}<div className="jj-replay" aria-live="polite"><b>试算 · 未封存</b><small>　允许本地存储时在本标签留稿</small><p>{!hypothesis?"先选择待验证的假设。":(mode==="basic"&&analysis?`按${analysis.selected}预计 ${analysis.prediction} 小镇币。比较图中各方法的偏差，再估计下一轮。`:estimate)||(error?"请先调整输入。":modeled&&!proof?"等待运行对照。":"正在试算…")}</p></div></>:<Report entry={current} fields={data.fields}/>}
          {!next&&<><b>{open?"判断依据":"复盘与修正"}</b><textarea required rows={3} minLength={4} maxLength={500} aria-label={open?"判断依据":"修正计划"} placeholder={open?(mode==="basic"?(topic.code==="D-01"?"哪些人值得留住？用图中的变化解释建议。":"哪一周发生异常？用指标变化向店长解释。"):topic.code==="D-01"?"解释清洗口径、客群命名、模型误差与经营建议。":"根据哪些数字作出选择？"):topic.code==="D-02"||topic.code==="D-04"?"写下修正计划和一条政策建议，可供政策沙盘引用。":"结果与预期有何不同？下次怎样调整？"} value={text} onChange={e=>write(e.target.value)}/></>}
          {restart&&!retake&&<button type="button" className="sj-link" onClick={()=>reopen(true)}>重做本环 · 另开委托</button>}
          {restart&&retake&&<section className="sd-retake"><h2>新委托</h2>
            <p>新委托将从第一章开始，后续两章也要重新完成。原报告和决策保留在档案中，不计入新进度。</p>
            <DepthPicker value={nextMode} set={pick}/>
          </section>}
          {next&&((restart&&retake)||(topic.code==="D-04"&&!mode))&&<label>新一份数据来源<select value={dataset} onChange={e=>chooseData(e.target.value)}><option value="auto">本人优先，不足用样本</option>{topic.code==="D-01"&&<option value="same">沿用原快照，对照不同方法</option>}<option value="formal">只用本人正式经营</option><option value="teaching">仅规则代理教学样本</option></select></label>}
          {error&&(!mode||!open)&&<p className="jj-risk" role="alert">{error}</p>}
          {restart&&retake&&<button type="button" className="sj-link" disabled={busy} onClick={()=>reopen(false)}>取消，继续当前委托</button>}
          {(!restart||retake)&&<button type="submit" className="bx-btn" data-kind={next?"ghost":"primary"} disabled={busy||(open&&(blocked||!estimate))||(!next&&text.trim().length<4)}>{open?"封存决策并核对":restart?`确认新委托 · ${depths[nextMode]}`:next?"重做本环":"归档修正计划"}<ArrowRight size={16}/></button>}
        </form>
      </div>}
    </DecisionDesk>
    {!archive && next && !retake && <NextStage code={topic.code}/>}
  </div>;
}

export default function TopicPage({topic}:{topic:Topic}) {
  const {user}=useSession();
  const client=useQueryClient();
  const source=useContext(InitialSource);
  const [dataset,choose]=useState(source.code===topic.code?source.dataset:"auto");
  const depth=source.code===topic.code?source.depth:undefined;
  const key=["town-work",user?.id,topic.code,dataset,depth];
  const query=useQuery({queryKey:key,gcTime:0,...practiceRead,refetchOnWindowFocus:false,
    queryFn:({signal})=>exchange<Packet>(`work/${topic.code}`,{dataset,depth},signal)});
  const data=query.data;
  if(data) return <Worksheet topic={topic} data={data} apply={packet=>client.setQueryData(key,packet)} key={data.number+data.status}/>;
  return <div className="jj-desk"><TrackBack code={topic.code}/>
    {query.error ? <p role="alert">{query.error.message} {dataset==="formal"&&<button className="sj-link" onClick={()=>choose("teaching")}>改用教学副本</button>} <button className="sj-link" onClick={()=>void query.refetch()}>重新读取资料</button></p> : "正在核对本期资料…"}
  </div>;
}
