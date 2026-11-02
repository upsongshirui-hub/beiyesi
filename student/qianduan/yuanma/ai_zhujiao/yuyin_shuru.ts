import { useEffect, useRef, useState } from "react";

type Recognition = {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  start: () => void;
  stop: () => void;
  abort: () => void;
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null;
  onend: (() => void) | null;
  onerror: ((event: { error: string }) => void) | null;
};

function constructor(): (new () => Recognition) | undefined {
  const scope = window as unknown as Record<string, unknown>;
  return (scope.SpeechRecognition || scope.webkitSpeechRecognition) as (new () => Recognition) | undefined;
}

/** 浏览器语音输入（Chrome / Edge 支持），学生可以直接“说”出问题。 */
export function useVoiceInput(onText: (text: string, final: boolean) => void) {
  const [listening, setListening] = useState(false);
  const [error, setError] = useState("");
  const recognition = useRef<Recognition | null>(null);
  const supported = typeof window !== "undefined" && !!constructor();
  const callback = useRef(onText);
  callback.current = onText;
  useEffect(() => () => recognition.current?.abort(), []);
  function start() {
    const Engine = constructor();
    if (!Engine || listening) return;
    setError("");
    const engine = new Engine();
    engine.lang = "zh-CN";
    engine.interimResults = true;
    engine.continuous = false;
    engine.onresult = (event) => {
      let text = "", final = false;
      for (let i = 0; i < event.results.length; i++) {
        text += event.results[i][0].transcript;
        final = event.results[i].isFinal;
      }
      callback.current(text, final);
    };
    engine.onerror = (event) => setError(event.error === "not-allowed" ? "麦克风权限被拒绝，请在浏览器地址栏中允许。" : "没有听清，请再说一次。");
    engine.onend = () => { setListening(false); recognition.current = null; };
    recognition.current = engine;
    try { engine.start(); setListening(true); } catch { setError("语音输入暂不可用。"); }
  }
  function stop() { recognition.current?.stop(); }
  return { supported, listening, error, start, stop };
}
