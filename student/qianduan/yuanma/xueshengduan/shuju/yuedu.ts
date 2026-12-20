import { useEffect, useRef, useState } from "react";
import type { useResumeSave } from "./weizhi";
import type { Lesson } from "@/gongxiang/kecheng/xieyi";
import { useSession } from "@/yingyong/huihua";
import { useClassroom } from "../xuexi/ketang";
import type { useLesson } from "./kecheng";
import { learningStorageKey, readLocal, readingSchema, writeLocal } from "./bendi";

export function useAutoReading(lesson: Lesson, context: ReturnType<typeof useLesson>, expanded: boolean, save: ReturnType<typeof useResumeSave>) {
  const { user } = useSession();
  const storageKey = learningStorageKey("reading", [user?.tenantId,user?.id,user?.memberId], [context.id,context.scene,lesson.version]);
  const [record] = useState(() => readLocal(storageKey, readingSchema) ||
    readLocal(learningStorageKey("reading", [user?.tenantId,user?.id], [...context.key,lesson.version]),readingSchema) || { seen: [], pending: {} });
  const [, refresh] = useState(0);
  const [storageError, setStorageError] = useState("");
  const latest = useRef({context,save});
  latest.current = {context,save};
  const sections = lesson.sections;
  const exposure = useRef(new Map<string, number>());

  function persist() {
    setStorageError(writeLocal(storageKey, record) ? "" : "本机阅读备份不可用，请保持联网以同步进度。");
    refresh((value) => value + 1);
  }
  function enqueue() {
    const {context,save} = latest.current;
    if (!context.progress.isSuccess || expanded) return;
    for (const section of sections) {
      if (context.progress.data.completed.includes(section.id)) continue;
      if (record.pending[section.id] || section.blocks.every(block => record.seen.includes(block.id))) {
        save.markRead(section.id);
      }
    }
  }
  function markRead(block: string) {
    if (record.seen.includes(block)) return;
    record.seen.push(block);
    persist();
    enqueue();
  }
  useEffect(() => { enqueue(); }, [context.progress.isSuccess]);
  useEffect(() => {
    if (expanded || !context.progress.isSuccess) return;
    const blocks = sections.flatMap((section) => section.blocks);
    const visible = new Set<string>();
    let lastActivity = -Infinity;
    let previous = performance.now();
    const activity = (event: Event) => {
      if (event.isTrusted && !(event.target as HTMLElement)?.closest?.(".ketang-mulu,.zhujiao-mianban,[role=dialog]")) lastActivity = performance.now();
    };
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
    window.addEventListener("touchmove", activity, { passive: true });
    return () => {
      observer.disconnect();
      clearInterval(timer);
      window.removeEventListener("pointerdown", activity);
      window.removeEventListener("wheel", activity);
      window.removeEventListener("keydown", activity);
      window.removeEventListener("touchmove", activity);
    };
  }, [expanded, context.progress.isSuccess]);
  return { error: storageError, markRead, seen: record.seen, pending: save.pending };
}
