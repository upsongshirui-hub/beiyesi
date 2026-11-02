import {clamp, computeDemand, cosineResult, tfidf, coordinateMapper, bindPointerDrag, resetState, scheduleFrame} from './interaction-kit.mjs';

const $ = selector => document.querySelector(selector);
function svgNode(tag, attrs = {}, text = '') {
  const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
  Object.entries(attrs).forEach(([key, value]) => node.setAttribute(key, value));
  node.textContent = text;
  return node;
}
function axes(svg, map, plot) {
  svg.append(svgNode('line', {x1:map.x(plot.xmin), y1:map.y(0), x2:map.x(plot.xmax), y2:map.y(0), stroke:'#aaa'}),
    svgNode('line', {x1:map.x(0), y1:map.y(plot.ymin), x2:map.x(0), y2:map.y(plot.ymax), stroke:'#aaa'}));
}
function list(target, rows) {
  target.replaceChildren(...rows.map(text => { const li = document.createElement('li'); li.textContent = text; return li; }));
}

// Example 1: input → pure calculation → curve, marker, values and trace.
const demandDefaults = {price:35, intercept:120, slope:1.4};
const demandState = {...demandDefaults};
function renderDemand() {
  const result = computeDemand(demandState), chart = $('#demand-chart');
  chart.replaceChildren();
  const plot = {x0:45, y0:15, width:385, height:180, xmin:0, xmax:150, ymin:0, ymax:120};
  const map = coordinateMapper(chart, plot);
  axes(chart, map, plot);
  chart.append(svgNode('path', {d:result.demand.map((p,i) => `${i?'L':'M'}${map.x(p[0])} ${map.y(p[1])}`).join(' '),
    fill:'none', stroke:'#176b87', 'stroke-width':2.5}),
    svgNode('circle', {cx:map.x(result.price), cy:map.y(result.quantity), r:6, fill:'#b54f37'}),
    svgNode('text', {x:300,y:220}, '价格 P（0–150 元）'),
    svgNode('text', {x:10,y:12}, '需求 Q（0–120 件）'));
  $('#demand-output').textContent = `需求量 ${result.quantity.toFixed(1)} 件；总收入 ${result.revenue.toFixed(1)} 元`;
  const peakPrice = demandState.intercept / (2 * demandState.slope);
  $('#demand-feedback').textContent = result.quantity === 0 ? '这个价格下，简化模型中的需求降为零。' :
    `模型中总收入在价格 ${peakPrice.toFixed(1)} 元附近最高。试着比较两侧。`;
  list($('#demand-trace'), result.trace.map(row => `${row.label}：${row.expression} = ${row.value.toFixed(1)}`));
  for (const key of ['price','slope']) {
    $(`#demand-${key}`).value = demandState[key];
    $(`#demand-${key}-value`).textContent = demandState[key];
  }
}
const drawDemand = scheduleFrame(renderDemand);
for (const key of ['price','slope']) $(`#demand-${key}`).addEventListener('input', event => {
  demandState[key] = Number(event.target.value); drawDemand();
});
$('#demand-reset').addEventListener('click', () => { resetState(demandDefaults, demandState); renderDemand(); });
$('#demand-preset').addEventListener('click', () => { Object.assign(demandState, {price:75,slope:2}); renderDemand(); });
renderDemand();

// Example 2: stable SVG root captures pointer; render replaces only its children.
const vectorDefaults = {a:{x:2,y:3}, b:{x:4,y:1}};
const vectorState = structuredClone(vectorDefaults);
const vectorSvg = $('#vector-chart');
// Equal units on both axes preserve the mathematical angle on screen.
const vectorPlot = {x0:107,y0:20,width:216,height:180,xmin:-6,xmax:6,ymin:-5,ymax:5};
function renderVector() {
  const result = cosineResult(vectorState.a, vectorState.b);
  vectorSvg.replaceChildren();
  const map = coordinateMapper(vectorSvg, vectorPlot);
  axes(vectorSvg, map, vectorPlot);
  const finite = [vectorState.a,vectorState.b].every(v => Number.isFinite(v.x) && Number.isFinite(v.y));
  if (finite) {
    ['a','b'].forEach((key, index) => {
      const v = vectorState[key], color = index ? '#b54f37' : '#176b87';
      vectorSvg.append(svgNode('line', {x1:map.x(0), y1:map.y(0), x2:map.x(v.x), y2:map.y(v.y), stroke:color, 'stroke-width':3}),
        svgNode('circle', {cx:map.x(v.x), cy:map.y(v.y), r:9, fill:color, 'data-vector':index}),
        svgNode('text', {x:map.x(v.x)+12, y:map.y(v.y)-8}, key.toUpperCase()));
    });
  }
  $('#vector-output').textContent = result.valid ? `余弦 ${result.cosine.toFixed(4)}；夹角 ${result.angle.toFixed(1)}°` : result.reason;
  list($('#vector-trace'), (result.trace || []).map(row => `${row.label} = ${row.value.toFixed(4)}`));
  for (const key of ['a','b']) for (const axis of ['x','y']) {
    const value = vectorState[key][axis];
    $(`#${key}-${axis}`).value = Number.isFinite(value) ? Number(value.toFixed(3)) : '';
  }
}
const cleanupDrag = bindPointerDrag(vectorSvg, {
  hitTest:event => {
    const target = event.target.closest?.('[data-vector]');
    return target ? Number(target.dataset.vector) : null;
  },
  onMove:(event, index) => {
    const point = coordinateMapper(vectorSvg, vectorPlot).pointer(event);
    if (!point) return;
    vectorState[index ? 'b' : 'a'] = {x:clamp(point.x,-6,6), y:clamp(point.y,-5,5)};
    renderVector();
  },
});
window.addEventListener('pagehide', cleanupDrag, {once:true});
for (const key of ['a','b']) for (const axis of ['x','y']) $(`#${key}-${axis}`).addEventListener('input', event => {
  const value = event.target.valueAsNumber;
  vectorState[key][axis] = Number.isFinite(value) ? clamp(value,axis==='x'?-6:-5,axis==='x'?6:5) : NaN;
  renderVector();
});
$('#vector-reset').addEventListener('click', () => { resetState(vectorDefaults, vectorState); renderVector(); });
renderVector();

// Example 3: matrix and step explanations derive from the SAME computed cells.
const corpusDefault = '网络 平台 网络\n平台 课程';
let matrix, selected = 0, step = 0;
function renderTrace() {
  const cells = matrix.cells.flat(), cell = cells[selected];
  $('#tfidf-next').disabled = !cell || step === 2;
  $('#tfidf-prev').disabled = !cell || step === 0;
  $('#tfidf-trace').textContent = cell ? `${cell.word} · D${cell.document} · 第 ${step+1}/3 步：${cell.trace[step]}` : '请输入至少一行语料。';
  [...$('#tfidf-output').querySelectorAll('button')].forEach((button,index) => button.setAttribute('aria-pressed', String(index===selected)));
}
function renderTfidf() {
  matrix = tfidf($('#tfidf-input').value.split('\n'), $('#tfidf-smoothing').checked);
  const cells = matrix.cells.flat(), max = Math.max(1e-9, ...cells.map(cell => cell.value));
  selected = 0; step = 0;
  $('#tfidf-output').replaceChildren(...cells.map((cell,index) => {
    const button = document.createElement('button');
    button.className = 'tfidf-cell';
    button.textContent = `${cell.word} / D${cell.document}: ${cell.value.toFixed(3)}`;
    button.style.backgroundColor = `hsl(198 30% ${97-25*cell.value/max}%)`;
    button.addEventListener('click', () => { selected=index; step=0; renderTrace(); });
    return button;
  }));
  renderTrace();
}
$('#tfidf-next').addEventListener('click', () => { step=Math.min(2,step+1); renderTrace(); });
$('#tfidf-prev').addEventListener('click', () => { step=Math.max(0,step-1); renderTrace(); });
$('#tfidf-input').addEventListener('input', scheduleFrame(renderTfidf));
$('#tfidf-smoothing').addEventListener('change', renderTfidf);
$('#tfidf-reset').addEventListener('click', () => {
  $('#tfidf-input').value=corpusDefault; $('#tfidf-smoothing').checked=true; renderTfidf();
});
renderTfidf();
