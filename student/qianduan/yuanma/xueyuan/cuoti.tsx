import { useState } from "react";
import { Link } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowRight, BookOpen, ChevronDown, RotateCcw } from "lucide-react";
import { Button } from "@/gongxiang/jichu/anniu";
import { formatMinuteTime } from "@/gongxiang/jichu/shijian";
import { useSession } from "@/yingyong/huihua";
import { type Result, retryQuestion } from "./dati";

export type Mistake = {
  concepts?:{id:string;name:string}[]; kind?:string;
  scope:string; scene:string; title:string; label:string; section:string; anchor?:string; node?:string;
  qid:string; token:string; question:string; choices:string[]; multiple:boolean; previous:number[];
  updated:string; corrected:boolean; groups?:{label:string;start:number}[];
};
const letters=(indices:number[])=>indices.map(i=>String.fromCharCode(65+i)).join("、");
const source=(item:Mistake)=>[item.title,item.label,item.section].filter(Boolean).join(" · ");
export function WrongBook({items,limit,link,corrected,toggle,clear,filtered}:{
  items:Mistake[]; limit:number; link:(item:Mistake,page:"ketang"|"tupu",node?:string)=>string;
  corrected:boolean;toggle:(done:boolean)=>void;clear:()=>void;filtered:boolean;
}) {
  const { user }=useSession();
  const client=useQueryClient();
  const [batch,setBatch]=useState<Mistake[]>([]);
  const [picks,setPicks]=useState<number[]>([]);
  const [solution,setSolution]=useState<Result>();
  const [error,setError]=useState("");
  const [waiting,setWaiting]=useState(false);
  const [index,setIndex]=useState(0);
  const [position,setPosition]=useState(0);
  const item=batch[index];
  const groups=item?.groups ?? [{label:"重做选项",start:0}];
  const complete=!!picks.length && (!item?.groups || picks.length===groups.length);
  const rows=items.filter(m=>m.corrected===corrected);
  const fixed=items.filter(m=>m.corrected).length;
  // Keep the answer and its explanation in the same row during the server refresh.
  // A corrected item belongs to the other list as soon as this section is closed.
  const active=item && items.find(m=>m.token===item.token);
  const visible=rows.filter(m=>m.token!==active?.token).slice(0,limit);
  if (active) visible.splice(position,0,active);
  function open(list:Mistake[],i=0,at=0) {
    if (waiting) return;
    setPosition(at);
    setIndex(i);setBatch(list);setError("");setSolution(undefined);setPicks([]);
  }
  async function check() {
    if (!user?.memberId || !item || !complete || waiting) return;
    setWaiting(true);setError("");
    try {
      const {scope,scene,qid,token}=item;
      const grade=await retryQuestion(user.memberId,{scope,scene,qid,token,selected:picks});
      setSolution(grade);
      void client.invalidateQueries({queryKey:["student-review"]});
      void client.invalidateQueries({queryKey:["academy"]});
    } catch(e) {setError(e instanceof Error?e.message:"未能保存，请重试。");}
    finally {setWaiting(false);}
  }
  function original(m:Mistake) {
    return m.node ? <Link className="fx-text" to={link(m,"tupu",m.node)}><BookOpen size={14}/>查看图谱</Link> :
      <Link className="fx-text" to={link(m,"ketang")+(m.anchor?"#"+encodeURIComponent(m.anchor):"")}><BookOpen size={14}/>{m.anchor?"回到原文":"回到课件"}</Link>;
  }
  return <>
    <div className="fx-wrong-tools">
      <div><button aria-pressed={!corrected} onClick={()=>toggle(false)}>待订正 {items.length-fixed}</button>
        <button aria-pressed={corrected} onClick={()=>toggle(true)}>已订正 {fixed}</button></div>
      {rows.length>1 && <Button size="sm" disabled={waiting} onClick={()=>open(rows.slice(0,5))}>连续重做 · {Math.min(rows.length,5)} 题</Button>}
    </div>
    {!visible.length && <div className="fx-empty"><BookOpen size={28}/><h3>{filtered?"没有符合筛选条件的错题":corrected?"暂无已订正的题目":fixed?"错题已全部订正":"目前没有待订正的错题"}</h3>
      <p>在支持的课件自测或知识图谱选择题中答错后，这里会自动收录。</p>
      {filtered?<Button variant="outline" onClick={clear}>清除筛选</Button>:fixed&&!corrected?<Button variant="outline" onClick={()=>toggle(true)}>查看已订正</Button>:<Button asChild variant="outline"><Link to="/wode">我的课程</Link></Button>}</div>}
    {visible.map((m,i)=>{
      const expanded=active?.token===m.token;
      const toggleRow=()=>expanded?open([]):open([m],0,i);
      const panelId="retry-"+m.token;
      return <article className="fx-item fx-wrong" key={m.token} data-expanded={expanded}>
        <div className="fx-num">{String(i+1).padStart(2,"0")}</div>
        <div className="fx-item-body"><h3><button disabled={waiting} aria-expanded={expanded} aria-controls={expanded?panelId:undefined} onClick={toggleRow}>{m.question}</button></h3>
          <p>{source(m)}</p>
          {!!m.concepts?.length && <div className="fx-concepts">{m.concepts.map(c=><Link key={c.id} to={link(m,"tupu",c.id)}>{c.name} ↗</Link>)}</div>}
          <div className="fx-meta"><small>{m.groups?"分组选择":m.multiple?"多选":"单选"} · {formatMinuteTime(m.updated)} {m.corrected?"已订正":"答错"}</small>{original(m)}</div></div>
        <Button size="sm" variant="outline" disabled={waiting} aria-expanded={expanded} aria-controls={expanded?panelId:undefined} onClick={toggleRow}>
          {expanded?"收起":m.corrected?"再练一次":"重做此题"}<ChevronDown size={14}/>
        </Button>
        {expanded && <div className="fx-retry fx-prompt" id={panelId} role="group" aria-label="错题重做">
          {batch.length>1 && <small>连续重做　{index+1} / {batch.length}</small>}
          {groups.map(({label,start},groupIndex)=>{
            const end=groups[groupIndex+1]?.start ?? item.choices.length;
            const many=item.multiple && !item.groups;
            return <fieldset key={start} disabled={waiting||!!solution} className="fx-options" aria-label={label}>
              {item.groups && <legend>{groupIndex+1}. {label}（单选）</legend>}
              {item.choices.slice(start,end).map((choice,offset)=>{
                const i=start+offset;
                return <label key={i} data-picked={picks.includes(i)} data-solution={solution?(solution.answers.includes(i)?"right":picks.includes(i)?"wrong":""):""}>
                  <input type={many?"checkbox":"radio"} name={"retry-"+start} checked={picks.includes(i)} onChange={()=>{
                    setPicks(prev=>{
                      const keep=many?prev:prev.filter(x=>x<start||x>=end);
                      return many && prev.includes(i)?prev.filter(x=>x!==i):[...keep,i].sort((a,b)=>a-b);
                    });
                    setError("");
                  }}/>
                  <span>{letters([i])}. {choice}</span>
                </label>;
              })}
            </fieldset>;
          })}
          {error && <p className="fx-error" role="alert">订正未保存。{error}</p>}
          {!solution?<Button onClick={()=>void check()} disabled={waiting||!complete}>{waiting?"正在核对…":"提交答案"}<ArrowRight size={16}/></Button>:
          <><div className="fx-answer" data-correct={solution.correct} role="status"><b>{solution.correct?"回答正确，已订正":"本次未答对，已留在待订正"}</b>
            <p>上次错选 {letters(item.previous)}　此次选 {letters(picks)}　正确答案 {letters(solution.answers)}</p>
            {solution.explanation && <p><strong>答案解析</strong>　{solution.explanation}</p>}</div>
            <div className="fx-choice">
              <Button variant="outline" onClick={()=>open(batch.map(m=>m.token===item.token && !solution.correct?{...m,previous:picks}:m),index,i)}><RotateCcw size={14}/>重新作答</Button>
              <Button onClick={()=>index+1<batch.length?open(batch,index+1,Math.max(0,rows.findIndex(row=>row.token===batch[index+1].token))):open([])}>{index+1<batch.length?"下一题":"完成并收起"}<ArrowRight size={14}/></Button>
            </div></>}
        </div>}
      </article>;
    })}
  </>;
}
