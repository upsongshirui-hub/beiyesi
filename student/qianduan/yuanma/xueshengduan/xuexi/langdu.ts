import { prefersReducedMotion } from "@/gongxiang/jichu/dongxiao";
import type { ContentBlock, Lesson } from "@/gongxiang/kecheng/xieyi";
import { useClassroom } from "@/xueshengduan/xuexi/ketang";
import { useEffect, useMemo, useRef } from "react";
import { toast } from "sonner";
import { playTutorVoice } from "@/zhujiao/yuyin";
import { useTutorCharacter } from "@/zhujiao/pianhao";
import { useAiPreferences } from "@/ai_zhujiao/pianhao";
import { createSpeaker } from "@/ai_zhujiao/langdian";
export function canNarrate(block: ContentBlock) {
  return block.type !== "experiment" && block.type !== "video" && !!(block.audioUrl || block.text.trim());
}

export function useNarration(lesson: Lesson) {
  const blocks = useMemo(
    () =>
      lesson.sections
        .flatMap((s) => s.blocks)
        .filter(canNarrate),
    [lesson],
  );
  const current = useClassroom((s) => s.current),
    playing = useClassroom((s) => s.playing),
    rate = useClassroom((s) => s.rate);
  const token = useRef(0);
  const index = Math.max(0, blocks.findIndex((b) => b.id === current));
  const active = blocks[index];
  const prefs = useAiPreferences();
  const { character } = useTutorCharacter();
  const speaker = useMemo(() => createSpeaker({ ...prefs, rate }, character), [prefs.speech, rate, character]);
  useEffect(() => {
    if (playing) speaker.resetFallback();
    return () => speaker.stop();
  }, [speaker, playing]);
  useEffect(() => {
    if (!playing || !active) return;
    const generation = ++token.current;
    const end = () => {
      if (token.current !== generation) return;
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
    // 保留已发布的教师音频；纯文字课件和互动课件共享在线优先、预取与回退。
    const options = { owner: "narration", onEnd: end, onError: fail };
    const next = blocks[index + 1];
    const stop = active.audioUrl
      ? playTutorVoice({ ...options, text: active.text, audioUrl: active.audioUrl, rate })
      : speaker.speak(active.text, { ...options, nextText: next?.audioUrl ? undefined : next?.text });
    return () => {
      token.current++;
      stop();
    };
  }, [active, index, blocks, playing, rate, speaker]);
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
  return { blocks, active, index };
}
