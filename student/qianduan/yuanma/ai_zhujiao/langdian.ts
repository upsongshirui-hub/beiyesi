import { speechSegments } from "@/zhujiao/yuyin_jiekou";
import type { TutorCharacter } from "@/zhujiao/pianhao";
import { playTutorVoice, useTutorVoice } from "@/zhujiao/yuyin";
import { serverSpeech } from "./jiekou";
import type { AiPreferences } from "./pianhao";

export type SpeakOptions = {
  owner: string;
  limit?: number;
  /** 当前段播放期间准备下一段的开头，不提前合成整章。 */
  nextText?: string;
  onSegment?: (index: number, total: number, segment: string) => void;
  onEnd?: () => void;
  onError?: () => void;
  onFallback?: () => void;
};

/** 首次先合成短句，其余按较长句分组，兼顾出声速度和请求数量。 */
export function readingSegments(text: string, limit = 110) {
  const value = text.trim();
  const first = speechSegments(value, Math.min(48, limit))[0];
  return first ? [first, ...speechSegments(value.slice(first.length), limit)] : [];
}

/**
 * 统一的朗读引擎：分句播放，服务端语音失败时自动改用浏览器语音继续。
 * 问答面板与教材朗读共用，保证同时只有一处发声。
 */
export function createSpeaker(prefs: AiPreferences, character: TutorCharacter) {
  const provider = prefs.speech === "browser" ? undefined : serverSpeech(prefs.speech);
  let downgraded = false;
  let active: ((cancelPending?: boolean) => void) | undefined;

  function speak(text: string, options: SpeakOptions) {
    active?.(false);
    const segments = readingSegments(text, options.limit ?? 110);
    const request = (text: string) => ({ text, rate: prefs.rate, character });
    provider?.cancelPending(segments.slice(0, 2).map(request));
    if (!segments.length) { options.onEnd?.(); return () => {}; }
    let cancelled = false;
    let stopPlayback: (() => void) | undefined;
    let unsubscribe: (() => void) | undefined;
    const stop = (cancelPending = true) => {
      if (cancelled) return;
      cancelled = true;
      unsubscribe?.();
      stopPlayback?.();
      if (cancelPending) provider?.cancelPending();
      if (active === stop) active = undefined;
    };
    active = stop;
    unsubscribe = useTutorVoice.subscribe((state) => {
      if (state.owner !== null && state.owner !== options.owner) stop();
    });
    const play = (index: number) => {
      if (cancelled) return;
      if (index >= segments.length) {
        cancelled = true;
        unsubscribe?.();
        if (active === stop) active = undefined;
        stopPlayback = undefined;
        options.onEnd?.();
        return;
      }
      options.onSegment?.(index, segments.length, segments[index]);
      const useServer = !!provider && !downgraded;
      const next = segments[index + 1] || readingSegments(options.nextText || "", options.limit ?? 110)[0];
      stopPlayback = playTutorVoice({
        owner: options.owner, text: segments[index], rate: prefs.rate, character,
        provider: useServer ? {
          synthesize: async (input, signal) => {
            // 当前句音频就绪后再预取，让下一句在播放期间生成，避免抢首句资源。
            const audio = await provider!.synthesize(input, signal);
            if (!cancelled && !signal.aborted && next) provider!.prefetch(request(next));
            return audio;
          },
        } : undefined,
        onEnd: () => play(index + 1),
        onError: () => {
          if (cancelled) return;
          // 在线语音临时不可用时降级一次，之后本轮都用浏览器语音，不打断讲解。
          if (useServer) { downgraded = true; provider?.cancelPending(); options.onFallback?.(); play(index); return; }
          stop();
          options.onError?.();
        },
      });
    };
    play(0);
    return stop;
  }

  return { speak, stop: () => { active?.(); provider?.cancelPending(); }, resetFallback: () => { downgraded = false; } };
}
