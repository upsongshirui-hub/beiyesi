import { api, apiResponse, ApiError, scope } from "@/gongxiang/jiekou/qingqiu";
import type { TutorSpeechAudio, TutorSpeechRequest } from "@/zhujiao/yuyin_jiekou";

export type AiMode = "auto" | "dayi" | "tuozhan" | "jiangjie";
export type OnlineVoice = "edge" | "aliyun" | "xunfei" | "tencent";
export type SpeechMode = "auto" | OnlineVoice;

export type AiStatus = {
  llm: { ready: boolean; providers: string[] };
  tts: { id: OnlineVoice | "browser"; label: string; available: boolean; server: boolean }[];
  modes: AiMode[];
};

export type AiRequest = {
  message: string;
  version: string;
  currentBlock: string;
  mode: AiMode;
  selection?: string;
  history?: { question: string; answer: string; currentBlock: string }[];
};

export type AiEvent =
  | { type: "meta"; mood?: string; mode?: AiMode; provider?: string }
  | { type: "progress"; stage: "review" }
  | { type: "delta"; text: string }
  | { type: "extension"; text: string }
  | { type: "citation"; blockId: string; label: string; quote?: string }
  | { type: "followups"; items: string[] }
  | { type: "refusal"; message: string }
  | { type: "done" };

export const fetchStatus = () => api<AiStatus>("/ai-zhujiao/status");
export const statusQuery = { queryKey: ["ai-zhujiao-status"], queryFn: fetchStatus, staleTime: 300_000, retry: 1 };

/** 自动档优先平台配置的音色。只用免密钥的 Edge 作第二选择，不串行调用多家付费服务。 */
function onlineVoices(status: AiStatus) {
  const ready = (id: OnlineVoice) => status.tts.some((voice) => voice.id === id && voice.available);
  const primary = (["aliyun", "xunfei", "tencent"] as const).find(ready);
  const edge = ready("edge") ? "edge" as const : undefined;
  return { primary: primary ?? edge, backup: primary && edge };
}

function parse(data: string): AiEvent | null {
  let value: unknown;
  try { value = JSON.parse(data); } catch { throw new Error("智能助教回复格式异常，请重试。"); }
  if (!value || typeof value !== "object") return null;
  const event = value as Record<string, unknown>;
  switch (event.type) {
    case "progress": return event.stage === "review" ? { type: "progress", stage: "review" } : null;
    case "meta": return { type: "meta", mood: String(event.mood || ""), mode: event.mode as AiMode, provider: String(event.provider || "") };
    case "delta": case "extension": return typeof event.text === "string" ? { type: event.type, text: event.text } : null;
    case "citation":
      return typeof event.blockId === "string" && typeof event.label === "string"
        ? { type: "citation", blockId: event.blockId, label: event.label, quote: typeof event.quote === "string" ? event.quote : undefined } : null;
    case "followups":
      return Array.isArray(event.items) ? { type: "followups", items: event.items.filter((item): item is string => typeof item === "string").slice(0, 3) } : null;
    case "refusal": return typeof event.message === "string" ? { type: "refusal", message: event.message } : null;
    case "error": throw new Error(typeof event.message === "string" ? event.message : "智能助教暂时不可用。");
    case "done": return { type: "done" };
    default: return null; // 未知事件忽略，便于后端以后增加能力
  }
}

/** 读取 text/event-stream；兼容逐块推送和一次性返回。 */
export async function askAi(course: string, scene: string, body: AiRequest, receive: (event: AiEvent) => void, signal: AbortSignal) {
  const timeout = AbortSignal.timeout(100_000);
  const combined = AbortSignal.any([signal, timeout]);
  try {
    const response = await apiResponse("/courses/" + encodeURIComponent(course) + "/ai-zhujiao" + scope(scene), {
      method: "POST", headers: { Accept: "text/event-stream" }, body: JSON.stringify(body), signal: combined,
    });
    if (!response.body) throw new Error("智能助教没有返回回复，请重试。");
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "", finished = false, size = 0;
    while (!finished) {
      const chunk = await reader.read();
      buffer += decoder.decode(chunk.value, { stream: !chunk.done });
      size += chunk.value?.length || 0;
      if (size > 400_000) throw new Error("智能助教回复过长，请缩小提问范围。");
      let boundary: number;
      while ((boundary = buffer.indexOf("\n\n")) !== -1) {
        const block = buffer.slice(0, boundary);
        buffer = buffer.slice(boundary + 2);
        const data = block.split("\n").filter((line) => line.startsWith("data:")).map((line) => line.slice(5).trimStart()).join("\n");
        if (!data) continue;
        const event = parse(data);
        if (!event) continue;
        receive(event);
        if (event.type === "done" || event.type === "refusal") finished = true;
      }
      if (chunk.done) break;
    }
    await reader.cancel().catch(() => {});
    if (!finished) throw new Error("回复连接中断，已收到的内容已保留。");
  } catch (error) {
    if (signal.aborted) throw error;
    if (timeout.aborted) throw new Error("智能助教回复超时，请稍后重试。");
    if (error instanceof ApiError && error.status === 404 && error.message.startsWith("请求的内容不存在"))
      throw new ApiError("智能助教服务尚未开放，请联系老师。", 404);
    throw error;
  }
}

/** 服务端语音：音频经本平台同源返回，口型可以按真实音量驱动。带预取缓存，连续朗读更顺畅。 */
export function serverSpeech(choice: SpeechMode, getStatus: () => Promise<AiStatus> = fetchStatus) {
  type Entry = { pending: Promise<Blob>; controller: AbortController; blob?: Blob };
  const cache = new Map<string, Entry>();
  let useBackup = false;
  const synthesize = async (request: TutorSpeechRequest, signal: AbortSignal) => {
    const { primary, backup } = choice === "auto" ? onlineVoices(await getStatus()) : { primary: choice, backup: undefined };
    signal.throwIfAborted();
    if (!primary) throw new Error("暂无在线语音");
    const fetchClip = async (provider: OnlineVoice, clipSignal = signal) => {
      const response = await apiResponse("/ai-zhujiao/tts", {
        method: "POST", signal: clipSignal,
        body: JSON.stringify({ text: request.text, provider, character: request.character || "male", rate: request.rate }),
      });
      return response.blob();
    };
    if (!backup) return fetchClip(primary);
    if (useBackup) return fetchClip(backup);
    // 仅自动档且 Edge 可用时，为它留出起播时间，不延长整句的等待上限。
    const deadline = AbortSignal.timeout(2_000);
    try { return await fetchClip(primary, AbortSignal.any([signal, deadline])); }
    catch (error) {
      // 切段或停止、权限和限流错误均不重试。
      const retry = error instanceof ApiError ? [502, 503, 504].includes(error.status) : deadline.aborted;
      if (signal.aborted || !retry) throw error;
      useBackup = true;
      return fetchClip(backup);
    }
  };
  const keyOf = (request: TutorSpeechRequest) => JSON.stringify([request.text, request.rate, request.character || "male"]);
  const trim = () => {
    let bytes = [...cache.values()].reduce((sum, entry) => sum + (entry.blob?.size || 0), 0);
    for (const [key, entry] of cache) {
      if (cache.size <= 24 && bytes <= 12 * 1024 * 1024) break;
      if (!entry.blob) continue;
      bytes -= entry.blob.size;
      cache.delete(key);
    }
  };
  const load = (request: TutorSpeechRequest) => {
    const key = keyOf(request);
    let entry = cache.get(key);
    if (entry?.controller.signal.aborted) { cache.delete(key); entry = undefined; }
    if (!entry) {
      const controller = new AbortController();
      const pending = synthesize(request, AbortSignal.any([controller.signal, AbortSignal.timeout(40_000)]));
      entry = { pending, controller };
      const created = entry;
      cache.set(key, created);
      void pending.then((blob) => { created.blob = blob; trim(); }, () => {
        if (cache.get(key) === created) cache.delete(key);
      });
    } else {
      // 重读同一段时复用音频，并将最近使用的条目移到末尾。
      cache.delete(key);
      cache.set(key, entry);
    }
    return entry;
  };
  return {
    resetFallback: () => { useBackup = false; },
    prefetch: (request: TutorSpeechRequest) => { void load(request).pending.catch(() => {}); },
    cancelPending: (keep: TutorSpeechRequest[] = []) => {
      const retained = new Set(keep.map(keyOf));
      for (const [key, entry] of cache) {
        if (!entry.blob && !retained.has(key)) { entry.controller.abort(); cache.delete(key); }
      }
    },
    synthesize: async (request: TutorSpeechRequest, signal: AbortSignal): Promise<TutorSpeechAudio> => {
      signal.throwIfAborted();
      const entry = load(request);
      const cancel = () => { if (!entry.blob) entry.controller.abort(); };
      signal.addEventListener("abort", cancel, { once: true });
      try {
        const blob = await entry.pending;
        signal.throwIfAborted();
        const url = URL.createObjectURL(blob);
        return { url, release: () => URL.revokeObjectURL(url) };
      } finally {
        signal.removeEventListener("abort", cancel);
      }
    },
  };
}
