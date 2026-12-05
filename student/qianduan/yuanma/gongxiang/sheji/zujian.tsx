/** 设计系统的通用展示组件：骨架屏、数字滚动、评分环、雷达图、变化量徽标。 */
import { useEffect, useRef, useState, type ReactNode } from "react";
import { prefersReducedMotion } from "@/gongxiang/jichu/dongxiao";

export function SkeletonPage({ label = "正在载入…", cards = 4 }: { label?: string; cards?: number }) {
  return <div className="bx-skel-page" role="status" aria-label={label}>
    <div className="bx-skeleton" style={{ height: 14, width: 140 }} />
    <div className="bx-skeleton" style={{ height: 34, width: "38%" }} />
    <div className="bx-skeleton" style={{ height: 120, borderRadius: 18 }} />
    <div className="bx-skel-row">{Array.from({ length: cards }, (_, i) =>
      <div key={i} className="bx-skeleton" style={{ height: 230, borderRadius: 16 }} />)}</div>
    <span className="bx-visually-hidden">{label}</span>
  </div>;
}

/** 数字从旧值平滑滚动到新值；减少动效时直接显示。 */
export function CountUp({ value, digits = 0, duration = 700, prefix = "", suffix = "" }:
  { value: number; digits?: number; duration?: number; prefix?: string; suffix?: string }) {
  const [shown, setShown] = useState(value);
  const from = useRef(value);
  useEffect(() => {
    if (prefersReducedMotion()) { setShown(value); from.current = value; return; }
    const start = performance.now(), a = from.current, b = value;
    let frame = 0;
    const tick = (t: number) => {
      const k = Math.min(1, (t - start) / duration), e = 1 - Math.pow(1 - k, 3);
      setShown(a + (b - a) * e);
      if (k < 1) frame = requestAnimationFrame(tick); else from.current = b;
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [value, duration]);
  return <span className="bx-num">{prefix}{shown.toLocaleString("zh-CN", { minimumFractionDigits: digits, maximumFractionDigits: digits })}{suffix}</span>;
}

export function ScoreRing({ value, size = 132, label = "总分", tone }: { value: number; size?: number; label?: string; tone?: string }) {
  const r = size / 2 - 9, c = 2 * Math.PI * r;
  const [drawn, setDrawn] = useState(prefersReducedMotion() ? value : 0);
  useEffect(() => { const id = requestAnimationFrame(() => setDrawn(value)); return () => cancelAnimationFrame(id); }, [value]);
  const color = tone ?? (value >= 80 ? "var(--bx-good)" : value >= 60 ? "var(--bx-brand)" : "var(--bx-warn)");
  return <div className="bx-ring" style={{ width: size, height: size }} role="img" aria-label={`${label} ${value} 分`}>
    <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`}>
      <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--bx-surface-3)" strokeWidth="8" />
      <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={color} strokeWidth="8" strokeLinecap="round"
        strokeDasharray={c} strokeDashoffset={c * (1 - drawn / 100)} transform={`rotate(-90 ${size / 2} ${size / 2})`}
        style={{ transition: "stroke-dashoffset 1.1s var(--bx-ease)" }} />
    </svg>
    <div className="bx-ring-text"><b><CountUp value={value} digits={0} duration={1100} /></b><small>{label}</small></div>
  </div>;
}

export function Radar({ items, size = 240, compare }: { items: { name: string; value: number }[]; size?: number; compare?: number[] }) {
  const n = items.length, cx = size / 2, cy = size / 2, R = size / 2 - 34;
  const pt = (i: number, v: number) => {
    const a = -Math.PI / 2 + (i * 2 * Math.PI) / n;
    return [cx + Math.cos(a) * R * v / 100, cy + Math.sin(a) * R * v / 100];
  };
  const poly = (vals: number[]) => vals.map((v, i) => pt(i, v).join(",")).join(" ");
  const [grow, setGrow] = useState(prefersReducedMotion() ? 1 : 0);
  useEffect(() => { const id = requestAnimationFrame(() => setGrow(1)); return () => cancelAnimationFrame(id); }, []);
  return <svg className="bx-radar" width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img"
    aria-label={items.map(i => `${i.name} ${Math.round(i.value)}`).join("，")}>
    {[25, 50, 75, 100].map(l => <polygon key={l} points={poly(items.map(() => l))} fill="none" stroke="var(--bx-line)" />)}
    {items.map((_, i) => { const [x, y] = pt(i, 100); return <line key={i} x1={cx} y1={cy} x2={x} y2={y} stroke="var(--bx-line)" />; })}
    {compare && <polygon points={poly(compare)} fill="none" stroke="var(--bx-copper)" strokeDasharray="4 4" strokeWidth="1.5" />}
    <g style={{ transform: `scale(${grow})`, transformOrigin: `${cx}px ${cy}px`, transition: "transform .9s var(--bx-ease-spring)" }}>
      <polygon points={poly(items.map(i => i.value))} fill="color-mix(in srgb, var(--bx-brand) 20%, transparent)" stroke="var(--bx-brand)" strokeWidth="2" />
      {items.map((it, i) => { const [x, y] = pt(i, it.value); return <circle key={i} cx={x} cy={y} r="3.5" fill="var(--bx-brand)" />; })}
    </g>
    {items.map((it, i) => { const [x, y] = pt(i, 122); return <text key={i} x={x} y={y} textAnchor="middle" dominantBaseline="middle"
      fontSize="11.5" fill="var(--bx-ink-2)">{it.name}</text>; })}
  </svg>;
}

export function Delta({ value, unit = "", good = "up" }: { value: number; unit?: string; good?: string }) {
  if (!value) return null;
  const up = value > 0;
  const positive = good === "none" ? undefined : (good === "down" ? !up : up);
  return <span className="bx-delta" data-dir={positive === undefined ? undefined : positive ? "up" : "down"}>
    {up ? "+" : ""}{Number.isInteger(value) ? value : value.toFixed(1)}{unit}</span>;
}

export function Sheet({ open, onClose, title, side = "right", children }:
  { open: boolean; onClose: () => void; title: string; side?: "left" | "right"; children: ReactNode }) {
  const ref = useRef<HTMLElement>(null);
  useEffect(() => {
    if (!open) return;
    const prev = document.activeElement as HTMLElement | null;
    ref.current?.focus();
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", key);
    return () => { document.removeEventListener("keydown", key); prev?.focus?.(); };
  }, [open, onClose]);
  if (!open) return null;
  return <>
    <div className="bx-sheet-scrim" onClick={onClose} />
    <aside ref={ref} tabIndex={-1} className="bx-sheet" data-side={side} role="dialog" aria-modal="true" aria-label={title}>{children}</aside>
  </>;
}
