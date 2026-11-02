import { prefersReducedMotion } from "@/gongxiang/jichu/dongxiao";
import type { Environment } from "@/gongxiang/jiekou/shenfen";
import type { Lesson } from "@/gongxiang/kecheng/xieyi";
import { useClassroom } from "@/xueshengduan/xuexi/ketang";
import { useEffect, useMemo, useRef } from "react";
import { toast } from "sonner";
import { playTutorVoice } from "@/zhujiao/yuyin";
export function useNarration(lesson: Lesson, environment: Environment) {
  const blocks = useMemo(
    () =>
      lesson.sections
        .flatMap((s) => s.blocks)
        .filter((b) => b.type !== "experiment" && b.type !== "video"),
    [lesson],
  );
  const current = useClassroom((s) => s.current),
    playing = useClassroom((s) => s.playing),
    rate = useClassroom((s) => s.rate);
  const token = useRef(0);
  const active = blocks.find((b) => b.id === current) || blocks[0];
  useEffect(() => {
    if (!playing || !active) return;
    const generation = ++token.current;
    const end = () => {
      if (token.current !== generation) return;
      const index = blocks.findIndex((b) => b.id === active.id);
      if (index < blocks.length - 1) {
        const next = blocks[index + 1];
        useClassroom.getState().next(next.id);
        document.getElementById(next.id)?.scrollIntoView({
          behavior: prefersReducedMotion() ? "instant" : "smooth",
          block: "center",
        });
      } else {
        useClassroom.getState().pause("本章教材已朗读完毕，可以继续实验与练习");
        toast.success("本章教材朗读完毕。");
      }
    };
    const fail = () => {
      if (token.current === generation) {
        useClassroom.getState().pause("朗读暂不可用，教材仍可继续阅读");
        toast.error("朗读暂不可用，请检查设备声音或课程音频。");
      }
    };
    const stop = active.audioUrl || environment.browserNarration
      ? playTutorVoice({ owner: "narration", text: active.text, audioUrl: active.audioUrl, rate, onEnd: end, onError: fail })
      : undefined;
    if (!stop) fail();
    return () => {
      token.current++;
      stop?.();
    };
  }, [active, blocks, playing, rate, environment.browserNarration]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement;
      if (
        target.closest(
          'input,textarea,select,button,a,[contenteditable="true"],video,[role="dialog"],.cm-editor',
        )
      )
        return;
      if (e.code === "Space") {
        e.preventDefault();
        const s = useClassroom.getState();
        s.playing ? s.pause("已暂停，按空格或点击继续") : s.resume();
      } else if (
        ["PageDown", "PageUp", "ArrowDown", "ArrowUp", "Home", "End"].includes(
          e.code,
        )
      )
        useClassroom.getState().pause("正在浏览教材");
    };
    const wheel = () =>
      useClassroom.getState().pause("正在浏览教材，点击继续可从选中段落朗读");
    window.addEventListener("keydown", key);
    window.addEventListener("wheel", wheel, { passive: true });
    window.addEventListener("touchmove", wheel, { passive: true });
    return () => {
      window.removeEventListener("keydown", key);
      window.removeEventListener("wheel", wheel);
      window.removeEventListener("touchmove", wheel);
    };
  }, []);
  return {
    blocks,
    active,
    index: Math.max(
      0,
      blocks.findIndex((b) => b.id === active?.id),
    ),
  };
}
