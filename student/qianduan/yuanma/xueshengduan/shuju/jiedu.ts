import { useEffect, useRef, useState } from "react";
import { z } from "zod";
import { useClassroom } from "../xuexi/ketang";
import { emptyExposure, qualifies, tick, validRange, type RangeSample } from "../xuexi/baolu";
import { readLocal, writeLocal } from "./bendi";
import type { useResumeSave } from "./weizhi";

const checkpoint = z.object({
  offset: z.number().min(0).lt(1), ms: z.number().min(0).max(8000),
  bands: z.array(z.number().min(0).max(1300)).length(40),
});
type Sample = RangeSample & {active: boolean; offset: number};
export function useSectionReading(save: ReturnType<typeof useResumeSave>, section: string, done: boolean, ready: boolean) {
  const latest = useRef({save,section,done,ready});
  latest.current = {save,section,done,ready};
  const sample = useRef<{section:string; range:Sample; at:number} | null>(null);
  // Keep these keys out of the network outbox. Only aggregate exposure and a
  // relative bookmark are kept locally, never the content or an interaction log.
  const key = (id:string) => "jinke-bookmark:" + save.start + id;
  const [records] = useState(() => new Map<string,z.infer<typeof checkpoint>>());
  const [storageError, setStorageError] = useState(false);
  const [coverage, setCoverage] = useState(0);
  const [active, setActive] = useState(false);
  const dirty = useRef(new Set<string>());
  function record(id:string) {
    let value = records.get(id);
    if (!value) {
      value = readLocal(key(id), checkpoint) || {...emptyExposure(),offset:0};
      records.set(id, value);
    }
    return value;
  }
  function persist() {
    if (!dirty.current.size) return;
    let failed = false;
    for (const id of dirty.current) if (!writeLocal(key(id),record(id))) failed = true;
    dirty.current.clear();
    setStorageError(failed);
  }
  function observe(id:string, data:Sample) {
    if (!validRange(data) || !Number.isFinite(data.offset) || data.offset < 0 || data.offset >= 1 || document.hidden) return;
    sample.current = {section:id,range:data,at:performance.now()};
    const current = record(id);
    if (current.offset !== data.offset) { current.offset = data.offset; dirty.current.add(id); }
  }
  useEffect(() => {
    let previous = performance.now();
    const reset = () => { if (sample.current) sample.current.at = -Infinity; persist(); };
    const timer = window.setInterval(() => {
      const now = performance.now(), elapsed = now - previous;
      previous = now;
      const {section:id,done,save,ready} = latest.current;
      const view = sample.current;
      const state = useClassroom.getState();
      const engaged = !!(ready && view && view.section === id && view.range.active === true && now - view.at < 60000 &&
        !document.hidden && document.hasFocus() && !state.assistant && !state.video && !document.querySelector('[role="dialog"]'));
      setActive(engaged);
      const current = record(id);
      if (!done && engaged && view) {
        tick(current, view.range, elapsed, true);
        dirty.current.add(id);
        if (qualifies(current)) save.markRead(id);
      }
      setCoverage(Math.floor(current.bands.filter(v => v >= 1300).length * 2.5));
      persist();
    }, 500);
    window.addEventListener("pagehide", reset);
    document.addEventListener("visibilitychange", reset);
    return () => {
      clearInterval(timer); persist();
      window.removeEventListener("pagehide", reset);
      document.removeEventListener("visibilitychange", reset);
    };
  }, [save.start]);
  return {observe, restore: (id:string) => record(id).offset, storageError, coverage, active};
}
