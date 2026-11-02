import { useSyncExternalStore } from "react";

export type Gexinghua = { avatar: string; font: "md" | "lg"; density: "cozy" | "compact" };
const KEY = "jinke-gexinghua:v1";
const DEFAULTS: Gexinghua = { avatar: "ye", font: "md", density: "cozy" };

function read(): Gexinghua {
  try {
    const raw = JSON.parse(localStorage.getItem(KEY) || "{}");
    return {
      avatar: typeof raw.avatar === "string" ? raw.avatar : DEFAULTS.avatar,
      font: raw.font === "lg" ? "lg" : "md",
      density: raw.density === "compact" ? "compact" : "cozy",
    };
  } catch {
    return { ...DEFAULTS };
  }
}

let memory: Gexinghua = read();
const listeners = new Set<() => void>();

export function getGexinghua(): Gexinghua { return memory; }
export function subscribeGexinghua(listener: () => void) {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}
export function applyGexinghua() {
  const root = document.documentElement;
  root.dataset.jinkeFont = memory.font;
  root.dataset.jinkeDensity = memory.density;
}
export function setGexinghua(patch: Partial<Gexinghua>) {
  memory = { ...memory, ...patch };
  try { localStorage.setItem(KEY, JSON.stringify(memory)); } catch {}
  applyGexinghua();
  listeners.forEach((listener) => listener());
}
export function useGexinghua(): Gexinghua {
  return useSyncExternalStore(subscribeGexinghua, getGexinghua, getGexinghua);
}
