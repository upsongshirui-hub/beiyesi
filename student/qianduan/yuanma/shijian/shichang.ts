import { useQuery } from "@tanstack/react-query";
import { ApiError } from "@/gongxiang/jiekou/qingqiu";
import { practiceRead } from "./chuangkou";
import { useSession } from "@/yingyong/huihua";
import type { Wallet } from "./shuju";

// 上游引用在存档中统一用 UTC，在页面与同一张回执的封存时间用同一本地时区。
export const evidenceTime = (text:string) => text.replace(/\b\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:Z|\+00:00)/g,
  t=>Number.isNaN(Date.parse(t))?t:new Date(t).toLocaleString("zh-CN"));

// 经营账用分/克，个人钱包用整枚货币。计算只在后端执行。
export const money = (cents: number) => (cents / 100).toLocaleString("zh-CN", {
  minimumFractionDigits: cents % 100 ? 2 : 0, maximumFractionDigits: 2,
});
export const kg = (grams: number) => (grams / 1000).toLocaleString("zh-CN", { maximumFractionDigits: 3 });
export const delta = (n: number) => (n > 0 ? "+" : "") + money(n);
export type Mode = "trial" | "solo";
export type Market = { payable?:number;overdue?:number;principal?:number; interest?:number; cash: number; credit: number; price: number; stock: number; book: number;
  arrears: number; supply: number; replacement: number };
export type Hypothesis = {strategy:string;demand:string;sold:string;profit:string;cash:string};
export type Plan = { report_no?:number; deferred?:boolean; hypothesis?:Hypothesis; beans: number; fresh: number; price: number; shifts: number; forecast: number; reason: string };
export type Scenario = {material:number;contribution:number;breakeven:number;revenue:number;cost:number;due:number;coverage:number; price:number; demand:number; sold:number; profit:number; flow:number; cash:number; credit:number };
export type Preview = {migration?:(string|number)[][]; scenarios:Scenario[]; funds: number; limit: number; capacity: number; fixed: number; beans: number;
  fresh: number; cost: number; target: number; ready: number; advance: number };
export type Result = Omit<Preview,"scenarios"> & { payable?:number;supplier_paid?:number;peers: number; peer_filled: number; remaining: number; allocated: number;
  unfilled: number; demand: number; sold: number; lost: Record<string, number>; revenue: number;
  beans_cost: number; fresh_cost: number; paid_fixed: number; repaid: number; due: number; paid: number;
  flow: number; profit: number; coverage: number; next: Market };
export type Choice = "credit" | "price" | "beans";
export type Evidence = "order" | "sales" | "bank" | "quote";
export type Report = { evidence: Evidence[]; comparison: Choice; note: string };
type Replay = { value: number; sold: number; flow: number; quote: number; credit: number };
export type Loan = {receipts?:number;purchases?:number;budget?:number;status:"pending"|"missing"|"approved"|"signed"|"funded"|"rejected"|"repaid"|"expired"|"arrears"; requested:number; approved?:number; interest?:number; message:string; revision:number};
type RoundState = { loan?:Loan; payroll?:{salary:number;interest:number}; week: number; opening: Market };
export type Sealed = RoundState & { reference?:{number:number;closed:string;source:string;forecast:number;cups:number;price:number}; decision: Plan; result: Result; receipts: {ref: string; memo: string; amount: number}[];
  comparisons: Record<Choice, Replay>; review?: Report; reward?: number };
type Week = { round_no: number; date_start: string; date_end: string; config: { total_rounds: number } };
export type Receipt = Week & { status: "closed"; closed_at: string; state: Sealed };
export type Term = { started_at: string; ended_at: string | null; decisions: number; revenue: number; profit: number; defaults: number };
export type Snapshot = {
  report?:{number:number;closed:string; source:string; forecast:number; note:string}; mode: Mode; current: Receipt | (Week & { status: "open"; state: RoundState });
  market: Market; wallet: Wallet; history: Receipt[]; term: Term | null; term_history: Term[];
  npcs: { laogu: { announcement: string; advice?: string }; heming: { announcement: string } };
};

// 任期只由正式任免改变；实训凭据仅驻留在当前浮窗，仅向教学接口发送。
let practiceTicket = "";
export async function enterPractice(track:string) {
  const data=await exchange<{ticket:string}>("placement",{track});
  practiceTicket=data.ticket;
  return data.ticket;
}
export function leavePractice(ticket:string) {
  if (!ticket) return;
  if(practiceTicket===ticket) practiceTicket="";
  void fetch("/xiaozhen/api/jingji/placement",{method:"POST",keepalive:true,credentials:"same-origin",
    headers:{"Content-Type":"application/json","X-Town-Practice":ticket},body:JSON.stringify({track:null})}).catch(()=>{});
}

export async function exchange<T>(path: string, data: object, signal?: AbortSignal): Promise<T> {
  const headers:Record<string,string>={"Content-Type":"application/json"};
  if(practiceTicket && (path==="coffee/brief" || /^(lab|work)\//.test(path) || (data as {mode?:string}).mode==="trial")) headers["X-Town-Practice"]=practiceTicket;
  const res = await fetch(`/xiaozhen/api/jingji/${path}`, { method: "POST", credentials: "same-origin",
    signal: signal && AbortSignal.any([signal, AbortSignal.timeout(15000)]), headers, body: JSON.stringify(data) });
  const value = await res.json().catch(() => null);
  if (!res.ok || !value) throw new ApiError(res.status === 404 ? "单人经营已关闭，原有实验仍可使用。" :
    typeof value?.detail === "string" ? value.detail : "暂时无法连接小镇，请检查网络后重试。", res.ok ? 502 : res.status);
  return value;
}

export function useMarket(mode: Mode = "solo") {
  const { user } = useSession();
  const key = ["town-market", user?.id, mode];
  const query = useQuery({ queryKey: key, queryFn: ({signal}) => exchange<Snapshot>("open", {mode}, signal),
    staleTime: 0, gcTime:0, ...practiceRead, refetchOnWindowFocus: true });
  return { ...query, key };
}
