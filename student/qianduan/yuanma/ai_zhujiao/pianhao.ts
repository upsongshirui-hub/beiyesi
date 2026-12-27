import { useSyncExternalStore } from "react";
import { useTutorConfiguration } from "@/zhujiao/peizhi";
import { useQueryClient } from "@tanstack/react-query";
import { statusQuery, type AiStatus, type SpeechMode } from "./jiekou";

type StoredPreferences = {
  speech: SpeechMode;
  rate: number;
  autoRead: boolean;
  subtitles: boolean;
};

export type AiPreferences = StoredPreferences & { getStatus: () => Promise<AiStatus> };
const defaults: StoredPreferences = { speech: "auto", rate: 1, autoRead: false, subtitles: true };
const changeEvent = "jinke-ai-zhujiao-preferences";
const memory = new Map<string, string>();
const cache = new Map<string, { raw: string; value: StoredPreferences }>();

function subscribe(update: () => void) {
  window.addEventListener(changeEvent, update);
  window.addEventListener("storage", update);
  return () => {
    window.removeEventListener(changeEvent, update);
    window.removeEventListener("storage", update);
  };
}

function read(key: string): StoredPreferences {
  let raw = memory.get(key) || "";
  try { raw = localStorage.getItem(key) || raw; } catch {}
  const cached = cache.get(key);
  if (cached && cached.raw === raw) return cached.value;
  let value = defaults;
  try {
    const parsed = JSON.parse(raw || "{}") as Partial<StoredPreferences>;
    value = {
      speech: parsed.speech && ["edge", "aliyun", "xunfei", "tencent"].includes(parsed.speech) ? parsed.speech : defaults.speech,
      rate: typeof parsed.rate === "number" && parsed.rate >= 0.6 && parsed.rate <= 1.6 ? parsed.rate : defaults.rate,
      autoRead: typeof parsed.autoRead === "boolean" ? parsed.autoRead : defaults.autoRead,
      subtitles: typeof parsed.subtitles === "boolean" ? parsed.subtitles : defaults.subtitles,
    };
  } catch {}
  cache.set(key, { raw, value });
  return value;
}

/** 语音、语速、自动朗读等设置，按账号保存在本机。 */
export function useAiPreferences() {
  const client = useQueryClient();
  const { accountScope } = useTutorConfiguration();
  const key = "jinke-ai-zhujiao:v1:" + accountScope;
  const value = useSyncExternalStore(subscribe, () => read(key), () => defaults);
  function update(change: Partial<StoredPreferences>) {
    const raw = JSON.stringify({ ...read(key), ...change });
    memory.set(key, raw);
    try { localStorage.setItem(key, raw); } catch {}
    window.dispatchEvent(new Event(changeEvent));
  }
  // 复用课内状态查询。学生在状态返回前就点朗读时，等待同一请求，不先播本机再中断换声。
  return { ...value, update, getStatus: () => client.ensureQueryData(statusQuery) };
}
