import { useSyncExternalStore } from "react";
import { useTutorConfiguration } from "./peizhi";

export type TutorCharacter = "male" | "female";
const memory = new Map<string, TutorCharacter>();
const changeEvent = "jinke-tutor-character-changed";
const motionMemory = new Map<string, boolean>();

function subscribe(update: () => void) {
  window.addEventListener(changeEvent, update);
  window.addEventListener("storage", update);
  return () => {
    window.removeEventListener(changeEvent, update);
    window.removeEventListener("storage", update);
  };
}

export function useTutorCharacter() {
  const { accountScope } = useTutorConfiguration();
  const key = "jinke-tutor-character:v1:" + accountScope;
  const character = useSyncExternalStore(subscribe, () => {
    try {
      const stored = localStorage.getItem(key);
      if (stored === "male" || stored === "female") return stored;
    } catch {}
    return memory.get(key) || "male";
  }, () => "male" as TutorCharacter);
  function select(next: TutorCharacter) {
    memory.set(key, next);
    try { localStorage.setItem(key, next); } catch {}
    window.dispatchEvent(new Event(changeEvent));
  }
  return { character, select };
}

export function useTutorMotion() {
  const { accountScope } = useTutorConfiguration();
  const key = "jinke-tutor-motion:v1:" + accountScope;
  const enabled = useSyncExternalStore(subscribe, () => {
    try {
      const stored = localStorage.getItem(key);
      if (stored === "true" || stored === "false") return stored === "true";
    } catch {}
    return motionMemory.get(key) ?? true;
  }, () => true);
  function select(next: boolean) {
    motionMemory.set(key, next);
    try { localStorage.setItem(key, String(next)); } catch {}
    window.dispatchEvent(new Event(changeEvent));
  }
  return { enabled, select };
}

