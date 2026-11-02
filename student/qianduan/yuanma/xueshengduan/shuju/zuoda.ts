import { api, ApiError, post } from "@/gongxiang/jiekou/qingqiu";
import { useLesson } from "@/xueshengduan/shuju/kecheng";
import type { Attempt } from "@/xueshengduan/shuju/leixing";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useBlocker, useNavigate, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { useSession } from "@/yingyong/huihua";
import { attemptRecoverySchema, learningStorageKey, readLocal, removeLocal, writeLocal } from "./bendi";
type Draft = Pick<Attempt, "answers" | "thoughts" | "marked">;
type SaveOperation = { id: string; draft: Draft; revision: number };
export function useAttemptWorkspace(
  initial: Attempt,
  context: ReturnType<typeof useLesson>,
) {
  const { path, link, key, scene, content } = context;
  const lesson = content.data!;
  const { user } = useSession();
  const storageKey = learningStorageKey("attempt", [user?.tenantId, user?.id], [...key, lesson.version, initial.id]);
  const [restored] = useState(() => readLocal(storageKey, attemptRecoverySchema));
  const initialConflict = !!restored && !restored.operation && !restored.submission && restored.revision !== initial.revision;
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const [draft, setDraft] = useState<Draft>(restored?.draft || {
    answers: initial.answers,
    thoughts: initial.thoughts,
    marked: initial.marked,
  });
  const [part, setPart] = useState(
      params.get("part") === "sikao" || !initial.questions.length ? "thinking" : "choice",
    ),
    [index, setIndex] = useState(0),
    [saveState, setSaveState] = useState(restored ? "已恢复本机草稿，待核对同步" : "已保存"),
    [error, setError] = useState(initialConflict ? "服务器答卷已有更新。本地草稿已保留，请先复制备份，再选择是否读取服务器答卷。" : restored?.submission ? "上次提交结果尚未确认，请重试提交以确认结果。" : ""),
    [storageError, setStorageError] = useState(""),
    [hasConflict, setHasConflict] = useState(initialConflict),
    [submissionPending, setSubmissionPending] = useState(!!restored?.submission),
    [confirm, setConfirm] = useState(false),
    [submitting, setSubmitting] = useState(false);
  const latest = useRef(draft),
    revision = useRef(restored?.revision ?? initial.revision),
    sequence = useRef(restored?.dirty ? 1 : 0),
    saved = useRef(0),
    pending = useRef<Promise<void> | null>(null),
    mounted = useRef(true),
    locked = useRef(false),
    operation = useRef<SaveOperation | null>(restored?.operation || null),
    submission = useRef(restored?.submission || null),
    conflict = useRef(initialConflict);
  function persist() {
    if (!mounted.current) return;
    const value = { draft: latest.current, revision: revision.current,
      dirty: sequence.current !== saved.current, operation: operation.current, submission: submission.current };
    if (!value.dirty && !value.operation && !value.submission) {
      removeLocal(storageKey);
      setStorageError("");
    } else setStorageError(writeLocal(storageKey, value) ? "" : "浏览器无法保存本机草稿，请复制备份并保持页面开启。");
  }
  const answered = initial.questions.filter(
      (q) => draft.answers[q.id]?.length,
    ).length,
    thought = initial.thinking.filter((q) =>
      draft.thoughts[q.id]?.trim(),
    ).length;
  const complete =
    initial.questions.length + initial.thinking.length > 0 && answered === initial.questions.length &&
    thought === initial.thinking.length;
  function change(update: (old: Draft) => Draft) {
    if (locked.current || submitting || submission.current || conflict.current) return;
    const next = update(latest.current);
    latest.current = next;
    sequence.current++;
    setDraft(next);
    setSaveState("尚未保存");
    setError("");
    persist();
  }
  async function save(): Promise<void> {
    if (submission.current) throw new Error("提交结果尚未确认，请先重试提交。");
    if (conflict.current) throw new Error("服务器答卷已有更新，请先处理版本冲突。");
    if (pending.current) {
      await pending.current;
      if (sequence.current !== saved.current) return save();
      return;
    }
    if (sequence.current === saved.current && !operation.current) return;
    if (!mounted.current) return;
    if (!operation.current) operation.current = { id: crypto.randomUUID(), draft: latest.current, revision: revision.current };
    const request = operation.current;
    persist();
    setSaveState("正在保存…");
    const promise = (async () => {
      try {
        const updated = await post<Attempt>(
          path("/attempt"),
          { ...request.draft, revision: request.revision, version: lesson.version },
          "PUT",
          request.id,
        );
        if (!mounted.current) return;
        revision.current = updated.revision;
        if (JSON.stringify(request.draft) === JSON.stringify(latest.current)) saved.current = sequence.current;
        operation.current = null;
        conflict.current = false;
        setHasConflict(false);
        setError("");
        persist();
        if (mounted.current)
          setSaveState(
            sequence.current === saved.current ? "已保存" : "尚未保存",
          );
      } catch (e) {
        if (mounted.current) {
          if (e instanceof ApiError && e.status === 409) {
            conflict.current = true;
            setHasConflict(true);
          }
          setSaveState("保存失败");
          setError((e as Error).message);
        }
        throw e;
      } finally {
        pending.current = null;
      }
    })();
    pending.current = promise;
    await promise;
    if (mounted.current && sequence.current !== saved.current) return save();
  }
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  useEffect(() => {
    if ((sequence.current === saved.current && !operation.current) || conflict.current || submission.current) return;
    const timer = setTimeout(() => {
      void save().catch(() => {});
    }, 900);
    return () => clearTimeout(timer);
  }, [draft]);
  useEffect(() => {
    const retry = () => {
      if (!submission.current && !conflict.current) void save().catch(() => {});
    };
    window.addEventListener("online", retry);
    return () => window.removeEventListener("online", retry);
  }, []);
  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => {
      if (
        !locked.current &&
        (sequence.current !== saved.current || pending.current || submission.current)
      ) {
        e.preventDefault();
        e.returnValue = "";
      }
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, []);
  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) =>
      !locked.current &&
      (sequence.current !== saved.current || !!pending.current || !!submission.current) &&
      currentLocation.pathname + currentLocation.search !== nextLocation.pathname + nextLocation.search,
  );
  async function finishSubmission() {
    locked.current = true;
    submission.current = null;
    removeLocal(storageKey);
    await Promise.all([
      qc.invalidateQueries({ queryKey: ["attempt", ...key] }),
      qc.invalidateQueries({ queryKey: ["progress", ...key] }),
      qc.invalidateQueries({ queryKey: ["dashboard"] }),
    ]);
    if (mounted.current) {
      toast.success("本章答卷已提交并锁定。");
      navigate(link("jiexi"), { replace: true });
    }
  }
  async function useServerDraft() {
    const current = await api<Attempt>(path("/attempt"));
    if (!mounted.current) return;
    if (current.submitted) { await finishSubmission(); return; }
    if (current.id !== initial.id) throw new Error("答卷已更换，请重新进入本章测验。");
    latest.current = { answers: current.answers, thoughts: current.thoughts, marked: current.marked };
    revision.current = current.revision;
    sequence.current = saved.current = 0;
    operation.current = null;
    submission.current = null;
    conflict.current = false;
    setDraft(latest.current);
    setHasConflict(false);
    setSubmissionPending(false);
    setError("");
    setSaveState("已读取服务器答卷");
    persist();
  }
  async function submit() {
    if ((!complete && !submission.current) || submitting || conflict.current) return;
    setSubmitting(true);
    setError("");
    try {
      if (!submission.current) {
        await save();
        if (!mounted.current) return;
        submission.current = { id: crypto.randomUUID(), revision: revision.current };
        setSubmissionPending(true);
        persist();
      }
      const request = submission.current;
      await post(path("/submit"), {
        version: lesson.version,
        revision: request.revision,
        idempotencyKey: request.id,
      }, "POST", request.id);
      await finishSubmission();
    } catch (e) {
      if (!mounted.current) return;
      if (submission.current) {
        try {
          const current = await api<Attempt>(path("/attempt"));
          if (current.submitted) { await finishSubmission(); return; }
          if (e instanceof ApiError && e.status === 409) {
            conflict.current = true;
            setHasConflict(true);
          }
        } catch {}
      }
      if (mounted.current) {
        setError((e as Error).message + (submission.current ? " 提交结果待确认，答卷暂时锁定；请重试提交。" : ""));
        setConfirm(false);
      }
    } finally {
      if (mounted.current) setSubmitting(false);
    }
  }
  const question = initial.questions[index];
  function choose(option: string) {
    if (!question) return;
    change((old) => ({
      ...old,
      answers: {
        ...old.answers,
        [question.id]:
          question.type === "single"
            ? [option]
            : (old.answers[question.id] || []).includes(option)
              ? old.answers[question.id].filter((v) => v !== option)
              : [...(old.answers[question.id] || []), option],
      },
    }));
  }

  return {
    lesson,
    link,
    scene,
    draft,
    part,
    setPart,
    index,
    setIndex,
    saveState,
    error: error || storageError,
    editingLocked: submitting || submissionPending || hasConflict,
    hasConflict,
    useServerDraft,
    confirm,
    setConfirm,
    submitting,
    answered,
    thought,
    complete,
    change,
    save,
    blocker,
    submit,
    question,
    choose,
  };
}
