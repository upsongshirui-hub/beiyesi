import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useSession } from "@/yingyong/huihua";
import { useDraft, useDraftKey } from "./caogao";
import { practiceRead } from "./chuangkou";
import { exchange } from "./shichang";
import { CampaignResult, type Campaign } from "./fenxi";
import { ChangedRun, DepthLine, depths, type Course } from "./shendu";
import { VizView } from "./tubiao";
import type { StudyRecord } from "./zhuxian";

const headings:Record<string,string[]>={
  cafe:["本月利润为什么不等于现金变动？","下一期采购、排班和还款预算","扩店建议与悲观情形"],
  bank:["客户授信意见及原件","风险追踪与贷后措施","组合敞口和季度收益复盘"],
  supply:["采购合同与议价条件","补货计划、交期与在途风险","运输收汇、履约成本及应急方案"],
  competition:["商圈研究结论与竞争反应","干预、对照与政策时滞","消费者、企业、平台和财政影响"],
  digital:["清洗规则与客群命名","模型误差、反例与假设检验","给委托人的决策建议与实绩核对计划"],
};
type Records=Record<string,StudyRecord>;
const questions={
  basic:["哪些记录有问题？哪些顾客值得留住？","看图比较预测偏差、收入和转店人数","给店长的建议及下一次核对时间"],
  professional:["清洗规则、聚类数与目标人群","哪种模型误差更小？压力测试和相关检验支持初判吗？","说明建议成立的条件、反例与实绩核对计划"],
  python:["清洗与分群参数、保留人数和客群命名","引用运行参数及误差，解释定价与指标检验的局限","写给店长的决策建议、复算与实绩核对步骤"],
};
type Rows=(string|number)[][];
type Files={campaign?:Campaign;"D-01"?:Rows[];"D-03"?:Rows;"D-04"?:[Rows,number,number]};
function Exhibits({files}:{files:Files}){
  const first=files["D-01"],price=files["D-03"],desk=files["D-04"];
  return <details><summary>核对数据附件 · 封存时的计算结果</summary>
    {first&&["清洗记录","客群中心","留出误差与预测"].map((title,i)=><VizView key={title} viz={{kind:"table",title,columns:[
      ["样本号","问题","原值","处理"],["群号","人数","近期 R","频次 F","金额 M"],["预测方法","MAE","RMSE","下周预测"]][i],rows:first[i]}}/>)}
    {files.campaign&&<CampaignResult value={files.campaign}/>}
    {price&&<VizView viz={{kind:"table",title:"定价与公平",columns:["轮次","统一价收入","方案收入","转店"],rows:price}}/>}
    {desk&&<><VizView viz={{kind:"table",title:"经营仪表盘",columns:["指标","对照","相关系数","区间"],rows:desk[0]}}/><p>两期销售额 · 个人预测 {desk[1]}，基准 {desk[2]}。</p></>}
  </details>;
}
type Delivery={course?:Course;attachments?:Files;complete?:boolean;number:number;closed:string;records:Records;conclusions:string[]};
export function Deliveries({track,records,titles,course}:{course?:Course;track:string;records:Records;titles:Record<string,string>}){
  const {user}=useSession(),client=useQueryClient();
  const key=["town-delivery",user?.id,track];
  const {data,error,refetch}=useQuery({queryKey:key,...practiceRead,gcTime:0,
    queryFn:({signal})=>exchange<Delivery[]>("delivery",{track},signal)});
  const labels=course?questions[course.depth]:headings[track];
  const references=Object.fromEntries(Object.keys(titles).filter(code=>records[code]).map(code=>[code,records[code].count]));
  const [values,set,clear]=useDraft(useDraftKey("delivery:"+track+ (course?":"+course.cycle:"")),["","",""]);
  const [busy,wait]=useState(false),[message,notify]=useState("");
  async function submit(){
    if(!data||busy)return;
    wait(true);notify("");
    try{
      await client.cancelQueries({queryKey:key});
      const saved=await exchange<Delivery[]>("delivery",{track,version:data[0]?.number??0,conclusions:values,references});
      client.setQueryData(key,saved);clear();notify(`第 ${saved[0].number} 份报告已封存。`);
    }catch(e){notify((e as Error).message);void refetch();}finally{wait(false);}
  }
  return <section className="zy-inset zy-tool"><h2>项目交付 · 业务报告</h2>
    {course&&<DepthLine course={course} stage={3}/>}
    {!Object.keys(references).length?<p>至少封存一份决策后，可引用本项目证据并写报告。</p>:<>
      <p>随报告固定本项目最新封存证据，不覆盖旧报告。可分阶段交付，不等于达标或通过教师审核。</p>
      <details className="zy-input"><summary>核对本次引用 · {Object.keys(references).length} 项</summary>
      {Object.keys(references).map(k=><p key={k}><b>{titles[k]} · 第 {references[k]} 份</b>　{records[k].experiment?.summary} {records[k].feedback}</p>)}</details>
      <div className="zy-fields zy-input">{labels.map((label,i)=><label key={label}>{label}<textarea rows={5} maxLength={500} disabled={busy} value={values[i]} onChange={e=>set(values.map((v,n)=>n===i?e.target.value:v))}/></label>)}</div>
      <button className="bx-btn zy-input" data-kind="primary" disabled={!data||busy||values.some(v=>v.trim().length<4)} onClick={()=>void submit()}>封存报告与证据</button>
      <small role="status">{message||"每栏至少 4 字。引用具体数字，说明推理、反例与下一步。"}</small></>}
    {error&&<button className="sj-link" onClick={()=>void refetch()}>重新读取报告</button>}
    {data?.map(r=><details key={r.number} className="jj-replay"><summary>第 {r.number} 份业务报告 · {new Date(r.closed).toLocaleString("zh-CN")}</summary>
      {r.course&&<p><b>委托 {r.course.cycle} · {depths[r.course.depth]} · {r.complete?"完整交付":"阶段报告"}</b></p>}
      {r.attachments&&<Exhibits files={r.attachments}/>}
      {(r.course?questions[r.course.depth]:headings[track]).map((label,i)=><p key={label}><b>{label}</b>　{r.conclusions[i]}</p>)}
      {Object.entries(r.records).map(([k,rec])=><div key={k} className="zy-inset"><b>{titles[k]} · {rec.at} · 第 {rec.evidence_no} 份</b>
        <p>方法：{rec.method}　{rec.hypothesis&&`初判：${rec.hypothesis}`}</p>{rec.experiment?.summary&&<p>运行依据：{rec.experiment.summary}　{rec.verdict}</p>}{rec.experiment?.previous&&<ChangedRun proof={rec.experiment}/>}<p>决定：{rec.decision}</p><p>结果：{rec.feedback}</p><p>修正：{rec.revision||"见本次交付建议"}</p></div>)}
    </details>)}
  </section>;
}
