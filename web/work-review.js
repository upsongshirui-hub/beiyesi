import {attachBundleReview} from "./work-bundle-review.js?v=20261130-bundles";
// 作品审核：学生在学生端提交的作品（HTML 演示页 / Jupyter 笔记本）先到这里，任课教师通过后才出现在官网「作业展示」。
// 作品内容是学生上传的不可信文件，只在带 sandbox 的 iframe 里显示；接口另外用 CSP sandbox 把它隔离成不透明来源。
const SUBJECTS = {
  'economics': '微观经济学', 'finance': '金融学', 'accounting': '会计学', 'international-trade': '国际贸易', 'management': '管理学',
  'marketing': '市场营销', 'econometrics': '计量经济学', 'economic-data-mining': '经济数据挖掘', 'other': '其他',
};
const TABS = [['pending', '待审核'], ['approved', '已展出'], ['returned', '已退回修改'], ['hidden', '已撤下']];
const STATUS = {pending: '待审核', approved: '已展出', returned: '已退回修改', hidden: '已撤下'};
// Expanding Tab 的色调与图标：待审 coral / 已展出 celadon / 退回 apricot / 撤下 lavender。
const TAB_META = {pending: ['coral', 'clock'], approved: ['celadon', 'check'], returned: ['apricot', 'edit'], hidden: ['lavender', 'shield']};

export function createWorkReview({api, content, notify, icon, esc, pageHead, empty, classrooms, onCount}) {
  const state = {status: 'pending', classroom: '', items: [], counts: {}, selected: '', busy: false, error: ''};
  let bundlePanel;
  let alive = false, epoch = 0;
  const time = value => {
    const date = value ? new Date(value) : null;
    return date && !Number.isNaN(date.getTime()) ? date.toLocaleString('zh-CN', {month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit'}) : '—';
  };
  const size = n => n > 1024 * 1024 ? (n / 1024 / 1024).toFixed(1) + ' MB' : Math.max(1, Math.round(n / 1024)) + ' KB';
  const current = () => state.items.find(item => item.id === state.selected);

  async function load(keepSelection = true) {
    const mine = ++epoch;
    const params = new URLSearchParams({status: state.status});
    if (state.classroom) params.set('classroom_id', state.classroom);
    try {
      const result = await api('/teacher/works?' + params);
      if (mine !== epoch || !alive) return;
      state.items = result.items; state.counts = result.counts; state.error = '';
      if (!keepSelection || !state.items.some(item => item.id === state.selected)) state.selected = state.items[0]?.id || '';
      onCount?.(result.counts.pending || 0);
    } catch (error) {
      if (mine !== epoch || !alive) return;
      state.error = error.message || '暂时无法读取作品列表';
    }
    render();
  }

  function listItem(item) {
    return `<li><button type="button" class="wr-item${item.id === state.selected ? ' is-active' : ''}" data-work="${esc(item.id)}" aria-current="${item.id === state.selected}">
      <span class="wr-kind ${item.file_kind}">${item.file_kind === 'ipynb' ? 'ipynb' : 'HTML'}</span>
      <span class="wr-item-text"><strong>${esc(item.title)}</strong><small>${esc(item.student_name || '学生')} · ${esc(item.classroom_name)} · ${time(item.submitted_at)}</small></span>
      ${item.featured ? '<span class="tag">首屏推荐</span>' : ''}
    </button></li>`;
  }

  function reviewForm(item) {
    if (item.status === 'approved') {
      return `<div class="wr-decided ok"><strong>已展出在官网「作业展示」</strong>
        <dl>${item.review.highlight ? `<dt>亮点</dt><dd>${esc(item.review.highlight)}</dd>` : ''}${item.review.improve ? `<dt>可改进</dt><dd>${esc(item.review.improve)}</dd>` : ''}</dl>
        <div class="row"><a class="btn small" href="/assignments?work=${encodeURIComponent(item.id)}" target="_blank" rel="noopener">在作业展示中查看 ↗</a>
        <button type="button" class="btn small danger" data-decision="hide">撤下展示</button></div></div>`;
    }
    if (item.status === 'returned') {
      return `<div class="wr-decided"><strong>已退回给学生修改</strong><p>${esc(item.return_reason)}</p><p class="muted">学生修改后重新提交，作品会回到「待审核」。</p></div>`;
    }
    const again = item.status === 'hidden';
    return `<form class="wr-form" id="wr-form">
      <h3>${again ? '重新展出这件作品' : '审核意见'}</h3>
      <p class="muted">通过前至少写一句点评。点评会和作品一起公开，请具体指出一个亮点，或一个可改进之处。</p>
      <label>亮点<textarea name="highlight" rows="2" maxlength="300" placeholder="例如：逐级报价，把流失的拐点定位到 18 元">${esc(item.review.highlight)}</textarea></label>
      <label>可改进<textarea name="improve" rows="2" maxlength="300" placeholder="例如：样本只来自住校生，建议在结论中说明">${esc(item.review.improve)}</textarea></label>
      <label class="wr-check"><input type="checkbox" name="featured"${item.featured ? ' checked' : ''}> 推荐到作业展示首屏（教师推荐大卡）</label>
      ${again ? '' : `<label>退回理由<textarea name="reason" rows="2" maxlength="600" placeholder="退回时填写：需要学生修改哪里？学生会看到这段话。"></textarea></label>`}
      <p class="wr-error" id="wr-error" role="alert"></p>
      <div class="row">
        <button type="submit" class="btn primary" data-decision="approve"${state.busy ? ' disabled' : ''}>${icon('check')}${again ? '重新展出' : '通过并展出'}</button>
        ${again ? '' : `<button type="submit" class="btn" data-decision="return"${state.busy ? ' disabled' : ''}>退回修改</button>`}
      </div>
    </form>`;
  }

  function detail(item) {
    if (!item) return `<section class="panel wr-detail">${empty('check', state.status === 'pending' ? '没有待审核的作品' : '这里还没有作品', state.status === 'pending' ? '学生在学生端提交作品后，会出现在这里等你审核。' : '换一个状态看看。', '', true)}</section>`;
    const block = (title, text) => text ? `<section><h3>${title}</h3><p>${esc(text).replace(/\n/g, '<br>')}</p></section>` : '';
    return `<section class="panel wr-detail" aria-label="作品详情">
      <header class="wr-head"><div><span class="tag">${STATUS[item.status] || item.status}</span> <span class="tag">${esc(SUBJECTS[item.subject] || item.subject)}</span> <span class="tag">${esc(item.type)}</span>
        <h2>${esc(item.title)}</h2><p class="muted">${esc(item.student_name)} · ${esc(item.classroom_name)} · 提交于 ${time(item.submitted_at)} · ${esc(item.file_name)}（${size(item.file_size)}）</p></div>
        <a class="btn small" href="/api/v1/teacher/works/${encodeURIComponent(item.id)}/content" target="_blank" rel="noopener">新窗口打开</a></header>
      <div class="wr-frame"><iframe src="/api/v1/teacher/works/${encodeURIComponent(item.id)}/content" title="作品预览：${esc(item.title)}" sandbox="allow-scripts allow-popups allow-modals allow-downloads" allow="fullscreen" referrerpolicy="no-referrer"></iframe></div>
      <div class="wr-body">
        <div class="wr-texts"><section data-bundle-panel></section>${block('研究问题', item.question)}${block('方法与证据', item.method)}${block('主要发现', item.findings)}</div>
        <div class="wr-side">${reviewForm(item)}</div>
      </div>
    </section>`;
  }

  function tabsHtml() {
    return TABS.map(([key, label]) => {
      const on = key === state.status, [tone, symbol] = TAB_META[key];
      const tabIcon = icon(symbol).replace('class="icon"', 'class="tg-exp-icon"');
      return `<button type="button" role="tab" class="tg-exp-tab${on ? ' active' : ''}" data-status="${key}" data-tone="${tone}" aria-selected="${on}" aria-label="${label}" title="${label}">${tabIcon}<span class="tg-exp-label"><span><span class="tg-exp-text">${label}</span></span></span><span class="tg-exp-count">${state.counts[key] || 0}</span></button>`;
    }).join('');
  }

  function panelHtml() {
    return (state.error ? `<div class="notice error" role="alert">${esc(state.error)} <button type="button" class="btn small" data-wr-retry>重试</button></div>` : '') +
      `<div class="wr-layout"><section class="panel wr-list" aria-label="作品列表">${state.items.length ? `<ol>${state.items.map(listItem).join('')}</ol>` : `<p class="muted wr-none">${state.status === 'pending' ? '暂时没有待审核的作品。' : '没有这个状态的作品。'}</p>`}</section>${detail(current())}</div>`;
  }

  // 局部刷新：标签和筛选条不重建，只同步选中态、计数与 #wr-panel 内容。
  function syncTabs() {
    content.querySelectorAll('.wr-toolbar [data-status]').forEach(tab => {
      const key = tab.dataset.status, on = key === state.status;
      tab.classList.toggle('active', on);
      tab.setAttribute('aria-selected', String(on));
      const count = tab.querySelector('.tg-exp-count');
      if (count) count.textContent = String(state.counts[key] || 0);
    });
  }

  function markLoading() {
    const panel = content.querySelector('#wr-panel');
    if (!panel) return;
    panel.innerHTML = '<section class="panel wr-detail"><div class="panel-body" aria-busy="true"><div class="skeleton-line" style="width:32%"></div><div class="skeleton-line"></div><div class="skeleton-line"></div></div></section>';
  }

  function bindBundle() {
    bundlePanel?.dispose();bundlePanel=null;const box=content.querySelector('[data-bundle-panel]'),item=current();
    if(box&&item)bundlePanel=attachBundleReview({box,item,api,esc,notify,refresh:()=>load(),setRevision:rev=>{item.revision=rev}});
  }

  function render() {
    if (!alive) return;
    const shell = content.querySelector('.wr-shell');
    if (shell) {
      syncTabs();
      const panel = shell.querySelector('#wr-panel');
      if (panel) panel.innerHTML = panelHtml();
      bindBundle();
      return;
    }
    const rooms = classrooms();
    content.innerHTML = pageHead('STUDENT WORKS', '作业审核智能体', '学生在学生端提交的作品先到这里。通过后，作品和你的点评会公开在官网「作业展示」；退回时学生会看到你的修改意见。') +
      `<div class="wr-shell"><div class="wr-toolbar"><div class="tg-expanding-tabs wr-status-tabs" role="tablist" aria-label="作品状态">${tabsHtml()}</div>
        <select id="wr-class" aria-label="按班级筛选"><option value="">全部班级</option>${rooms.map(c => `<option value="${esc(c.id)}"${c.id === state.classroom ? ' selected' : ''}>${esc(c.name)}</option>`).join('')}</select></div>` +
      `<div id="wr-panel">${panelHtml()}</div></div>`;
    bindBundle();
  }

  async function decide(decision, form) {
    const item = current(); if (!item || state.busy) return;
    if(decision==='approve'&&!bundlePanel?.canApprove())return;
    const data = form ? Object.fromEntries(new FormData(form)) : {};
    const body = {decision, revision: item.revision, highlight: (data.highlight || '').trim(), improve: (data.improve || '').trim(),
      reason: (data.reason || '').trim(), featured: !!data.featured};
    const fail = text => { const box = content.querySelector('#wr-error'); if (box) box.textContent = text; else notify(text, true); };
    if (decision === 'approve' && !body.highlight && !body.improve) return fail('请至少写一句点评：一个亮点，或一个可改进之处。');
    if (decision === 'return' && !body.reason) return fail('退回时请写明需要修改的地方。');
    if (decision === 'hide' && !confirm('撤下后，这件作品会立即从官网「作业展示」消失。确定撤下吗？')) return;
    state.busy = true; render();
    try {
      await api(`/teacher/works/${encodeURIComponent(item.id)}/review`, {method: 'POST', body});
      notify(decision === 'approve' ? '已通过，作品现在展出在「作业展示」。' : decision === 'return' ? '已退回，学生会看到你的修改意见。' : '已撤下展示。');
      state.busy = false; await load(false);
    } catch (error) {
      state.busy = false; render(); fail(error.message || '操作没有成功，请稍后重试');
    }
  }

  function onClick(event) {
    if (!alive) return;
    const tab = event.target.closest('[data-status]'), work = event.target.closest('[data-work]'), retry = event.target.closest('[data-wr-retry]');
    const hide = event.target.closest('[data-decision="hide"]');
    if (tab) { state.status = tab.dataset.status; state.selected = ''; syncTabs(); markLoading(); load(false); }
    else if (work) { state.selected = work.dataset.work; render(); if (matchMedia('(max-width: 900px)').matches) content.querySelector('.wr-detail')?.scrollIntoView({behavior: 'smooth', block: 'start'}); }
    else if (retry) load();
    else if (hide) decide('hide');
  }
  function onSubmit(event) {
    if (!alive || event.target.id !== 'wr-form') return;
    event.preventDefault();
    decide(event.submitter?.dataset.decision || 'approve', event.target);
  }
  function onChange(event) {
    if (alive && event.target.id === 'wr-class') { state.classroom = event.target.value; state.selected = ''; load(false); }
  }

  return {
    async mount() {
      alive = true;
      content.addEventListener('click', onClick); content.addEventListener('submit', onSubmit); content.addEventListener('change', onChange);
      content.innerHTML = pageHead('STUDENT WORKS', '作业审核智能体', '正在读取学生提交的作品…');
      await load();
    },
    leave() {
      if (!alive) return;
      alive = false; epoch++;bundlePanel?.dispose();
      content.removeEventListener('click', onClick); content.removeEventListener('submit', onSubmit); content.removeEventListener('change', onChange);
    },
    async refreshCount() {
      try { const result = await api('/teacher/works?status=pending'); onCount?.(result.counts.pending || 0); } catch {}
    },
  };
}
