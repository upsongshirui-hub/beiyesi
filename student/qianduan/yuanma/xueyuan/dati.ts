import { useCallback, useEffect } from "react";
import { useQueryClient, type QueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { ApiError, post } from "@/gongxiang/jiekou/qingqiu";
import { useSession } from "@/yingyong/huihua";

export type Attempt = {scope:string;scene:string;qid:string;selected:number[];token?:string};
export type Result = {correct:boolean;recorded:boolean;answers:number[];explanation:string};
type Event = Attempt & {memberId:string; requestId:string};
const queues = new Map<string, Event[]>();
const sending = new Set<string>();
const storageKey = (id:string) => "jinke-practice:1:"+id;
function queue(id:string) {
  let items=queues.get(id);
  if (items) return items;
  try {
    const cached=JSON.parse(sessionStorage.getItem(storageKey(id))||"[]");
    if (Array.isArray(cached)) items=cached.filter(e=>e?.memberId===id && typeof e.requestId==="string");
  } catch { /* session storage may be unavailable */ }
  const result=items||[];
  queues.set(id,result);
  return result;
}
function persist(id:string) {
  try {
    const list=queue(id);
    if (list.length) sessionStorage.setItem(storageKey(id),JSON.stringify(list));
    else sessionStorage.removeItem(storageKey(id));
    return true;
  } catch { return false; }
}
// A correct choice immediately following a wrong choice must arrive second.
// Keep only short option indices in this tab, never lesson content or solutions.
async function deliver(id:string, client:QueryClient) {
  const list=queue(id);
  if (sending.has(id)||!list.length) return;
  sending.add(id);
  try {
    while (list.length) {
      const {requestId,...body}=list[0];
      try {
        const result=await post<Result>("/xueyuan/review/answer",body,"POST",requestId);
        if (result.recorded) {
          toast.success("已收进错题本，原题改对后仍可复习",{id:"practice-saved"});
          void client.invalidateQueries({queryKey:["student-review"]});
          void client.invalidateQueries({queryKey:["academy"]});
        }
      } catch (err) {
        if (!(err instanceof ApiError && [403,404,409,422].includes(err.status))) {
          toast.warning(persist(id)?"答题记录待同步，联网后在此标签页自动重试。":"答题记录待同步，暂时请勿关闭页面。",{id:"practice-pending"});
          break;
        }
        toast.error("答题记录未保存。"+err.message,{id:"practice-saved"});
      }
      list.shift();persist(id);
    }
  } finally { sending.delete(id); }
}
export function usePracticeDelivery() {
  const id=useSession().user?.memberId;
  const client=useQueryClient();
  useEffect(()=>{
    if (!id) return;
    const retry=()=>void deliver(id,client);
    retry();window.addEventListener("online",retry);
    const timer=window.setInterval(retry,20000);
    return ()=>{window.removeEventListener("online",retry);window.clearInterval(timer);};
  },[id,client]);
}
export function usePractice() {
  const id=useSession().user?.memberId;
  const client=useQueryClient();
  return useCallback((attempt:Attempt)=>{
    if (!id) return;
    const items=queue(id);
    if (items.length>=250) {toast.error("待同步记录较多，请联网后再作答。");return;}
    items.push({...attempt,memberId:id,requestId:crypto.randomUUID()});
    persist(id);void deliver(id,client);
  },[client,id]);
}
export async function retryQuestion(id:string, body:Attempt) {
  if (queue(id).some(e=>e.qid===body.qid && e.scene===body.scene && e.scope===body.scope)) {
    throw new Error("原题作答尚在同步，请稍后重试。");
  }
  return post<Result>("/xueyuan/review/answer",{...body,memberId:id});
}
