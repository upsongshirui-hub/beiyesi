import { useSyncExternalStore } from "react";
import { useTutorConfiguration } from "@/zhujiao/peizhi";
import type { SpeechId } from "./jiekou";

export type AiPreferences = {
  speech: SpeechId;
  rate: number;
  autoRead: boolean;
  subtitles: boolean;
};

const defaults: AiPreferences = { speech: "browser", rate: 1, autoRead: false, subtitles: true };
const changeEvent = "jinke-ai-zhujiao-preferences";
const memory = new Map<string, string>();
const cache = new Map<string, { raw: string; value: AiPreferences }>();

function subscribe(update: () => void) {
  window.addEventListener(changeEvent, update);
  window.addEventListener("storage", update);
  return () => {
    window.removeEventListener(changeEvent, update);
    window.removeEventListener("storage", update);
  };
}

function read(key: string): AiPreferences {
  let raw = memory.get(key) || "";
  try { raw = localStorage.getItem(key) || raw; } catch {}
  const cached = cache.get(key);
  if (cached && cached.raw === raw) return cached.value;
  let value = defaults;
  try {
    const parsed = JSON.parse(raw || "{}") as Partial<AiPreferences>;
    value = {
      speech: (["browser", "edge", "aliyun", "xunfei", "tencent"] as const).includes(parsed.speech as SpeechId) ? parsed.speech as SpeechId : defaults.speech,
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
  const { accountScope } = useTutorConfiguration();
  const key = "jinke-ai-zhujiao:v1:" + accountScope;
  const value = useSyncExternalStore(subscribe, () => read(key), () => defaults);
  function update(change: Partial<AiPreferences>) {
    const raw = JSON.stringify({ ...read(key), ...change });
    memory.set(key, raw);
    try { localStorage.setItem(key, raw); } catch {}
    window.dispatchEvent(new Event(changeEvent));
  }
  return { ...value, update };
}
