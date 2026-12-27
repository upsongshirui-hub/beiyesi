import {useState} from "react";
import {useQuery} from "@tanstack/react-query";
import {Link} from "react-router-dom";
import {useSession} from "@/yingyong/huihua";
import {exchange} from "./shichang";
import {legacy} from "./changnei";
import {practiceRead} from "./chuangkou";
import {VizView} from "./tubiao";

type Brief = {store:string;name:string;story:string;slips:{date:string;week:string;sales:number}[];
  letter:{letter:string;period:string;groups:{label:string;days:number;mean:number;zero:number}[]};
  weekend:{change:number;factor:number;n:number;mae:{mul:number;add:number};fri:number;sat:number;date:string;forecasts:{mul:number;add:number}}};
function ReceiptBrief({use}:{use:(note:string)=>void}){
  const {user}=useSession();
  const [rule,pick]=useState<"mul"|"add">();
  const q=useQuery({queryKey:["town-brief",user?.id],gcTime:0,...practiceRead,queryFn:({signal})=>exchange<Brief>("coffee/brief",{},signal)});
  const d=q.data;
  if(!d)return q.error?<button className="sj-link" type="button" onClick={()=>void q.refetch()}>重新调取小票</button>:<p>正在核对林晓的交班簿…</p>;
  const w=d.weekend;
  return <><p><b>{d.name} · 林晓的两周</b>　{d.story}。这是所选分店的教学日账，并非栖木周账。</p>
    <VizView viz={{kind:"bars",title:"封账前七日 · 杯",items:d.slips.map(s=>({label:s.date.slice(5),value:s.sales}))}}/>
    <p>{d.letter.letter}</p><VizView viz={{kind:"table",title:d.letter.period,columns:["对照","天数","日均杯数","零杯日"],rows:d.letter.groups.map(g=>[g.label,g.days,g.mean,g.zero])}}/>
    <p>不能只看成交量判断客流，需核验停业和缺料。周五卖出 {w.fri} 杯，如何估算周六（{w.date}）？</p>
    <div className="jj-choices"><button type="button" aria-pressed={rule==="add"} onClick={()=>pick("add")}>加差额 {w.change}</button><button type="button" aria-pressed={rule==="mul"} onClick={()=>pick("mul")}>乘比例 {w.factor}</button></div>
    {rule&&<div className="jj-replay"><p>本次预测 {w.forecasts[rule]} 杯，实际 {w.sat}。留出 {w.n} 个周六：加法 MAE {w.mae.add}，乘法 MAE {w.mae.mul}。单次猜中不等于样本外误差更小。</p>
      <button type="button" className="sj-link" onClick={()=>use(`${d.name}日账：${w.n}个周六，${rule==="add"?"加法":"乘法"} MAE ${w.mae[rule]} 杯。`)}>只摘录证据，不换算为本周订单</button></div>}
    <div className="zy-actions"><button className="sj-link" type="button" onClick={()=>legacy("story",d.store)}>查异常与签配送单</button>
    <button className="sj-link" type="button" onClick={()=>legacy("bench",d.store)}>调用预测工作台</button>
    <Link className="sj-link" replace to={`/shijian?view=shift&store=${d.store}`}>核对团购排班</Link></div>
    <small>调用工具将离开当前章，专项档案独立；返回岗位时保留本标签的输入。</small></>;
}
export function CafeBrief({use}:{use:(note:string)=>void}){
  const [shown,set]=useState(false);
  return <details className="zy-inset" onToggle={e=>set(e.currentTarget.open)}><summary>接店交班簿 · 查小票、预测与排班</summary>{shown&&<ReceiptBrief use={use}/>}</details>;
}
export function TellerBrief(){
  const {user}=useSession();
  const {data}=useQuery({queryKey:["town-counter-summary",user?.id],...practiceRead,gcTime:0,queryFn:({signal})=>exchange<{credit:string}>("scene/risk",{step:"summary"},signal)});
  return <details className="zy-inset"><summary>何明远的柜台 · {data?.credit??"四位客户的面谈记录"}</summary>
    <p>先向阿依古丽核对淡季收入，再核验林晓月结册、周伯共同还款意向与小谭新增借款。签批条件会留到季度回访。四人不含本人门店。</p>
    <button className="sj-link" type="button" onClick={()=>legacy("credit")}>转入四人独立柜台 · 调查与贷后处置</button></details>;
}
