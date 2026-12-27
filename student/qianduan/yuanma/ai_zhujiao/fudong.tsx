import { LockKeyhole, LockKeyholeOpen, Minus, Move, Plus } from "lucide-react";
import { useLayoutEffect, useRef, useState, type ReactNode, type PointerEvent } from "react";
import { useTutorConfiguration } from "@/zhujiao/peizhi";

type Dock = { x: number; y: number; locked: boolean; small: boolean };
const clamp = (x: number) => Math.max(0, Math.min(1, x));
function restore(key: string): Dock {
  try {
    const saved = JSON.parse(localStorage.getItem(key) || "null");
    if (Number.isFinite(saved?.x) && Number.isFinite(saved?.y))
      return { x: clamp(saved.x), y: clamp(saved.y), locked: saved.locked === true, small: saved.small === true };
  } catch { /* Restricted storage still allows moving during this session. */ }
  return { x: 1, y: 1, locked: false, small: window.matchMedia("(max-width: 700px)").matches };
}

export function TutorDock({ onOpen, children, hint }: { onOpen: () => void; children: ReactNode; hint: string }) {
  const { accountScope } = useTutorConfiguration();
  const key = "jinke-tutor-dock:v1:" + accountScope;
  const [dock, setDock] = useState(() => restore(key));
  const [moving, setMoving] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const [touchTools, setTouchTools] = useState(false);
  const hold = useRef<number | undefined>(undefined);
  const hide = useRef<number | undefined>(undefined);
  useLayoutEffect(() => () => {
    window.clearTimeout(hold.current);
    window.clearTimeout(hide.current);
  }, []);
  function revealTools() {
    setTouchTools(true);
    window.clearTimeout(hide.current);
    hide.current = window.setTimeout(() => setTouchTools(false), 4000);
  }
  const drag = useRef<{ id: number; x: number; y: number; from: Dock; moved: boolean } | null>(null);
  const [bounds, setBounds] = useState({ top: 0, width: 0, height: 0 });
  const suppressClick = useRef(false);
  useLayoutEffect(() => {
    const el = root.current!;
    const classroom = el.closest(".aiz-classroom");
    const measure = () => {
      const header = classroom?.querySelector(".published-classroom-bar") ?? document.querySelector(".dinglan");
      const footer = classroom?.querySelector(".langdu-tiao, .langdu-fubiao");
      const bottom = Math.min(window.innerHeight, footer?.getBoundingClientRect().top ?? window.innerHeight) - 10;
      const top = Math.max(8, Math.min((header?.getBoundingClientRect().bottom ?? 0) + 8, bottom - el.offsetHeight));
      setBounds({ top, width: Math.max(0, document.documentElement.clientWidth - 20 - el.offsetWidth),
        height: Math.max(0, bottom - top - el.offsetHeight) });
    };
    const sizes = new ResizeObserver(measure);
    const observe = () => {
      sizes.disconnect(); sizes.observe(el);
      classroom?.querySelectorAll(".published-classroom-bar, .langdu-tiao, .langdu-fubiao").forEach(item => sizes.observe(item));
      measure();
    };
    const changes = new MutationObserver(observe);
    if (classroom) changes.observe(classroom, { childList: true });
    observe();
    window.addEventListener("resize", measure);
    return () => { sizes.disconnect(); changes.disconnect(); window.removeEventListener("resize", measure); };
  }, []);
  function save(value: Dock) {
    setDock(value);
    try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* Memory only. */ }
  }
  function offset(from: Dock, dx: number, dy: number) {
    return { ...from, x: clamp(from.x + dx / (bounds.width || 1)), y: clamp(from.y + dy / (bounds.height || 1)) };
  }
  function move(e: PointerEvent<HTMLButtonElement>, end = false) {
    const start = drag.current;
    if (!start || start.id !== e.pointerId) return;
    const dx = e.clientX - start.x, dy = e.clientY - start.y;
    if (Math.hypot(dx, dy) >= 5) {
      start.moved = true;
      window.clearTimeout(hold.current);
    }
    if (start.moved) {
      const next = offset(start.from, dx, dy);
      if (end) save(next); else setDock(next);
      setMoving(!end);
      suppressClick.current = true;
    }
    if (end) drag.current = null;
  }
  const pin = dock.locked ? "解锁智能助教位置" : "固定智能助教位置";
  const size = dock.small ? "恢复智能助教形象" : "最小化智能助教";
  return <div ref={root} className="aiz-dock" data-tools={touchTools} data-mini={dock.small} data-locked={dock.locked} data-drag={moving}
    data-left={dock.x < .5} data-high={dock.y < .3}
    style={{ left: 10 + bounds.width * dock.x, top: bounds.top + bounds.height * dock.y }}>
    <button type="button" id="ketang-zhujiao-rukou" className="zhujiao-huanqi aiz-huanqi" aria-expanded={false}
      aria-label="展开智能助教对话" aria-description="长按显示固定和缩小控件，可直接拖动头像" title={hint + (dock.locked ? " · 已固定" : " · 拖动或用方向键移动")}
      onDragStart={e => e.preventDefault()}
      onPointerDown={e => {
        if (!e.isPrimary || e.button !== 0) return;
        suppressClick.current = false;
        e.currentTarget.setPointerCapture(e.pointerId);
        if (e.pointerType !== "mouse") {
          window.clearTimeout(hold.current);
          hold.current = window.setTimeout(() => { suppressClick.current = true; revealTools(); }, 450);
        }
        if (dock.locked) return;
        drag.current = { id: e.pointerId, x: e.clientX, y: e.clientY, from: dock, moved: false };
      }} onPointerMove={e => move(e)} onPointerUp={e => {window.clearTimeout(hold.current); move(e, true);}}
      onPointerCancel={() => window.clearTimeout(hold.current)}
      onContextMenu={e => e.preventDefault()}
      onLostPointerCapture={e => {
        window.clearTimeout(hold.current);
        if (drag.current?.id === e.pointerId) { setDock(drag.current.from); drag.current = null; setMoving(false); }
      }}
      onKeyDown={e => {
        if (dock.locked || !["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home"].includes(e.key)) return;
        e.preventDefault();
        const step = e.shiftKey ? 40 : 12;
        save(e.key === "Home" ? { ...dock, x: 1, y: 1 } : offset(dock,
          e.key === "ArrowLeft" ? -step : e.key === "ArrowRight" ? step : 0,
          e.key === "ArrowUp" ? -step : e.key === "ArrowDown" ? step : 0));
      }}
      onClick={e => { if (!suppressClick.current || e.detail === 0) onOpen(); suppressClick.current = false; }}>
      <span className="sr-only">{hint}</span>{children}
      {!dock.locked && !dock.small && <Move size={13} className="aiz-drag-sign" aria-hidden />}
    </button>
    <div className="aiz-dock-tools" onPointerDown={e=>{if(e.pointerType!=="mouse") revealTools();}}>
      <button type="button" title={pin} aria-label={pin} aria-pressed={dock.locked} onClick={() => save({ ...dock, locked: !dock.locked })}>
        {dock.locked ? <LockKeyhole size={15} /> : <LockKeyholeOpen size={15} />}</button>
      <button type="button" title={size} aria-label={size} onClick={() => save({ ...dock, small: !dock.small })}>
        {dock.small ? <Plus size={16} /> : <Minus size={16} />}</button>
    </div>
  </div>;
}
