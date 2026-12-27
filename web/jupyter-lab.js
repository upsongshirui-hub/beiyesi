import { createJupyterKernel } from './jupyter-kernel.js?v=20261223-jupyter-lab2';

const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

function renderMarkdown(md) {
  const lines = String(md || '').replace(/\r\n/g, '\n').split('\n');
  let html = '', inUl = false, inOl = false;
  const closeLists = () => {
    if (inUl) { html += '</ul>'; inUl = false; }
    if (inOl) { html += '</ol>'; inOl = false; }
  };
  const inline = text => esc(text)
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/\*([^*]+)\*/g, '<em>$1</em>');
  for (const raw of lines) {
    const line = raw.trim();
    if (!line) { closeLists(); continue; }
    if (/^###\s+/.test(line)) { closeLists(); html += `<h3>${inline(line.replace(/^###\s+/, ''))}</h3>`; continue; }
    if (/^##\s+/.test(line)) { closeLists(); html += `<h2>${inline(line.replace(/^##\s+/, ''))}</h2>`; continue; }
    if (/^#\s+/.test(line)) { closeLists(); html += `<h1>${inline(line.replace(/^#\s+/, ''))}</h1>`; continue; }
    if (/^>\s?/.test(line)) { closeLists(); html += `<blockquote>${inline(line.replace(/^>\s?/, ''))}</blockquote>`; continue; }
    if (/^[-*]\s+/.test(line)) {
      if (inOl) { html += '</ol>'; inOl = false; }
      if (!inUl) { html += '<ul>'; inUl = true; }
      html += `<li>${inline(line.replace(/^[-*]\s+/, ''))}</li>`;
      continue;
    }
    if (/^\d+\.\s+/.test(line)) {
      if (inUl) { html += '</ul>'; inUl = false; }
      if (!inOl) { html += '<ol>'; inOl = true; }
      html += `<li>${inline(line.replace(/^\d+\.\s+/, ''))}</li>`;
      continue;
    }
    closeLists();
    html += `<p>${inline(line)}</p>`;
  }
  closeLists();
  return html || '<p class="muted">（空笔记单元格，双击可编辑）</p>';
}

function sanitizeTableHtml(raw) {
  if (!raw || typeof raw !== 'string') return '';
  const doc = new DOMParser().parseFromString(raw, 'text/html');
  const table = doc.querySelector('table');
  if (!table) return '';
  for (const el of table.querySelectorAll('script,style,iframe,object,embed,link,img')) el.remove();
  for (const el of table.querySelectorAll('*')) {
    for (const attr of [...el.attributes]) {
      if (!['class', 'colspan', 'rowspan', 'scope'].includes(attr.name.toLowerCase())) {
        el.removeAttribute(attr.name);
      }
    }
  }
  return table.outerHTML;
}

const TIER_LABEL = { not_started: '未开始', needs_work: '待改进', good: '良好', excellent: '优秀' };

const params = new URLSearchParams(location.search);
const courseId = params.get('course_id') || '';
const scene = params.get('scene') || '';
const version = params.get('version') || '';
const chapterNoParam = params.get('chapter_no') || '';
const returnParam = params.get('return') || '';
const portalHint = params.get('portal') || (scene === 'teacher-preview' || (!courseId && chapterNoParam) ? 'teacher' : 'student');

const $ = id => document.getElementById(id);

let csrfToken = '';
let workspace = null;
let cells = [];
let stateSummary = null;
let kernel = null;
let runningCellId = null;
let runAllActive = false;
let kernelExecutedIds = new Set();
let editingMdId = null;
let saveTimer = 0;
let toastTimer = 0;
let customSeq = 1;

function showToast(text, isError = false) {
  const el = $('jlab-toast');
  if (!el) return;
  clearTimeout(toastTimer);
  el.textContent = text;
  el.classList.toggle('is-error', isError);
  el.hidden = false;
  toastTimer = setTimeout(() => { el.hidden = true; }, 3400);
}

function setBanner(text, isError = false) {
  const el = $('jlab-banner');
  if (!el) return;
  if (!text) { el.hidden = true; el.textContent = ''; return; }
  el.textContent = text;
  el.classList.toggle('is-error', isError);
  el.hidden = false;
}

function setKernelStatus(kind, text) {
  const pill = $('jlab-kernel-pill');
  const label = $('jlab-kernel-text');
  if (pill) pill.dataset.state = kind;
  if (label) label.textContent = text;
  const busy = kind === 'busy';
  $('jlab-stop-kernel').disabled = !busy && !runAllActive;
  $('jlab-run-all').disabled = busy || runAllActive || !workspace;
}

async function api(path, { method = 'GET', body = null, idempotencyKey = '' } = {}) {
  const headers = { 'X-Jinke-Portal': portalHint };
  if (method !== 'GET') {
    headers['Content-Type'] = 'application/json';
    if (csrfToken) headers['X-CSRF-Token'] = csrfToken;
    if (idempotencyKey) headers['Idempotency-Key'] = idempotencyKey;
  }
  const response = await fetch(`/api/v1${path}`, {
    method,
    credentials: 'same-origin',
    headers,
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const err = new Error(data.message || `请求失败（HTTP ${response.status}）`);
    err.status = response.status;
    err.code = data.code || '';
    throw err;
  }
  return data;
}

function safeReturnUrl() {
  if (returnParam && returnParam.startsWith('/') && !returnParam.startsWith('//')) {
    return returnParam;
  }
  return portalHint === 'teacher' ? '/teacher/#lessons' : '/student/wode';
}

function autoResizeEditor(ta) {
  if (!ta) return;
  const lines = Math.max(3, (ta.value || '').split('\n').length);
  const h = Math.min(480, Math.max(88, lines * 21 + 26));
  ta.style.height = `${h}px`;
}

function normalizeLoadedCells(rawCells, templateCells) {
  const templateById = new Map((templateCells || []).map(c => [c.id, c]));
  return (rawCells || []).map(c => ({
    id: String(c.id),
    cell_type: c.cell_type === 'markdown' ? 'markdown' : 'code',
    title: String(c.title || templateById.get(c.id)?.title || ''),
    source: String(c.source ?? ''),
    required: Boolean(c.required || templateById.get(c.id)?.required),
    execution_count: Number(c.execution_count) || 0,
    status: ['ok', 'error'].includes(c.status) ? c.status : 'idle',
    stdout: String(c.stdout || ''),
    stderr: String(c.stderr || ''),
    plots: Array.isArray(c.plots) ? c.plots : [],
    plots_count: Number(c.plots_count) || (Array.isArray(c.plots) ? c.plots.length : 0),
    table_preview: String(c.table_preview || ''),
  }));
}

function serializeCellsForApi() {
  return cells.map(c => ({
    id: c.id,
    cell_type: c.cell_type,
    title: c.title || '',
    source: c.source || '',
    required: Boolean(c.required),
    execution_count: Number(c.execution_count) || 0,
    status: c.status === 'ok' || c.status === 'error' ? c.status : 'idle',
    stdout: (c.stdout || '').slice(0, 15000),
    stderr: (c.stderr || '').slice(0, 15000),
    plots_count: Array.isArray(c.plots) ? c.plots.length : (Number(c.plots_count) || 0),
    table_preview: (c.table_preview || '').slice(0, 11000),
  }));
}

function computeLocalStateFallback(latestCheckpoints = null) {
  const spec = workspace?.experiment || {};
  const reqCells = cells.filter(c => c.cell_type === 'code' && c.required);
  const doneCells = reqCells.filter(c => c.status === 'ok' && c.execution_count > 0).length;
  const pct = reqCells.length ? Math.round(doneCells / reqCells.length * 100) : 0;
  const cps = latestCheckpoints || stateSummary?.checkpoint_results || (spec.checkpoints || []).map(cp => ({
    id: cp.id, label: cp.label, hint: cp.hint, passed: false, detail: '待运行校验',
  }));
  const passedCps = cps.filter(cp => cp.passed).length;
  const runs = stateSummary?.run_count || 0;
  const okRuns = stateSummary?.success_run_count || 0;
  let score = stateSummary?.quality_score ?? null;
  let tier = stateSummary?.quality_tier || 'not_started';
  if (runs > 0 || doneCells > 0) {
    const cpScore = cps.length ? (65 * passedCps / cps.length) : 65;
    const compScore = reqCells.length ? (20 * doneCells / reqCells.length) : 20;
    const rel = runs > 0 ? 10 * Math.min(1, (okRuns / runs) / 0.75) : 0;
    const bonus = passedCps >= Math.max(1, cps.length - 1) ? 5 : 0;
    score = Math.round(Math.min(100, cpScore + compScore + rel + bonus));
    tier = score >= 85 && doneCells >= reqCells.length ? 'excellent' : score >= 65 ? 'good' : 'needs_work';
  }
  stateSummary = {
    ...(stateSummary || {}),
    progress_percent: pct,
    completed_cells: doneCells,
    required_cells: reqCells.length,
    passed_checkpoints: passedCps,
    total_checkpoints: cps.length,
    checkpoint_results: cps,
    quality_score: score,
    quality_tier: tier,
  };
}

function renderSidebar() {
  const s = stateSummary || {};
  const pct = Math.max(0, Math.min(100, Number(s.progress_percent) || 0));
  const tier = s.quality_tier || 'not_started';
  $('jlab-progress-val').textContent = `${pct}%`;
  $('jlab-cells-val').textContent = `${Number(s.completed_cells) || 0} / ${Number(s.required_cells) || 0} 必做`;
  $('jlab-quality-val').textContent = s.quality_score == null ? '—' : `${s.quality_score} 分`;
  const runs = Number(s.run_count) || 0;
  const okRuns = Number(s.success_run_count) || 0;
  $('jlab-runs-val').textContent = runs ? `运行 ${runs} 次 · 成功 ${okRuns} 次` : '尚未运行';
  $('jlab-progress-bar').style.width = `${pct}%`;
  const badge = $('jlab-tier-badge');
  badge.dataset.tier = tier;
  badge.textContent = TIER_LABEL[tier] || '未开始';

  if (workspace?.mode === 'teacher-preview') {
    $('jlab-sync-hint').textContent = '教师演示模式：可自由修改、运行、出图，不会写入任何学生学情记录。';
  } else if (s.status === 'submitted') {
    $('jlab-sync-hint').textContent = `已提交（第 ${Number(s.submission_count) || 1} 次）· 进度与质量已同步至班级学情。`;
  } else {
    $('jlab-sync-hint').textContent = '每运行一次单元格，进度与检查点将自动同步至班级学情。';
  }

  const cps = Array.isArray(s.checkpoint_results) ? s.checkpoint_results : [];
  const passed = cps.filter(cp => cp.passed).length;
  $('jlab-cp-ratio').textContent = `${passed} / ${cps.length}`;
  $('jlab-cp-list').innerHTML = cps.length ? cps.map(cp => `
    <li class="jlab-cp-item${cp.passed ? ' is-passed' : ''}">
      <span class="jlab-cp-mark" aria-hidden="true">${cp.passed ? '✓' : '○'}</span>
      <div class="jlab-cp-text">
        <strong>${esc(cp.label || cp.id)}</strong>
        <small>${esc(cp.detail || cp.hint || '')}</small>
      </div>
    </li>
  `).join('') : '<li class="jlab-cp-empty">当前实验无额外检查点</li>';

  $('jlab-outline-count').textContent = `${cells.length} 格`;
  $('jlab-outline').innerHTML = cells.map((c, idx) => {
    const labelText = `${c.cell_type === 'code' ? `[${idx + 1}] ` : '📝 '}${c.title || (c.cell_type === 'code' ? `代码单元 ${idx + 1}` : `笔记 ${idx + 1}`)}`;
    return `
    <button type="button" class="jlab-outline-btn" data-jump-cell="${esc(c.id)}" data-type="${esc(c.cell_type)}" data-status="${esc(c.status)}" title="${esc(labelText)}">
      <span class="jlab-outline-dot" aria-hidden="true"></span>
      <span class="jlab-outline-label">${esc(labelText)}</span>
    </button>
  `;
  }).join('');
}

function renderCellOutputHtml(cell) {
  const hasStd = Boolean(cell.stdout);
  const hasErr = Boolean(cell.stderr);
  const hasTable = Boolean(cell.table_preview);
  const hasPlots = Array.isArray(cell.plots) && cell.plots.length > 0;
  if (!hasStd && !hasErr && !hasTable && !hasPlots) return '';
  const tag = cell.execution_count ? `Out [${cell.execution_count}]:` : 'Out:';
  return `<div class="jlab-output"><div class="jlab-out-row">
    <div class="jlab-out-gutter">${esc(tag)}</div>
    <div class="jlab-out-body">
      ${hasStd ? `<pre class="jlab-stdout">${esc(cell.stdout)}</pre>` : ''}
      ${hasTable ? `<div class="jlab-table-wrap">${sanitizeTableHtml(cell.table_preview)}</div>` : ''}
      ${hasPlots ? `<div class="jlab-plots">${cell.plots.map((png, i) => `<img class="jlab-plot-img" src="data:image/png;base64,${png}" alt="Python 图表输出 ${i + 1}">`).join('')}</div>` : ''}
      ${hasErr ? `<pre class="jlab-stderr">${esc(cell.stderr)}</pre>` : ''}
    </div>
  </div></div>`;
}

function renderCells() {
  const host = $('jlab-cells');
  host.innerHTML = cells.map((cell, idx) => {
    const isCode = cell.cell_type === 'code';
    const isRunning = runningCellId === cell.id;
    const prompt = isRunning ? 'In [*]:' : (cell.execution_count ? `In [${cell.execution_count}]:` : 'In [ ]:');
    const isEditingMd = !isCode && editingMdId === cell.id;
    const templateMap = new Map((workspace?.experiment?.cells || []).map(c => [c.id, c]));
    const isTemplateCell = templateMap.has(cell.id);
    const body = isCode
      ? `<div class="jlab-code-row">
           <div class="jlab-prompt">${esc(prompt)}</div>
           <textarea class="jlab-editor" data-cell-editor="${esc(cell.id)}" spellcheck="false" autocapitalize="off" autocomplete="off" aria-label="${esc(cell.title || `代码单元 ${idx + 1}`)}">${esc(cell.source)}</textarea>
         </div>${renderCellOutputHtml(cell)}`
      : (isEditingMd
          ? `<textarea class="jlab-md-editor" data-md-editor="${esc(cell.id)}" aria-label="编辑 Markdown 笔记">${esc(cell.source)}</textarea>`
          : `<div class="jlab-md-view" data-md-view="${esc(cell.id)}" title="双击编辑 Markdown 笔记">${renderMarkdown(cell.source)}</div>`);
    const firstCodeIdx = cells.findIndex(c => c.cell_type === 'code');
    const showRunAbove = isCode && idx > firstCodeIdx;
    return `<article class="jlab-cell${isRunning ? ' is-running' : ''}${cell.status === 'error' ? ' is-error' : ''}" id="cell-${esc(cell.id)}" data-cell-id="${esc(cell.id)}" data-type="${esc(cell.cell_type)}">
      <header class="jlab-cell-head">
        <div class="jlab-cell-meta">
          <span class="jlab-cell-badge">${isCode ? 'Python' : 'Markdown'}</span>
          ${cell.required ? '<span class="jlab-cell-req">必做</span>' : ''}
          <span class="jlab-cell-title">${esc(cell.title || (isCode ? `自由代码单元 ${idx + 1}` : '实验笔记'))}</span>
        </div>
        <div class="jlab-cell-actions">
          ${isCode ? `<button type="button" class="jlab-cell-act is-run" data-cell-action="run" data-cell="${esc(cell.id)}"${runningCellId || runAllActive ? ' disabled' : ''}>${isRunning ? '运行中…' : '▶ 运行'}</button>` : `<button type="button" class="jlab-cell-act" data-cell-action="toggle-md" data-cell="${esc(cell.id)}">${isEditingMd ? '完成预览' : '编辑'}</button>`}
          ${showRunAbove ? `<button type="button" class="jlab-cell-act" data-cell-action="run-above" data-cell="${esc(cell.id)}"${runningCellId || runAllActive ? ' disabled' : ''} title="从第 1 步依次运行到本单元格">运行至此</button>` : ''}
          <button type="button" class="jlab-cell-act" data-cell-action="add-below" data-cell="${esc(cell.id)}" title="在下方插入代码单元">+ 下方</button>
          <button type="button" class="jlab-cell-act" data-cell-action="up" data-cell="${esc(cell.id)}"${idx === 0 ? ' disabled' : ''} title="上移">↑</button>
          <button type="button" class="jlab-cell-act" data-cell-action="down" data-cell="${esc(cell.id)}"${idx === cells.length - 1 ? ' disabled' : ''} title="下移">↓</button>
          ${isTemplateCell && isCode ? `<button type="button" class="jlab-cell-act" data-cell-action="restore" data-cell="${esc(cell.id)}" title="恢复本单元初始代码">还原</button>` : ''}
          ${!cell.required ? `<button type="button" class="jlab-cell-act" data-cell-action="delete" data-cell="${esc(cell.id)}" title="删除单元">删除</button>` : ''}
        </div>
      </header>
      ${body}
    </article>`;
  }).join('');

  for (const ta of host.querySelectorAll('textarea.jlab-editor, textarea.jlab-md-editor')) {
    autoResizeEditor(ta);
  }
  $('jlab-bottom-add').hidden = false;
  renderSidebar();
}

function updateSingleCellDom(cellId) {
  const cell = cells.find(c => c.id === cellId);
  const article = document.getElementById(`cell-${cellId}`);
  if (!cell || !article) { renderCells(); return; }
  const isRunning = runningCellId === cell.id;
  article.classList.toggle('is-running', isRunning);
  article.classList.toggle('is-error', cell.status === 'error');
  const promptEl = article.querySelector('.jlab-prompt');
  if (promptEl) promptEl.textContent = isRunning ? 'In [*]:' : (cell.execution_count ? `In [${cell.execution_count}]:` : 'In [ ]:');
  const runBtn = article.querySelector('[data-cell-action="run"]');
  if (runBtn) {
    runBtn.textContent = isRunning ? '运行中…' : '▶ 运行';
    runBtn.disabled = Boolean(runningCellId);
  }
  const existingOut = article.querySelector('.jlab-output');
  const nextHtml = renderCellOutputHtml(cell);
  if (existingOut) existingOut.remove();
  if (nextHtml) article.insertAdjacentHTML('beforeend', nextHtml);
  renderSidebar();
}

async function syncProgress(action, deltas = {}) {
  if (!workspace || workspace.mode !== 'student') return;
  try {
    const resp = await api('/experiments/progress', {
      method: 'POST',
      body: {
        course_id: workspace.course.id,
        scene: workspace.course.scene,
        version: workspace.course.version,
        action,
        cells: serializeCellsForApi(),
        checkpoint_results: (stateSummary?.checkpoint_results || []).map(cp => ({
          id: cp.id, passed: Boolean(cp.passed), detail: cp.detail || '',
        })),
        run_delta: Number(deltas.run_delta) || 0,
        success_delta: Number(deltas.success_delta) || 0,
        error_delta: Number(deltas.error_delta) || 0,
        student_note: stateSummary?.student_note || '',
      },
    });
    if (resp?.state) {
      stateSummary = resp.state;
      renderSidebar();
    }
  } catch (err) {
    if (action !== 'open') showToast(`进度同步提醒：${err.message}`, true);
  }
}

function scheduleSaveDraft() {
  if (!workspace || workspace.mode !== 'student') return;
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => { void syncProgress('save'); }, 1800);
}

function setRunButtonsDisabled(disabled) {
  for (const btn of document.querySelectorAll('[data-cell-action="run"], [data-cell-action="run-above"]')) {
    btn.disabled = disabled;
  }
}

async function executeCell(cellId, { focusNext = false, autoDeps = true } = {}) {
  const cell = cells.find(c => c.id === cellId);
  if (!cell || cell.cell_type !== 'code' || !kernel) return false;
  if (runningCellId) return false;
  runningCellId = cell.id;
  cell.stdout = '';
  cell.stderr = '';
  cell.plots = [];
  cell.plots_count = 0;
  cell.table_preview = '';
  cell.status = 'idle';
  setRunButtonsDisabled(true);
  updateSingleCellDom(cell.id);

  const specCheckpoints = workspace?.experiment?.checkpoints || [];
  const res = await kernel.runCell({
    code: cell.source,
    packages: workspace?.experiment?.packages || ['numpy', 'pandas', 'matplotlib'],
    checkpoints: specCheckpoints,
    onOutput(stream, text) {
      if (stream === 'stderr') cell.stderr += text;
      else cell.stdout += text;
      updateSingleCellDom(cell.id);
    },
    onPlot(png) {
      cell.plots.push(png);
      cell.plots_count = cell.plots.length;
      updateSingleCellDom(cell.id);
    },
  });

  // Smart prerequisite resolution: if a single-cell run hits NameError because
  // earlier cells in this notebook haven't been executed in the current kernel yet,
  // transparently run those unexecuted upstream cells in order and re-run this cell.
  if (!res.ok && autoDeps && !res.cancelled && !res.timedOut && /\bNameError\b/.test(cell.stderr || '')) {
    const idx = cells.findIndex(c => c.id === cellId);
    const unrunAbove = cells.slice(0, idx).filter(c => c.cell_type === 'code' && !kernelExecutedIds.has(c.id));
    if (unrunAbove.length > 0) {
      runningCellId = null;
      cell.stderr = '';
      cell.stdout = '';
      cell.status = 'idle';
      updateSingleCellDom(cell.id);
      showToast('检测到本单元依赖前置步骤变量，正在自动按顺序补跑前置步骤…');
      const prevRunAll = runAllActive;
      runAllActive = true;
      document.body.dataset.jlabRunAll = '1';
      $('jlab-run-all').disabled = true;
      $('jlab-stop-kernel').disabled = false;
      try {
        for (const dep of unrunAbove) {
          if (!runAllActive) return false;
          const depOk = await executeCell(dep.id, { autoDeps: false });
          if (!depOk) {
            showToast(`前置步骤「${dep.title || dep.id}」运行出错，请先修正。`, true);
            return false;
          }
        }
        const retryOk = await executeCell(cellId, { focusNext, autoDeps: false });
        if (retryOk) showToast('已自动补跑前置步骤并完成当前单元格运行。');
        return retryOk;
      } finally {
        runAllActive = prevRunAll;
        document.body.dataset.jlabRunAll = prevRunAll ? '1' : '0';
        $('jlab-run-all').disabled = !workspace || Boolean(runningCellId) || runAllActive;
        $('jlab-stop-kernel').disabled = !runningCellId && !runAllActive;
        setRunButtonsDisabled(Boolean(runningCellId) || runAllActive);
      }
    }
  }

  cell.execution_count = (Number(cell.execution_count) || 0) + 1;
  cell.status = res.ok ? 'ok' : 'error';
  if (res.ok) {
    kernelExecutedIds.add(cell.id);
  } else if (/\bNameError\b/.test(cell.stderr || '') && !cell.stderr.includes('提示：')) {
    cell.stderr += '\n💡 提示：变量未定义，请检查变量名拼写，或在上方单元格中先定义该变量。';
  }
  if (res.tableHtml) cell.table_preview = res.tableHtml;
  runningCellId = null;

  // Update local checkpoint display immediately
  const cpMeta = new Map(specCheckpoints.map(cp => [cp.id, cp]));
  let mergedCps = null;
  if (Array.isArray(res.checkpoints) && res.checkpoints.length) {
    mergedCps = res.checkpoints.map(r => {
      const meta = cpMeta.get(r.id) || {};
      return { id: r.id, label: meta.label || r.id, hint: meta.hint || '', passed: Boolean(r.passed), detail: r.detail || '' };
    });
  }
  stateSummary = {
    ...(stateSummary || {}),
    run_count: (Number(stateSummary?.run_count) || 0) + 1,
    success_run_count: (Number(stateSummary?.success_run_count) || 0) + (res.ok ? 1 : 0),
    error_run_count: (Number(stateSummary?.error_run_count) || 0) + (res.ok ? 0 : 1),
  };
  computeLocalStateFallback(mergedCps);
  setRunButtonsDisabled(runAllActive);
  updateSingleCellDom(cell.id);

  await syncProgress('run', { run_delta: 1, success_delta: res.ok ? 1 : 0, error_delta: res.ok ? 0 : 1 });

  if (focusNext) {
    const idx = cells.findIndex(c => c.id === cellId);
    const nextCode = cells.slice(idx + 1).find(c => c.cell_type === 'code');
    if (nextCode) {
      const nextEl = document.querySelector(`[data-cell-editor="${CSS.escape(nextCode.id)}"]`);
      nextEl?.focus();
    }
  }
  return res.ok;
}

async function runUpToCell(targetCellId) {
  if (runningCellId || runAllActive) return;
  const idx = cells.findIndex(c => c.id === targetCellId);
  if (idx < 0) return;
  runAllActive = true;
  document.body.dataset.jlabRunAll = '1';
  $('jlab-run-all').disabled = true;
  $('jlab-stop-kernel').disabled = false;
  setRunButtonsDisabled(true);
  let allOk = true;
  try {
    const codeIds = cells.slice(0, idx + 1).filter(c => c.cell_type === 'code').map(c => c.id);
    for (const id of codeIds) {
      if (!runAllActive) { allOk = false; break; }
      const ok = await executeCell(id, { autoDeps: false });
      if (!ok) {
        allOk = false;
        showToast('运行已停止在出错的单元格，请修正后继续。', true);
        break;
      }
    }
    if (runAllActive && allOk) showToast('已按顺序运行至当前单元格。');
  } finally {
    runAllActive = false;
    document.body.dataset.jlabRunAll = '0';
    $('jlab-run-all').disabled = !workspace || Boolean(runningCellId);
    $('jlab-stop-kernel').disabled = !runningCellId;
    setRunButtonsDisabled(false);
  }
}

async function runAllCells() {
  if (runningCellId || runAllActive) return;
  runAllActive = true;
  document.body.dataset.jlabRunAll = '1';
  $('jlab-run-all').disabled = true;
  $('jlab-stop-kernel').disabled = false;
  setRunButtonsDisabled(true);
  let allOk = true;
  try {
    const codeIds = cells.filter(c => c.cell_type === 'code').map(c => c.id);
    for (const id of codeIds) {
      if (!runAllActive) { allOk = false; break; }
      const ok = await executeCell(id, { autoDeps: false });
      if (!ok) {
        allOk = false;
        showToast('运行已停止在出错的单元格，请修正后继续。', true);
        break;
      }
    }
    if (runAllActive && allOk) showToast('全部代码单元格已运行完成。');
  } finally {
    runAllActive = false;
    document.body.dataset.jlabRunAll = '0';
    $('jlab-run-all').disabled = !workspace || Boolean(runningCellId);
    $('jlab-stop-kernel').disabled = !runningCellId;
    setRunButtonsDisabled(false);
  }
}

function addCell(type, afterId = null) {
  const id = `custom-${Date.now().toString(36)}-${customSeq++}`;
  const entry = {
    id,
    cell_type: type === 'markdown' ? 'markdown' : 'code',
    title: type === 'markdown' ? '学习笔记' : '自由代码单元',
    source: type === 'markdown' ? '### 实验笔记\n记录你的观察与结论…' : '# 在此自由编写 Python 代码\n',
    required: false,
    execution_count: 0,
    status: 'idle',
    stdout: '',
    stderr: '',
    plots: [],
    plots_count: 0,
    table_preview: '',
  };
  if (afterId) {
    const idx = cells.findIndex(c => c.id === afterId);
    if (idx >= 0) cells.splice(idx + 1, 0, entry);
    else cells.push(entry);
  } else {
    cells.push(entry);
  }
  if (type === 'markdown') editingMdId = id;
  renderCells();
  scheduleSaveDraft();
  const focusSel = type === 'markdown' ? `[data-md-editor="${CSS.escape(id)}"]` : `[data-cell-editor="${CSS.escape(id)}"]`;
  document.querySelector(focusSel)?.focus();
}

function exportIpynb() {
  const nb = {
    nbformat: 4,
    nbformat_minor: 5,
    metadata: {
      kernelspec: { display_name: 'Python 3 (Pyodide)', language: 'python', name: 'python3' },
      language_info: { name: 'python', version: '3.12' },
      jinke_experiment_id: workspace?.experiment?.experiment_id || '',
    },
    cells: cells.map(c => {
      const lines = (c.source || '').split('\n').map((l, i, arr) => i < arr.length - 1 ? `${l}\n` : l);
      if (c.cell_type === 'markdown') {
        return { cell_type: 'markdown', id: c.id, metadata: { title: c.title }, source: lines };
      }
      const outputs = [];
      if (c.stdout) outputs.push({ output_type: 'stream', name: 'stdout', text: c.stdout.split('\n').map(l => `${l}\n`) });
      if (c.stderr) outputs.push({ output_type: 'stream', name: 'stderr', text: c.stderr.split('\n').map(l => `${l}\n`) });
      for (const png of c.plots || []) {
        outputs.push({ output_type: 'display_data', data: { 'image/png': png }, metadata: {} });
      }
      return {
        cell_type: 'code',
        id: c.id,
        execution_count: c.execution_count || null,
        metadata: { title: c.title, required: Boolean(c.required) },
        source: lines,
        outputs,
      };
    }),
  };
  const blob = new Blob([JSON.stringify(nb, null, 2)], { type: 'application/x-ipynb+json;charset=utf-8' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  const name = (workspace?.experiment?.experiment_id || 'experiment').replace(/[^\w.-]+/g, '_');
  a.download = `${name}.ipynb`;
  a.click();
  URL.revokeObjectURL(a.href);
  showToast(`已导出 ${a.download}`);
}

async function importIpynb(file) {
  if (!file) return;
  try {
    const raw = JSON.parse(await file.text());
    if (!Array.isArray(raw.cells) || !raw.cells.length) throw new Error('文件不是有效的 .ipynb 笔记本。');
    const templateIds = new Set((workspace?.experiment?.cells || []).filter(c => c.required).map(c => c.id));
    cells = raw.cells.slice(0, 40).map((item, idx) => {
      const id = String(item.id || `import-${idx + 1}`);
      const src = Array.isArray(item.source) ? item.source.join('') : String(item.source || '');
      return {
        id,
        cell_type: item.cell_type === 'markdown' ? 'markdown' : 'code',
        title: String(item.metadata?.title || (item.cell_type === 'markdown' ? `导入笔记 ${idx + 1}` : `导入代码 ${idx + 1}`)),
        source: src,
        required: templateIds.has(id),
        execution_count: 0,
        status: 'idle',
        stdout: '',
        stderr: '',
        plots: [],
        plots_count: 0,
        table_preview: '',
      };
    });
    kernelExecutedIds.clear();
    kernel?.restart();
    renderCells();
    scheduleSaveDraft();
    showToast(`已导入 ${cells.length} 个单元格，请点击「全部运行」验证。`);
  } catch (err) {
    showToast(`导入失败：${err.message}`, true);
  }
}

function openSubmitDialog() {
  if (!workspace || workspace.mode !== 'student') return;
  const s = stateSummary || {};
  $('jlab-submit-summary').innerHTML = `
    <div class="jlab-sum-chip"><small>必做单元完成</small><strong>${Number(s.completed_cells) || 0} / ${Number(s.required_cells) || 0}</strong></div>
    <div class="jlab-sum-chip"><small>检查点通过</small><strong>${Number(s.passed_checkpoints) || 0} / ${Number(s.total_checkpoints) || 0}</strong></div>
    <div class="jlab-sum-chip"><small>预计质量分</small><strong>${s.quality_score == null ? '待运行' : `${s.quality_score} 分`}</strong></div>
  `;
  $('jlab-student-note').value = s.student_note || '';
  $('jlab-submit-dialog').showModal();
}

async function handleSubmitConfirm(event) {
  event.preventDefault();
  if (!workspace || workspace.mode !== 'student') return;
  const btn = $('jlab-submit-confirm');
  btn.disabled = true;
  btn.textContent = '正在提交…';
  try {
    const clientEventId = `exp-sub-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
    const note = $('jlab-student-note').value.trim();
    const resp = await api('/experiments/submit', {
      method: 'POST',
      idempotencyKey: clientEventId,
      body: {
        course_id: workspace.course.id,
        scene: workspace.course.scene,
        version: workspace.course.version,
        cells: serializeCellsForApi(),
        checkpoint_results: (stateSummary?.checkpoint_results || []).map(cp => ({
          id: cp.id, passed: Boolean(cp.passed), detail: cp.detail || '',
        })),
        run_delta: 0,
        success_delta: 0,
        error_delta: 0,
        student_note: note,
        client_event_id: clientEventId,
      },
    });
    if (resp?.state) stateSummary = resp.state;
    renderSidebar();
    $('jlab-submit-dialog').close();
    showToast(`实验已提交！质量评级：${TIER_LABEL[resp.quality_tier] || '已评定'}（${resp.quality_score} 分），已同步至班级学情。`);
  } catch (err) {
    showToast(`提交失败：${err.message}`, true);
  } finally {
    btn.disabled = false;
    btn.textContent = '确认提交实验';
  }
}

function bindEvents() {
  $('jlab-back-btn').onclick = () => {
    if (returnParam && returnParam.startsWith('/') && !returnParam.startsWith('//')) {
      location.href = returnParam;
    } else if (window.opener && !window.opener.closed) {
      window.close();
    } else if (history.length > 1) {
      history.back();
    } else {
      location.href = safeReturnUrl();
    }
  };

  $('jlab-toggle-sidebar').onclick = () => {
    const shell = $('jlab-shell');
    const collapsed = shell.classList.toggle('is-sidebar-collapsed');
    $('jlab-toggle-sidebar').setAttribute('aria-expanded', String(!collapsed));
  };

  $('jlab-run-all').onclick = () => void runAllCells();
  $('jlab-stop-kernel').onclick = () => { runAllActive = false; kernelExecutedIds.clear(); kernel?.stop(); };
  $('jlab-restart-kernel').onclick = () => {
    runAllActive = false;
    kernelExecutedIds.clear();
    kernel?.restart();
    for (const c of cells) {
      if (c.cell_type === 'code') {
        c.execution_count = 0; c.status = 'idle'; c.stdout = ''; c.stderr = ''; c.plots = []; c.plots_count = 0; c.table_preview = '';
      }
    }
    renderCells();
    showToast('Python 内核已重启，变量与输出已清空。');
  };

  $('jlab-add-code').onclick = () => addCell('code');
  $('jlab-add-md').onclick = () => addCell('markdown');
  $('jlab-bottom-add').onclick = event => {
    const btn = event.target.closest('[data-add-cell]');
    if (btn) addCell(btn.dataset.addCell);
  };
  $('jlab-save-btn').onclick = async () => {
    if (workspace?.mode !== 'student') { showToast('教师演示模式无需保存草稿。'); return; }
    await syncProgress('save');
    showToast('实验草稿已保存。');
  };
  $('jlab-reset-btn').onclick = async () => {
    if (!workspace) return;
    if (!window.confirm('确认恢复为本章初始实验代码？当前编辑的内容将被覆盖。')) return;
    runAllActive = false;
    kernelExecutedIds.clear();
    kernel?.restart();
    cells = normalizeLoadedCells(workspace.experiment.cells, workspace.experiment.cells);
    if (workspace.mode === 'student') {
      await syncProgress('reset');
    } else {
      stateSummary = null;
      computeLocalStateFallback();
    }
    renderCells();
    showToast('已恢复为初始实验代码。');
  };

  $('jlab-export-ipynb').onclick = exportIpynb;
  $('jlab-import-ipynb').onchange = event => {
    const file = event.target.files?.[0];
    event.target.value = '';
    void importIpynb(file);
  };

  $('jlab-submit-btn').onclick = openSubmitDialog;
  $('jlab-submit-close').onclick = () => $('jlab-submit-dialog').close();
  $('jlab-submit-cancel').onclick = () => $('jlab-submit-dialog').close();
  $('jlab-submit-form').onsubmit = handleSubmitConfirm;

  $('jlab-outline').onclick = event => {
    const btn = event.target.closest('[data-jump-cell]');
    if (!btn) return;
    const target = document.getElementById(`cell-${btn.dataset.jumpCell}`);
    target?.scrollIntoView({ behavior: 'smooth', block: 'center' });
  };

  const cellsHost = $('jlab-cells');
  cellsHost.addEventListener('click', event => {
    const actBtn = event.target.closest('[data-cell-action]');
    if (!actBtn) return;
    const action = actBtn.dataset.cellAction;
    const cid = actBtn.dataset.cell;
    const idx = cells.findIndex(c => c.id === cid);
    if (idx < 0) return;
    if (action === 'run') { void executeCell(cid); return; }
    if (action === 'run-above') { void runUpToCell(cid); return; }
    if (action === 'toggle-md') {
      editingMdId = editingMdId === cid ? null : cid;
      renderCells();
      return;
    }
    if (action === 'add-below') { addCell('code', cid); return; }
    if (action === 'up' && idx > 0) {
      [cells[idx - 1], cells[idx]] = [cells[idx], cells[idx - 1]];
      renderCells(); scheduleSaveDraft(); return;
    }
    if (action === 'down' && idx < cells.length - 1) {
      [cells[idx], cells[idx + 1]] = [cells[idx + 1], cells[idx]];
      renderCells(); scheduleSaveDraft(); return;
    }
    if (action === 'restore') {
      const tpl = (workspace?.experiment?.cells || []).find(c => c.id === cid);
      if (tpl) {
        cells[idx].source = tpl.source;
        renderCells(); scheduleSaveDraft();
        showToast('已恢复该单元初始代码。');
      }
      return;
    }
    if (action === 'delete' && !cells[idx].required) {
      cells.splice(idx, 1);
      renderCells(); scheduleSaveDraft();
    }
  });

  cellsHost.addEventListener('dblclick', event => {
    const mdView = event.target.closest('[data-md-view]');
    if (!mdView) return;
    editingMdId = mdView.dataset.mdView;
    renderCells();
    document.querySelector(`[data-md-editor="${CSS.escape(editingMdId)}"]`)?.focus();
  });

  cellsHost.addEventListener('input', event => {
    const ta = event.target.closest('textarea[data-cell-editor], textarea[data-md-editor]');
    if (!ta) return;
    const cid = ta.dataset.cellEditor || ta.dataset.mdEditor;
    const cell = cells.find(c => c.id === cid);
    if (!cell) return;
    cell.source = ta.value;
    autoResizeEditor(ta);
    scheduleSaveDraft();
  });

  cellsHost.addEventListener('keydown', event => {
    const ta = event.target.closest('textarea[data-cell-editor]');
    if (!ta) return;
    const cid = ta.dataset.cellEditor;
    if (event.key === 'Tab') {
      event.preventDefault();
      const start = ta.selectionStart, end = ta.selectionEnd;
      ta.value = ta.value.slice(0, start) + '    ' + ta.value.slice(end);
      ta.selectionStart = ta.selectionEnd = start + 4;
      const cell = cells.find(c => c.id === cid);
      if (cell) cell.source = ta.value;
      return;
    }
    if (event.key === 'Enter' && (event.shiftKey || event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      void executeCell(cid, { focusNext: event.shiftKey });
    }
  });

  window.addEventListener('beforeunload', () => kernel?.dispose());
}

async function boot() {
  bindEvents();
  try {
    const me = await api('/auth/me');
    csrfToken = me?.csrf_token || '';
  } catch (err) {
    setBanner(`登录状态已失效（${err.message}），请先登录后重新进入实验台。`, true);
    $('jlab-cells').innerHTML = `<div class="jlab-loading"><a href="/login">前往登录页 →</a></div>`;
    return;
  }

  try {
    const query = new URLSearchParams();
    if (courseId) query.set('course_id', courseId);
    if (scene) query.set('scene', scene);
    if (version) query.set('version', version);
    if (chapterNoParam) query.set('chapter_no', chapterNoParam);
    workspace = await api(`/experiments/workspace?${query.toString()}`);

    const exp = workspace.experiment;
    document.title = `${exp.chapter_label || '实验台'} · ${exp.title} · 智商博学`;
    $('jlab-chapter-pill').textContent = exp.chapter_label || '课程实验';
    $('jlab-title').textContent = exp.title;
    $('jlab-subtitle').textContent = exp.subtitle || workspace.course?.title || '';

    const modeBadge = $('jlab-mode-badge');
    modeBadge.hidden = false;
    if (workspace.mode === 'teacher-preview') {
      modeBadge.textContent = '教师演示模式 · 不计入学情';
      modeBadge.classList.add('is-preview');
      $('jlab-submit-btn').hidden = true;
      $('jlab-save-btn').hidden = true;
      setBanner('当前为教师演示模式：你可以自由运行、修改与展示本章实验代码，所有运行结果仅在本地浏览器生效，不会写入学生学情。');
    } else {
      modeBadge.textContent = '学生实验 · 进度实时同步学情';
      modeBadge.classList.remove('is-preview');
      $('jlab-submit-btn').hidden = false;
    }

    cells = normalizeLoadedCells(workspace.cells, exp.cells);
    stateSummary = workspace.state;
    kernel = createJupyterKernel({
      pyodideBaseUrl: workspace.pyodide_base_url,
      fontUrl: workspace.font_url,
      onStatus: setKernelStatus,
    });
    setKernelStatus('ready', '内核待命 · Python 3 (Pyodide)');
    renderCells();

    if (workspace.mode === 'student' && stateSummary?.status === 'not_started') {
      void syncProgress('open');
    }
  } catch (err) {
    setBanner(`实验台加载失败：${err.message}`, true);
    $('jlab-cells').innerHTML = `<div class="jlab-loading">${esc(err.message)}</div>`;
  }
}

void boot();
