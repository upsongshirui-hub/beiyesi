import { practiceRead } from "./chuangkou";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, BookOpen, ChartNoAxesCombined, ClipboardList, Layers, MapPin, NotebookPen, Store, Landmark } from "lucide-react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { useSession } from "@/yingyong/huihua";
import { exchange } from "./shichang";
import "./changnei.css";

export const scenes = {
  shift: { place:"栖木咖啡", project:"cafe", role:"值班经理", title:"团购周的排班与备货", npc:"mia",
    hint:"用八周小票制订七天班表。团购会带来新收入，还是挤走散客？", target:"trial", next:"三轮试营业" },
  risk: { place:"小镇银行", project:"bank", role:"风控复核员", title:"授信策略复核", npc:"suqing",
    hint:"用 300 笔历史样本重算错拒和坏账成本。贷后回访值得投入吗？", target:"E-03", next:"三轮信贷签批" },
};
export type Job = keyof typeof scenes;
type Section = "main" | "single" | "business" | "free" | "archive";
type Store = { id:string; name:string; guest:string; feature:string };
type Summary = { status:"new"|"open"|"closed"; number:number; note?:string; story?:string; bench?:string;
  credit?:string; store?:string; stores?:Store[] };

export function useSection(bank:boolean) {
  const [params, setParams]=useSearchParams();
  const raw=params.get("section");
  const section:Section=raw==="story" || raw==="single" ? "single" : raw==="archive"?"archive":raw==="free"?"free":bank&&raw!=="main"?"business":"main";
  const change=(value:Section)=>setParams(previous=>{
    const next=new URLSearchParams(previous);
    next.set("section",value);
    return next;
  },{replace:true});
  return [section,change] as const;
}

export function SceneSwitch({id,section,change,count,total}:{id:string; section:Section; change:(value:Section)=>void; count:number; total:number}) {
  const options:[Section,typeof Store,string,string][]=[
    ["main",ClipboardList,"岗位实训",`连续课程 · ${count}/${total}`],
    ["single",Layers,"专项训练","独立选练"],
    ["archive",BookOpen,"经营档案","报告与评价"],
  ];
  if(id==="cafe")options.splice(2,0,["free",Store,"自由经营","正式门店 · 16 轮"]);
  if(id==="bank")options.unshift(["business",Landmark,"客户服务","存取款与经营贷"]);
  return <div className="cn-switch" role="group" aria-label="任务类型">
    {options.map(([id,Icon,label,detail])=><button type="button" key={id} aria-label={label} aria-pressed={section===id} onClick={()=>change(id)}>
      <Icon aria-hidden size={19}/><span><b>{label}</b><small>{detail}</small></span>
    </button>)}
  </div>;
}

export function legacy(mode:"story"|"bench"|"credit", store?:string, tool?:"lab") {
  window.parent.postMessage({type:"town-legacy",mode,store,tool},location.origin);
}

export function Portrait({id}:{id:string}) {
  return <img className="cn-portrait" data-character={id} alt="" src="/xiaozhen/static/assets/placeholder-portrait.svg"/>;
}

export function SceneBoard({code}:{code:Job}) {
  const {user}=useSession();
  const client=useQueryClient();
  const key=["town-scene",user?.id,code];
  const read=(signal?:AbortSignal,store?:string)=>exchange<Summary>(`scene/${code}`,{step:"summary",store},signal);
  const summary=useQuery({queryKey:key,gcTime:0,...practiceRead,refetchOnWindowFocus:false,
    queryFn:({signal})=>read(signal)});
  const select=useMutation({
    mutationFn:async (store:string)=>{
      const next=await read(undefined,store);
      await exchange("coffee/store",{store});
      return next;
    },
    onSuccess:next=>client.setQueryData(key,next),
  });
  const d=summary.data, t=scenes[code], cafe=code==="shift";
  if(summary.isPending) return <p role="status">正在读取任务进度…</p>;
  if(!d) return <div role="alert">{summary.error?.message || "任务进度尚未载入。"}
    <button type="button" className="sj-link" onClick={()=>void summary.refetch()}>重新读取</button></div>;
  const progress = d.status==="closed" ? `第 ${d.number} 份 · 查看复盘` : d.status==="open" ? `第 ${d.number} 份 · 继续任务` : "领取任务";
  const current=d.stores?.find(s=>s.id===d.store);
  return <section aria-label="专项训练" className="cn-board" aria-busy={select.isPending}>
    {cafe && !current && <p role="status">当前服务只支持原分配门店，更新服务后可切换门店。</p>}
    {cafe && current && <div className="cn-shop">
      <div role="group" aria-label="选择门店"><b><MapPin size={16}/>选择门店</b>
        {d.stores?.map(s=><button key={s.id} type="button" data-store={s.id} aria-pressed={d.store===s.id}
          disabled={select.isPending} onClick={()=>s.id!==d.store && select.mutate(s.id)}>{s.name}</button>)}
      </div>
      <p role="status">{select.isPending?"正在切换门店…":`${current?.guest} · ${current?.feature}。`} <span>选店只影响林晓的案例、工作台和排班。各店分开存档，试营业和正式店固定为栖木咖啡。</span></p>
      {select.error && <p role="alert" className="jj-risk">切换未完成，请重试。{select.error.message}</p>}
    </div>}
    <div className="jj-section"><h2>综合案例</h2><small>沿用原存档 · 与岗位考核分开</small></div>
    <div className="cn-roles" inert={select.isPending}>
      {cafe ? <button type="button" onClick={()=>legacy("story",d.store)}>
        <span><Portrait id="linxiao"/><span><small>协助林晓 · 门店助理</small><b>林晓的两周</b></span></span>
        <p>从收银小票里找异常，比较预测方法，签下十四天的冷链配送单，再回店核对经营结果。</p>
        <strong>{d.story}<ArrowRight size={15}/></strong>
      </button> : <button type="button" onClick={()=>legacy("credit")}>
        <span><Portrait id="heming"/><span><small>独立 NPC 案例 · 信贷实习</small><b>进入小镇银行柜台</b></span></span>
        <p>面谈阿依古丽、林晓、周伯和小谭，核对原件、签批额度，三个月后回访。</p>
        <strong>{d.credit}<ArrowRight size={15}/></strong>
      </button>}
    </div>
    <div className="jj-section"><h2>单项工具</h2><small>任选练习 · 不生成正式订单</small></div>
    <div className="cn-roles" inert={select.isPending}>
        {cafe && <button type="button" onClick={()=>legacy("bench",d.store)}>
          <span><Portrait id="laogu"/><span><small>向老顾询价 · 销量分析师</small><b>预测工作台</b></span></span>
          <p>分解销售序列，诊断相关性，比较平滑模型与豆价，导出实验笔记。</p>
          <strong>{d.bench}<ArrowRight size={15}/></strong>
        </button>}
        <Link to={`/shijian?view=${code}${d.store?`&store=${d.store}`:""}`} replace>
          <span><Portrait id={t.npc}/><span><small>{cafe?"米娅下单":"苏晴委托"} · {t.role}</small><b>{t.title}</b></span></span>
          <p>{t.hint}</p><strong>{progress}<ArrowRight size={15}/></strong>
        </Link>
        {cafe && <button type="button" onClick={()=>legacy("bench",d.store,"lab")}>
          <span><span className="cn-portrait cn-chart"><ChartNoAxesCombined size={25}/></span><span><small>工作台工具 · 共用本店日账</small><b>自由实验</b></span></span>
          <p>拖动滞后天数，比较散点图、月度热力图和同期走势，寻找客流规律。</p>
          <strong>直接看图<ArrowRight size={15}/></strong>
        </button>}
    </div>
  </section>;
}

// 只有学生点击报告中的“带回”才携带这次的文字摘录；引用仍需本人确认，不覆盖已填内容。
export function useNote(job:Job):string {
  const { state }=useLocation();
  return state?.job===job && typeof state.note==="string" ? state.note : "";
}
export function Handoff({note,value="",update}:{note:string;value?:string;update?:(text:string)=>void}) {
  if(!note) return null;
  const text = value ? value+"\n"+note : note;
  const added=value.includes(note);
  return <aside className="cn-note">
    <b><NotebookPen size={15}/> 岗位交接单</b><p>{note}</p>
    <small>仅作比较，不能替代本轮的销量或还款凭证。</small>
    {update && <button type="button" disabled={added || text.length>180} className="sj-link" onClick={()=>update(text)}>
      {added ? "已引用" : text.length>180 ? "剩余字数不足，请手动摘录" : "引用到判断依据"}</button>}
  </aside>;
}
