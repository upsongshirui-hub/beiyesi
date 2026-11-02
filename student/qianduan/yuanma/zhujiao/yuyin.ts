import { create } from "zustand";
import { isMediaUrl } from "@/gongxiang/jiekou/dizhi";
import { speechSegments, type TutorSpeechAudio, type TutorSpeechProvider } from "./yuyin_jiekou";

type VoiceState = {
  owner: string | null;
  speaking: boolean;
  mouth: number;
  mode: "idle" | "speech" | "amplitude" | "timing";
};
export const useTutorVoice = create<VoiceState>(() => ({ owner: null, speaking: false, mouth: 0, mode: "idle" }));
let stopCurrent: (() => void) | null = null;

export function stopTutorVoice() {
  stopCurrent?.();
}

type VoiceOptions = {
  owner: string;
  text: string;
  audioUrl?: string;
  rate?: number;
  character?: "male" | "female";
  provider?: TutorSpeechProvider;
  onEnd?: () => void;
  onError?: () => void;
};

export function playTutorVoice(options: VoiceOptions) {
  if (!options.provider || options.audioUrl) return playVoiceSource(options);
  stopCurrent?.();
  const controller = new AbortController();
  let stopPlayback: (() => void) | undefined;
  let generated: TutorSpeechAudio | undefined;
  let disposed = false;
  const cleanup = () => { generated?.release?.(); generated = undefined; };
  const stop = () => {
    if (disposed) return;
    disposed = true;
    controller.abort();
    clearTimeout(timeout);
    stopPlayback?.();
    cleanup();
    if (stopCurrent === stop) {
      stopCurrent = null;
      useTutorVoice.setState({ owner: null, speaking: false, mouth: 0, mode: "idle" });
    }
  };
  const finish = () => { stop(); options.onEnd?.(); };
  const fail = () => { if (!disposed) { stop(); options.onError?.(); } };
  const timeout = setTimeout(fail, 12000);
  stopCurrent = stop;
  useTutorVoice.setState({ owner: options.owner, speaking: false, mouth: 0, mode: "idle" });
  void Promise.resolve().then(() => {
    if (disposed) throw new Error("Speech cancelled");
    return options.provider!.synthesize({ text: options.text, rate: options.rate || 1,
      character: options.character }, controller.signal);
  }).then((audio) => {
    if (disposed) { audio.release?.(); return; }
    generated = audio;
    if (!isMediaUrl(audio.url) && !audio.url.startsWith("blob:")) throw new Error("Invalid speech URL");
    clearTimeout(timeout);
    stopCurrent = null;
    stopPlayback = playVoiceSource({ ...options, provider: undefined, audioUrl: audio.url, onEnd: finish, onError: fail });
    stopCurrent = stop;
  }).catch(fail);
  return stop;
}

function playVoiceSource({ owner, text, audioUrl, rate = 1, onEnd, onError }: VoiceOptions) {
  stopCurrent?.();
  let disposed = false;
  let speaking = false;
  let audio: HTMLAudioElement | null = null;
  let context: AudioContext | null = null;
  let analyser: AnalyserNode | null = null;
  let samples: Uint8Array<ArrayBuffer> | null = null;
  let utterance: SpeechSynthesisUtterance | null = null;
  let frame = 0;
  let previousFrame = 0;
  let level = 0;
  let boundaryUntil = 0;
  let hasBoundaries = false;
  let started = 0;
  let watchdog: ReturnType<typeof setTimeout>;

  const reset = () => {
    speaking = false;
    level = 0;
    if (!disposed) useTutorVoice.setState({ speaking: false, mouth: 0 });
  };
  const start = () => {
    if (disposed) return;
    clearTimeout(watchdog);
    speaking = true;
    started = performance.now();
    useTutorVoice.setState({ speaking: true });
  };
  const stop = () => {
    if (disposed) return;
    disposed = true;
    clearTimeout(watchdog);
    cancelAnimationFrame(frame);
    document.removeEventListener("visibilitychange", visibility);
    if (audio) {
      audio.onplaying = audio.onwaiting = audio.onstalled = audio.onpause = audio.onended = audio.onerror = null;
      audio.pause();
      audio.removeAttribute("src");
      audio.load();
    }
    if (utterance) {
      utterance.onstart = utterance.onend = utterance.onerror = utterance.onboundary = utterance.onpause = utterance.onresume = null;
      window.speechSynthesis.cancel();
    }
    if (context) void context.close().catch(() => {});
    if (stopCurrent === stop) {
      stopCurrent = null;
      useTutorVoice.setState({ owner: null, speaking: false, mouth: 0, mode: "idle" });
    }
  };
  const finish = () => {
    if (disposed) return;
    stop();
    onEnd?.();
  };
  const fail = () => {
    if (disposed) return;
    stop();
    onError?.();
  };
  const visibility = () => {
    if (document.hidden) {
      level = 0;
      useTutorVoice.setState({ mouth: 0 });
    }
  };
  const tick = (now: number) => {
    if (disposed) return;
    frame = requestAnimationFrame(tick);
    if (now - previousFrame < 40) return;
    previousFrame = now;
    let target = 0;
    if (speaking && !document.hidden) {
      if (analyser && samples) {
        analyser.getByteTimeDomainData(samples);
        const power = samples.reduce((sum, sample) => sum + ((sample - 128) / 128) ** 2, 0) / samples.length;
        target = Math.min(1, Math.max(0, (Math.sqrt(power) - 0.012) * 9));
      } else if (!hasBoundaries || now < boundaryUntil) {
        target = Math.max(0, Math.sin((now - started) * 0.019 * rate)) * 0.8;
      }
    }
    level += (target - level) * (target > level ? 0.65 : 0.45);
    const mouth = speaking && level > 0.03 ? Math.round(level * 20) / 20 : 0;
    if (useTutorVoice.getState().mouth !== mouth) useTutorVoice.setState({ mouth });
  };
  stopCurrent = stop;
  useTutorVoice.setState({ owner, speaking: false, mouth: 0, mode: audioUrl ? "timing" : "speech" });
  document.addEventListener("visibilitychange", visibility);
  frame = requestAnimationFrame(tick);
  watchdog = setTimeout(fail, 12_000);

  if (audioUrl) {
    audio = new Audio(audioUrl);
    audio.playbackRate = rate;
    audio.onplaying = start;
    audio.onpause = reset;
    audio.onwaiting = audio.onstalled = () => {
      reset();
      clearTimeout(watchdog);
      watchdog = setTimeout(fail, 15_000);
    };
    audio.onended = finish;
    audio.onerror = fail;
    const url = new URL(audioUrl, window.location.href);
    if ((url.origin === window.location.origin || url.protocol === "data:") && "AudioContext" in window) {
      try {
        context = new AudioContext();
        const audioContext = context;
        const element = audio;
        void audioContext.resume().then(() => {
          if (disposed || audioContext.state !== "running") return;
          try {
            analyser = audioContext.createAnalyser();
            analyser.fftSize = 256;
            samples = new Uint8Array(analyser.fftSize);
            audioContext.createMediaElementSource(element).connect(analyser);
            analyser.connect(audioContext.destination);
            useTutorVoice.setState({ mode: "amplitude" });
          } catch {
            analyser = null;
            samples = null;
          }
        }).catch(() => {});
      } catch {}
    }
    void audio.play().catch(fail);
  } else if (text.trim() && "speechSynthesis" in window && "SpeechSynthesisUtterance" in window) {
    const segments = speechSegments(text);
    let segment = 0;
    const speakNext = () => {
      if (disposed) return;
      const next = new SpeechSynthesisUtterance(segments[segment++]);
      utterance = next;
      next.lang = "zh-CN";
      next.rate = rate;
      const voice = window.speechSynthesis.getVoices().find((candidate) => candidate.lang.startsWith("zh"));
      if (voice) next.voice = voice;
      hasBoundaries = false;
      next.onstart = next.onresume = start;
      next.onpause = reset;
      next.onboundary = (event) => {
        if (disposed || event.name !== "word") return;
        hasBoundaries = true;
        started = performance.now();
        boundaryUntil = started + Math.min(900, Math.max(160, (event.charLength || 1) * 180 / rate));
      };
      next.onend = () => {
        if (disposed) return;
        reset();
        if (segment < segments.length) {
          watchdog = setTimeout(fail, 12_000);
          speakNext();
        } else finish();
      };
      next.onerror = fail;
      try { window.speechSynthesis.speak(next); } catch { fail(); }
    };
    speakNext();
  } else {
    queueMicrotask(fail);
  }
  return stop;
}
