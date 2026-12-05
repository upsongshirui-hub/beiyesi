// 教师端 · 实践作业：布置实践包、拖拽调整评分权重、实时进度看板（掌握度热力图、班级雷达、选择流向、章节漏斗）。
const DIM_KEYS = ['result', 'decision', 'risk', 'theory'];
const DIM_NAMES = {result: '经营与结果', decision: '决策质量', risk: '风险控制', theory: '理论运用'};
const DIM_COLORS = {result: '#2f6b55', decision: '#9a6a3a', risk: '#3d5a78', theory: '#7b8f5a'};
const STATUS = {not_started: ['未开始', 'idle'], active: ['进行中', 'active'], finished: ['已完成', 'done']};
const POLL_MS = 10000;

export function createPracticeStudio({api, content, notify, openDialog, dialog, icon, esc, pageHead}) {
  const state = {catalog: null, assignments: [], selected: null, board: null, timer: 0, epoch: 0, classId: '', lastRows: new Map()};
  const reduce = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const fmtDate = value => value ? new Date(value).toLocaleString('zh-CN', {month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit'}) : '不设截止';
  const pct = v => `${Math.round(v * 100)}%`;

  async function mount(classroom, selector) {
    leave();
    const epoch = ++state.epoch;
    state.classId = classroom?.id || '';
    content.innerHTML = pageHead('经管实验室', '实验作业', '把数字经济数据分析布置给班级，设置评分权重并查看学生进度。',
      `<div class="row">${selector}<button type="button" class="btn primary" data-ps="new"${classroom ? '' : ' disabled'}>${icon('plus')}布置实践</button></div>`) +
      `<div id="ps-root" class="ps-root"><div class="ps-skeleton"><i></i><i></i><i></i></div></div>`;
    content.querySelector('[data-ps="new"]')?.addEventListener('click', () => composer());
    if (!classroom) { root().innerHTML = emptyBlock('先创建一个班级', '实践作业以班级为单位布置。请先到“班级管理”创建班级并邀请学生加入。'); return; }
    try {
      const [catalog, list] = await Promise.all([state.catalog ? Promise.resolve(state.catalog) : api('/teacher/shijian/catalog'),
        api('/teacher/shijian/assignments?classroom_id=' + encodeURIComponent(classroom.id))]);
      if (epoch !== state.epoch) return;
      state.catalog = catalog; state.assignments = list.items;
      if (!state.assignments.some(a => a.id === state.selected)) state.selected = state.assignments[0]?.id || null;
      render();
    } catch (error) { root().innerHTML = `<p class="notice error">${esc(error.message)}</p>`; }
  }
  const root = () => content.querySelector('#ps-root');
  function leave() { window.clearTimeout(state.timer); state.timer = 0; state.board = null; state.lastRows.clear(); }

  function emptyBlock(title, text, action = '') {
    return `<section class="panel"><div class="empty-state"><span class="empty-icon">${icon('flask')}</span><h3>${title}</h3><p>${text}</p>${action}</div></section>`;
  }

  function render() {
    if (!state.assignments.length) {
      root().innerHTML = emptyBlock('这个班级还没有实验作业', '布置「电商平台用户价值挖掘」，学生将在经管实验室收到任务。',
        `<button type="button" class="btn primary" data-ps="new2">${icon('plus')}布置第一份实践</button>`) + catalogStrip();
      root().querySelector('[data-ps="new2"]').onclick = () => composer();
      root().querySelectorAll('[data-ps-pick]').forEach(b => b.onclick = () => composer(b.dataset.psPick));
      return;
    }
    root().innerHTML = `<div class="ps-layout"><nav class="ps-list" aria-label="实践作业列表">${state.assignments.map(a => `
      <button type="button" class="ps-item${a.id === state.selected ? ' on' : ''}" data-ps-open="${esc(a.id)}" aria-current="${a.id === state.selected}">
        <span class="ps-item-top"><b>${esc(a.title)}</b>${a.status === 'closed' ? '<span class="tag">已关闭</span>' : ''}</span>
        <small>${esc(a.package_title)} · ${esc(fmtDate(a.due_at))}</small>
        <span class="ps-item-bar" style="--v:${a.students ? a.finished / a.students : 0}"><i></i></span>
        <small class="ps-item-meta">${a.finished}/${a.students} 完成${a.average != null ? ` · 平均 ${a.average} 分` : ''}</small>
      </button>`).join('')}</nav><div id="ps-board" class="ps-board"><div class="ps-skeleton"><i></i><i></i><i></i></div></div></div>`;
    root().querySelectorAll('[data-ps-open]').forEach(b => b.onclick = () => { state.selected = b.dataset.psOpen; state.lastRows.clear(); render(); });
    loadBoard(true);
  }

  function catalogStrip() {
    const items = state.catalog?.items || [];
    return `<section class="ps-catalog">${items.map(p => `<article class="ps-pkg"><span class="ps-pkg-form">${esc(p.form)}</span><h3>${esc(p.title)}</h3>
      <p>${esc(p.summary)}</p><small>${esc(p.discipline)} · 约 ${p.minutes} 分钟 · ${p.chapters.length} 章 · ${p.endings} 个结局</small>
      <button type="button" class="btn small" data-ps-pick="${esc(p.id)}">布置这个实践</button></article>`).join('')}</section>`;
  }

  async function loadBoard(first = false) {
    window.clearTimeout(state.timer);
    const id = state.selected, epoch = state.epoch;
    if (!id) return;
    try {
      const board = await api(`/teacher/shijian/assignments/${encodeURIComponent(id)}/board`);
      if (epoch !== state.epoch || id !== state.selected) return;
      const host = content.querySelector('#ps-board');
      if (!host) return;
      const scroll = window.scrollY;
      state.board = board;
      host.innerHTML = boardHtml(board);
      bindBoard(host, board);
      if (!first) window.scrollTo({top: scroll});
      flashChanges(host, board);
    } catch (error) {
      const host = content.querySelector('#ps-board');
      if (host && first) host.innerHTML = `<p class="notice error">${esc(error.message)}</p>`;
    }
    if (!document.hidden) state.timer = window.setTimeout(() => loadBoard(), POLL_MS);
  }

  function flashChanges(host, board) {
    for (const row of board.rows) {
      const key = `${row.status}|${row.percent}|${row.score}`;
      const before = state.lastRows.get(row.member_id);
      if (before !== undefined && before !== key && !reduce()) host.querySelector(`[data-row="${CSS.escape(row.member_id)}"]`)?.classList.add('ps-flash');
      state.lastRows.set(row.member_id, key);
    }
  }

  function boardHtml(b) {
    const a = b.assignment, s = b.summary;
    const metric = (label, value, unit = '', tone = '') => `<div class="ps-metric${tone ? ' ' + tone : ''}"><small>${label}</small><b>${esc(value)}</b>${unit ? `<span>${unit}</span>` : ''}</div>`;
    return `<header class="ps-head">
        <div><p class="ps-kicker">${esc(b.package.discipline)} · ${esc(b.package.form)} · ${esc(a.classroom)}</p><h2>${esc(a.title)}</h2>
          <p class="muted">${esc(a.note || '没有附加说明')} · ${esc(fmtDate(a.due_at))}</p></div>
        <div class="ps-head-actions"><span class="ps-live" title="每 ${POLL_MS / 1000} 秒自动刷新"><i></i>实时 · ${new Date(b.generated_at).toLocaleTimeString('zh-CN', {hour: '2-digit', minute: '2-digit', second: '2-digit'})}</span>
          <button type="button" class="btn small" data-ps="edit">${icon('settings')}参数与截止</button>
          <a class="btn small" href="/api/v1/teacher/shijian/assignments/${encodeURIComponent(a.id)}/export.csv">${icon('arrow')}导出成绩</a>
          <button type="button" class="btn small" data-ps="toggle">${a.status === 'closed' ? '重新开放' : '关闭作业'}</button></div>
      </header>
      <div class="ps-metrics">${metric('班级人数', s.students, '人')}${metric('已开始', s.started, `/${s.students}`)}${metric('已完成', s.finished, `/${s.students}`, 'good')}
        ${metric('平均分', s.average ?? '—', s.average != null ? '分' : '')}${metric('可能卡住', s.stuck, '人', s.stuck ? 'warn' : '')}${metric('提示使用', s.hints, '次')}</div>
      <div class="ps-grid2">
        <section class="panel ps-card"><h3>章节漏斗</h3><p class="muted">到达每一章的人数</p>${funnel(b)}</section>
        <section class="panel ps-card"><h3>班级四维表现</h3><p class="muted">已完成同学的平均得分</p>${radar(b.dims)}</section>
      </div>
      <section class="panel ps-card"><h3>选择流向</h3><p class="muted">关键抉择处，同学们分别走向了哪条分支；右侧为结局分布。</p>${flows(b)}</section>
      <section class="panel ps-card"><div class="between"><div><h3>概念掌握热力图</h3><p class="muted">每格为该同学在相关题目上的首次正确率；空白表示尚未作答。</p></div>
        <div class="ps-legend"><span>0%</span><i class="ps-scale"></i><span>100%</span></div></div>${heatmap(b)}</section>
      ${b.mistakes.length ? `<section class="panel ps-card"><h3>常见错误</h3><div class="ps-mistakes">${b.mistakes.map(m => `<div><span>${esc(m.label)}</span><i style="--v:${m.count / b.mistakes[0].count}"></i><b>${m.count}</b></div>`).join('')}</div></section>` : ''}
      <section class="panel"><div class="panel-heading"><h2>学生进度</h2><span class="muted">点击一行查看路径、关键时刻与反思</span></div>${table(b)}</section>`;
  }

  function funnel(b) {
    const max = Math.max(1, b.summary.students);
    return `<ol class="ps-funnel">${b.funnel.map(f => `<li><span>${esc(f.title)}</span><i style="--v:${f.count / max}"></i><em>${f.count}</em></li>`).join('')}</ol>`;
  }

  function radar(dims) {
    const size = 250, cx = size / 2, cy = size / 2, R = 74, n = dims.length;
    const pt = (i, v) => { const t = -Math.PI / 2 + i * 2 * Math.PI / n; return [cx + Math.cos(t) * R * v / 100, cy + Math.sin(t) * R * v / 100]; };
    const poly = vals => vals.map((v, i) => pt(i, v).join(',')).join(' ');
    const any = dims.some(d => d.value > 0);
    return `<svg class="ps-radar" viewBox="0 0 ${size} ${size}" role="img" aria-label="${dims.map(d => d.name + ' ' + d.value).join('，')}">
      ${[25, 50, 75, 100].map(l => `<polygon points="${poly(dims.map(() => l))}" class="g"/>`).join('')}
      ${dims.map((_, i) => { const [x, y] = pt(i, 100); return `<line x1="${cx}" y1="${cy}" x2="${x}" y2="${y}" class="g"/>`; }).join('')}
      ${any ? `<polygon points="${poly(dims.map(d => d.value))}" class="v"/>` : ''}
      ${dims.map((d, i) => { const [x, y] = pt(i, 142); return `<text x="${x}" y="${y}" text-anchor="middle" dominant-baseline="middle">${esc(d.name)}${any ? ` ${Math.round(d.value)}` : ''}</text>`; }).join('')}
      ${any ? '' : `<text x="${cx}" y="${cy}" text-anchor="middle" class="empty">尚无完成的同学</text>`}</svg>`;
  }

  function flows(b) {
    if (!b.decisions.length) return '<p class="ps-empty">同学们做出选择后，这里会显示各分支的人数。</p>';
    const palette = ['#2f6b55', '#9a6a3a', '#3d5a78', '#a3a08a'];
    const cols = b.decisions.map(d => {
      const total = d.options.reduce((sum, o) => sum + o.count, 0) || 1;
      return `<div class="ps-flow-col"><b title="${esc(d.title)}">${esc(d.title)}</b><div class="ps-flow-stack">${d.options.map((o, i) =>
        `<span style="flex:${o.count};--c:${palette[i % palette.length]}" title="${esc(o.label)}：${o.count} 人"><em>${esc(o.label.slice(0, 10))}</em><strong>${o.count}</strong></span>`).join('')}</div>
        <small>${total} 人作出选择</small></div>`;
    }).join('<span class="ps-flow-arrow" aria-hidden="true"></span>');
    const endTotal = b.endings.reduce((s, e) => s + e.count, 0);
    const ends = `<div class="ps-flow-col ps-flow-end"><b>结局</b>${b.endings.map(e => `<div class="ps-end tone-${esc(e.tone)}"><span>${esc(e.title)}</span><i style="--v:${endTotal ? e.count / endTotal : 0}"></i><strong>${e.count}</strong></div>`).join('')}</div>`;
    return `<div class="ps-flows">${cols}<span class="ps-flow-arrow" aria-hidden="true"></span>${ends}</div>`;
  }

  function heatmap(b) {
    if (!b.rows.length) return '<p class="ps-empty">班级里还没有学生。</p>';
    const color = v => v == null ? 'transparent' : `color-mix(in srgb, #2f6b55 ${Math.round(15 + v * 85)}%, #f6efe2)`;
    return `<div class="ps-heat" style="--cols:${b.concepts.length}" role="table" aria-label="概念掌握热力图">
      <div class="ps-heat-row head" role="row"><span role="columnheader">学生</span>${b.concepts.map(c => `<span role="columnheader" title="${esc(c.name)}">${esc(c.name)}</span>`).join('')}</div>
      ${b.rows.map(r => `<div class="ps-heat-row" role="row"><span role="rowheader">${esc(r.name)}</span>${b.concepts.map(c => {
        const v = r.concepts[c.id];
        return `<span role="cell" class="cell${v == null ? ' none' : v < .5 ? ' light' : ''}" style="--bg:${color(v)}" title="${esc(r.name)} · ${esc(c.name)}：${v == null ? '未作答' : pct(v)}">${v == null ? '' : pct(v)}</span>`;
      }).join('')}</div>`).join('')}</div>`;
  }

  function table(b) {
    if (!b.rows.length) return '<p class="ps-empty">班级里还没有学生。</p>';
    const endings = Object.fromEntries(b.endings.map(e => [e.id, e]));
    return `<div class="table-wrap"><table class="ps-table"><thead><tr><th>学生</th><th>状态</th><th>进度</th><th>当前位置</th><th>得分</th><th>四维</th><th>结局</th><th>提示</th><th>最近活动</th></tr></thead><tbody>
      ${b.rows.map(r => { const [label, tone] = STATUS[r.status] || [r.status, '']; return `<tr data-row="${esc(r.member_id)}" tabindex="0" ${r.status === 'not_started' ? '' : 'data-detail="1"'}>
        <td><div class="student"><span class="student-avatar">${esc(Array.from(r.name)[0] || '学')}</span><div>${esc(r.name)}<small>${esc(r.number || '—')}</small></div></div></td>
        <td><span class="ps-status ${tone}">${label}</span>${r.stuck ? '<span class="ps-status warn">可能卡住</span>' : ''}${r.late ? '<span class="ps-status bad">逾期</span>' : ''}</td>
        <td><span class="ps-progress" style="--v:${r.percent / 100}"><i></i></span><small>${r.percent}%</small></td>
        <td>${esc(r.chapter || '—')}<small class="ps-sub">${esc(r.scene || '')}</small></td>
        <td class="ps-score">${r.score != null ? Math.round(r.score) : '—'}</td>
        <td>${r.dims ? `<span class="ps-dims">${DIM_KEYS.map(k => `<i style="--v:${(r.dims[k] || 0) / 100};--c:${DIM_COLORS[k]}" title="${DIM_NAMES[k]} ${Math.round(r.dims[k] || 0)}"></i>`).join('')}</span>` : '—'}</td>
        <td>${r.ending ? `<span class="ps-end-tag tone-${esc(endings[r.ending]?.tone || '')}">${esc(endings[r.ending]?.title || r.ending)}</span>` : '—'}</td>
        <td>${r.hints}</td><td class="muted">${r.updated_at ? new Date(r.updated_at).toLocaleString('zh-CN', {month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit'}) : '—'}</td></tr>`; }).join('')}
      </tbody></table></div>`;
  }

  function bindBoard(host, b) {
    host.querySelector('[data-ps="edit"]').onclick = () => composer(b.assignment.package, b.assignment);
    host.querySelector('[data-ps="toggle"]').onclick = async () => {
      try {
        await api('/teacher/shijian/assignments/' + encodeURIComponent(b.assignment.id), {method: 'PATCH', body: {status: b.assignment.status === 'closed' ? 'active' : 'closed'}});
        notify(b.assignment.status === 'closed' ? '作业已重新开放。' : '作业已关闭，学生端不再显示。');
        await refreshList();
      } catch (error) { notify(error.message, true); }
    };
    host.querySelectorAll('tr[data-detail]').forEach(tr => {
      const open = () => studentDetail(b, tr.dataset.row);
      tr.onclick = open; tr.onkeydown = e => { if (e.key === 'Enter') open(); };
    });
  }

  async function refreshList() {
    const list = await api('/teacher/shijian/assignments?classroom_id=' + encodeURIComponent(state.classId));
    state.assignments = list.items;
    render();
  }

  async function studentDetail(b, memberId) {
    const row = b.rows.find(r => r.member_id === memberId);
    openDialog(row ? row.name + ' 的实践记录' : '实践记录', '<div class="loading-state"><span class="loading-dot"></span>正在载入…</div>');
    try {
      const d = await api(`/teacher/shijian/assignments/${encodeURIComponent(b.assignment.id)}/students/${encodeURIComponent(memberId)}`);
      const body = document.querySelector('#dialog-body');
      body.innerHTML = `<div class="ps-detail">
        <p class="muted">${d.status === 'finished' ? `已完成 · ${Math.round(d.score)} 分` : '进行中'} · 提示 ${d.hints} 次</p>
        <h3>走过的路径</h3><ol class="ps-path">${d.path.map(p => `<li>${esc(p.title)}</li>`).join('')}</ol>
        ${d.moments.length ? `<h3>关键时刻</h3><ul class="ps-moments">${d.moments.map(m => `<li class="tone-${esc(m.tone)}">${esc(m.text)}</li>`).join('')}</ul>` : ''}
        ${d.rounds.length ? `<h3>决策与理由</h3><ul class="ps-moments">${d.rounds.map(r => `<li>${r.quarter ? `Q${r.quarter} · 利润 ${r.profit} 万元` : `第 ${r.round} 轮 · 效率 ${r.efficiency}%`}${r.reason ? `<br><em>“${esc(r.reason)}”</em>` : ''}</li>`).join('')}</ul>` : ''}
        ${d.reflections.length ? `<h3>反思</h3>${d.reflections.map(x => `<blockquote class="ps-quote"><small>${esc(x.prompt)}</small>${esc(x.text)}</blockquote>`).join('')}` : ''}
      </div>`;
    } catch (error) { document.querySelector('#dialog-body').innerHTML = `<p class="notice error">${esc(error.message)}</p>`; }
  }

  /* ------------------------------------------------------------ 布置 / 编辑 */
  function composer(packageId, existing) {
    const items = state.catalog?.items || [];
    let pkg = items.find(p => p.id === (packageId || existing?.package)) || (!existing && items[0]);
    if (existing && !pkg) { notify('该实验已下线，仍可查看班级作答记录。', true); return; }
    if (!pkg) return;
    const current = existing?.params || {};
    let weights = {...pkg.rubric, ...(current.rubric || {})};
    const dueValue = existing?.due_at ? toLocalInput(existing.due_at) : toLocalInput(new Date(Date.now() + 7 * 86400000).toISOString());
    openDialog(existing ? '调整实践作业' : '布置实践', `<form class="ps-form" id="ps-form">
      ${existing ? '' : `<fieldset class="ps-pick"><legend>选择实践包</legend>${items.map(p => `<label class="ps-pick-item"><input type="radio" name="package" value="${esc(p.id)}"${p.id === pkg.id ? ' checked' : ''}>
        <span><b>${esc(p.title)}</b><small>${esc(p.discipline)} · ${esc(p.form)} · 约 ${p.minutes} 分钟 · ${p.endings} 个结局</small></span></label>`).join('')}</fieldset>`}
      <label>作业标题<input name="title" maxlength="160" value="${esc(existing?.title || pkg.title)}"></label>
      <label>给学生的说明<textarea name="note" rows="2" maxlength="2000" placeholder="例如：完成后在复盘页写下你最想重做的决策。">${esc(existing?.note || '')}</textarea></label>
      <label>截止时间<input type="datetime-local" name="due" value="${dueValue}"></label>
      <div id="ps-params" class="ps-params"></div>
      <div class="ps-rubric-block"><span class="ps-label">评分权重 <small>拖动分隔点调整，四项合计 100%</small></span><div id="ps-rubric" class="ps-rubric"></div></div>
      ${existing ? '' : `<fieldset class="ps-seed"><legend>数据与事件</legend>
        <label><input type="radio" name="seed" value="class" checked>同班同一组市场事件（结果可比较；数据与凭证仍按学号错开）</label>
        <label><input type="radio" name="seed" value="personal">每人独立随机（更难互相参考）</label></fieldset>`}
      <p class="error-text" id="ps-error"></p>
      <div class="form-actions"><button type="button" class="btn" data-dialog-close>取消</button><button class="btn primary">${existing ? '保存调整' : '布置给本班'}</button></div>
    </form>`);
    dialog.classList.add('ps-dialog');
    dialog.addEventListener('close', () => dialog.classList.remove('ps-dialog'), {once: true});
    const form = document.querySelector('#ps-form');
    const paramsHost = form.querySelector('#ps-params'), rubricHost = form.querySelector('#ps-rubric');
    const drawParams = () => {
      const values = current.params || {};
      paramsHost.innerHTML = Object.entries(pkg.params).map(([key, spec]) => {
        const value = values[key] ?? spec.value;
        if (spec.options) return `<label>${esc(spec.label)}<select name="p:${key}">${spec.options.map(([v, l]) => `<option value="${esc(v)}"${v === value ? ' selected' : ''}>${esc(l)}</option>`).join('')}</select></label>`;
        if (typeof spec.value === 'boolean') return `<label class="ps-toggle"><input type="checkbox" name="p:${key}"${value ? ' checked' : ''}><span>${esc(spec.label)}</span></label>`;
        return `<label>${esc(spec.label)}<input type="number" name="p:${key}" min="${spec.min}" max="${spec.max}" value="${value}"></label>`;
      }).join('');
    };
    const drawRubric = () => rubricWidget(rubricHost, weights, next => { weights = next; });
    drawParams(); drawRubric();
    form.querySelectorAll('input[name="package"]').forEach(r => r.onchange = () => {
      pkg = items.find(p => p.id === r.value); weights = {...pkg.rubric};
      form.querySelector('input[name="title"]').value = pkg.title; drawParams(); drawRubric();
    });
    form.onsubmit = async event => {
      event.preventDefault();
      const data = new FormData(form), params = {};
      for (const [key, spec] of Object.entries(pkg.params)) {
        const raw = data.get('p:' + key);
        params[key] = typeof spec.value === 'boolean' ? raw === 'on' : typeof spec.value === 'number' ? Number(raw) : String(raw);
      }
      const due = data.get('due') ? new Date(String(data.get('due'))).toISOString() : null;
      const button = form.querySelector('.btn.primary'); button.disabled = true;
      try {
        if (existing) {
          await api('/teacher/shijian/assignments/' + encodeURIComponent(existing.id), {method: 'PATCH', body: {
            title: data.get('title'), note: data.get('note'), due_at: due, clear_due: !due, params, rubric: weights}});
          notify('实践作业已更新。');
        } else {
          const created = await api('/teacher/shijian/assignments', {method: 'POST', body: {classroom_id: state.classId, package: pkg.id,
            title: data.get('title'), note: data.get('note'), due_at: due, params, rubric: weights, seed_mode: data.get('seed') || 'class'}});
          state.selected = created.id;
          notify('已布置给本班，学生可在经管实验室查看。');
        }
        dialog.close();
        await refreshList();
      } catch (error) { form.querySelector('#ps-error').textContent = error.message; button.disabled = false; }
    };
  }

  function toLocalInput(iso) {
    const d = new Date(iso); const pad = n => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
  }

  /** 四段权重条：拖动三个分隔点重新分配权重（5% 步进），也支持方向键微调。拖动中只更新样式，不重建节点。 */
  function rubricWidget(host, initial, onChange) {
    const total = DIM_KEYS.reduce((s, k) => s + (initial[k] || 0), 0) || 1;
    const cuts = []; let acc = 0;
    for (const k of DIM_KEYS.slice(0, 3)) { acc += (initial[k] || 0) / total; cuts.push(Math.round(acc * 20) / 20); }
    host.innerHTML = `<div class="ps-rubric-bar">${DIM_KEYS.map(k => `<span data-k="${k}" style="--c:${DIM_COLORS[k]}"><b>${DIM_NAMES[k]}</b><em></em></span>`).join('')}
      ${cuts.map((_, i) => `<button type="button" class="ps-handle" data-i="${i}" role="slider" aria-label="${DIM_NAMES[DIM_KEYS[i]]}与${DIM_NAMES[DIM_KEYS[i + 1]]}的分界" aria-valuemin="0" aria-valuemax="100"></button>`).join('')}</div>`;
    const bar = host.querySelector('.ps-rubric-bar');
    const update = () => {
      const w = {}; let prev = 0;
      DIM_KEYS.forEach((k, i) => {
        const endAt = i < 3 ? cuts[i] : 1; w[k] = Math.round((endAt - prev) * 100) / 100;
        const seg = bar.querySelector(`[data-k="${k}"]`);
        seg.style.left = prev * 100 + '%'; seg.style.width = (endAt - prev) * 100 + '%'; seg.querySelector('em').textContent = pct(w[k]);
        prev = endAt;
      });
      bar.querySelectorAll('.ps-handle').forEach(h => { const c = cuts[Number(h.dataset.i)]; h.style.left = c * 100 + '%'; h.setAttribute('aria-valuenow', String(Math.round(c * 100))); });
      onChange(w);
    };
    const setCut = (i, value) => {
      const lo = (i ? cuts[i - 1] : 0) + .05, hi = (i < 2 ? cuts[i + 1] : 1) - .05;
      cuts[i] = Math.round(Math.min(hi, Math.max(lo, value)) * 20) / 20; update();
    };
    bar.querySelectorAll('.ps-handle').forEach(h => {
      const i = Number(h.dataset.i);
      h.addEventListener('pointerdown', e => { e.preventDefault(); h.setPointerCapture(e.pointerId); h.classList.add('drag'); });
      h.addEventListener('pointermove', e => { if (!h.hasPointerCapture(e.pointerId)) return; const r = bar.getBoundingClientRect(); setCut(i, (e.clientX - r.left) / r.width); });
      h.addEventListener('pointerup', () => h.classList.remove('drag'));
      h.addEventListener('keydown', e => { if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') { e.preventDefault(); setCut(i, cuts[i] + (e.key === 'ArrowLeft' ? -.05 : .05)); } });
    });
    update();
  }

  document.addEventListener('visibilitychange', () => { if (!document.hidden && state.board && !state.timer) loadBoard(); });
  return {mount, leave, refresh: () => loadBoard()};
}
