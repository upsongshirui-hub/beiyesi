import { useEffect, useRef, useState } from "react";
import { useSession } from "@/yingyong/huihua";
import { learningStorageKey, readLocal, removeLocal, resumeSchema } from "./bendi";
import type { useLesson } from "./kecheng";
import { useDelivery } from "./tongbu";

export function useResumeSave(context: ReturnType<typeof useLesson>, version: string, resume: string, enabled: boolean) {
  const { user } = useSession();
  const {progress, id, scene} = context;
  const sync = useDelivery({course: id, scene, version});
  const storageKey = learningStorageKey("resume", [user?.tenantId, user?.id], [context.path("/progress"), version]);
  const [legacy] = useState(() => readLocal(storageKey, resumeSchema));
  const seen = useRef("");
  const cloud = progress.data?.resume || "";
  const restoredResume = sync.position && (cloud === sync.position.expectedResume || cloud === sync.position.resume)
    ? sync.position.resume : !sync.position ? legacy?.resume : undefined;

  useEffect(() => {
    if (!enabled || !resume || seen.current === resume) return;
    seen.current = resume;
    if (sync.position?.resume === resume || (resume === cloud && !sync.position)) {
      if (legacy?.resume === resume) removeLocal(storageKey);
      return;
    }
    // On a conflict the server value wins until the student chooses to move.
    if (sync.position && resume === cloud && cloud !== sync.position.expectedResume) return;
    const saved = sync.queue({kind:"position", resume, expectedResume:cloud});
    if (saved && legacy && readLocal(storageKey, resumeSchema)?.id === legacy.id) removeLocal(storageKey);
    const timer = setTimeout(sync.flush, 400);
    return () => clearTimeout(timer);
  }, [enabled, resume, storageKey]);
  useEffect(() => () => sync.flush(), [sync.start]);
  const keepCloud = () => {
    seen.current = cloud;
    sync.keepCloud();
  };
  const retry = () => {
    if (sync.conflict && resume && progress.isSuccess) sync.queue({kind:"position",resume,expectedResume:cloud});
    sync.retry();
  };
  function markRead(section: string, key?: string) {
    if (!progress.data || progress.data.completed.includes(section) || sync.pending.has(section)) return;
    sync.queue({kind:"read", completed:section}, true, key);
  }
  return {...sync, retry, keepCloud, restoredResume, markRead, status: enabled ? sync.status : "等待读取进度"};
}
