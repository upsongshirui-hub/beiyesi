import { MessageCircleQuestion } from "lucide-react";
import { useEffect, useState } from "react";
import { createPortal } from "react-dom";

type Picked = { text: string; x: number; y: number };

function documents(): Document[] {
  const result: Document[] = [document];
  document.querySelectorAll<HTMLIFrameElement>(".published-classroom-frame").forEach((frame) => {
    try { if (frame.contentDocument) result.push(frame.contentDocument); } catch {}
  });
  return result;
}

function pick(source: Document): Picked | null {
  const selection = source.getSelection();
  const text = selection?.toString().replace(/\s+/g, " ").trim() || "";
  if (!selection || selection.rangeCount === 0 || text.length < 2 || text.length > 1200) return null;
  const range = selection.getRangeAt(0);
  const node = range.commonAncestorContainer instanceof Element ? range.commonAncestorContainer : range.commonAncestorContainer.parentElement;
  // 只响应课件正文中的选区，忽略助教面板、输入框等。
  if (source === document && !node?.closest(".ketang-zhu")) return null;
  if (node?.closest("input,textarea,.zhujiao-mianban")) return null;
  const rect = range.getBoundingClientRect();
  let offsetX = 0, offsetY = 0;
  if (source !== document) {
    const frame = [...document.querySelectorAll<HTMLIFrameElement>(".published-classroom-frame")].find((item) => {
      try { return item.contentDocument === source; } catch { return false; }
    });
    const box = frame?.getBoundingClientRect();
    offsetX = box?.left || 0;
    offsetY = box?.top || 0;
  }
  return { text, x: rect.left + offsetX + rect.width / 2, y: rect.top + offsetY };
}

/**
 * 选中课件文字后浮出“问老师”。同源 iframe 里的已发布课件也支持。
 */
export function SelectionAsk({ onAsk }: { onAsk: (text: string) => void }) {
  const [picked, setPicked] = useState<Picked | null>(null);
  useEffect(() => {
    let watched: Document[] = [];
    let timer: ReturnType<typeof setTimeout>;
    const update = () => {
      clearTimeout(timer);
      timer = setTimeout(() => {
        for (const source of watched) {
          const result = pick(source);
          if (result) { setPicked(result); return; }
        }
        setPicked(null);
      }, 180);
    };
    const bind = () => {
      watched.forEach((source) => source.removeEventListener("selectionchange", update));
      watched = documents();
      watched.forEach((source) => source.addEventListener("selectionchange", update));
    };
    bind();
    // iframe 课件加载较晚，定时重新绑定一次即可。
    const rebinding = setInterval(bind, 3000);
    const hide = () => setPicked(null);
    window.addEventListener("scroll", hide, true);
    return () => {
      clearTimeout(timer);
      clearInterval(rebinding);
      watched.forEach((source) => source.removeEventListener("selectionchange", update));
      window.removeEventListener("scroll", hide, true);
    };
  }, []);
  if (!picked) return null;
  return createPortal(
    <button type="button" className="aiz-xuanqu" style={{ left: Math.max(60, Math.min(window.innerWidth - 60, picked.x)), top: Math.max(80, picked.y - 46) }}
      onMouseDown={(event) => event.preventDefault()}
      onClick={() => { onAsk(picked.text); setPicked(null); }}>
      <MessageCircleQuestion size={15} />问老师
    </button>,
    document.body,
  );
}
