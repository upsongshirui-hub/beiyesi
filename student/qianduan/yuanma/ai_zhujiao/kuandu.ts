import { useSyncExternalStore } from "react";
import { useTutorConfiguration } from "@/zhujiao/peizhi";

const changed = "jinke-ai-zhujiao-width-changed";
const memory = new Map<string, number>();

export function clampAiWidth(value: number) {
  return Math.min(640, Math.max(320, Math.round(Number.isFinite(value) ? value : 380)));
}

function subscribe(update: () => void) {
  window.addEventListener(changed, update);
  window.addEventListener("storage", update);
  return () => {
    window.removeEventListener(changed, update);
    window.removeEventListener("storage", update);
  };
}

/** 右侧助教宽度按账号保存在本机，两个课堂入口共用同一设置。 */
export function useAiWidth() {
  const { accountScope } = useTutorConfiguration();
  const key = "jinke-ai-zhujiao-width:v1:" + accountScope;
  const value = useSyncExternalStore(subscribe, () => {
    try {
      const saved = Number(localStorage.getItem(key));
      if (saved >= 320 && saved <= 640) return clampAiWidth(saved);
    } catch {}
    return memory.get(key) ?? 380;
  }, () => 380);
  const select = (next: number) => {
    const width = clampAiWidth(next);
    memory.set(key, width);
    try { localStorage.setItem(key, String(width)); } catch {}
    window.dispatchEvent(new Event(changed));
  };
  return { value, wide: value >= 460, select, toggle: () => select(value >= 460 ? 380 : 460), clamp: clampAiWidth };
}
