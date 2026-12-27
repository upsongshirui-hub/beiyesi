import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import { useTutorVoice } from "@/zhujiao/yuyin";
import type { TutorCharacter } from "@/zhujiao/pianhao";
import { createSpeaker } from "./langdian";
import type { AiPreferences } from "./pianhao";

/** 去掉 Markdown、公式和代码记号，让语音更自然。 */
export function spokenText(text: string) {
  return text
    .replace(/```[\s\S]*?```/g, "（代码请看屏幕）")
    .replace(/\$\$([\s\S]+?)\$\$|\\\[([\s\S]+?)\\\]/g, "（公式请看屏幕）")
    .replace(/\$([^$\n]+)\$|\\\(([^)]*?)\\\)/g, (_, a, b) => (a || b || "").replace(/\\[a-zA-Z]+/g, " "))
    .replace(/\*\*|__|`|#+\s|>\s/g, "")
    .replace(/^\s*[-*]\s+/gm, "")
    .replace(/[ \t]+/g, " ")
    .trim();
}

type SpeakOptions = { onEnd?: () => void; onFallback?: () => void };

/**
 * 回答朗读：逐句显示字幕；服务端语音失败时自动改用浏览器语音继续。
 * 与教材朗读共用同一个朗读引擎，保证同时只有一处发声。
 */
export function useSpeech(prefs: AiPreferences, character: TutorCharacter) {
  const owner = useTutorVoice((state) => state.owner);
  const speaking = useTutorVoice((state) => state.speaking);
  const [subtitle, setSubtitle] = useState("");
  const [active, setActive] = useState<string | null>(null);
  const stopRef = useRef<(() => void) | null>(null);
  const speaker = useMemo(() => createSpeaker(prefs, character), [prefs.speech, prefs.rate, character]);

  // 部分浏览器首次查询只触发异步装载；进课堂时预热列表，不提前发声或合成。
  useEffect(() => { window.speechSynthesis?.getVoices(); }, []);

  useEffect(() => {
    setActive(null);
    setSubtitle("");
    return () => { speaker.stop(); stopRef.current = null; };
  }, [speaker]);
  // 被其他朗读接管（例如教材朗读）时，同步清理本地状态。
  useEffect(() => {
    if (active && owner !== null && owner !== active) { setActive(null); setSubtitle(""); }
  }, [owner, active]);

  const stop = useCallback(() => {
    stopRef.current?.();
    stopRef.current = null;
    setActive(null);
    setSubtitle("");
  }, []);

  const speak = useCallback((id: string, text: string, options: SpeakOptions = {}) => {
    stop();
    speaker.resetFallback();
    setActive(id);
    stopRef.current = speaker.speak(spokenText(text), {
      owner: id,
      onSegment: (_index, _total, segment) => setSubtitle(segment),
      onFallback: () => {
        toast.message("在线语音暂不可用，已改用浏览器语音继续。");
        options.onFallback?.();
      },
      onEnd: () => { stopRef.current = null; setActive(null); setSubtitle(""); options.onEnd?.(); },
      onError: () => {
        stopRef.current = null;
        setActive(null);
        setSubtitle("");
        toast.error("语音暂不可用，请检查设备声音；文字内容仍可阅读。");
      },
    });
  }, [speaker, stop]);

  return { speak, stop, subtitle: active ? subtitle : "", active, speaking: speaking && owner === active };
}
