import { useEffect, useState } from "react";

const fallback = new Map<string, { text: string; error: string }>();

export function useTextDraft(key: string, limit: number, initial = "") {
  function read() {
    if (fallback.has(key)) return fallback.get(key)!;
    try {
      const stored = sessionStorage.getItem(key);
      if (stored !== null && stored.length <= limit) return { text: stored, error: "" };
    } catch {}
    return { text: initial, error: "" };
  }
  const [record, setRecord] = useState(() => ({ key, ...read() }));
  const current = record.key === key ? record : { key, ...read() };
  if (record.key !== key) setRecord(current);
  function write(text: string) {
    if (text.length > limit) return;
    let error = "";
    try { sessionStorage.setItem(key, text); }
    catch { error = "草稿暂时无法备份，离开或刷新前请先复制输入。"; }
    fallback.set(key, { text, error });
    setRecord({ key, text, error });
  }
  useEffect(() => {
    if (!current.error || !current.text) return;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = ""; };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [current.error, current.text]);
  return { text: current.text, error: current.error, write };
}
