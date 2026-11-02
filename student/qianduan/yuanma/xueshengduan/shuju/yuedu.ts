import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "@/gongxiang/jiekou/qingqiu";
import type { Lesson } from "@/gongxiang/kecheng/xieyi";
import { useSession } from "@/yingyong/huihua";
import { useClassroom } from "../xuexi/ketang";
import type { useLesson } from "./kecheng";
import type { Progress } from "./leixing";
import { learningStorageKey, readLocal, readingSchema, writeLocal } from "./bendi";

export function useAutoReading(lesson: Lesson, context: ReturnType<typeof useLesson>, expanded: boolean) {
  const { user } = useSession();
  const queryClient = useQueryClient();
  const storageKey = learningStorageKey("reading", [user?.tenantId, user?.id], [...context.key, lesson.version]);
  const [record] = useState(() => readLocal(storageKey, readingSchema) || { seen: [], pending: {} });
  const [, refresh] = useState(0);
  const [error, setError] = useState("");
  const [storageError, setStorageError] = useState("");
  const [saving, setSaving] = useState(false);
  const latest = useRef(context);
  latest.current = context;
  const mounted = useRef(true);
  const sending = useRef(false);
  const controller = useRef<AbortController | null>(null);
  const sections = lesson.sections;
  const exposure = useRef(new Map<string, number>());

  function persist() {
    setStorageError(writeLocal(storageKey, record) ? "" : "本机阅读备份不可用，请保持联网以同步进度。");
    refresh((value) => value + 1);
  }
  function enqueue() {
    const completed = latest.current.progress.data?.completed || [];
    let changed = false;
    for (const section of sections) {
      if (!completed.includes(section.id) && !record.pending[section.id] && section.blocks.every((block) => record.seen.includes(block.id))) {
        record.pending[section.id] = crypto.randomUUID();
        changed = true;
      }
    }
    if (changed) persist();
  }
  async function sync() {
    if (!mounted.current || !latest.current.progress.isSuccess) return;
    enqueue();
    if (sending.current || !navigator.onLine) return;
    if (!Object.keys(record.pending).length) return;
    sending.current = true;
    setSaving(true);
    const request = new AbortController();
    controller.current = request;
    try {
      for (const [section, operation] of Object.entries(record.pending)) {
        if (!sections.some((value) => value.id === section)) { delete record.pending[section]; continue; }
        const updated = await api<Progress>(latest.current.path("/progress"), {
          method: "POST", body: JSON.stringify({ completed: section, version: lesson.version }),
          headers: { "Idempotency-Key": operation }, signal: request.signal,
        });
        if (!mounted.current) return;
        if (!updated.completed.includes(section)) throw new Error("阅读进度尚未确认，将自动重试。");
        queryClient.setQueryData(["progress", ...latest.current.key, lesson.version], updated);
        delete record.pending[section];
        persist();
        useClassroom.getState().celebrate();
      }
      setError("");
      void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
    } catch (failure) {
      if (mounted.current && !request.signal.aborted) setError("阅读进度待同步，联网后会自动重试。" + (failure instanceof Error ? failure.message : ""));
    } finally {
      sending.current = false;
      if (mounted.current) setSaving(false);
    }
  }
  function markRead(block: string) {
    if (!mounted.current || record.seen.includes(block)) return;
    record.seen.push(block);
    persist();
    void sync();
  }
  useEffect(() => {
    mounted.current = true;
    const retry = () => { void sync(); };
    const timer = window.setInterval(retry, 15000);
    window.addEventListener("online", retry);
    return () => {
      mounted.current = false;
      controller.current?.abort();
      clearInterval(timer);
      window.removeEventListener("online", retry);
    };
  }, []);
  useEffect(() => { if (context.progress.isSuccess) void sync(); }, [context.progress.isSuccess]);
  useEffect(() => {
    if (expanded || !context.progress.isSuccess) return;
    const blocks = sections.flatMap((section) => section.blocks);
    const visible = new Set<string>();
    let lastActivity = performance.now();
    let previous = performance.now();
    const activity = () => { lastActivity = performance.now(); };
    const observer = new IntersectionObserver((entries) => {
      for (const entry of entries) {
        if (entry.isIntersecting) visible.add(entry.target.id);
        else visible.delete(entry.target.id);
      }
    });
    blocks.forEach((block) => { const element = document.getElementById(block.id); if (element) observer.observe(element); });
    const timer = window.setInterval(() => {
      const currentTime = performance.now();
      const elapsed = Math.min(1200, currentTime - previous);
      previous = currentTime;
      const classroom = useClassroom.getState();
      if (document.activeElement?.matches('input, textarea, select, [contenteditable="true"]')) return;
      if (document.hidden || !document.hasFocus() || classroom.assistant || classroom.video || document.querySelector('[role="dialog"]') ||
          (!classroom.playing && currentTime - lastActivity > 60000)) return;
      for (const block of blocks) {
        if (block.type === "video" || record.seen.includes(block.id) || !visible.has(block.id)) continue;
        const rectangle = document.getElementById(block.id)?.getBoundingClientRect();
        if (!rectangle) continue;
        const viewport = window.innerHeight - 240;
        const visibleHeight = Math.max(0, Math.min(rectangle.bottom, window.innerHeight - 110) - Math.max(rectangle.top, 130));
        if (visibleHeight < Math.min(rectangle.height * 0.65, viewport * 0.6)) continue;
        const duration = (exposure.current.get(block.id) || 0) + elapsed;
        exposure.current.set(block.id, duration);
        const required = Math.max(3000, Math.min(12000, (block.text.length / 12) * 1000));
        if (duration >= required) markRead(block.id);
      }
    }, 1000);
    window.addEventListener("pointerdown", activity, { passive: true });
    window.addEventListener("wheel", activity, { passive: true });
    window.addEventListener("keydown", activity);
    return () => {
      observer.disconnect();
      clearInterval(timer);
      window.removeEventListener("pointerdown", activity);
      window.removeEventListener("wheel", activity);
      window.removeEventListener("keydown", activity);
    };
  }, [expanded, context.progress.isSuccess]);
  return { error: error || storageError, saving, markRead,
    seen: record.seen, pending: record.pending,
    status: saving ? "正在自动同步阅读进度…" : Object.keys(record.pending).length ? "阅读进度已在本机记录，等待同步" : "阅读时自动记录进度" };
}
