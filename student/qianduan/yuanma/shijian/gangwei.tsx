import { useDraft, useDraftKey } from "./caogao";
import { practiceRead } from "./chuangkou";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, BookOpen, Check, Save } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useSession } from "@/yingyong/huihua";
import { exchange } from "./shichang";
import { Portrait, scenes, type Job } from "./changnei";
import { VizView } from "./tubiao";

const week = Array.from("一二三四五六日", d=>"周"+d);
const sum = (ns:number[])=>ns.reduce((x,y)=>x+y,0);
const signed = (v:number)=> (v>0?"+":"") + Number(v.toFixed(2));
type Shift = {orders:number[];staff:number[];accept:boolean};
type ShiftCase = {store:string;guest:string;first:string;weeks:number[][];dates:string[];day:number;
  booking:number;price:number;cost:number;wage:number;cap:number;deal:number;penalty:number};
type ShiftResult = {note:string;profit:number;baseline:number;other:number;days:{walk:number;group:number;sold:number;
  served:number;waste:number;stockout:number;queue:number;profit:number}[]};
type Risk = {threshold:number;audit:number;objective:"cash"|"relationship"};
type RiskCase = {base:number;signed:boolean;objective:Risk["objective"];stress:number;auc:number;
  audits:{title:string;cost:number;cut:number}[];curve:{approved:number;bad:number;tn:number;tp:number;fp:number;profit:number;loss:number;gain:number;opportunity:number}[]};
type Metric = {approved:number;bad:number;missed:number;threshold:number;value:number;cash:number;loss:number;cost:number;opportunity:number};
type RiskResult = {note:string;selected:Metric;baseline:Metric;other:Metric;best:Metric};
type Task = {number:number;latest:number;reason?:string} & (
  {case:ShiftCase;choice?:Shift;result?:ShiftResult} | {case:RiskCase;choice?:Risk;result?:RiskResult});
const isShift = (x:Task):x is Extract<Task,{case:ShiftCase}> => "weeks" in x.case;

function schedule(c:ShiftCase, count:number, accept:boolean):Shift {
  const orders=week.map((_,i)=>Math.min(600, Math.round(sum(c.weeks.slice(-count).map(w=>w[i]))/count)
    + (accept && i===c.day ? c.booking:0)));
  return {orders,staff:orders.map(v=>Math.max(1,Math.min(6,Math.ceil(v/c.cap)))),accept};
}
function Sales({c}:{c:ShiftCase}) {
  const [lag,setLag]=useState(7);
  const all=c.weeks.flat(), min=Math.min(...all), max=Math.max(...all);
  const heat = (v:number) => (v-min)/(max-min||1);
  const mae=sum(all.slice(14).map((v,i)=>Math.abs(v-all[i+14-lag])))/42;
  return <>
    <h2>八周小票 · {c.store}</h2>
    <p>从 {c.first} 开始，主要顾客是{c.guest}。色块越深，售出的杯数越多。零杯日也计入均值。</p>
    <table className="cn-heat"><thead><tr><th>周次</th>{week.map(d=><th key={d}>{d}</th>)}</tr></thead>
      <tbody>{c.weeks.map((w,i)=><tr key={i}><th>{i+1}</th>{w.map((n,j)=><td key={j} style={{background:`rgba(21,86,64,${.06+.94*heat(n)})`,color:heat(n)>.59?"#fff":"#0c2019"}}>{n}</td>)}</tr>)}</tbody></table>
    <label className="jj-slider"><span>参照几天前的小票？</span><output>{lag} 天</output>
      <input type="range" aria-label="对照滞后天数" min={1} max={14} value={lag} onChange={e=>setLag(+e.target.value)}/></label>
    <VizView viz={{kind:"lines", title:"最近一周 · 杯", x:week,series:[{name:"实售",values:all.slice(-7)},
      {name:`${lag} 天前`,values:all.slice(-7-lag,-lag)}]}}/>
    <p>固定比较最后 42 天，平均每天相差 <b>{mae.toFixed(1)} 杯</b>。试试把滞后从 1 天改成 7 天，哪一种更适合估算周末？</p>
  </>;
}
function Roster({c,x,update}:{c:ShiftCase;x:Shift;update:(x:Shift)=>void}) {
  const edit=(key:"staff"|"orders",i:number,v:number)=>update({...x,[key]:x[key].map((n,j)=>j===i?v:n)});
  const cost=sum(x.orders)*c.cost+sum(x.staff)*c.wage;
  return <>
    <h2>七天班表 · {c.dates[0]} 起</h2>
    <p>初始草案按最近四周同日均值加团购生成。切换接单只改变承诺，不会自动改表。</p>
    <div className="jj-choices">{[true,false].map(t=><button type="button" key={String(t)} aria-pressed={x.accept===t} onClick={()=>update({...x,accept:t})}>{t?`接下 ${c.booking} 杯团购`:"只接散客"}</button>)}</div>
    <div className="jj-actions">{[1,4,8].map(n=><button className="sj-link" key={n} onClick={()=>update(schedule(c,n,x.accept))}>{n===1?"按上周同日填表":`按 ${n} 周均值填表`}</button>)}</div>
    <small>填表会替换七天草案；接单时额外备足团购，人数按备货量向上取整。</small>
    <div className="cn-scroll"><table className="cn-table"><thead><tr><th>日期</th><th>上周</th><th>备货 / 杯</th><th>人手</th><th>产能</th></tr></thead>
      <tbody>{week.map((d,i)=><tr key={d} data-mark={i===c.day && x.accept || undefined}>
        <th>{d}{c.day===i&&x.accept?" · 团":""}</th><td>{c.weeks[7][i]}</td>
        <td><input aria-label={d+"备货"} type="number" min="0" max="600" value={Number.isFinite(x.orders[i])?x.orders[i]:""} onChange={e=>edit("orders",i,e.target.valueAsNumber)}/></td>
        <td><select aria-label={d+"人手"} value={x.staff[i]} onChange={e=>edit("staff",i,+e.target.value)}>{[1,2,3,4,5,6].map(n=><option key={n}>{n}</option>)}</select></td>
        <td className={x.orders[i]>x.staff[i]*c.cap?"jj-risk":""}>{x.staff[i]*c.cap}</td>
      </tr>)}</tbody></table></div>
    <p>计划成本 <b>{Number.isFinite(cost)?cost.toLocaleString():"—"} 元</b> · {sum(x.staff)} 人次。{x.orders.some((n,i)=>n>x.staff[i]*c.cap)?"有些天的备货超过产能，红色数字标出了瓶颈。":"每日备货须为 0 至 600 杯的整数。"}</p>
  </>;
}
function ShiftReport({r,x,c}:{r:ShiftResult;x:Shift;c:ShiftCase}) {
  return <>
    <h2>一周回放 · {x.accept?"接下团购":"只接散客"}</h2>
    <p>本周利润 <b>{r.profit.toLocaleString()} 元</b>。若只把决定改为{x.accept?"拒单":"接单"}，其他安排不变，利润为 {r.other} 元。</p>
    <p>林晓按上周同日的销量备货，按备货配足人手、不接团购，利润 {r.baseline} 元。你的方案与她相差 <b>{signed(r.profit-r.baseline)} 元</b>。</p>
    <div className="cn-scroll"><table className="cn-table cn-ledger"><thead><tr>{["日期","备货","人手","散客","团购履约","实售","报废","排队流失","缺料流失","利润 / 元"].map(h=><th key={h}>{h}</th>)}</tr></thead>
      <tbody>{r.days.map((d,i)=><tr key={i} data-mark={i===c.day||undefined}><th>{week[i]}</th><td>{x.orders[i]}</td><td>{x.staff[i]}</td><td>{d.walk}</td><td>{d.group?`${d.served}/${d.group}`:"—"}</td><td>{d.sold}</td><td>{d.waste}</td><td>{d.queue}</td><td>{d.stockout}</td><td>{d.profit}</td></tr>)}</tbody></table></div>
    <small>先看人手能接多少杯，再检查原料。排队流失和缺料流失不重复计算。</small>
  </>;
}

function Threshold({c,x,update,edit}:{c:RiskCase;x:Risk;update:(x:Risk)=>void;edit:boolean}) {
  const m=c.curve[x.threshold-1];
  const marks = [1,5,10,15,20,25,30,35,40];
  return <>
    <h2>{edit?"签发回访方案":"错拒与违约 · 300 笔验证样本"}</h2>
    <p>{c.signed?"沿用开局时本人柜台已签政策":"未签柜台政策，采用教学基准"}：阈值 {c.base}% · {c.objective==="cash"?"现金收益":"客户关系"}。模型区分度 AUC {c.auc}。</p>
    {!edit && <VizView viz={{kind:"lines",title:"阈值 % 对两类错误的影响（笔）",x:marks.map(String),series:[{name:"错拒正常户",values:marks.map(t=>c.curve[t-1].fp)},{name:"放行违约户",values:marks.map(t=>c.curve[t-1].bad)}]}}/>}
    <label className="jj-slider">通过阈值<output>{x.threshold}%</output><input type="range" aria-label="复核通过阈值" min={1} max={40} value={x.threshold} onChange={e=>update({...x,threshold:+e.target.value})}/></label>
    <div className="cn-scroll"><table className="cn-table"><thead><tr><th>判断 / 实际</th><th>正常还款</th><th>发生违约</th></tr></thead>
      <tbody><tr><th>批准</th><td>{m.tn} 笔</td><td className="jj-risk">{m.bad} 笔 · 放错</td></tr>
      <tr><th>拒绝</th><td className="jj-risk">{m.fp} 笔 · 错拒</td><td>{m.tp} 笔</td></tr></tbody></table></div>
    <p>原始验证集：放款 {m.approved} 笔，利息 {m.gain} 万元，违约损失 {m.loss} 万元，净收益 {m.profit} 万元。错拒客户的机会成本 {m.opportunity} 万元。</p>
    {edit && <>
      <div className="jj-choices"><button aria-pressed={x.objective==="cash"} onClick={()=>update({...x,objective:"cash"})}>现金收益优先</button><button aria-pressed={x.objective==="relationship"} onClick={()=>update({...x,objective:"relationship"})}>客户关系优先</button></div>
      <div className="cn-audits">{c.audits.map((a,i)=><button key={i} aria-pressed={x.audit===i} onClick={()=>update({...x,audit:i})}><b>{a.title}</b><span>{a.cost*10000} 元 / 笔</span><span>减损 {a.cut}%</span></button>)}</div>
      <p>处置开支使损失增加 {c.stress}%。回访覆盖全部批准客户，共需 <b>{(m.approved*c.audits[x.audit].cost).toFixed(2)} 万元</b>。封存后对照原政策及同一阈值不回访的结果。</p>
    </>}
  </>;
}
function RiskReport({r,c,x}:{r:RiskResult;c:RiskCase;x:Risk}) {
  return <>
    <h2>压力复核 · {x.objective==="cash"?"现金收益":"客户关系"}优先</h2>
    <p>处置开支增加 {c.stress}%，选择{c.audits[x.audit].title}。同一阈值下，相比常规处理，回访后的净收益变化 <b>{signed(r.selected.cash-r.other.cash)} 万元</b>。</p>
    <div className="cn-scroll"><table className="cn-table cn-ledger"><thead><tr>{["策略","阈值","批准","违约","错拒","损失","回访费","现金净收益","机会成本","目标值"].map(h=><th key={h}>{h}</th>)}</tr></thead>
      <tbody>{[r.baseline,r.selected,r.other,r.best].map((m,i)=><tr key={i} data-mark={i===1||undefined}><th>{["原基准","我的方案","同阈值常规","样本内最优"][i]}</th><td>{m.threshold}%</td><td>{m.approved}</td><td>{m.bad}</td><td>{m.missed}</td><td>{m.loss}</td><td>{m.cost}</td><td>{m.cash}</td><td>{m.opportunity}</td><td>{m.value}</td></tr>)}</tbody></table></div>
    <small>金额单位：万元。原基准按常规处理；在相同压力与所选目标下比较。最优仅在你的回访方式下遍历 40 档阈值，不能代替新样本检验。</small>
    <p>相比基准，目标值变化 {signed(r.selected.value-r.baseline.value)} 万元。{r.selected.missed>r.baseline.missed?"错拒增加了。若把客户流失也算进去，是否还愿意收紧？":"想进一步减少违约，要放弃多少正常客户？"}</p>
  </>;
}
function Guide({data,step}:{data:Task;step:number}) {
  const shift=isShift(data);
  return <aside className="cn-guide jj-paper">
    <h2><BookOpen size={17}/> 随手讲义</h2>
    <b>{shift?["同一个星期几", "团购要算哪笔账", "区分两种损失"][step]:["模型分数不是审批意见", "回访也要算成本", "验证集不是新客户"][step]}</b>
    {isShift(data)?<>
      <p>往前推 7 天能对齐星期几，但节日、天气和促销可能改变客流。不要直接把历史销量当作真实需求。</p>
      <p>散客每杯 {data.case.price} 元，备货每杯 {data.case.cost} 元。每人每天工资 {data.case.wage} 元，可做 {data.case.cap} 杯。剩料当天报废。</p>
      <p>团购优先出杯，每杯 {data.case.deal} 元。少交一杯赔 {data.case.penalty} 元。注意散客被挤出的机会成本。</p>
      <details><summary>查看计算公式</summary><p>日利润＝团购实交收入＋散客实售收入－全部备料成本－工资－少交赔款。平均绝对误差＝逐日绝对误差之和 ÷ 天数。</p></details>
      <small>回放取自工作台已公开的历史周，用原销量模拟散客需求；团购为另加的情景。不会开启测试集。</small>
    </>:<>
      <p>违约概率不高于阈值就批准。调高门槛数值实际是放宽政策：正常客户更容易通过，风险客户也可能获批。</p>
      <p>现金目标只看利息减去损失和回访费。关系目标再扣掉错拒正常客户损失的利息。</p>
      <details><summary>查看计算公式</summary><p>压力损失＝原损失 ×（1＋处置费用率）×（1－回访减损率）。回访费＝获批笔数 × 每笔费用。回访不改变审批名单。</p></details>
      <small>样本来自柜台的模拟已放款客户，不能代表实际被拒客户。处置开支和回访效果为教学假设，不动测试集与审批记录。</small>
    </>}
  </aside>;
}

type Run = (params:object)=>Promise<Task>;
function Desk({code,data,run}:{code:Job;data:Task;run:Run}) {
  const scene=scenes[code], shift=isShift(data);
  const [page,setPage]=useState(data.choice?1:0);
  const key=useDraftKey(`scene:${code}:${isShift(data)?data.case.store:"bank"}:${data.number}:${!!data.result}`);
  const [reason,setReason]=useDraft(key+":reason",data.reason??"");
  const [panels,show]=useState(()=>({left:innerWidth>800,right:innerWidth>800}));
  function fold(side:"left"|"right"){
    show({...innerWidth<=800?{left:false,right:false}:panels,[side]:!panels[side]});
  }
  const initial:Shift|Risk=data.choice??(isShift(data)?schedule(data.case,4,true):
    {threshold:data.case.base,audit:0,objective:data.case.objective});
  const [plan,setPlan]=useDraft<Shift|Risk>(key,initial);
  const [busy,setBusy]=useState(false),[error,setError]=useState("");
  const [saved,setSaved]=useState(false);
  const step = data.result?2:page;
  const titles=shift?["核对历史客流","签七天班表","核账与交接"]:["辨认两类错误","定阈值和回访","压力测试与交接"];
  const valid=!("orders" in plan)||plan.orders.every(v=>Number.isInteger(v)&&v>=0&&v<=600);
  const dirty=!data.result && (reason!==(data.reason??"")|| JSON.stringify(plan)!==JSON.stringify(initial));
  useEffect(()=>window.scrollTo(0,0),[step,data.number]);
  async function send(action:"save"|"seal"|"next"|"open",number=data.number) {
    if(busy) return;
    if(action==="open" && dirty && !window.confirm("当前草案只保存在本标签。仍要查看历史吗？"))return;
    setError(""); setBusy(true); setSaved(false);
    try {
      await run(action==="save"||action==="seal"?{step:action,number,choice:plan,reason}:{step:action,number});
      if(action==="save")setSaved(true);
    } catch (e) {setError(e instanceof Error?e.message:"未能保存，请重试。");}
    finally {setBusy(false);}
  }
  const update=(x:Shift|Risk)=>{setPlan(x);setSaved(false);};
  return <>
    <header className="cn-title">
      <div><small>{isShift(data)?data.case.store:scene.place}　/　{scene.role}　·　第 {data.number} 份</small><h1>{scene.title}</h1></div>
      {data.latest>1 && <div className="jj-actions">
        {data.number>1 && <button className="sj-link" disabled={busy} onClick={()=>void send("open",data.number-1)}>上一份</button>}
        {data.number<data.latest && <button className="sj-link" disabled={busy} onClick={()=>void send("open",data.number+1)}>下一份</button>}
        {data.number<data.latest-1 && <button className="sj-link" disabled={busy} onClick={()=>void send("open",0)}>回到最新</button>}
      </div>}
    </header>
    <div className="jj-section"><button type="button" className="sj-link" aria-expanded={panels.left} onClick={()=>fold("left")}>{panels.left?"收起任务栏":"展开任务栏"}</button>
      <small>第 {step+1} 步 · {titles[step]}</small><button type="button" className="sj-link" aria-expanded={panels.right} onClick={()=>fold("right")}>{panels.right?"收起讲义":"展开讲义"}</button></div>
    <div className="cn-desk-grid" data-left={panels.left} data-right={panels.right}>
      <nav className="cn-check" aria-label="岗位任务清单">
        {titles.map((name,i)=><button key={i} aria-current={step===i?"step":undefined} disabled={busy || !!data.result || i===2}
          onClick={()=>setPage(i)}><span>{i<step||data.result?<Check size={14}/>:i+1}</span>{name}</button>)}
        <small>独立存档，不计岗位实训成绩。<br/>{data.result?"已封存，可随时回看。":"允许存储时本标签自动留稿。跨设备请暂存方案。"}</small>
      </nav>
      <main className="jj-aside cn-center">
        <section className="cn-letter"><Portrait id={scene.npc}/>
          <div>{isShift(data)?<><b>米娅 · 读书会预订</b><p>{data.case.dates[data.case.day]}（{week[data.case.day]}）要 {data.case.booking} 杯，能按时交齐吗？别忘了门口还有等咖啡的散客。</p></>:
            <><b>苏晴 · 风险复核委托</b><p>催收处置开支预计让损失增加 {data.case.stress}%。如果增加回访，能挽回多少损失？别把本来能还款的客户都挡在门外。</p></>}</div>
        </section>
        <section className="jj-paper cn-work">
          {isShift(data) && "orders" in plan && (data.result?<ShiftReport r={data.result} x={plan} c={data.case}/>:page===0?<Sales c={data.case}/>:<Roster c={data.case} x={plan} update={update}/>)}
          {!isShift(data) && "threshold" in plan && (data.result?<RiskReport r={data.result} x={plan} c={data.case}/>:<Threshold c={data.case} x={plan} edit={page===1} update={update}/>)}
          {data.result?<>
            <div className="cn-note"><b>我的判断</b><p>{data.reason}</p><b>可带回的结论</b><p>{data.result.note}</p><small>仅携带文字，岗位实训数字、评分和余额不变。</small></div>
            <div className="jj-section">
              {data.latest===data.number && <button className="sj-link" disabled={busy} onClick={()=>void send("next")}>{shift?"换一周再试":"换个压力情景"} →</button>}
              <Link replace className="bx-btn" data-kind="primary" to={`/shijian?view=${scene.target}`} state={{job:code,note:data.result.note}}>带回{scene.next} <ArrowRight size={16}/></Link>
            </div>
          </>:page===0?<button className="bx-btn" data-kind="primary" onClick={()=>setPage(1)}>下一步 · {titles[1]} <ArrowRight size={16}/></button>:<>
            <label className="cn-reason">决策说明<textarea aria-label="岗位决策说明" rows={3} maxLength={180} placeholder={shift?"引用一条客流证据，说说为什么这样备货和排班。":"举出一种错判的代价，说明你的阈值和回访安排。"} value={reason} onChange={e=>{setReason(e.target.value);setSaved(false);}}/></label>
            <div className="jj-section"><button className="sj-link" disabled={!valid||busy} onClick={()=>void send("save")}><Save size={15}/>{saved?"方案已暂存":"暂存方案"}</button>
              <button className="bx-btn" data-kind="primary" disabled={!valid||reason.trim().length<4||busy} onClick={()=>void send("seal")}>封存并查看结果 <ArrowRight size={16}/></button></div>
            <small>说明至少 4 个字。封存后不能修改，可另开一份。</small>
          </>}
          {error && <p role="alert" className="jj-risk">{error}</p>}
        </section>
      </main>
      <Guide data={data} step={step}/>
    </div>
  </>;
}

export function SceneTask({code}:{code:Job}) {
  const {user}=useSession(),client=useQueryClient();
  const [params]=useSearchParams();
  const store=code==="shift"?params.get("store")??undefined:undefined;
  const key=["scene-task",user?.id,code,store], path=`scene/${code}`;
  const query=useQuery({queryKey:key,gcTime:0,...practiceRead,refetchOnWindowFocus:false,
    queryFn:({signal})=>exchange<Task>(path,{store},signal)});
  const run:Run=async params=>{
    const value=await exchange<Task>(path,{...params,store});
    client.setQueryData(key,value);
    return value;
  };
  return <div className="jj-desk cn-desk">
    <div className="jj-nav"><Link className="sj-back" replace to={`/shijian?view=${scenes[code].project}&section=single`}><ArrowLeft size={15}/>返回{scenes[code].place}</Link></div>
    {query.data ? <Desk code={code} key={`${store}:${query.data.number}:${!!query.data.result}`} data={query.data} run={run}/> : query.error ? <p role="alert">{query.error.message}
      <button className="sj-link" onClick={()=>void query.refetch()}>重新读取</button></p>:<p>正在读取岗位任务单…</p>}
  </div>;
}
