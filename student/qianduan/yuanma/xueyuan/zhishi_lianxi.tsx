import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { ChevronDown, RotateCcw } from "lucide-react";
import { Button } from "@/gongxiang/jichu/anniu";
import { useSession } from "@/yingyong/huihua";
import { retryQuestion, type Result } from "./dati";
import type { Practice } from "./shuju";

export function wrongBook(scope:string, concept:string) {
  return "/fuxi?"+new URLSearchParams({view:"mistakes",source:scope,concept});
}
export function PointPractice({questions,scope,scene,concept,expand}:{
  questions:Practice[];scope:string;scene:string;concept:string;expand:boolean;
}) {
  const {user}=useSession();
  const client=useQueryClient();
  const panel=useRef<HTMLElement>(null);
  const [open,setOpen]=useState(expand);
  // The list is sorted by unresolved mistakes on the server. Keep this round's
  // order stable while the graph refreshes following a wrong answer.
  const [round]=useState(()=>questions.map(q=>q.qid));
  const [index,setIndex]=useState(0);
  const [picked,setPicked]=useState<number[]>([]);
  const [answer,setAnswer]=useState<Result>();
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  useEffect(()=>{
    if(!open)return;
    const raf=requestAnimationFrame(()=>panel.current?.scrollIntoView({block:"nearest"}));
    return ()=>cancelAnimationFrame(raf);
  },[open,index,answer]);
  const question=questions.find(q=>q.qid===round[index]);
  if(!question)return null;
  const q=question, multiple=q.multiple&&!q.groups;
  const groups=q.groups??[{start:0,label:multiple?"多选":"单选"}];
  const complete=multiple?picked.length>0:picked.length===groups.length;
  function reset(next:number){setPicked([]);setAnswer(undefined);setError("");setIndex(next);}
  async function submit(){
    if(!user?.memberId||busy||!complete||answer)return;
    setBusy(true);setError("");
    try {
      const grade=await retryQuestion(user.memberId,{scope,scene,qid:q.qid,selected:picked});
      setAnswer(grade);
      if(grade.recorded){
        void client.invalidateQueries({queryKey:["student-review"]});
        void client.invalidateQueries({queryKey:["academy"]});
      }
    } catch(err) {setError(err instanceof Error?err.message:"提交失败，请稍后再试。");}
    finally {setBusy(false);}
  }
  return <section className="xy-practice" ref={panel}>
    <button className="xy-practice-toggle" onClick={()=>setOpen(v=>!v)} aria-expanded={open}>
      <strong>{open?q.kind:"随堂练习"}</strong><span>{open?`${index+1} / ${round.length}`:`${round.length} 题 · 开始作答`}<ChevronDown size={15}/></span>
    </button>
    {open && <div className="xy-practice-body">
      <p>{q.question}</p>
      {groups.map(({start,label},g)=>{
        const end=groups[g+1]?.start??q.choices.length;
        return <fieldset key={start} disabled={busy||!!answer}>
          <legend>{label}</legend>
          {q.choices.slice(start,end).map((choice,offset)=>{
            const i=start+offset;
            return <label key={i} data-picked={picked.includes(i)} data-result={answer?(answer.answers.includes(i)?"right":picked.includes(i)?"wrong":""):""}>
              <input type={multiple?"checkbox":"radio"} name={`point-${q.qid}-${g}`} checked={picked.includes(i)} onChange={()=>{
                setPicked(prev=>{
                  const keep=multiple?prev:prev.filter(x=>x<start||x>=end);
                  return multiple&&prev.includes(i)?prev.filter(x=>x!==i):[...keep,i].sort((a,b)=>a-b);
                });setError("");
              }}/><span>{String.fromCharCode(65+i)}. {choice}</span>
            </label>;
          })}
        </fieldset>;
      })}
      {error && <p role="alert">未能提交，选择已保留。{error}</p>}
      {!answer?<Button size="sm" onClick={()=>void submit()} disabled={busy||!complete}>{busy?"正在核对…":"提交答案"}</Button>:<>
        <div className="xy-practice-result" role="status" data-right={answer.correct}>
          <b>{answer.correct?"回答正确":"已收进错题本"}</b> · 正确答案 {answer.answers.map(i=>String.fromCharCode(65+i)).join("、")}
          {answer.explanation&&<p><b>答案解析</b>　{answer.explanation}</p>}
          {(!answer.correct||q.pending)&&<Link to={wrongBook(scope,concept)}>去错题本独立订正 →</Link>}
        </div>
        <div className="xy-practice-actions"><Button size="sm" variant="outline" onClick={()=>reset(index)}><RotateCcw size={13}/>再练一次</Button>
          {index+1<round.length?<Button size="sm" onClick={()=>reset(index+1)}>下一题</Button>:<Button size="sm" onClick={()=>{reset(0);setOpen(false);}}>完成练习</Button>}</div>
      </>}
    </div>}
  </section>;
}
