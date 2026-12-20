import { WrongBook, type Mistake } from "./cuoti";
import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, ArrowUpRight, BookOpen, Check, CheckCircle2, ChevronRight, Compass, History, Layers, ListRestart, RotateCcw, Search, X } from "lucide-react";
import { api, post } from "@/gongxiang/jiekou/qingqiu";
import { Button } from "@/gongxiang/jichu/anniu";
import { Dialog, DialogContent, DialogTitle, DialogDescription } from "@/gongxiang/jichu/duihuakuang";
import { Loading, ErrorView } from "@/gongxiang/jichu/fankui";
import { formatMinuteTime } from "@/gongxiang/jichu/shijian";
import { useSession } from "@/yingyong/huihua";
import "./fuxi.css";

type Mark = "review" | "mastered" | null;
type Source = { scope: string; title: string; scene?: string; section?: string; updated: string };
type Card = Source & {
  automatic?:boolean; wrongCount?:number; practiceCount?:number;
  id: string; name: string; english?: string; question: string; explanation: string;
  anchor?: string; state: Mark; field: string; personal?: boolean; related?: string;
};
type Reading = Source & {label:string; done:number; total:number};
type Review = {mistakes:Mistake[]; items:Card[]; records:Reading[]; explore:Card[]};
const tabs = { review:"待复习", mistakes:"错题本", mastered:"已掌握", records:"学习记录", explore:"课外拓展" };
type Tab = keyof typeof tabs;
const idOf = (card:Card) => JSON.stringify([card.scope,card.id]);
const normalize = (v:string) => v.normalize("NFKC").toLowerCase().trim();
function match(parts:(string | undefined)[], value:string) {
  const text = normalize(parts.join(" "));
  return normalize(value).split(/\s+/).every(word => text.includes(word));
}
function link(item:Source, page:"ketang"|"tupu", node?:string) {
  const [,course,...rest] = item.scope.split(":");
  const search = new URLSearchParams();
  if (course && item.scene) { search.set("scene",item.scene); search.set("version",rest.join(":")); }
  if (node) search.set("node",node);
  return (course ? `/kecheng/${encodeURIComponent(course)}/${page}` : "/xueyuan/tupu") + "?" + search;
}
function source(card:Card) {
  return [card.title,card.personal && "个人补充",card.section || card.field].filter(Boolean).join(" · ");
}
function MarkLinks({card}:{card:Card}) {
  if (card.scope==="extension") return null;
  return <div className="fx-links">
    {card.scope.startsWith("course:") && card.anchor && <Link to={link(card,"ketang")+"#"+encodeURIComponent(card.anchor)}><BookOpen size={15}/>回到原文</Link>}
    {!!card.practiceCount && <Link to={link(card,"tupu",card.id)+"&practice=1"}>去练习 · {card.practiceCount} 题</Link>}
    {card.scope!=="extension" && <Link to={link(card,"tupu",card.id)}>查看图谱<ArrowUpRight size={14}/></Link>}
  </div>;
}
export default function ReviewCenter() {
  const {user} = useSession();
  const client = useQueryClient();
  const key = ["student-review",user?.tenantId,user?.id,user?.memberId];
  const query = useQuery({queryKey:key,queryFn:({signal})=>api<Review>("/xueyuan/review",{signal}),
    staleTime:0,refetchOnWindowFocus:true,refetchOnReconnect:true});
  const [params,setParams] = useSearchParams();
  const selected = params.get("view") || "review";
  const tab:Tab = Object.hasOwn(tabs,selected) ? selected as Tab : "review";
  const corrected = params.get("done")==="1";
  const scope = params.get("source") || "";
  const concept = tab==="mistakes"?params.get("concept")||"":"";
  const search = params.get("q") || "";
  const [limit,setLimit] = useState(10);
  const [flight,setFlight] = useState(false);
  const [failure,setFailure] = useState("");
  const [notice,setNotice] = useState("");
  const [round,setRound] = useState<Card[]>([]);
  const [index,setIndex] = useState(0);
  const [revealed,setRevealed] = useState(false);
  const [learned,setLearned] = useState(0);
  const current = round[index];
  const data = query.data;
  const sources = useMemo(()=>{
    const result = new Map<string,{label:string;pending:number;known:number}>();
    if (!data) return result;
    for (const item of [...data.items,...data.records,...data.mistakes]) {
      const bucket = result.get(item.scope) || {label:item.title,pending:0,known:0};
      if ("state" in item) item.state==="review" ? bucket.pending++ : bucket.known++;
      result.set(item.scope,bucket);
    }
    return result;
  },[data]);
  useEffect(()=>{setLimit(10);},[scope,search,tab,corrected,concept]);
  function filter(next:Tab, value="", term="", done=corrected, point=concept) {
    const p=new URLSearchParams();
    if (next!=="review") p.set("view",next);
    if (next==="mistakes" && done) p.set("done","1");
    if (value) p.set("source",value);
    if (point && value && value===scope && next==="mistakes") p.set("concept",point);
    if (term) p.set("q",term);
    setParams(p,{replace:true,flushSync:true});setNotice("");setFailure("");
  }
  function start(cards:Card[]) {
    setRound(cards.slice(0,5));setIndex(0);setRevealed(false);setLearned(0);setFailure("");setNotice("");
  }
  async function change(card:Card,state:Mark,advance=false) {
    if (flight) return;
    setFlight(true);setFailure("");setNotice("");
    try {
      if (card.automatic || state!==card.state || advance) {
        const saved=await post<{concept:string;state:Mark}>("/xueyuan/marks?scope="+encodeURIComponent(card.scope),{concept:card.id,state},"PUT");
        if (saved.concept!==card.id || saved.state!==state) throw new Error("标记未确认，请重试。");
        await client.cancelQueries({queryKey:key});
        client.setQueryData<Review>(key,old=>{
          if (!old) return old;
          const updated = {...card,state,automatic:false,updated:new Date().toISOString()};
          const keep = old.items.filter(c=>idOf(c)!==idOf(card));
          return {...old,items:state?[updated,...keep]:keep, explore:old.explore.map(c=>idOf(c)===idOf(card)?updated:c)};
        });
        void client.invalidateQueries({queryKey:key});
      }
      if (advance) {
        if (state==="mastered") setLearned(n=>n+1);
        setRevealed(false);setIndex(n=>n+1);
      } else setNotice(`「${card.name}」${state==="mastered"?"已标为掌握":state==="review"?"已加入待复习":"已移除标记"}`);
    } catch (error) { setFailure(error instanceof Error ? `保存失败，请重试。${error.message}` : "保存失败，请重试。"); }
    finally { setFlight(false); }
  }
  if (!data) return query.error ? <ErrorView error={query.error} retry={()=>void query.refetch()}/> : <Loading label="正在整理复习内容…"/>;
  const all = data.items;
  const pending = all.filter(c=>c.state==="review");
  const counts = {review:pending.length,mistakes:data.mistakes.length,mastered:all.length-pending.length,records:data.records.length,explore:data.explore.length};
  const cards = (tab==="explore" ? data.explore : all.filter(c=>c.state===tab)).filter(c=>
    (!scope || c.scope===scope) && match([c.name,c.english,c.title,c.section,c.field,c.related],search));
  if (tab==="review") cards.reverse();
  if (search.trim()) {
    const exact = (c:Card) => [c.name,c.english].some(term=>term && normalize(term)===normalize(search));
    cards.sort((a,b)=>Number(exact(b))-Number(exact(a)));
  }
  const records = data.records.filter(r=>(!scope || r.scope===scope) && match([r.title,r.label,r.section],search));
  const mistakes=data.mistakes.filter(m=>(!scope || m.scope===scope) && (!concept || m.concepts?.some(c=>c.id===concept)) &&
    match([m.title,m.question,m.section,m.label,...m.choices,...(m.concepts||[]).map(c=>c.name)],search));
  const pointName=concept && data.mistakes.find(m=>m.scope===scope&&m.concepts?.some(c=>c.id===concept))?.concepts?.find(c=>c.id===concept)?.name;
  const unresolved=data.mistakes.filter(m=>!m.corrected).length;
  const wrongSources=new Set(data.mistakes.map(m=>m.scope));
  function tabSource(next:Tab) {
    if (next==="explore" || tab==="explore") return "";
    if (next==="records" && !scope.startsWith("course:")) return "";
    if (next==="mistakes" && !wrongSources.has(scope)) return "";
    return scope;
  }
  const listSize = tab==="mistakes"?mistakes.filter(m=>m.corrected===corrected).length:tab==="records"?records.length:cards.length;
  const empty = !search && !scope && !concept;
  const recent = data.records[0];
  const study = tab==="review" && cards.length>0;
  const recs = data.explore.filter(c=>!c.state).slice(0,2);
  const feedback = failure ? <p className="fx-error" role="alert">{failure}</p> : null;
  return <div className="ye-rongqi fx-page">
    <header className="fx-heading"><div><h1>个人知识复习中心</h1><p>{pending.length} 个知识点待复习，{counts.mastered} 个已掌握。{unresolved?`还有 ${unresolved} 道错题待订正。`:"暂无待订正的错题。"}</p></div>
      {study ? <Button size="lg" onClick={()=>start(cards)} disabled={flight}><Layers size={17}/>开始复习 · {Math.min(cards.length,5)} 张<ArrowRight size={16}/></Button>
        : unresolved>0 && tab!=="mistakes" ? <Button onClick={()=>filter("mistakes")}>去订正错题<ArrowRight size={16}/></Button>
        : <Button asChild variant="outline"><Link to="/wode">{tab==="mistakes"?"去课程练习":"去课程选知识点"}<ArrowUpRight size={15}/></Link></Button>}</header>
    {query.error && <div className="fx-error" role="alert">暂时无法更新，以下为上次加载的内容。<button onClick={()=>void query.refetch()}>重新加载</button></div>}
    <div className="fx-grid">
      <section className="fx-main" aria-label="复习内容">
        <nav className="fx-tabs" aria-label="复习分类">{(Object.keys(tabs) as Tab[]).map(t=><button key={t} aria-pressed={tab===t}
          onClick={()=>filter(t,tabSource(t))}>{tabs[t]}<span>{counts[t]}</span></button>)}</nav>
        <div className="fx-tools">
          <label><Search size={16}/><input type="search" aria-label="搜索复习内容" value={search} placeholder={tab==="mistakes"?"搜索题目、概念或课程":tab==="records"?"搜索课程、班级或小节":"搜索知识点、课程或英文名"} onChange={e=>filter(tab,scope,e.target.value)}/></label>
          {tab!=="explore" && <select aria-label="按来源筛选" value={scope} onChange={e=>filter(tab,e.target.value,search)}><option value="">全部来源</option>
            {scope && !sources.has(scope) && <option value={scope}>原来源已不可用</option>}
            {[...sources].filter(([k])=>tab==="mistakes"?wrongSources.has(k)||k===scope:tab!=="records" || k.startsWith("course:")).map(([k,x])=><option key={k} value={k}>{x.label}</option>)}</select>}
        </div>
        {concept && <button className="fx-filter-note" onClick={()=>filter(tab,scope,search,corrected,"")}>{pointName||"所选知识点"} · 取消筛选 <X size={14}/></button>}
        <div className="fx-context">{tab==="mistakes"?"答错即收录。看提示后在原题改对，仍保留在待订正。在这里重做答对后移至已订正。":tab==="explore"?"平台原创案例 · 根据已标记的概念优先推荐，选学不计入课程进度。":tab==="records"?"每门课在各班级的最近一次同步记录。":tab==="review"?"关联错题全部订正后，自动加入的知识点会移出。可选择「订正后保留」。":"掌握情况由你标记，随时可以放回待复习。"}</div>
        {!round.length && feedback}{notice && <p role="status" className="fx-notice">{notice}</p>}
        {tab==="mistakes" ? <WrongBook key={JSON.stringify([scope,search,corrected,concept])} items={mistakes} limit={limit} link={link} corrected={corrected}
          filtered={!empty} toggle={done=>filter(tab,scope,search,done)} clear={()=>filter(tab)}/> : tab==="records" ? records.slice(0,limit).map(r=><article key={r.scope+"|"+r.scene} className="fx-record">
          <div><small><History size={13}/>{formatMinuteTime(r.updated)}　{r.label}</small><h3>{r.title}</h3><p>{r.section?"上次读到 · "+r.section:"已阅读课件"}</p>
          <div className="fx-track"><i style={{width:(r.total?Math.min(100,100*r.done/r.total):0)+"%"}}/></div><small>{r.done} / {r.total} 节已读</small></div>
          <Link to={link(r,"ketang")} className="fx-text">{r.done===r.total?"回顾课件":"继续学习"}<ArrowRight size={15}/></Link></article>) :
        cards.slice(0,limit).map((card,i)=><article className="fx-item" key={idOf(card)}>
          <div className="fx-num">{String(i+1).padStart(2,"0")}</div>
          <div className="fx-item-body"><h3><button onClick={()=>start([card])} disabled={flight}>{card.name}</button></h3>
            <p>{source(card)}{tab==="explore" && card.state && <b className="fx-label">{tabs[card.state]}</b>}</p>
            {card.scope==="extension" && <p className="fx-reason">{card.related?`关联「${card.related}」 · `:""}{card.question}</p>}
            {!!card.wrongCount && <Link className="fx-auto" to={"/fuxi?"+new URLSearchParams({view:"mistakes",source:card.scope,concept:card.id})}>{card.automatic?"由错题加入 · ":""}{card.wrongCount} 题待订正 →</Link>}
            <div className="fx-meta">{card.updated && <small>{formatMinuteTime(card.updated)} {card.automatic?"答错":"标记"}</small>}<MarkLinks card={card}/></div>
          </div>
          <div className="fx-buttons">
            <Button size="sm" variant="outline" disabled={flight} onClick={()=>start([card])}>{tab==="explore"?"试一题":"回想一下"}<ChevronRight size={14}/></Button>
            <button className="fx-text" disabled={flight} onClick={()=>void change(card,card.state==="review"?"mastered":"review")}>{card.state==="review"?<><Check size={15}/>标为已掌握</>:card.state==="mastered"?<><RotateCcw size={14}/>再复习</>:<>加入待复习</>}</button>
            {card.automatic && <button className="fx-text" disabled={flight} onClick={()=>void change(card,"review")}>订正后保留</button>}
            {card.state && !card.automatic && <button className="fx-remove" aria-label={"移除标记 "+card.name} disabled={flight} title="移除标记" onClick={()=>void change(card,null)}><X size={14}/></button>}
          </div>
        </article>)}
        {tab!=="mistakes" && !listSize && <div className="fx-empty"><ListRestart size={31}/><h3>{!empty?"没有符合条件的内容":tab==="review"?"待复习已清空":tab==="records"?"暂无阅读记录":"还没有已掌握的知识点"}</h3>
          <p>{!empty?"试试其他关键词或来源。":"打开课程知识图谱，选中知识点并标记，也可以从课外案例开始。"}</p>
          {!empty?<Button variant="outline" onClick={()=>filter(tab)}>清除筛选</Button>:<div><Button asChild variant="outline"><Link to="/wode">我的课程</Link></Button> <Button onClick={()=>filter("explore")}>浏览课外拓展</Button></div>}</div>}
        {listSize>limit && <button className="fx-more" onClick={()=>setLimit(n=>n+10)}>再显示 {Math.min(10,listSize-limit)} 条 · 共 {listSize} 条</button>}
      </section>
      <aside className="fx-side">
        {recent && <section className="fx-resume"><small><BookOpen size={16}/>最近阅读</small><h3>{recent.title}</h3><p>{recent.section}</p>
          <Link to={link(recent,"ketang")}>继续学习<ArrowRight size={16}/></Link></section>}
        <section><h2>按来源查看</h2><p>包含手动标记和错题关联的知识点</p>
          {[...sources].filter(([,x])=>x.pending+x.known).map(([k,x])=><button className="fx-bucket" key={k} onClick={()=>filter(x.pending?"review":"mastered",k)}>
            <strong>{x.label}</strong><div className="fx-track"><i style={{width:100*x.known/(x.pending+x.known)+"%"}}/></div><small>已掌握 {x.known}　待复习 {x.pending}</small></button>)}
          {!all.length && <Link className="fx-text" to="/xueyuan/tupu">从学科图谱开始<ArrowRight size={14}/></Link>}
        </section>
        {!!recs.length && <section><h2><Compass size={19}/>课外拓展</h2>
          {recs.map(c=><button key={c.id} className="fx-suggest" onClick={()=>start([c])} disabled={flight}><span>{c.name}<small>{c.related?"关联「"+c.related+"」":c.field}</small></span><ChevronRight size={16}/></button>)}
          <button className="fx-text" onClick={()=>filter("explore")}>查看全部拓展<ArrowRight size={15}/></button></section>}
      </aside>
    </div>
    <Dialog open={round.length>0} onOpenChange={open=>{if(!open&&!flight){setRound([]);setFailure("");}}}>
      <DialogContent className="fx-dialog" showCloseButton={!flight}>
        <DialogTitle>{current?`回想练习　${index+1} / ${round.length}`:"本轮复习完成"}</DialogTitle>
        <DialogDescription>{current?source(current):`共复习 ${round.length} 张，${learned} 张标为已掌握，${round.length-learned} 张留在待复习。`}</DialogDescription>
        {current?<div key={idOf(current)} className="fx-prompt"><h2>{current.name}</h2><p>{current.question || "试着用自己的话解释这个概念，并举一个例子。"}</p>
          {revealed?<><div className="fx-answer"><b>{current.scope==="extension"?"参考解法":"知识点解释"}</b><p>{current.explanation||"可回到原图谱查看上下文。"}</p></div><MarkLinks card={current}/>{feedback}
            <div className="fx-choice"><Button variant="outline" disabled={flight} onClick={()=>void change(current,"review",true)}><RotateCcw size={15}/>还要复习</Button>
            <Button disabled={flight} onClick={()=>void change(current,"mastered",true)}><Check size={15}/>已掌握</Button></div></>:<Button onClick={()=>setRevealed(true)}>查看参考答案<ArrowRight size={15}/></Button>}
        </div>:<Button onClick={()=>setRound([])}><CheckCircle2 size={16}/>返回复习中心</Button>}
      </DialogContent>
    </Dialog>
  </div>;
}
