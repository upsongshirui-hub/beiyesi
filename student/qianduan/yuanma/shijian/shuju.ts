import { useQuery } from "@tanstack/react-query";
import { api, ApiError, post } from "@/gongxiang/jiekou/qingqiu";
import { useSession } from "@/yingyong/huihua";

export type Concept = { id: string; name: string; mastered?: boolean };
export type Chapter = { id: string; title: string };
export type VarMeta = { label: string; unit: string; initial: number; max?: number; good?: "up" | "down" | "none" };
export type Role = { name: string; title: string; tone: string };
export type MapNode = { id: string; title: string; type: string; chapter: string; ending: boolean };
export type MapEdge = { start: string; end: string; label: string; choice?: string };
export type StoryMap = { chapters: Chapter[]; nodes: MapNode[]; edges: MapEdge[]; endings: { id: string; title: string; tone: string }[] };
export type Progress = { percent: number; chapter: string; chapter_index: number; chapter_title: string; scene_title: string };
export type AttemptSummary = { id: string; status: "active" | "finished" | "abandoned"; score: number | null; ending: string;
  assignment_id: string | null; updated_at: string; progress: Progress; vars: Record<string, number> };
export type Assignment = { id: string; package: string; title: string; note: string; status: string; due_at: string | null;
  classroom: string; classroom_id: string; done?: boolean; params: Record<string, unknown> };
export type PackageMeta = {
  id: string; title: string; subtitle: string; discipline: string; form: string; engine: string; minutes: number; people: string;
  summary: string; cover: string; prerequisites: Concept[]; concepts: Concept[]; chapters: Chapter[]; scenes: number; endings: number;
};
export type PackageItem = PackageMeta & { attempt: AttemptSummary | null; best: number | null; endings_found: string[]; assignments: Assignment[] };
export type Planned = { id: string; title: string; discipline: string; form: string; minutes: number; people: string; summary: string; stage: string; cover: string };
export type Catalog = { items: PackageItem[]; planned: Planned[]; resume: (AttemptSummary & { package: string; cover: string; title: string; discipline: string; form: string }) | null };
export type Brief = PackageMeta & { roles: Record<string, Role>; assumptions: string[]; vars: Record<string, VarMeta>; map: StoryMap;
  rubric: Record<string, number>; attempts: AttemptSummary[]; assignments: Assignment[]; endings_found: string[] };

export type Viz =
  | { kind: "table"; title?: string; columns: string[]; rows: (string | number)[][] }
  | { kind: "bars" | "hist"; title?: string; unit?: string; items: { label: string; value: number; hl?: boolean }[] }
  | { kind: "lines"; title?: string; unit?: string; x: string[]; series: { name: string; values: number[] }[] }
  | { kind: "stats"; items: [string, string][] };

export type Field = { key: string; label: string; type: "range"; min: number; max: number; step: number; unit: string; help?: string; concept?: string };
export type SimReport = { quarter: number; price: number; rival: number; stores: number; staff: number; marketing: number; cups: number;
  per_store: number; revenue: number; bean: number; costs: Record<string, number>; profit: number; margin: number;
  parts: { label: string; value: number }[]; notes: string[]; reason?: string };
export type MarketResult = { round: number; role: "buyer" | "seller"; value: number; quote: number; trades: { price: number; tick: number; me: boolean }[];
  eq: { q: number; low: number; high: number; price: number; surplus: number }; efficiency: number; profit: number; traded: boolean;
  mean: number | null; demand: number[]; supply: number[]; ceiling: number | null; tax: number; count: number };

export type SceneView = {
  id: string; type: string; chapter: string; title: string; concept: string | null;
  lines: { role: string; text: string }[]; hints: number; hints_used: number; hint_texts: string[];
  choices?: { id: string; label: string; desc: string; tag: string }[];
  question?: string; options?: (string | { id: string; label: string; desc: string; code: string })[];
  prompt?: string; unit?: string; table?: Viz | null; placeholder?: string; min?: number; text?: string; final?: boolean;
  viz?: Viz[];
  // sim
  round?: number; rounds?: number; fields?: Field[]; last?: Record<string, number>; rival?: number; bean?: number;
  history?: (SimReport | { round: number; mean: number | null; efficiency: number; trades: MarketResult["trades"] })[]; assumptions?: string[]; reason_min?: number;
  // ledger
  doc?: { title: string; issuer: string; items: [string, string][]; no: string; stamp: string };
  accounts?: { name: string; element: string }[]; journal?: { no: string; title: string; lines: [string, string, string][] }[];
  trial?: Viz | null; voucher_title?: string;
  // market
  card?: { role: "buyer" | "seller"; value: number }; rule?: { ceiling: number | null; tax: number }; traders?: number;
  // price-lever (D-03 算法定价)
  slots?: string[]; weathers?: string[]; price_min?: number; price_max?: number; price_grid?: Record<string, number>;
  demand_heatmap?: number[][]; preview_revenue?: number; preview_cups?: number; policy_cap?: number;
};
export type Feedback = { tone: "good" | "bad" | "warn" | "neutral"; title: string; text: string; concept?: string } | null;
export type ActResult = { feedback: Feedback; changes: Record<string, number>; retry: boolean;
  detail?: { report?: SimReport; result?: MarketResult; viz?: Viz[]; entry?: unknown; preview?: { cups: number; revenue: number; profit: number } } | null };
export type WalletEntry = { ts: string; scene: string; amount: number; balance: number; memo: string };
export type Wallet = { badge?:boolean; version:number; savings:number; savings_entries:WalletEntry[]; experience?: number; balance: number; role: string | null; entries: WalletEntry[] };
export type AttemptView = {
  attempt: { id: string; package: string; status: string; scene: string; score: number | null; ending: string; assignment_id: string | null;
    progress: Progress; hint_count: number; hint_limit: number };
  scene: SceneView; vars: Record<string, number>; flags: string[]; visited: string[];
  choices: { scene: string; choice: string }[]; log: { scene: string; title: string; action: string; label: string; tone: string }[];
  wallet?: Wallet;
};
export type Review = {
  attempt: AttemptSummary; package: PackageMeta; ending: { id: string; title: string; tone: string; text: string }; score: number;
  dims: { key: string; name: string; value: number; weight: number }[];
  moments: { scene: string; title: string; text: string; concept: string | null; tone: string }[];
  map: StoryMap; visited: string[]; choices: { scene: string; choice: string }[];
  concepts: { id: string; name: string; results: boolean[] }[]; reflections: { scene: string; prompt: string; text: string }[];
  rounds: (SimReport | MarketResult)[]; vars: Record<string, number>; varsMeta: Record<string, VarMeta>; hints: number;
  mistakes: Record<string, number>; cohort: { count: number; percentile: number; bins: number[]; scope: string };
  endings: { id: string; title: string; tone: string }[];
};

export function usePractice<T>(path: string | null) {
  const { user } = useSession();
  return useQuery({
    queryKey: ["practice", user?.id, path],
    queryFn: async ({ signal }) => {
      try { return await api<T>(path!, { signal }); }
      catch (error) {
        // 实践包列表是平台内置的，正常情况下不会 404；出现 404 说明后端仍是旧版本。
        if (error instanceof ApiError && error.status === 404 && path === "/shijian/packages")
          throw new ApiError("经管实验室暂不可用，请刷新页面或联系管理员检查服务版本。", 404);
        throw error;
      }
    },
    enabled: !!path,
    // 作答可能在几秒内开始或结束，回简报和大厅时不能沿用平台默认的 30 秒缓存。
    staleTime: 0,
    refetchOnMount: "always",
  });
}

export const startAttempt = (pid: string, body: { assignment_id?: string | null; restart?: boolean }) =>
  post<AttemptView>("/shijian/packages/" + encodeURIComponent(pid) + "/start", body);
export const actOn = (attempt: string, scene: string, payload: Record<string, unknown>) =>
  post<AttemptView & { result: ActResult }>("/shijian/attempts/" + attempt + "/act", { scene, payload });
export const askHint = (attempt: string, scene: string) => post<AttemptView & { hint: string; level: number }>("/shijian/attempts/" + attempt + "/hint", { scene });
export const askCoach = (attempt: string, scene: string, question: string) =>
  post<{ reply: string; level: string; live: boolean }>("/shijian/attempts/" + attempt + "/coach", { scene, question });

/** 实践与学苑的连接：复盘后带着问题去会客厅。 */
export const SALON: Record<string, { slug: string; question: string }> = {
  "coffee-chain": { slug: "coase", question: "我在经营模拟里决定自建烘焙，这和您说的企业边界有什么关系？" },
  "double-auction": { slug: "smith", question: "集市实验里没人知道别人的底价，价格却会收敛，这是“看不见的手”吗？" },
  "ecommerce-rfm": { slug: "keynes", question: "平台的优惠券补贴，能改变消费者对未来的预期吗？" },
  "startup-ledger": { slug: "smith", question: "企业为什么需要可信的账簿？分工越细，记账是不是越重要？" },
};

export const ENGINE_ICON: Record<string, string> = { sim: "经营模拟", data: "数据分析", ledger: "账务实训", market: "课堂实验", case: "案例决策" };

// 只改学生看到的分类，不改电商课包 ID、历史教学元数据和旧作答规则。
export function packageLabel(b: PackageMeta, form: string) {
  return b.id.startsWith("ecommerce-rfm") ? "数据分析 · 电商实训" : `${b.discipline} · ${form}`;
}
export const rubricLabels: Record<string,string> = {
  result: "经营与结果", decision: "决策质量", risk: "风险控制", theory: "理论运用",
};
