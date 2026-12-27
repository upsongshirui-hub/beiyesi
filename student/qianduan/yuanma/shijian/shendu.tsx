import { useState } from "react";
import { Link } from "react-router-dom";
import { ChartColumn, Code2, Download, SlidersHorizontal } from "lucide-react";
import { useDraft } from "./caogao";

export const depths = {basic:"基础模式",professional:"专业模式",python:"进阶模式"};
export type Depth = keyof typeof depths;
export const isDepth=(v:unknown):v is Depth=>v==="basic"||v==="professional"||v==="python";
export type Course = {depth:Depth; cycle:number};
type RunSummary = {params:Inputs; at:string; summary:string};
export type Run = RunSummary & {hypothesis:string;script?:string;previous?:RunSummary};
const parameterNames:Record<string,string>={frequency:"高频门槛",value:"金额门槛",window:"周数",k:"聚类数",alpha:"平滑系数",model:"预测方法",clean:"清洗策略",basket:"商品搭配",design:"对照分组",coupon:"优惠",prices:"价格表",stress:"敏感客群占比",m0:"指标 1",m1:"指标 2",m2:"指标 3",method:"相关方法"};
const indicators=["售价","销量","豆价","净利润","经营现金流","授信","销售额"];
const optionNames:Record<string,string[]>={m0:indicators,m1:indicators,m2:indicators,clean:["填补","删行"],model:["上周持平","线性趋势","指数平滑","隔周季节"],method:["Pearson","Spearman"],design:["各期随机","节庆发券"],basket:["可颂配拿铁","可颂配美式","拿铁配可颂"]};
export function ChangedRun({proof}:{proof:Run}){
  const before=proof.previous;
  if(!before)return null;
  const changes=Object.entries(proof.params).flatMap(([k,v])=>{
    const old=before.params[k];
    if(JSON.stringify(old)===JSON.stringify(v))return [];
    if(k==="prices"&&Array.isArray(old)&&Array.isArray(v)){
      const prices=v.flat();
      return [`调整了 ${old.flat().filter((p,i)=>p!==prices[i]).length} 格价格`];
    }
    const label=(n:Inputs[string])=>typeof n!=="number"?"—":optionNames[k]?.[n]??(k==="stress"?`${n}%`:n);
    return [`${parameterNames[k]??k}：${label(old)} → ${label(v)}`];
  });
  return <div className="sd-previous"><b>与上一次试算比较</b><p>{changes.join("；")}</p>
    <small>上次：{before.summary}</small>
    {changes.length>1&&<small>本次同时改了多项，不能把差异归因于某一项。</small>}
  </div>;
}
export const tasks = {
  basic:["看图识别客群，估计下周营收","拖动价格，观察客流与收入","对比趋势，找出异常周","解释图中变化，给店长建议"],
  professional:["选模型并比较留出误差","检验敏感客群占比的影响","对比相关方法和检验窗口","说明假设、参数、证据与局限"],
  python:["运行清洗、聚类与预测代码","用价格矩阵做压力测试","用 Python 复算指标相关性","提交运行依据及可复现结论"],
};
export function DepthPicker({value,set,current}:{value:Depth;set:(d:Depth)=>void;current?:Depth}){
  return <fieldset className="sd-picker"><legend>{current?"更换模式 · 选择新委托的操作深度":"选择本次委托的操作深度"}</legend>
    <div>{(["basic","professional","python"] as const).map((k,i)=>{
      const Icon=[ChartColumn,SlidersHorizontal,Code2][i];
      return <button type="button" key={k} aria-pressed={value===k} aria-label={depths[k]} onClick={()=>set(k)}>
        <b><Icon size={16}/>{depths[k]}{current===k&&<em>当前</em>}</b><span>{["看图和拖动，无需编程","自选模型，调参验证假设","Python 参数单元与源码复算"][i]}</span></button>;
    })}</div>{!current&&<small>确认进入后，三章和报告沿用同一模式。复盘后可用原快照另开委托。</small>}
  </fieldset>;
}
export function DepthLine({course,stage,showLink=true}:{course:Course;stage:number;showLink?:boolean}){
  return <div className="sd-path" data-depth={course.depth}>
    <strong>委托 {course.cycle} · {depths[course.depth]}</strong>
    <ol>{["分群与预测","定价与公平","仪表盘","决策报告"].map((v,i)=><li key={v} aria-current={i===stage?"step":undefined}>{v}</li>)}</ol>
    <span>{tasks[course.depth][stage]}</span>
    {showLink&&<Link className="sj-link" replace to="/shijian?view=digital&section=main" state={{changeDepth:true}}>更换模式 →</Link>}
  </div>;
}
export function Verdict({value,set}:{value:string;set:(v:string)=>void}){
  return <label>对原假设的判断<select aria-label="对原假设的判断" value={value} onChange={e=>set(e.target.value)}>
    <option value="" disabled>请依据结果选择</option>{["支持","推翻","证据不足"].map(k=><option key={k}>{k}</option>)}</select></label>;
}
export function RunRecord({proof,verdict}:{proof:Run;verdict?:string}){
  function download(src:string){
    const link=document.createElement("a");
    link.href=URL.createObjectURL(new Blob([src],{type:"text/plain;charset=utf-8"}));
    link.download="town-analysis.py";link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1000);
  }
  return <section className="zy-analysis sd-result"><b>{proof.script?"Python 运行结果":"模型对照结果"}{verdict&&` · ${verdict}`}</b><p>{proof.summary}</p>
    <ChangedRun proof={proof}/>
    {proof.script&&<><details><summary>查看本次代码、输入和参数</summary><pre>{proof.script}</pre></details>
      <button className="sj-link" type="button" onClick={()=>download(proof.script!)}><Download size={15}/> 下载 .py</button>
      <small>含本次冻结的数值样本；本地用 Python 3.10 或更高版本运行，仅需标准库。</small></>}
  </section>;
}

// 仅接受列明的数值或 6 × 3 价格矩阵。计算与下载源码均来自同一组后端 Python 函数。
type Inputs=Record<string,number|number[][]>;
export function PythonCell({initial,hint,command,draft,onEdit,run,busy}:{initial:Inputs;hint:string;command:string;draft:string;onEdit:()=>void;run:(params:Inputs)=>void;busy:boolean}){
  const template=Object.entries(initial).map(([k,v])=>`${k} = ${JSON.stringify(v)}`).join("\n");
  const [src,edit]=useDraft(draft+":cell",template);
  const [error,warn]=useState("");
  function apply(){
    const args:Inputs={};
    try{
      for(const line of src.split("\n").filter(l=>l.trim())){
        const m=/^\s*([a-z0-9_]+)\s*=\s*(.+?)\s*$/.exec(line);
        if(!m || !Object.hasOwn(initial,m[1]) || Object.hasOwn(args,m[1])) throw Error();
        const v=JSON.parse(m[2]);
        if(m[1]==="prices"){
          if(!Array.isArray(v)||v.length!==6||!v.every(row=>Array.isArray(row)&&row.length===3&&row.every(Number.isInteger)))throw Error();
        }else if(!Number.isFinite(v))throw Error();
        args[m[1]]=v;
      }
      if(Object.keys(args).length!==Object.keys(initial).length)throw Error();
    }catch{return warn("保留给出的变量名，每行一次赋值。只能输入数值或完整的价格矩阵。");}
    warn("");run(args);
  }
  return <div className="zy-analysis sd-cell"><b><Code2 size={16}/> Python · 参数单元</b><p>{hint}</p>
    <textarea spellCheck={false} aria-label="Python 参数" disabled={busy} rows={Math.max(4,Object.keys(initial).length)} maxLength={1200}
      value={src} onChange={e=>{edit(e.target.value);warn("");onEdit();}}/>
    <code>{command}</code><small>在线仅运行上述固定函数。可编辑参数，运行后下载完整程序，在本地改写算法。</small>
    {error&&<p role="alert" className="jj-risk">{error}</p>}
    <div className="zy-actions"><button type="button" className="bx-btn" data-kind="primary" disabled={busy} onClick={apply}>运行 Python</button>
      <button type="button" className="sj-link" disabled={busy} onClick={()=>{edit(template);warn("");onEdit();}}>还原参数</button></div>
  </div>;
}
