import { useEffect, useSyncExternalStore } from "react";
import { z } from "zod";
import { api, ApiError } from "@/gongxiang/jiekou/qingqiu";
import type { User } from "@/gongxiang/jiekou/shenfen";
import { queryClient } from "@/yingyong/huancun";
import { useSession } from "@/yingyong/huihua";
import { readLocal, removeLocal, writeLocal } from "./bendi";
import type { Progress } from "./leixing";

// One durable slot for the latest position and one independent slot per read
// section. Never derive a retry's target from the currently displayed section.
const id = z.string().min(1).max(160);
const schema = z.object({
  course: id, scene: z.string().min(1).max(180), version: id,
  key: id, change: z.discriminatedUnion("kind", [
    z.object({ kind: z.literal("position"), resume: id, expectedResume: z.string().max(160) }),
    z.object({ kind: z.literal("read"), completed: id }),
  ]),
});
type Job = z.infer<typeof schema>;
export type Scope = Pick<Job, "course" | "scene" | "version">;
const prefix = (user: User) => "jinke-learning:v2:" + JSON.stringify([user.tenantId, user.id, user.memberId]) + ":";
const group = (user: User, s: Scope) => prefix(user) + JSON.stringify([s.course, s.scene, s.version]) + ":";
const slot = (user: User, job: Job) => group(user, job) + (job.change.kind === "read" ? "read:" + job.change.completed : "position");
const jobs = new Map<string, Job>();
const volatile = new Set<string>();
const errors = new Map<string, string>();
const sending = new Set<string>();
const blocked = new Set<string>();
const conflicts = new Set<string>();
const listeners = new Set<() => void>();
let revision = 0;
const subscribe = (fn: () => void) => { listeners.add(fn); return () => { listeners.delete(fn); }; };
const snapshot = () => revision;
function refresh() { revision++; listeners.forEach(fn => fn()); }
function persist(name: string, job: Job) {
  jobs.set(name, job);
  if (writeLocal(name, job)) volatile.delete(name);
  else volatile.add(name);
  errors.delete(name); blocked.delete(name); conflicts.delete(name);
}
function pull(user: User, name: string) {
  if (volatile.has(name)) return;
  const job = readLocal(name, schema);
  if (job && slot(user, job) === name && ![".",".."].includes(job.course)) jobs.set(name, job);
  else jobs.delete(name);
  errors.delete(name); blocked.delete(name); conflicts.delete(name);
}
function restore(user: User) {
  try {
    for (let i = 0; i < localStorage.length; i++) {
      const name = localStorage.key(i);
      if (name?.startsWith(prefix(user)) && !jobs.has(name)) pull(user, name);
    }
  } catch { /* a memory-only queue remains available */ }
}
function invalidate(user: User, scope: Scope) {
  void queryClient.invalidateQueries({queryKey: ["dashboard", user.id, user.tenantId]});
  void queryClient.invalidateQueries({queryKey: ["progress", user.id, scope.course, scope.scene],
    predicate: q => q.queryKey[5] === user.tenantId && q.queryKey[6] === scope.version});
}
async function send(user: User, name: string) {
  if (!navigator.onLine || sending.has(name) || blocked.has(name) || !name.startsWith(prefix(user))) return;
  const job = jobs.get(name);
  if (!job || !user.memberId) return;
  if (!volatile.has(name) && readLocal(name, schema)?.key !== job.key) {
    pull(user, name); refresh(); return;
  }
  const {course, scene, version, change} = job;
  const endpoint = `/courses/${encodeURIComponent(course)}/progress?scene=${encodeURIComponent(scene)}&version=${encodeURIComponent(version)}`;
  const {kind, ...fields} = change;
  errors.delete(name); sending.add(name); refresh();
  try {
    const data = await api<Progress>(endpoint, {
      method: "POST", keepalive: true, headers: { "Idempotency-Key": job.key },
      body: JSON.stringify({ version, memberId: user.memberId, ...fields }),
    });
    if (!Array.isArray(data.completed) || (change.kind === "read" ? !data.completed.includes(change.completed) : data.resume !== change.resume)) {
      throw new Error("服务未确认本次阅读记录，请重试。");
    }
    // An idempotent response can be a historical snapshot. Refetch the latest
    // revision instead of replacing a newer query cache with this response.
    const changesPosition = change.kind === "position";
    queryClient.setQueriesData<Progress>({queryKey:["progress",user.id,course,scene],
      predicate: q => q.queryKey[5] === user.tenantId && q.queryKey[6] === version}, previous => {
      if (!previous) return previous;
      const completed = [...new Set([...previous.completed,...data.completed])];
      const resume = changesPosition && previous.resume === change.expectedResume ? data.resume : previous.resume;
      return {...previous, completed, done:completed.length, resume};
    });
    conflicts.delete(name);
    invalidate(user, job);
    const latest = jobs.get(name);
    if (!volatile.has(name) && readLocal(name, schema)?.key !== latest?.key) pull(user, name);
    else if (latest?.key === job.key) {
      if (readLocal(name, schema)?.key === job.key) removeLocal(name);
      jobs.delete(name); volatile.delete(name);
    } else if (latest?.change.kind === "position" && kind === "position") {
      persist(name, {...latest, change: {...latest.change, expectedResume: data.resume}});
    }
  } catch (failure) {
    if (jobs.get(name)?.key !== job.key) return;
    if (failure instanceof ApiError && [401,403,404,409,412,422].includes(failure.status)) {
      blocked.add(name);
      if (failure.status === 412) { conflicts.add(name); invalidate(user, job); }
    }
    errors.set(name, failure instanceof ApiError ? failure.message : "网络暂时不可用，阅读记录待同步。");
  } finally {
    sending.delete(name); refresh();
    if (jobs.has(name) && jobs.get(name)?.key !== job.key) void send(user, name);
  }
}
function flush(user: User, start = prefix(user)) {
  for (const name of jobs.keys()) if (name.startsWith(start)) void send(user, name);
}
// Remains mounted on the dashboard and overview after a student leaves a lesson.
export function useProgressDelivery() {
  const {user} = useSession();
  useSyncExternalStore(subscribe, snapshot);
  useEffect(() => {
    if (!user?.memberId) return;
    restore(user); refresh();
    const retry = () => { refresh(); flush(user); };
    const offline = () => refresh();
    const hide = () => { if (document.hidden) flush(user); };
    const storage = (e: StorageEvent) => {
      if (!e.key?.startsWith(prefix(user))) return;
      const prior = jobs.get(e.key);
      pull(user, e.key);
      if (prior && !jobs.has(e.key)) invalidate(user, prior);
      refresh();
    };
    const warn = (e: BeforeUnloadEvent) => {
      if ([...volatile].some(name => name.startsWith(prefix(user)))) { e.preventDefault(); e.returnValue = ""; }
    };
    const unload = () => flush(user);
    const timer = window.setInterval(unload, 15000);
    window.addEventListener("storage", storage);
    window.addEventListener("online", retry);
    window.addEventListener("offline", offline);
    window.addEventListener("pagehide", unload);
    window.addEventListener("beforeunload", warn);
    document.addEventListener("visibilitychange", hide);
    flush(user);
    return () => {
      clearInterval(timer);
      window.removeEventListener("storage", storage);
      window.removeEventListener("online", retry);
      window.removeEventListener("offline", offline);
      window.removeEventListener("pagehide", unload);
      window.removeEventListener("beforeunload", warn);
      document.removeEventListener("visibilitychange", hide);
    };
  }, [user?.tenantId, user?.id, user?.memberId]);
  return user ? [...volatile].some(name => name.startsWith(prefix(user))) : false;
}
export function useDelivery(scope: Scope) {
  const {user} = useSession();
  useSyncExternalStore(subscribe, snapshot);
  const start = user ? group(user, scope) : "";
  const names = [...jobs.keys()].filter(k => k.startsWith(start));
  const position = jobs.get(start + "position")?.change;
  const pending = new Set(names.flatMap(k => {
    const job = jobs.get(k);
    return job?.change.kind === "read" ? [job.change.completed] : [];
  }));
  function queue(change: Job["change"], immediate = false, key = crypto.randomUUID() as string) {
    if (!user) return false;
    const job = {...scope, change, key};
    const name = slot(user, job);
    if (change.kind === "read" && jobs.has(name)) return !volatile.has(name);
    persist(name, job); refresh();
    if (immediate) flush(user, start);
    return !volatile.has(name);
  }
  const failed = names.map(k => errors.get(k)).find(Boolean);
  const memoryOnly = names.some(k => volatile.has(k));
  const busy = names.some(k => sending.has(k));
  const status = names.length === 0 ? "学习位置已同步" : !navigator.onLine ? "离线 · 待同步" : busy ? "正在同步…" : "阅读记录待同步";
  return {start, status, queue, pending, memoryOnly, count: names.length,
    error: [failed, memoryOnly && "浏览器无法保存本机备份，请保持页面开启并重试。"].filter(Boolean).join(" "),
    position: position?.kind === "position" ? position : undefined,
    conflict: conflicts.has(start + "position"),
    keepCloud: () => {
      const name = start + "position";
      if (!conflicts.has(name)) return;
      if (readLocal(name, schema)?.key === jobs.get(name)?.key) removeLocal(name);
      jobs.delete(name); errors.delete(name); blocked.delete(name); volatile.delete(name); conflicts.delete(name);
      refresh();
    },
    flush: () => { if (user) flush(user, start); },
    retry: () => { names.forEach(k => blocked.delete(k)); if (user) flush(user, start); },
  };
}
