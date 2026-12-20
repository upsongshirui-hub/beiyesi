import { api, apiResponse } from "@/gongxiang/jiekou/qingqiu";
import { useSession } from "@/yingyong/huihua";
import { useQuery } from "@tanstack/react-query";

export type Scholar = {
  slug: string; name: string; field: string; work: string; question: string;
  works?: string[]; source_type?: string; years?: string; portrait?: string | null; portrait_asset_id?: string | null;
  award_year?: number | null; award_source?: string; award_motivation?: string; portrait_credit?: string; example?: boolean;
  /** 人格卡：思维动作、语言风格、时代坐标、资料范围、合成音色。 */
  moves?: string[]; style?: string; era?: { year: number; label: string; key?: boolean }[]; cutoff?: number | null;
  accent?: string; sources?: { level: "A" | "B" | "C" | "D"; title: string; scope: string }[];
  voice?: { character: "male" | "female"; rate: number; label: string } | null;
  opening?: string; starters?: string[];
};
export type Chapter = { title: string; minutes: number; steps: { claim: string; concept: string | null; anchor: string }[] };
export type Work = {
  id?: string;
  pdf_asset_id?: string | null;
  access_url?: string;
  title: string; category: string; kind: "work" | "topic"; concept: string | null;
  authors?: string[]; scholars?: string[]; source_type?: string; example?: boolean;
  year?: string; introduction?: string; themes?: string[]; reading_guide?: string[]; discussion?: string;
  /** full＝公版或开放获取可读全文；excerpt＝授权节选；guide＝仅导读与梳理。 */
  license?: "full" | "excerpt" | "guide"; pages?: string;
  chapters?: Chapter[]; excerpts?: { text: string; original: string; anchor: string; license: string }[];
};
export type ClassResource = {
  id: string;
  classroom_id: string;
  book: Work | null;
  scholar: Pick<Scholar, "slug" | "name" | "field" | "portrait" | "portrait_asset_id"> | null;
  question: string;
  book_unavailable: boolean;
  scholar_unavailable: boolean;
};

export function academyAssetUrl(id: string) {
  return "/api/v1/xueyuan/assets/" + encodeURIComponent(id);
}
export type Source = "book" | "extension" | "dialogue" | "course";
export type RelationType = "prerequisite" | "derives" | "contrast" | "applies" | "extends" | "related";
export type Practice = {
  qid:string; question:string; choices:string[]; multiple:boolean; kind:string; pending:boolean;
  groups?:{label:string;start:number}[];
};
export type Concept = {
  origin?:string; review?:string; wrongCount?:number; practices?:Practice[];
  id: string; name: string; x: number; y: number; explanation: string;
  question: string; hint: string; source: Source;
  anchor: string | null; shared: string | null; extension: string | null;
  english?: string; field?: string; conditions?: string; illustration?: string; misconception?: string;
  evidence?: { title: string; location: string; anchor?: string | null }[];
  summary?: string; importance?: number; levels?: { intro?: string; advanced?: string }; formula?: string;
  choices?: string[]; answer?: number | null; feedback?: string;
  perspectives?: { scholar: string; name: string; view: string }[]; section?: string; personal?: boolean; embedded?: boolean;
};
export type Edge = { start: string; end: string; label: string; source: Source; explanation?: string; type?: RelationType };
export type Graph = {
  reviewStatus?:string;
  coverage?: { covered:number; sections:number; approved:number; edges:number; linked:number };
  nodes: Concept[];
  edges: Edge[];
  version?: string; title?: string;
  example?: boolean;
};
export type ChatMode = "free" | "socratic" | "debate";
export type Reply = {
  moves: string[]; text: string;
  quote?: { text: string; source: string; kind: string } | null;
  sources: { title: string; location: string; kind: string }[];
  concepts: { id: string; name: string }[];
  followups: string[];
  claim?: string; condition?: string; counter?: string; stance?: string; step?: number | null; note?: string;
  example?: boolean;
};

export function useAcademy<T>(path: string, enabled = true, refetchInterval: number | false = false) {
  const { user } = useSession();
  return useQuery({
    queryKey: ["academy", user?.tenantId, user?.id, path],
    queryFn: ({ signal }) => api<T>(path, { signal }),
    enabled,
    refetchInterval,
  });
}

/** 关系类型的中文名、方向性与读法，图谱与关系卡共用。 */
export const relationTypes: Record<RelationType, { name: string; directed: boolean; reading: string }> = {
  prerequisite: { name: "前置", directed: true, reading: "学它之前要先懂" },
  derives: { name: "推导出", directed: true, reading: "由它可以推出" },
  contrast: { name: "对照辨析", directed: false, reading: "容易混淆，需要区分" },
  applies: { name: "应用于", directed: true, reading: "用来解释的现象" },
  extends: { name: "延伸到", directed: false, reading: "跨学派、跨学科的延伸" },
  related: { name: "相关", directed: false, reading: "存在联系" },
};

/* ------------------------------------------------------------ 学者对话：流式接口 */
export type ChatEvent =
  | { type: "status"; stage: "retrieving" | "composing"; sources?: { title: string; location: string; kind: string }[] }
  | { type: "delta"; text: string }
  | { type: "reply"; reply: Reply }
  | { type: "error"; message: string; partial?: boolean }
  | { type: "done" };
export type StoredMessage = { id: string; role: "student" | "scholar"; text: string; reply?: Reply; at?: string };
export type Session = { messages: StoredMessage[]; board: { pinned?: string[] }; updated_at: string | null };
export type RecentSession = { slug: string; name: string; portrait?: string | null; portrait_asset_id?: string | null; mode: ChatMode; turns: number; last: string; updated_at: string };

export async function streamChat(slug: string, body: { mode: ChatMode; message: string; regenerate?: boolean; class_resource_id?: string },
  receive: (event: ChatEvent) => void, signal: AbortSignal) {
  const response = await apiResponse("/xueyuan/scholars/" + encodeURIComponent(slug) + "/chat", {
    method: "POST", headers: { Accept: "text/event-stream" }, body: JSON.stringify(body),
    signal: AbortSignal.any([signal, AbortSignal.timeout(120_000)]),
  });
  if (!response.body) throw new Error("学者没有回应，请重试。");
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "", finished = false;
  while (!finished) {
    const chunk = await reader.read();
    buffer += decoder.decode(chunk.value, { stream: !chunk.done });
    let cut: number;
    while ((cut = buffer.indexOf("\n\n")) !== -1) {
      const block = buffer.slice(0, cut);
      buffer = buffer.slice(cut + 2);
      const data = block.split("\n").filter(l => l.startsWith("data:")).map(l => l.slice(5).trimStart()).join("\n");
      if (!data) continue;
      const event = JSON.parse(data) as ChatEvent;
      receive(event);
      if (event.type === "done" || event.type === "error") finished = true;
    }
    if (chunk.done) break;
  }
  await reader.cancel().catch(() => {});
  if (!finished) throw new Error("连接中断，已收到的内容已保留。");
}
