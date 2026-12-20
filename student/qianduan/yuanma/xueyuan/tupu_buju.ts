import type { Concept, Edge } from "./shuju";

const ink = ["#288372", "#467eb7", "#bb7836", "#8770b3", "#54844e", "#b3606c", "#39899e", "#a5724a"];
const color = (index: number) => ink[index % ink.length];
const clamp = (v: number, low: number, high: number) => Math.min(high, Math.max(low, v));
export type Size = { width: number; height: number };
export type Point = { x: number; y: number };
export type Branch = { id: string; title: string; nodes: Concept[]; color: string };
export type Leaf = Point & { node: Concept; width: number };
export type Limb = Branch & Point & { width: number; direction: number; leaves: Leaf[]; open: boolean };

// A section is a navigation aid, never a relation in the knowledge graph.
export function courseBranches(nodes: Concept[]): Branch[] {
  const groups = new Map<string, Concept[]>();
  const sorted = [...nodes].sort((a, b) => (a.section || "").localeCompare(b.section || "", "zh", { numeric: true }));
  for (const n of sorted) {
    // Body-only imports can have a different link for every paragraph in one section.
    const heading = n.evidence?.[0]?.title?.trim();
    const section = !n.embedded && n.section && heading ? JSON.stringify([n.section, heading]) : null;
    const key = section || n.anchor || n.evidence?.[0]?.anchor || n.section || heading || n.field || (n.personal ? "个人补充" : "本课知识");
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key)!.push(n);
  }
  return Array.from(groups, ([id, members], i) => {
    const first = members[0];
    const title = members.find(n => n.evidence?.[0]?.title)?.evidence?.[0]?.title?.trim()
      || first.section || first.field || (first.personal ? "个人补充" : "本课知识");
    return { id, title, nodes: members, color: color(i) };
  });
}

// Balanced branches on desktop. On narrow screens the same hierarchy follows one trunk.
export function mindLayout(groups: Branch[], selected: string | undefined, expanded: Set<string>, size: Size) {
  const { width, height } = size;
  const compact = width < 724 || groups.length === 1;
  const rootWidth = compact ? Math.min(width - 32, 266) : clamp(width * .16, 134, 194);
  const half = compact ? groups.length : Math.ceil(groups.length / 2);
  const preview = clamp(Math.floor((height / half - 16) / 36), 2, 3);
  const sides = compact ? [groups] : [groups.slice(0, half), groups.slice(half)];
  const limbs: Limb[] = [];
  let totalHeight = height;
  sides.forEach((side, index) => {
    const direction = compact || index === 1 ? 1 : -1;
    const usable = compact ? Math.min(608, width - 32) : (width - rootWidth) / 2 - 12;
    const branchWidth = Math.floor(Math.min(184, usable * (compact ? .435 : .39)));
    const leafWidth = Math.floor(Math.min(184, usable * (compact ? .43 : .34)));
    const link = Math.min(80, (usable - branchWidth - leafWidth) * (compact ? .9 : .39));
    const leafX = compact ? width / 2 - usable / 2 + branchWidth + link + 6 : width / 2 + direction * (width / 2 - leafWidth - 12);
    const x = leafX - direction * (link + branchWidth / 2);
    const items = side.map(group => {
      const open = expanded.has(group.id);
      const active = group.nodes.find(n => n.id === selected);
      const visible = open || group.nodes.length <= 2 ? group.nodes : group.nodes.slice(0, Math.min(preview, group.nodes.length - 1));
      if (!open && active && !visible.includes(active)) visible[visible.length - 1] = active;
      return { group, open, visible, span: Math.max(81, visible.length * 36 + 16) };
    });
    const top = compact ? 96 : 6;
    const needed = items.reduce((sum, i) => sum + i.span, 0);
    const extra = Math.max(0, (height - top - needed - 6) / Math.max(1, items.length));
    let y = top;
    for (const { group, open, visible, span } of items) {
      const center = y + (span + extra) / 2;
      const pitch = Math.min(46, 36 + extra / visible.length);
      const leaves = visible.map((node, i) => ({ node, x: leafX, width: leafWidth, y: center + (i - (visible.length - 1) / 2) * pitch }));
      limbs.push({ ...group, x, y: center, width: branchWidth, direction, leaves, open });
      y += span + extra;
    }
    totalHeight = Math.max(totalHeight, y + 6);
  });
  const root = { x: width / 2, y: compact ? 44 : Math.min(totalHeight, height) / 2, width: rootWidth };
  return { limbs, root, width, height: totalHeight, compact };
}

export function nodeDegrees(edges: Edge[]) {
  const count = new Map<string, number>();
  for (const edge of edges) {
    for (const key of [edge.start, edge.end]) count.set(key, (count.get(key) || 0) + 1);
  }
  return count;
}

export type Vertex = Point & { node: Concept; r: number; label: number; color: string };
const span = (n: Vertex) => Math.max(n.label / 2, n.r + 7);
const top = (n: Vertex) => n.r + 7;
const bottom = (n: Vertex) => n.r + 27;
function collides(a: Vertex, b: Vertex) {
  return Math.abs(a.x - b.x) < span(a) + span(b) + 7 && a.y - top(a) < b.y + bottom(b) && b.y - top(b) < a.y + bottom(a);
}

// Only the supplied edges exert attraction. Fixed initial positions keep a repeated visit stable.
export function networkLayout(nodes: Concept[], edges: Edge[], size: Size, focus?: string, path?: string[]) {
  const fields = [...new Set(nodes.map(n => n.field || "本课知识"))];
  const degrees = nodeDegrees(edges);
  const include = new Set([focus]);
  if (focus) for (const e of edges) {
    if (e.start === focus) include.add(e.end);
    if (e.end === focus) include.add(e.start);
  }
  const ordered = path ? path.map(id => nodes.find(n => n.id === id)!).filter(Boolean) :
    nodes.filter(n => !focus || include.has(n.id)).sort((a, b) => Number(b.id === focus) - Number(a.id === focus) || (degrees.get(b.id) || 0) - (degrees.get(a.id) || 0));
  const count = ordered.length;
  const width = size.width;
  const narrow = width < 540;
  const area = focus ? (narrow ? 12100 : 17400) : (narrow ? 8550 : 12300);
  let height = Math.max(size.height, path ? count * 106 : Math.ceil(count * area / width));
  const cx = width / 2, cy = height / 2 - 9;
  const points: Vertex[] = ordered.map((node, i) => {
    const main = node.id === focus;
    const r = main ? (narrow ? 23 : 30) : Math.round((focus ? 11 : 7) + Math.min(12, Math.sqrt(degrees.get(node.id) || 0) * (focus ? 3 : 2)));
    const textWidth = Array.from(node.name).reduce((w, c) => w + (c.charCodeAt(0) < 128 ? 8.6 : 15), 16);
    const label = Math.min(textWidth, path ? width - 30 : narrow ? 102 : focus ? 162 : 130);
    const fraction = main ? 0 : .87 * Math.sqrt((i + 1) / count);
    const angle = i * 2.39996;
    const x = path ? cx : cx + (cx - 20) * Math.cos(angle) * fraction;
    const y = path ? (i + .5) * height / count - 8 : cy + (cy - 24) * Math.sin(angle) * fraction;
    return { node, x, y, r, label, color: color(fields.indexOf(node.field || "本课知识")) };
  });
  const byId = new Map(points.map(p => [p.node.id, p]));
  const links = edges.filter(e => byId.has(e.start) && byId.has(e.end));
  if (!path && count > 1) {
    // Bounded force pass, then reserve the actual circle + label rectangle. Large graphs skip the quadratic simulation.
    const sx = Math.max(1, Math.min(1.65, width / height)), sy = Math.max(1, Math.min(1.6, height / width));
    const spacing = Math.sqrt(width * height / count / sx / sy);
    const index = new Map(points.map((p, i) => [p.node.id, i]));
    const pairs = links.map(e => [index.get(e.start)!, index.get(e.end)!]);
    const force = points.map(() => ({ x: 0, y: 0 }));
    for (let step = 0; step < (count <= 180 ? 95 : 0); step++) {
      const push = (i: number, j: number, attract: boolean) => {
        const a = points[i], b = points[j], dx = (a.x - b.x) / sx, dy = (a.y - b.y) / sy;
        const d = Math.max(1, Math.hypot(dx, dy));
        const k = attract ? -.12 * (d - spacing * .72) : .064 * spacing ** 2 / d;
        const fx = dx * k / d, fy = dy * k / d;
        force[i].x += fx; force[i].y += fy; force[j].x -= fx; force[j].y -= fy;
      };
      points.forEach((p, i) => {
        force[i].x = (cx - p.x) * .028;
        force[i].y = (cy - p.y) * .028;
      });
      for (const [i, j] of pairs) push(i, j, true);
      for (let i = 0; i < count; i++) for (let j = 0; j < i; j++) push(i, j, false);
      const move = 10 * (1 - step / 95);
      points.forEach((p, i) => {
        if (p.node.id === focus) return;
        p.x = clamp(p.x + clamp(force[i].x * sx, -move, move), span(p) + 13, width - span(p) - 13);
        p.y = clamp(p.y + clamp(force[i].y * sy, -move, move), top(p) + 12, height - bottom(p) - 12);
      });
    }
    const placed: Vertex[] = [];
    for (const p of points) {
      p.x = clamp(p.x, span(p) + 8, width - span(p) - 8);
      p.y = clamp(p.y, top(p) + 8, height - bottom(p) - 8);
      if (placed.some(q => collides(p, q))) {
        const { x, y } = p;
        let best = Infinity, fitX = x, fitY = height + top(p);
        // Test the nearest free horizontal interval on rows above and below this label.
        for (let dy = 0; dy < best && dy <= height; dy += 10) {
          for (const row of [y + dy, y - dy]) {
            if (row < top(p) + 6 || row > height - bottom(p) - 6) continue;
            p.y = row;
            const occupied = placed.filter(q => q.y + bottom(q) > row - top(p) && q.y - top(q) < row + bottom(p)).sort((a,b) => a.x - b.x);
            for (const dir of [1, -1]) {
              p.x = x;
              for (const q of dir === 1 ? occupied : [...occupied].reverse()) {
                if (collides(p, q)) p.x = q.x + dir * (span(q) + span(p) + 8);
              }
              const dist = Math.hypot(dy, p.x - x);
              if (dist < best && p.x >= span(p) + 6 && p.x <= width - span(p) - 6) {
                best = dist; fitX = p.x; fitY = row;
              }
            }
          }
        }
        p.x = fitX; p.y = fitY;
        height = Math.max(height, p.y + bottom(p) + 8);
      }
      placed.push(p);
    }
  }
  return { points, byId, links, width, height, fields: fields.map((name, i) => ({ name, color: color(i) })).filter(f => points.some(p => (p.node.field || "本课知识") === f.name)) };
}
