import { useEffect, useRef, useState } from "react";
import { api } from "@/gongxiang/jiekou/qingqiu";
import { useSession } from "@/yingyong/huihua";
import { learningStorageKey, readLocal, removeLocal, resumeSchema, writeLocal } from "./bendi";
import { useQueryClient } from "@tanstack/react-query";

export function useResumeSave(endpoint: string, version: string, resume: string, enabled: boolean) {
  const { user } = useSession();
  const queryClient = useQueryClient();
  const storageKey = learningStorageKey("resume", [user?.tenantId, user?.id], [endpoint, version]);
  const [restored] = useState(() => readLocal(storageKey, resumeSchema));
  const [status, setStatus] = useState(restored ? "已恢复本机待同步位置" : "等待读取学习位置");
  const [error, setError] = useState("");
  const [storageError, setStorageError] = useState("");
  const latest = useRef<typeof restored>(null);
  const pending = useRef<Promise<void> | null>(null);
  const mounted = useRef(true);
  const control = useRef<AbortController | null>(null);
  const ready = useRef(false);

  function flush(): Promise<void> {
    if (pending.current) return pending.current;
    if (!ready.current || !latest.current || !mounted.current) return Promise.resolve();
    if (!navigator.onLine) {
      setStatus("离线中，学习位置待同步");
      return Promise.resolve();
    }
    const request = new AbortController();
    control.current = request;
    const operation = (async () => {
      if (mounted.current) { setStatus("正在保存学习位置…"); setError(""); }
      try {
        while (latest.current && mounted.current) {
          const position = latest.current;
          await api(endpoint, {
            method: "POST",
            body: JSON.stringify({ resume: position.resume, version }),
            headers: { "Idempotency-Key": position.id },
            signal: request.signal,
          });
          if (latest.current.id === position.id) latest.current = null;
          if (readLocal(storageKey, resumeSchema)?.id === position.id) removeLocal(storageKey);
        }
        if (mounted.current) setStatus("学习位置已同步");
        void queryClient.invalidateQueries({ queryKey: ["dashboard", user?.id, user?.tenantId] });
      } catch (failure) {
        if (mounted.current && !request.signal.aborted) {
          setStatus("学习位置尚未同步");
          setError(failure instanceof Error ? failure.message : "保存失败，请重试。");
        }
      } finally {
        pending.current = null;
      }
    })();
    pending.current = operation;
    return operation;
  }

  useEffect(() => {
    ready.current = enabled;
    if (!enabled || !resume) return;
    const existing = readLocal(storageKey, resumeSchema);
    const position = existing?.resume === resume ? existing : { resume, id: crypto.randomUUID() };
    latest.current = position;
    setStorageError(writeLocal(storageKey, position) ? "" : "浏览器无法保存本机备份，请保持页面开启并重试同步。");
    setStatus(navigator.onLine ? "学习位置待保存" : "离线中，学习位置待同步");
    const timer = setTimeout(() => { void flush(); }, 700);
    return () => clearTimeout(timer);
  }, [enabled, resume, storageKey]);

  useEffect(() => {
    mounted.current = true;
    const sync = () => { void flush(); };
    const timer = window.setInterval(sync, 15000);
    const hide = () => { if (document.visibilityState === "hidden") sync(); };
    const warn = (event: BeforeUnloadEvent) => {
      if (latest.current) {
        event.preventDefault();
        event.returnValue = "";
      }
    };
    window.addEventListener("online", sync);
    window.addEventListener("beforeunload", warn);
    document.addEventListener("visibilitychange", hide);
    return () => {
      mounted.current = false;
      control.current?.abort();
      window.clearInterval(timer);
      window.removeEventListener("online", sync);
      window.removeEventListener("beforeunload", warn);
      document.removeEventListener("visibilitychange", hide);
    };
  }, [storageKey]);

  return { status, error: error || storageError, retry: flush, restoredResume: restored?.resume };
}
