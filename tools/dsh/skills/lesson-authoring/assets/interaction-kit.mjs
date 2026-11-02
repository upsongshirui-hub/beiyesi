/**
 * 小型、无框架的交互课件工具箱。
 * 约定：compute 是纯函数；render 是唯一 DOM 写入点；事件只更新 state。
 */
export const clamp = (value, min, max) => Math.max(min, Math.min(max, value));
export const cloneState = state => structuredClone(state);

export function scheduleFrame(render) {
  let raf = 0;
  return (...args) => {
    if (raf) cancelAnimationFrame(raf);
    raf = requestAnimationFrame(() => { raf = 0; render(...args); });
  };
}

export function resetState(defaults, current) {
  const next = cloneState(defaults);
  if (current && typeof current === "object") Object.keys(current).forEach(key => delete current[key]);
  if (current && typeof current === "object") Object.assign(current, next);
  return current || next;
}

export function coordinateMapper(svg, plot) {
  const {xmin, xmax, ymin, ymax, x0, y0, width, height} = plot;
  const x = value => x0 + (value - xmin) / (xmax - xmin || 1) * width;
  const y = value => y0 + height - (value - ymin) / (ymax - ymin || 1) * height;
  const data = (px, py) => ({
    x: xmin + (px - x0) / (width || 1) * (xmax - xmin),
    y: ymin + (y0 + height - py) / (height || 1) * (ymax - ymin),
  });
  const pointer = event => {
    const ctm = svg.getScreenCTM?.();
    if (!ctm) return null;
    const point = new DOMPoint(event.clientX, event.clientY).matrixTransform(ctm.inverse());
    return data(point.x, point.y);
  };
  return {x, y, data, pointer};
}

export function bindPointerDrag(svg, {hitTest, onMove, onEnd = () => {}, onCancel = () => {}}) {
  let active = false;
  let pointerId = null;
  let activeHit = null;
  const down = event => {
    const hit = hitTest(event);
    if (active || event.button !== 0 || hit == null || hit === false) return;
    active = true; pointerId = event.pointerId; activeHit = hit; svg.setPointerCapture?.(pointerId);
    event.preventDefault(); onMove(event, activeHit);
  };
  const move = event => { if (active && event.pointerId === pointerId) onMove(event, activeHit); };
  const end = event => {
    if (!active || event.pointerId !== pointerId) return;
    active = false; svg.releasePointerCapture?.(pointerId); pointerId = null; activeHit = null; onEnd(event);
  };
  const cancel = event => { if (active) { active = false; pointerId = null; activeHit = null; onCancel(event); } };
  svg.addEventListener("pointerdown", down); svg.addEventListener("pointermove", move);
  svg.addEventListener("pointerup", end); svg.addEventListener("pointercancel", cancel);
  return () => {
    if (active && svg.hasPointerCapture?.(pointerId)) svg.releasePointerCapture(pointerId);
    active = false;
    svg.removeEventListener("pointerdown", down); svg.removeEventListener("pointermove", move);
    svg.removeEventListener("pointerup", end); svg.removeEventListener("pointercancel", cancel);
  };
}

export function computeDemand({price, intercept = 120, slope = 1.4}) {
  if (![price, intercept, slope].every(Number.isFinite) || price < 0 || intercept <= 0 || slope <= 0)
    throw new RangeError('价格须非负，需求截距与斜率须为正数。');
  const quantity = Math.max(0, intercept - slope * price);
  return {price, quantity, revenue: price * quantity,
    demand: Array.from({length:101}, (_, index) => {
      const p = index * intercept / slope / 100;
      return [p, Math.max(0, intercept - slope * p)];
    }),
    trace: [{label:'需求量（件）', expression:`max(0, ${intercept} − ${slope} × ${price})`, value:quantity},
      {label:'总收入（元）', expression:`${price} × ${quantity}`, value:price * quantity}]};
}

export function cosineResult(a, b) {
  if (![a.x, a.y, b.x, b.y].every(Number.isFinite)) return {valid:false, reason:'请输入有限的向量坐标。'};
  const dot = a.x * b.x + a.y * b.y;
  const normA = Math.hypot(a.x, a.y), normB = Math.hypot(b.x, b.y);
  if (!normA || !normB) return {valid: false, reason: "零向量没有方向，余弦相似度未定义。", dot, normA, normB};
  const cosine = clamp(dot / (normA * normB), -1, 1);
  return {valid: true, dot, normA, normB, cosine, angle: Math.acos(cosine) * 180 / Math.PI,
    trace: [{label: "点积", value: dot}, {label: "模长乘积", value: normA * normB}, {label: "余弦", value: cosine}]};
}

export function tfidf(corpus, smoothing = true) {
  const docs = corpus.filter(text => text.trim()).map(text => text.trim().toLowerCase().split(/\s+/).filter(Boolean));
  const vocab = [...new Set(docs.flat())].sort();
  const df = word => docs.filter(doc => doc.includes(word)).length;
  const cells = vocab.map(word => docs.map((doc, index) => {
    const count = doc.filter(token => token === word).length;
    const tf = count / (doc.length || 1);
    const idf = smoothing ? Math.log((docs.length + 1) / (df(word) + 1)) + 1 : Math.log(docs.length / (df(word) || 1));
    return {word, document: index + 1, count, tf, idf, value: tf * idf,
      trace: [`TF = ${count}/${doc.length} = ${tf.toFixed(4)}`,
        `IDF = ${smoothing ? `ln((${docs.length}+1)/(${df(word)}+1))+1` : `ln(${docs.length}/${df(word)})`} = ${idf.toFixed(4)}`,
        `TF-IDF = ${tf.toFixed(4)} × ${idf.toFixed(4)} = ${(tf * idf).toFixed(4)}`]};
  }));
  return {vocab, cells, documents: docs.length, smoothing};
}
