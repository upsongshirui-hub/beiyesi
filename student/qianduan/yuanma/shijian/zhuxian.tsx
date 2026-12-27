import { createContext, useEffect, useRef, useState, type ReactNode } from "react";
import { DepthPicker, DepthLine, depths, isDepth, type Course, type Depth, type Run } from "./shendu";
import { Deliveries } from "./jiaofu";
import { BusinessBank } from "./yewu";
import { PracticeTools } from "./zhuanlian";
import "./zhiye.css";
import { practiceRead } from "./chuangkou";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, BookOpen, Check, ChevronRight } from "lucide-react";
import { Link, useLocation } from "react-router-dom";
import { useSession } from "@/yingyong/huihua";
import { Portrait, SceneBoard, SceneSwitch, useSection } from "./changnei";
import { enterPractice, exchange, leavePractice } from "./shichang";
import type { Wallet, Catalog } from "./shuju";
import { WalletButton } from "./qianbao";

type Track = {
  id:string; title:string; building:string; role:string; challenge:string; outcome:string;
  stages:[string,string,string][];
};
// 章编号只用于定位原存档。课程入口、章节顺序、完成状态和下一步均使用同一份目录。
export const tracks: Track[] = [
  { id:"cafe", title:"咖啡店经营与财务", building:"cafe", role:"栖木咖啡 · 门店经营经理",
    challenge:"客流没少，为什么店里却少卖了咖啡？从一笔进货单追到现金流和授信。",
    outcome:"给下一任店长留下一份可以执行的扩店方案，说明缺钱、缺货和需求不足的区别。",
    stages:[
      ["trial","三轮试营业","订豆、排班、定价；只改一个变量，核实销量落差。"],
      ["S2-A","重做饮品菜单","比较三款饮品的弧弹性，判断顾客对哪一种涨价最敏感。"],
      ["S2-B","分配促销预算","用无投放基线剔除节庆客流，比较三个渠道的增量回报。"],
      ["S2-C","决定是否赊购扩建","把 8,000 小镇币扩建款拆成十二期，检查最坏情形下的现金缺口。"],
      ["S2-D","月末核账","匹配借贷科目，解释利润和现金流不一致的原因。"],
    ] },
  { id:"bank", title:"银行授信与风险管理", building:"bank", role:"小镇银行 · 银行信贷经理",
    challenge:"港湾烘焙坊要续借多少？先核流水，再给授信决定做压力测试。",
    outcome:"提交有单据依据的授信意见，说明额度、质押条件与坏账风险。",
    stages:[
      ["E-03","三轮信贷签批","按销售、采购与实付租薪算覆盖倍数，决定放款档位。"],
      ["S3-A","复核经营贷卷宗","手算现金流，检验减额后的备货能力与客流下跌的影响。"],
      ["S3-D","核验供应链凭证","找出重复质押和金额不符的凭证，估计外币回款风险。"],
      ["S3-B","管理支行风险","外部利率变化后调整准备策略，跟踪三期风险和信贷收缩。"],
    ] },
  { id:"supply", title:"采购、库存与国际贸易", building:"warehouse", role:"港口仓库 · 采购与供应链经理",
    challenge:"下一船豆子要订多少？在断供赔付、存货占款与汇率风险之间安排采购。",
    outcome:"形成一份包含订货量、到港时间、保险和收款条件的采购单。",
    stages:[
      ["E-02","三轮挂牌与履约","对比现货和锁价合同，用每轮回款补货，承担仓储费和缺单赔偿。"],
      ["S4-A","制订补货计划","核对需求波动与经济订货量，选择安全库存、现货或远期交付。"],
      ["S4-B","签订运输合同","沿用订货量，选择路线、投保与币种，按到账时间比较净收益。"],
    ] },
  { id:"competition", title:"市场竞争与公共政策", building:"grocery", role:"商务中心 · 商圈经济研究员",
    challenge:"降价能抢来多少顾客？跟踪三家门店的客流，再分析平台抽佣和补贴。",
    outcome:"用同一轮市场的干预组和对照组，解释谁获益、谁承担成本。",
    stages:[
      ["E-04","三店定价博弈","面对两家代理门店，平衡售价、备料和人力，追踪顾客的二次选择。"],
      ["D-02","要不要退出平台","找出抽佣率与平台收入的关系，预测其他门店的去留。"],
      ["S5-A","设计财政干预","给管理处提交税收、补贴和利率情景建议，在副本中核算成本。"],
      ["S5-B","对比政策路径","把刚才的政策与不干预方案比较，从四个立场解释差异。"],
    ] },
  { id:"digital", title:"数据分析", building:"academy", role:"数据研究室 · 商业分析师",
    challenge:"哪些顾客值得留住？先做消费分群和营收预测，再用定价实验和实际结果验证。",
    outcome:"完成客群分析、算法定价表和经营仪表盘，区分相关关系与因果关系。",
    stages:[
      ["D-01","消费分群与营收预测","从 240 份合成样本中找出值得留住的顾客，比较四种预测方法，向店长建议下周备货量。"],
      ["D-03","三轮算法定价","设计 18 格动态价格，处理消费者投诉，接受价格波动上限检验。"],
      ["D-04","制作决策仪表盘","检验两条相关假设，封存未来两期预测，回看实绩误差并打印报告。"],
    ] },
];

export const statuses = { review:"待复盘", retry:"建议重练", active:"进行中", archived:"已归档", passed:"已达标" };
export type StudyRecord = {
  course?:Course; verdict?:string; experiment?:Run;
  method:string;decision:string;hypothesis:string;count:number; reviews:number; status:keyof typeof statuses; first:string;
  revision:string; feedback:string; evidence_no:number; at:string;
};
type Progress = {course?:Course;resume?:Record<string,string>; wallet: Wallet; records: Record<string, StudyRecord>; profiles:Record<string,{role:string; started:string; last_visit:string}> };
export function useProgress(enabled=true,gate=false) {
  const { user } = useSession();
  return useQuery({enabled,staleTime:0,queryKey:["town-progress",user?.id,gate?"gate":"records"], queryFn:({signal})=>exchange<Progress>("progress",{},signal),...practiceRead,gcTime:0});
}
export const href = (code:string) => `/shijian?view=${code}`;
const submitted = (r?:StudyRecord) => !!r && ["passed","archived","retry"].includes(r.status);
export function activeRecords(progress?:Progress) {
  const path=progress?.course;
  return Object.fromEntries(Object.entries(progress?.records??{}).filter(([k,r])=>
    !path||trackOf(k)?.id!=="digital"||r.course?.cycle===path.cycle));
}
export function counts(t:Track,records:Progress["records"]) {
  const items=t.stages.map(([k])=>records[k]);
  const count=(status:string)=>items.filter(r=>r?.status===status).length;
  return {done:items.filter(submitted).length,passed:count("passed"),retry:count("retry"),pending:count("review")};
}
export const offices:Record<string,{npc:string; mentor:string; scope:string; material:string; subject:string}>={
  cafe:{npc:"linxiao",mentor:"林晓",scope:"接店、定价、排班并制订预算。试营业无权调动正式门店资金。",material:"栖木试营业独立期初；后续章节引用已封存的门店记录，不足时用教学样本。",subject:"组织交接 → 预测与产能 → 弹性与保本 → 增量回报 → 融资与报表"},
  bank:{npc:"heming",mentor:"何明远",scope:"调查、复核并按档签批其他企业。不得审批本人门店或改变其授信。",material:"独立 NPC 企业卷宗。保留原店长任期，退出后恢复原身份。",subject:"尽调与信息不对称 → 覆盖倍数 → 质押核验 → 贷后监测与组合风险"},
  supply:{npc:"laogu",mentor:"老顾",scope:"签订采购与运输合同，安排交货和保险；不能核准自己的贸易融资。",material:"教学仓库与订单，库存和违约成本结转至下一轮。",subject:"供货承诺 → 合同与赔付 → EOQ 与安全库存 → 运输与汇率敞口"},
  competition:{npc:"chenjie",mentor:"陈姐",scope:"观察竞价、估计抽佣影响并提交政策建议；无权修改正式税率。",material:"三店固定客群与管理处政策沙盘，不改变正式市场。",subject:"需求与替代 → 寡头博弈 → 双边市场 → 税负归宿与反事实评估"},
  digital:{npc:"suqing",mentor:"苏晴",scope:"分析授权快照、交付报告与预测，不代门店下单或修改客户授信。",material:"本人封存的周账或标注的教学样本。240 份客群资料均为合成数据。",subject:"清洗与探索 → RFM 分群 → 模型验证 → 定价公平 → 相关、因果与实绩复核"},
};

export const InitialSource = createContext<{code:string;dataset:string;depth?:Depth}>({code:"",dataset:"auto"});
export function PracticeGate({track:t,code,children}:{track:Track;code:string;children:ReactNode}) {
  const [ready,start]=useState(false);
  const digital=t.id==="digital";
  const progress=useProgress(digital && !ready,true);
  const course=progress.data?.course;
  const legacy=!!(digital&&!course&&progress.data?.records[code]&&!progress.data.resume?.[code]);
  const {state}=useLocation();
  const retakeDepth:unknown=state?.retakeDepth;
  const [selected,pick]=useState<Depth>(isDepth(state?.depth)?state.depth:"basic");
  const [source,choose]=useState<{code:string;dataset:string;depth?:Depth}>({code,dataset:"auto"});
  const [busy,wait]=useState(false);
  const [error,warn]=useState("");
  const current=useRef("");
  const alive=useRef(false);
  const office=offices[t.id];
  const i=t.stages.findIndex(([k])=>k===code);
  useEffect(()=>{
    alive.current=true;
    function cleanup(){alive.current=false;leavePractice(current.current);current.current="";}
    window.addEventListener("pagehide",cleanup);
    return ()=>{cleanup();window.removeEventListener("pagehide",cleanup);};
  },[]);
  async function confirm(){
    if(busy)return;
    wait(true);
    try {
      const ticket=await enterPractice(t.id);
      if(!alive.current){leavePractice(ticket);return;}
      if(digital&&!legacy) choose(s=>({...s,depth:course?.depth??selected}));
      current.current=ticket;start(true);
    } catch(e){warn((e as Error).message);} finally{wait(false);}
  }
  if(ready)return <InitialSource.Provider value={source}>{children}</InitialSource.Provider>;
  if(digital&&(progress.isPending||progress.isFetching))return <p className="jj-desk">正在核对本人的委托…</p>;
  if(digital&&progress.error)return <section className="jj-desk"><TrackBack code={code}/><p role="alert">{progress.error.message}</p><button className="sj-link" onClick={()=>void progress.refetch()}>重新核对委托</button></section>;
  return <section className="jj-desk zy-gate"><TrackBack code={code}/><article className="jj-paper">
    <div className="zy-mentor"><Portrait id={office.npc}/><div><small>岗位实训 · {office.mentor}交接</small><h1>{t.role}</h1></div></div>
    <h2>第 {i+1} 章 · {t.stages[i][1]}</h2><p>{t.stages[i][2]}</p><p><b>业务权限　</b>{office.scope}</p>
    <p><b>资料来源　</b>{office.material}</p><p className="jj-replay">本次只写入该岗位的学习档案，不改变正式任期、企业账或个人存款。离开后可从本章继续。</p>
    {code==="D-01"&&isDepth(retakeDepth)&&course?.cycle===state.retakeCycle&&<p className="jj-replay">准备另开{depths[retakeDepth]}委托。进入后可核对数据来源，确认新委托前不会换档。</p>}
    {legacy&&<p>这是已封存的旧版记录，按原口径查看。要选操作深度，请复盘后从第一章另开委托。</p>}
    {digital&&!legacy&&(course?<DepthLine course={course} stage={i}/>:<DepthPicker value={selected} set={pick}/>)}
    {['D-01','D-04'].includes(code)&&!progress.data?.resume?.[code]&&!progress.data?.records[code]&&!(code==="D-04"&&course&&progress.data?.records["D-01"])&&<div className="zy-fields"><label>新建时使用的周账<select value={source.dataset} onChange={e=>choose({code,dataset:e.target.value})}>
      <option value="auto">本人正式优先，其次试玩或教学副本</option><option value="formal">只用本人正式经营</option><option value="teaching">仅规则代理教学样本</option></select></label>
      <small>只在第一次新建时生效。已打开的任务继续原快照；要更换来源，请复盘后重练。</small></div>}
    {error&&<p role="alert">{error}</p>}
    <button type="button" className="bx-btn" data-kind="primary" disabled={busy} onClick={()=>void confirm()}>确认进入岗位实训 <ArrowRight size={15}/></button>
  </article></section>;
}
export function trackOf(code:string) {
  return tracks.find(t=>t.stages.some(([k])=>k===code));
}
export function NextStage({code}:{code:string}) {
  const track = trackOf(code);
  if(!track) return null;
  const index = track.stages.findIndex(([k])=>k===code);
  const next = track.stages[index+1];
  return <aside className="jj-step-next">
    <div><small>{track.title}　·　第 {index+1} / {track.stages.length} 环</small>
      <p>{next ? next[2] : track.outcome}</p></div>
    <Link replace className="bx-btn" data-kind="primary" to={next?href(next[0]):href(track.id)+"&section=main"}>
      {next ? `下一环 · ${next[1]}` : "查看项目复盘"}<ArrowRight size={15}/></Link>
  </aside>;
}
export function TrackBack({code}:{code:string}) {
  const track = trackOf(code);
  const chapter=track?.stages.findIndex(([k])=>k===code)??-1;
  return <Link replace className="sj-back" to={track?href(track.id)+"&section=main":href("hall")}><ArrowLeft size={15}/>{track?`${track.role}  /  岗位实训  /  第 ${chapter+1} 章`:"实验大厅"}</Link>;
}
export function TrackCards({records}:{records:Progress["records"]}) {
  return <div className="jj-track-grid">{tracks.map((t,i)=>{
    const {done:count,passed}=counts(t,records);
    return <Link replace className="jj-track-card" key={t.id} to={href(t.id)}>
      <div className="jj-track-art"><img src="/portal-assets/homepage/assets/tunnel/card-07-town.svg" data-building={t.building} alt=""/></div>
      <div><small>0{i+1}　/　{t.role}</small><h2>{t.title}</h2><p>{t.challenge}</p>{t.id==="digital"&&<small>基础看图 · 专业建模 · 进阶 Python</small>}
        <div className="jj-section"><span>完成 {count}/{t.stages.length} · 达标 {passed}</span><strong>{count===t.stages.length?"复盘":count?"继续":"进入"} <ArrowRight size={15}/></strong></div>
      </div>
    </Link>;
  })}</div>;
}
export function Project({track:t,catalog}:{track:Track; catalog:Catalog}) {
  const progress=useProgress();
  const job=t.id==="cafe"?"shift":t.id==="bank"?"risk":null;
  const [section,change]=useSection(t.id==="bank");
  const path=t.id==="digital"?progress.data?.course:undefined;
  const [choice,choose]=useState<Depth>();
  const selected=choice??path?.depth??"basic";
  const location=useLocation();
  const picker=useRef<HTMLDivElement>(null);
  useEffect(()=>{
    if(section==="main"&&location.state?.changeDepth&&!progress.isPending)picker.current?.scrollIntoView({block:"nearest"});
  },[section,location.key,progress.isPending]);
  const routeState=t.id==="digital"&&!path?{depth:selected}:undefined;
  const records=activeRecords(progress.data);
  const profile=progress.data?.profiles?.[t.id];
  const resume=progress.data?.resume??{};
  // 未动过的后续章不阻塞另开委托；已经打开的章必须先做完。
  const pendingStage=t.stages.find(([k],i)=>resume[k] || (i===0||records[k])&&!submitted(records[k]));
  const active=t.stages.filter(([k])=>resume[k]).sort(([a],[b])=>resume[b].localeCompare(resume[a]));
  const next=active[0] ?? t.stages.find(([k])=>["review","active"].includes(records[k]?.status)) ?? t.stages.find(([k])=>!submitted(records[k]));
  const {done,passed,retry,pending}=counts(t,records);
  const office=offices[t.id];
  if(progress.isPending) return <div className="jj-desk">正在读取任务进度…</div>;
  const report=t.stages.map(([k,title])=>{
    const r=records[k];
    return r?<details key={k}><summary>{title} · {statuses[r.status]}</summary><p>{r.at} · 封存第 {r.evidence_no} 份{r.course&&` · ${depths[r.course.depth]}`}</p><p>首次判断：{r.first}</p><p>{r.feedback}</p>{r.revision&&<p>修正：{r.revision}</p>}<Link className="sj-link" replace to={href(k)}>核对回执 →</Link></details>:null;
  });
  return <div className="jj-desk jj-project">
    <div className="jj-nav"><Link replace className="sj-back" to={href("hall")}><ArrowLeft size={15}/>实验大厅</Link>
      <WalletButton wallet={progress.data?.wallet}/><Link replace className="sj-link" to={href("progress")}><BookOpen size={15}/>我的学习档案</Link></div>
    <header className="jj-title"><div><small>当前身份：{progress.data?.wallet.role??"小镇居民"}　/　{section==="business"?"小镇银行 · 客户服务":`可选实训：${t.role}`}</small>
      <h1>{t.title}</h1><p>{section==="business"?"办理个人储蓄或门店融资。想学审贷？进入岗位实训，处理无关联的客户卷宗。":t.challenge}</p></div></header>
    {progress.error && <p role="alert">{progress.error.message} <button type="button" className="sj-link" onClick={()=>void progress.refetch()}>重新读取进度</button></p>}
    <SceneSwitch id={t.id} section={section} change={change} count={done} total={t.stages.length}/>
    {t.id==="digital"&&section==="main"&&progress.data&&<div className="sd-entry" ref={picker}>
      {path&&<DepthLine course={path} stage={next?t.stages.indexOf(next):3} showLink={false}/>}
      <DepthPicker value={selected} set={choose} current={path?.depth}/>
      {path&&<div className="jj-section" role="status">
        {selected===path.depth?<p>本委托的三章使用同一模式。选其他模式可查看换档步骤，不会改动当前记录。</p>:
          pendingStage?<><p>先完成并复盘「{pendingStage[1]}」，再从第一章另开{depths[selected]}委托。</p>
            <Link replace className="sj-link" to={href(pendingStage[0])}>继续当前委托 · {depths[path.depth]} →</Link></>:
          <><p>从第一章重新开始，原委托保存在档案中。下一步可选用原快照。</p>
            <Link replace className="bx-btn" data-kind="primary" to={href("D-01")} state={{retakeDepth:selected,retakeCycle:path.cycle}}>准备新委托 · {depths[selected]} <ArrowRight size={15}/></Link></>}
      </div>}
    </div>}
    {section==="business"?<BusinessBank/>:section==="single"?<>
      {job&&<SceneBoard code={job}/>}
      {!job&&<PracticeTools id={t.id}/>}
      {t.id==="digital"&&<section className="jj-paper jj-extra"><h2>综合案例 · 数据实训</h2>{catalog.items.map(it=><Link replace className="sj-link" to={`/shijian/${it.id}`} key={it.id}>{it.title} · {it.scenes} 幕 →</Link>)}</section>}
    </>:section==="free"&&t.id==="cafe"?<section className="jj-paper jj-news"><h2>栖木咖啡 · 16 轮自由经营</h2>
      <p>正式门店独立建账。初始现金 2,200，免息周转额度 5,000，并不等于现金 7,200。每次结算后库存、欠付和信用延续。试营业结果、选练分店和个人存款不会带入。</p>
      <Link className="bx-btn" data-kind="primary" replace to={href("solo")}>{records.solo?"继续经营":"查看资产与任期"} →</Link></section>:
    section==="archive"?<section className="jj-paper jj-news"><div className="jj-section"><h2>{t.role} · 经营档案</h2><button className="sj-link" onClick={()=>window.print()}>打印报告</button></div>
      <p>{profile?`首次实训 ${new Date(profile.started).toLocaleDateString("zh-CN")} · 最近进入 ${new Date(profile.last_visit).toLocaleDateString("zh-CN")}`:"未确认过本岗位，原有记录仍可查阅。"}</p>
      <p>完成 {done}/{t.stages.length} · 达标 {passed} · 待复盘 {pending} · 建议重练 {retry}</p>
      <p>{t.outcome}</p>
      <Deliveries course={path} track={t.id} records={records} titles={{...Object.fromEntries(t.stages.map(([k,label])=>[k,label])),...(t.id==="cafe"?{solo:"正式门店"}:{})}}/>
      <h2>章节证据</h2>{report}{!t.stages.some(([k])=>records[k])&&<p>尚无封存证据。完成决策后，在这里核对原件和修正计划。</p>}
      {t.id==="cafe"&&<Link replace className="sj-link" to={href("solo")+"&archive=1"}>正式门店报表与历史决策 →</Link>}</section>:
    <div className="jj-columns">
      <section className="jj-paper"><div className="jj-section"><h2 id="main-tasks">岗位实训</h2><small>完成 {done}/{t.stages.length} · 达标 {passed} · 待复盘 {pending} · 建议重练 {retry}</small></div>
        <ol className="jj-stages">{t.stages.map(([k,label,goal],i)=>{
          const r=records[k];
          return <li key={k}><Link replace aria-current={k===next?.[0]?"step":undefined} state={routeState} to={href(k)}>
            <span>{r?.status==="passed"?<Check size={16}/>:i+1}</span>
            <div><b>{label}</b> {r&&<small className={r.status==="retry"?"jj-risk":""}> · {statuses[r.status]}</small>}<p>{goal}</p></div><ChevronRight size={16}/>
          </Link></li>;
        })}</ol>
      </section>
      <aside className="jj-aside">
        <section className="jj-paper jj-news"><div className="zy-mentor"><Portrait id={office.npc}/><div><small>{office.mentor} · 岗位导师</small><h2>{next?"本次交接":"项目复盘"}</h2></div></div>
          <p>{next?next[2]:t.outcome}</p>
          {!next&&<button type="button" className="bx-btn" data-kind="primary" onClick={()=>change("archive")}>汇总证据，撰写业务报告</button>}
          {next?<Link replace className="bx-btn" data-kind="primary" state={routeState} to={href(next[0])}>{done||records[next[0]]||resume[next[0]]?"继续":"开始"} · {next[1]} <ArrowRight size={16}/></Link>:report}
          <p>{office.scope}</p><p>{office.subject}</p><small>{office.material} 开始每章时固定资料。</small>
        </section>
        <section className="jj-paper jj-extra"><h2>交付目标</h2><p>{t.outcome}</p>
          {job&&<button className="sj-link" type="button" onClick={()=>change("single")}>{job==="shift"?"向林晓调取小票 · 预测与排班选练":"跟何明远面谈 · 四人柜台与贷后回访"} →</button>}
          {t.id==="digital"&&<><p>正式经营满三轮可追踪分群预测，仪表盘沿用同一委托快照，独立开局需四周。</p>{catalog.items.map(it=><Link replace className="sj-link" to={`/shijian/${it.id}`} key={it.id}>选练 · {it.title} →</Link>)}</>}
        </section>
      </aside>
    </div>}
  </div>;
}
