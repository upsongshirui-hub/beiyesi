// 成果图：每个学科用自己的图形语言画作品的核心证据，访客不读字也能分辨学科。
//   priceDemand 价格–购买去向对照（经济学）   flow 贸易流向图（国际贸易）
//   poster 调研海报（市场营销）               heatmap 主题×时段热力图（经济数据挖掘）
//   regression 散点与回归线（计量经济学）     compound 复利曲线（金融学）
//   waterfall 利润瀑布图（会计学）            contribution 贡献份额条（管理学）
// figure() 返回完整 <svg>；figureParts() 返回 {w, h, body}，供翻页预览嵌入。

export const SERIF = "Georgia,'Songti SC','STSong','SimSun',serif";
export const SANS = "system-ui,'PingFang SC','Microsoft YaHei',sans-serif";
const INK = '#1f3a2f', MUTED = '#6b7d70', GRID = '#e1e6dc', PAPER = '#fbfaf5', RED = '#b23a2c';
// Subject colours from subjects.js are cover tints; some are too pale for lines and text, so figures use a deeper accent.
export const ACCENT = {
  'economics': '#9a7432', 'finance': '#3f4a3c', 'accounting': '#8a6a35', 'international-trade': '#24584a',
  'management': '#7d4a3d', 'marketing': '#5f6a3a', 'econometrics': '#3f6670', 'economic-data-mining': '#8a6640',
};
export const esc = text => String(text).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
// Blend a colour toward the paper: t = 0 keeps the colour, t = 1 gives paper.
export function tint(hex, t) {
  const a = hex.match(/\w\w/g).map(x => parseInt(x, 16)), b = [251, 250, 245];
  return '#' + a.map((v, i) => Math.round(v + (b[i] - v) * t).toString(16).padStart(2, '0')).join('');
}
const txt = (x, y, s, {size = 16, fill = MUTED, weight = 400, anchor = 'start', font = SANS, extra = ''} = {}) =>
  `<text x="${x}" y="${y}" font-family="${font}" font-size="${size}" font-weight="${weight}" fill="${fill}" text-anchor="${anchor}"${extra}>${esc(s)}</text>`;
const f1 = n => Number(n.toFixed(1));

function priceDemand(f, acc) {
  const w = 640, h = 400, L = 84, R = 604, T = 74, B = 326, lo = f.prices[0], hi = f.prices.at(-1);
  const x = p => L + (p - lo) / (hi - lo) * (R - L), y = v => B - v / 100 * (B - T);
  let s = `<rect x="${x(f.turn)}" y="${T}" width="${R - x(f.turn)}" height="${B - T}" fill="${RED}" opacity=".06"/>`;
  for (const v of [0, 25, 50, 75, 100]) s += `<line x1="${L}" x2="${R}" y1="${y(v)}" y2="${y(v)}" stroke="${GRID}"/>` + txt(L - 10, y(v) + 5, v + '%', {size: 14, anchor: 'end'});
  f.prices.forEach(p => { s += txt(x(p), B + 26, p, {size: 16, anchor: 'middle', fill: p === f.now ? INK : MUTED, weight: p === f.now ? 600 : 400}); });
  s += txt(R, B + 52, '拿铁价格（元）', {size: 15, anchor: 'end'});
  s += `<line x1="${x(f.turn)}" x2="${x(f.turn)}" y1="${T - 6}" y2="${B}" stroke="${RED}" stroke-width="1.5" stroke-dasharray="5 5"/>` +
    txt(x(f.turn) + 8, T + 16, `拐点 ${f.turn} 元`, {size: 16, fill: RED, weight: 600});
  s += `<path d="M${x(f.now)} ${B + 34}l-6 9h12z" fill="${INK}"/>` + txt(x(f.now) + 10, B + 52, '现价', {size: 14, fill: INK});
  const line = (data, color, dash) => `<polyline points="${data.map((v, i) => `${f1(x(f.prices[i]))},${f1(y(v))}`).join(' ')}" fill="none" stroke="${color}" stroke-width="${dash ? 3 : 4}" stroke-linejoin="round" stroke-linecap="round"${dash ? ' stroke-dasharray="9 7"' : ''}/>` +
    data.map((v, i) => `<circle cx="${f1(x(f.prices[i]))}" cy="${f1(y(v))}" r="${dash ? 4.5 : 5.5}" fill="${dash ? PAPER : color}" stroke="${color}" stroke-width="2.5"/>`).join('');
  s += line(f.away, RED, true) + line(f.stay, acc, false);
  f.stay.forEach((v, i) => { s += txt(f1(x(f.prices[i])), f1(y(v)) + (v < f.away[i] ? 26 : -13), v, {size: 15, fill: acc, weight: 600, anchor: 'middle'}); });
  s += `<rect x="${L}" y="22" width="26" height="4" rx="2" fill="${acc}"/>` + txt(L + 34, 30, '留在校内窗口', {size: 15, fill: INK}) +
    `<line x1="${L + 158}" x2="${L + 184}" y1="24" y2="24" stroke="${RED}" stroke-width="3" stroke-dasharray="7 5"/>` + txt(L + 192, 30, '换到校外连锁', {size: 15, fill: INK});
  return {w, h, body: s};
}

const FLOW_POS = {'中国': [470, 168], '北美': [118, 132], '欧盟': [318, 104], '东盟': [500, 268], '中东': [378, 196], '拉美': [196, 298], '日韩': [578, 120]};
const FLOW_LABEL = {'北美': [-6, -30, 'middle'], '欧盟': [0, -24, 'middle'], '东盟': [18, 30, 'start'], '中东': [-14, 6, 'end'], '拉美': [0, 34, 'middle'], '日韩': [0, -24, 'middle']};
const LAND = [[130, 128, 88, 58], [196, 292, 38, 70], [326, 108, 46, 34], [336, 252, 44, 74], [390, 188, 28, 22], [478, 140, 96, 56], [506, 262, 34, 24], [580, 124, 10, 24], [562, 334, 42, 24]];
function flow(f, acc) {
  const w = 640, h = 400;
  let s = '';
  for (let gx = 12; gx < w; gx += 13) for (let gy = 40; gy < 372; gy += 13) {
    if (LAND.some(([cx, cy, rx, ry]) => ((gx - cx) / rx) ** 2 + ((gy - cy) / ry) ** 2 < 1)) s += `<circle cx="${gx}" cy="${gy}" r="2.1" fill="#dbe3d6"/>`;
  }
  const [ox, oy] = FLOW_POS[f.origin];
  const curve = ([dx, dy]) => { const mx = (ox + dx) / 2, my = (oy + dy) / 2, len = Math.hypot(dx - ox, dy - oy), bend = len * .28; return `M${ox} ${oy}Q${f1(mx)} ${f1(my - bend)} ${dx} ${dy}`; };
  for (const [name, a] of f.routes) s += `<path d="${curve(FLOW_POS[name])}" fill="none" stroke="#a9b3a6" stroke-width="${Math.max(1.2, a * .32)}" stroke-dasharray="3 5" stroke-linecap="round"/>`;
  for (const [name, , b] of f.routes) s += `<path d="${curve(FLOW_POS[name])}" fill="none" stroke="${acc}" stroke-width="${Math.max(1.6, b * .36)}" stroke-linecap="round" opacity=".88"/>`;
  for (const [name, a, b] of f.routes) {
    const [dx, dy] = FLOW_POS[name], [lx, ly, anchor] = FLOW_LABEL[name], up = b > a;
    s += `<circle cx="${dx}" cy="${dy}" r="6" fill="${PAPER}" stroke="${acc}" stroke-width="3"/>` +
      `<text x="${dx + lx}" y="${dy + ly}" font-family="${SANS}" text-anchor="${anchor}" font-size="17" stroke="${PAPER}" stroke-width="5" stroke-linejoin="round" paint-order="stroke"><tspan font-weight="600" fill="${INK}">${esc(name)}</tspan><tspan dx="6" fill="${up ? acc : RED}" font-weight="600">${a}→${b}%</tspan></text>`;
  }
  s += `<circle cx="${ox}" cy="${oy}" r="11" fill="${RED}"/><circle cx="${ox}" cy="${oy}" r="18" fill="none" stroke="${RED}" stroke-opacity=".35" stroke-width="2"/>` +
    txt(ox + 22, oy + 6, f.origin, {size: 17, fill: RED, weight: 700, extra: ` stroke="${PAPER}" stroke-width="5" stroke-linejoin="round" paint-order="stroke"`});
  s += `<line x1="20" x2="48" y1="24" y2="24" stroke="${acc}" stroke-width="6" stroke-linecap="round"/>` + txt(56, 30, '2025 年份额', {size: 15, fill: INK}) +
    `<line x1="170" x2="198" y1="24" y2="24" stroke="#a9b3a6" stroke-width="3" stroke-dasharray="3 5" stroke-linecap="round"/>` + txt(206, 30, '2022 年', {size: 15, fill: INK}) +
    `<circle cx="300" cy="24" r="7" fill="${RED}"/>` + txt(314, 30, '出口地', {size: 15, fill: INK});
  return {w, h, body: s};
}

function poster(f, acc) {
  const w = 480, h = 600, shades = [acc, tint(acc, .32), tint(acc, .58), tint(acc, .78)], total = f.slices.reduce((n, x) => n + x[1], 0);
  let s = `<rect width="${w}" height="${h}" fill="#fffdf6"/><rect width="${w}" height="124" fill="${acc}"/>` +
    txt(30, 40, '调研海报 · 示例数据', {size: 14, fill: '#e9ecd9'}) +
    txt(30, 80, f.heading, {size: 31, fill: '#fffdf2', weight: 600, font: SERIF}) + txt(30, 108, f.sub, {size: 16, fill: '#eef0df'});
  const cx = 128, cy = 250, r = 74, C = 2 * Math.PI * r; let off = 0;
  f.slices.forEach(([, v], i) => { const len = v / total * C; s += `<circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="${shades[i]}" stroke-width="36" stroke-dasharray="${f1(len - 2)} ${f1(C - len + 2)}" stroke-dashoffset="${f1(-off)}" transform="rotate(-90 ${cx} ${cy})"/>`; off += len; });
  s += txt(cx, cy - 4, '排队动机', {size: 15, anchor: 'middle'}) + txt(cx, cy + 20, `n=${212}`, {size: 14, anchor: 'middle'});
  f.slices.forEach(([name, v], i) => { const y = 196 + i * 36; s += `<rect x="256" y="${y - 14}" width="16" height="16" rx="3" fill="${shades[i]}"/>` + txt(282, y, name, {size: 17, fill: INK}) + txt(448, y, v + '%', {size: 18, fill: INK, weight: 700, anchor: 'end'}); });
  s += `<line x1="30" x2="450" y1="352" y2="352" stroke="${GRID}"/>`;
  [[f.stat, 30], [f.stat2, 250]].forEach(([[big, label], x]) => { s += txt(x, 412, big, {size: 50, fill: acc, weight: 700, font: SERIF}) + txt(x, 440, label, {size: 15, fill: INK}); });
  f.personas.forEach(([name, desc], i) => { const x = 30 + i * 220; s += `<rect x="${x}" y="462" width="200" height="58" rx="8" fill="${tint(acc, .86)}"/>` + txt(x + 14, 486, name, {size: 16, fill: INK, weight: 700}) + txt(x + 14, 508, desc, {size: 14}); });
  s += txt(30, 558, f.quote, {size: 20, fill: INK, font: SERIF, weight: 600}) + txt(450, 584, '— ' + f.quoteBy, {size: 14, anchor: 'end'});
  return {w, h, body: s};
}

function heatmap(f, acc) {
  const w = 560, h = 440, x0 = 112, y0 = 70, cw = 86, ch = 58, max = Math.max(...f.values.flat());
  let s = '';
  f.cols.forEach((c, j) => { s += txt(x0 + j * cw + cw / 2, y0 - 16, c, {size: 16, fill: INK, anchor: 'middle', weight: 600}); });
  f.rows.forEach((r, i) => {
    s += txt(x0 - 14, y0 + i * ch + ch / 2 + 6, r, {size: 16, fill: INK, anchor: 'end'});
    f.values[i].forEach((v, j) => {
      const k = v / max, fill = tint(acc, 1 - (.08 + k * .92));
      s += `<rect x="${x0 + j * cw + 2}" y="${y0 + i * ch + 2}" width="${cw - 4}" height="${ch - 4}" rx="5" fill="${fill}"/>` +
        txt(x0 + j * cw + cw / 2, y0 + i * ch + ch / 2 + 6, v, {size: 17, anchor: 'middle', weight: k > .55 ? 700 : 500, fill: k > .55 ? '#fffdf2' : INK});
    });
  });
  const by = y0 + f.rows.length * ch + 26;
  for (let i = 0; i < 10; i++) s += `<rect x="${x0 + i * 22}" y="${by}" width="22" height="10" fill="${tint(acc, 1 - (.08 + i / 9 * .92))}"/>`;
  s += txt(x0 - 8, by + 10, '低', {size: 14, anchor: 'end'}) + txt(x0 + 228, by + 10, f.legend || '高（差评占比）', {size: 14});
  return {w, h, body: s};
}

function regression(f, acc) {
  const w = 560, h = 420, L = 74, R = 530, T = 50, B = 346, ymin = 1200, ymax = 2000;
  const x = v => L + v / 40 * (R - L), y = v => B - (v - ymin) / (ymax - ymin) * (B - T);
  let seed = 7; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  let s = '';
  for (const v of [1200, 1400, 1600, 1800, 2000]) s += `<line x1="${L}" x2="${R}" y1="${y(v)}" y2="${y(v)}" stroke="${GRID}"/>` + txt(L - 10, y(v) + 5, v, {size: 14, anchor: 'end'});
  for (const v of [0, 10, 20, 30, 40]) s += txt(x(v), B + 26, v, {size: 15, anchor: 'middle'});
  s += txt(R, B + 52, '日降雨量（毫米）', {size: 15, anchor: 'end'}) + txt(L - 56, T - 22, '日单量', {size: 15});
  for (let i = 0; i < f.n; i++) {
    const rain = rnd() < .58 ? 0 : 1 + rnd() * 38, noise = (rnd() + rnd() + rnd() - 1.5) * 150;
    const v = Math.min(ymax - 10, Math.max(ymin + 10, f.base + f.slope * rain + noise));
    s += `<circle cx="${f1(x(rain + (rain ? 0 : rnd() * .8)))}" cy="${f1(y(v))}" r="4.6" fill="${acc}" fill-opacity=".38" stroke="${acc}" stroke-opacity=".7"/>`;
  }
  s += `<line x1="${x(0)}" y1="${f1(y(f.base))}" x2="${x(40)}" y2="${f1(y(f.base + f.slope * 40))}" stroke="${RED}" stroke-width="3.5" stroke-linecap="round"/>`;
  s += `<rect x="${L + 12}" y="${T + 4}" width="226" height="60" rx="8" fill="#fffdf6" stroke="${GRID}"/>` +
    txt(L + 26, T + 30, f.note, {size: 16, fill: RED, weight: 600}) + txt(L + 26, T + 52, `${f.r2} · 控制周末与气温`, {size: 14});
  return {w, h, body: s};
}

function compound(f, acc) {
  const w = 640, h = 400, L = 64, R = 488, T = 40, B = 336, ymax = 100;
  const x = yr => L + yr / f.years * (R - L), y = v => B - Math.min(v, ymax) / ymax * (B - T);
  const series = r => { const out = [0]; let bal = 0; for (let m = 1; m <= f.years * 12; m++) { bal = bal * (1 + r / 12) + f.monthly; if (m % 12 === 0) out.push(bal / 1e4); } return out; };
  let s = '';
  for (const v of [0, 25, 50, 75, 100]) s += `<line x1="${L}" x2="${R}" y1="${y(v)}" y2="${y(v)}" stroke="${GRID}"/>` + txt(L - 10, y(v) + 5, v, {size: 14, anchor: 'end'});
  for (const yr of [0, 10, 20, 30, 40]) s += txt(x(yr), B + 26, `${yr}年`, {size: 15, anchor: 'middle'});
  s += txt(L - 48, T - 16, '万元', {size: 15});
  const pts = arr => arr.map((v, i) => `${f1(x(i))},${f1(y(v))}`).join(' ');
  const principal = Array.from({length: f.years + 1}, (_, i) => i * f.monthly * 12 / 1e4);
  s += `<polyline points="${pts(principal)}" fill="none" stroke="#b9c2b5" stroke-width="2.5"/>`;
  const labels = [];
  f.rates.forEach((r, i) => {
    const data = series(r), color = [tint(acc, .62), tint(acc, .3), acc][i];
    if (i === f.rates.length - 1) s += `<polygon points="${x(0)},${B} ${pts(data)} ${x(f.years)},${B}" fill="${acc}" opacity=".08"/>`;
    s += `<polyline points="${pts(data)}" fill="none" stroke="${color}" stroke-width="${i === 2 ? 4 : 3}" stroke-linejoin="round"/>`;
    labels.push([data.at(-1), `${r * 100}%  ${data.at(-1).toFixed(1)} 万`, color, i === 2]);
    if (i === 2) {
      const real = data.map((v, yr) => v / (1 + f.inflation) ** yr);
      s += `<polyline points="${pts(real)}" fill="none" stroke="${RED}" stroke-width="3" stroke-dasharray="8 6"/>`;
      labels.push([real.at(-1), `扣除通胀 ${real.at(-1).toFixed(1)} 万`, RED, true]);
    }
  });
  labels.push([principal.at(-1), `本金 ${principal.at(-1)} 万`, '#8d978a', false]);
  labels.sort((a, b) => b[0] - a[0]);
  let last = -1e9;
  for (const [v, label, color, strong] of labels) { let ly = y(v) + 6; if (ly - last < 24) ly = last + 24; last = ly; s += txt(R + 12, ly, label, {size: 15, fill: color, weight: strong ? 700 : 500}); }
  return {w, h, body: s};
}

function waterfall(f, acc) {
  const w = 560, h = 420, L = 40, R = 540, T = 58, B = 330, n = f.steps.length + 1, slot = (R - L) / n, bw = slot * .62;
  const max = f.steps[0][1], y = v => B - v / max * (B - T);
  let s = `<line x1="${L}" x2="${R}" y1="${B}" y2="${B}" stroke="#c9d1c4"/>`, run = 0;
  const bar = (i, from, to, fill, label, value, strong) => {
    const bx = L + i * slot + (slot - bw) / 2, top = Math.min(y(from), y(to)), hgt = Math.max(2, Math.abs(y(from) - y(to)));
    s += `<rect x="${f1(bx)}" y="${f1(top)}" width="${f1(bw)}" height="${f1(hgt)}" rx="3" fill="${fill}"/>` +
      txt(f1(bx + bw / 2), f1(top - 9), value, {size: 15, anchor: 'middle', fill: strong ? INK : MUTED, weight: strong ? 700 : 500}) +
      txt(f1(bx + bw / 2), B + 24, label, {size: 14, anchor: 'middle', fill: INK});
  };
  f.steps.forEach(([label, v], i) => {
    const from = run; run += v;
    bar(i, i ? from : 0, run, v > 0 ? acc : '#d29a8f', label, (v > 0 ? '+' : '') + v.toFixed(1), i === 0);
    if (i < f.steps.length - 1) s += `<line x1="${f1(L + i * slot + (slot + bw) / 2)}" x2="${f1(L + (i + 1) * slot + (slot - bw) / 2)}" y1="${f1(y(run))}" y2="${f1(y(run))}" stroke="#aab5a6" stroke-dasharray="3 3"/>`;
  });
  bar(n - 1, 0, run, RED, f.total, run.toFixed(1), true);
  s += txt(L, 30, '单位：千元', {size: 14}) + `<rect x="${R - 196}" y="18" width="14" height="14" rx="2" fill="${acc}"/>` + txt(R - 176, 30, '收入', {size: 14, fill: INK}) +
    `<rect x="${R - 126}" y="18" width="14" height="14" rx="2" fill="#d29a8f"/>` + txt(R - 106, 30, '成本费用', {size: 14, fill: INK});
  return {w, h, body: s};
}

function contribution(f, acc) {
  const w = 560, h = 400, L = 130, R = 430, shades = [acc, tint(acc, .3), tint(acc, .55), tint(acc, .76)];
  let s = txt(L, 40, '组内四人贡献份额（由高到低）', {size: 15, fill: INK}) + txt(530, 40, '满意度', {size: 15, fill: INK, anchor: 'end'});
  f.groups.forEach(([name, parts, score], i) => {
    const y = 80 + i * 92; let x = L;
    s += txt(L - 14, y + 30, name, {size: 17, fill: INK, anchor: 'end', weight: 600});
    parts.forEach((p, j) => {
      const pw = (R - L) * p / 100;
      s += `<rect x="${f1(x)}" y="${y}" width="${f1(pw - 2)}" height="46" rx="3" fill="${shades[j]}"/>`;
      if (pw > 34) s += txt(f1(x + pw / 2), y + 29, p + '%', {size: 15, anchor: 'middle', fill: j < 2 ? '#fffdf2' : INK, weight: 600});
      x += pw;
    });
    s += `<rect x="452" y="${y + 18}" width="${f1(score * .8 - 40)}" height="10" rx="5" fill="${tint(acc, .7)}"/>` + txt(530, y + 30, score, {size: 22, fill: score >= 80 ? RED : INK, weight: 700, anchor: 'end', font: SERIF});
  });
  s += `<line x1="${L + (R - L) / 4}" x2="${L + (R - L) / 4}" y1="62" y2="350" stroke="${RED}" stroke-width="1.2" stroke-dasharray="4 4"/>` +
    txt(L + (R - L) / 4 + 6, 368, '完全平均 = 每人 25%', {size: 14, fill: RED});
  return {w, h, body: s};
}

const DRAW = {priceDemand, flow, poster, heatmap, regression, compound, waterfall, contribution};
export function figureParts(work) {
  return DRAW[work.figure.kind](work.figure, ACCENT[work.subject] || INK);
}
export function figure(work, cls = 'fig') {
  const {w, h, body} = figureParts(work);
  return `<svg class="${cls}" viewBox="0 0 ${w} ${h}" role="img" aria-label="${esc(work.figure.caption)}" focusable="false"><rect width="${w}" height="${h}" fill="${PAPER}"/>${body}</svg>`;
}
