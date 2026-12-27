const statusLabels = {new:'未处理',in_progress:'处理中',resolved:'已解决',archived:'已归档'};
const kindLabels = {feedback:'问题与建议',survey:'一分钟问卷'};
const answerLabels = {kind:'反馈类型',area:'使用位置',role:'填写者身份',message:'具体内容',contact:'联系方式',needs:'希望使用的功能',rating:'使用感受（1—5 分）',wish:'最希望改进的事'};
const answerValues = {
  kind:{problem:'遇到问题',idea:'一个建议',like:'喜欢这里'},
  area:{homepage:'官网首页',course:'教案与课件制作',video:'讲解视频',learning:'学生学习与实验',other:'其他'},
  role:{visitor:'先来看看',teacher:'教师',student:'学生',other:'其他'},
  needs:{course:'更轻松地准备课程',lab:'制作可运行的实验',video:'把难点讲得更清楚',learning:'探索新的学习方式'}
};
const dateLabel = value => {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '—' : date.toLocaleString('zh-CN',{hour12:false});
};
function element(tag,text,className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = String(text);
  if (className) node.className = className;
  return node;
}

// This module only mounts after the workspace has verified an administrator.
// Every API request still relies on the server's role, tenant and CSRF checks.
export function initAdminFeedback({container,api}) {
  container.className = 'card admin-feedback';
  container.innerHTML = `<details id="admin-feedback-details">
    <summary><span class="af-heading">意见与反馈 <span class="af-pending" id="af-pending">正在读取…</span></span><span class="af-toggle">查看与处理</span></summary>
    <p class="muted af-description">查看官网提交的问题、建议与问卷；联系方式和内部备注仅管理员可见。</p>
    <form id="af-filters" class="af-filters">
      <label>内容类型<select name="kind"><option value="">全部类型</option><option value="feedback">问题与建议</option><option value="survey">一分钟问卷</option></select></label>
      <label>处理状态<select name="status"><option value="">全部状态</option><option value="new">未处理</option><option value="in_progress">处理中</option><option value="resolved">已解决</option><option value="archived">已归档</option></select></label>
      <label>开始日期（UTC）<input type="date" name="since"></label><label>结束日期（UTC）<input type="date" name="until"></label>
      <button type="submit" class="secondary">筛选</button><button id="af-refresh" type="button" class="secondary">刷新</button>
    </form>
    <p id="af-status" class="muted" role="status" aria-live="polite"></p>
    <p id="af-error" class="af-error" role="alert" hidden></p>
    <div id="af-list" class="scroll" aria-busy="true"></div>
    <div class="af-pagination"><span id="af-page-label"></span><div class="row"><button type="button" class="secondary" id="af-previous" disabled>上一页</button><button type="button" class="secondary" id="af-next" disabled>下一页</button></div></div>
  </details>`;
  const find = selector => container.querySelector(selector);
  const filters = find('#af-filters'), list = find('#af-list'), status = find('#af-status');
  const error = find('#af-error'), pending = find('#af-pending');
  const previous = find('#af-previous'), next = find('#af-next');
  const limit = 20;
  let offset = 0, total = 0, listSequence = 0, detailSequence = 0, saveSequence = 0;
  let applied = new URLSearchParams(), dialogRecord = null;
  let saving = false, conflicted = false;

  const dialog = element('dialog',undefined,'admin-feedback-dialog');
  dialog.setAttribute('aria-labelledby','af-detail-title');
  dialog.innerHTML = `<div class="af-dialog-heading"><div><p class="eyebrow">SMART BUSINESS / FEEDBACK</p><h2 id="af-detail-title">反馈详情</h2></div><button type="button" class="secondary" id="af-detail-close" aria-label="关闭反馈详情">关闭</button></div>
    <div id="af-detail-body"></div>`;
  document.body.append(dialog);
  const detailBody = dialog.querySelector('#af-detail-body');
  dialog.querySelector('#af-detail-close').addEventListener('click',()=>dialog.close());
  dialog.addEventListener('close',()=>{
    detailSequence++;
    saveSequence++;
    dialogRecord = null;
    conflicted = false;
    saving = false;
    detailBody.replaceChildren();
  });

  function showError(message) {
    error.textContent = message || '';
    error.hidden = !message;
  }
  function badge(value) {
    const node = element('span',statusLabels[value] || value,'af-state');
    if (Object.hasOwn(statusLabels,value)) node.dataset.state = value;
    return node;
  }
  function renderList(items) {
    if (!items.length) {list.replaceChildren(element('p','没有符合当前条件的反馈。','empty'));return;}
    const table = element('table');
    const head = element('thead'), heading = element('tr');
    ['提交时间（本机）','类型','内容摘要','状态','操作'].forEach(text=>heading.append(element('th',text)));
    head.append(heading);table.append(head);
    const body = element('tbody');
    items.forEach(item=>{
      const row = element('tr');
      row.append(element('td',dateLabel(item.created_at),'af-time'),element('td',kindLabels[item.kind] || item.kind));
      row.append(element('td',item.summary || '查看详情','af-summary'));
      const state = element('td');state.append(badge(item.status));row.append(state);
      const actions = element('td'), button = element('button','查看与处理','secondary af-open-detail');
      button.type = 'button';
      button.addEventListener('click',()=>openDetail(item.id));
      actions.append(button);row.append(actions);body.append(row);
    });
    table.append(body);list.replaceChildren(table);
  }
  async function load() {
    const sequence = ++listSequence;
    showError('');status.textContent = '正在读取反馈…';list.setAttribute('aria-busy','true');
    previous.disabled = true;next.disabled = true;
    const params = new URLSearchParams(applied);
    params.set('offset',String(offset));params.set('limit',String(limit));
    try {
      const result = await api('/admin/feedback?'+params);
      if (sequence !== listSequence) return;
      total = Number(result.total) || 0;
      pending.textContent = `未处理 ${Number(result.pending_count) || 0}`;
      if (offset && offset >= total) {offset = Math.max(0,Math.floor((total-1)/limit)*limit);return load();}
      renderList(result.items);
      status.textContent = `共 ${total} 条${applied.size ? '（当前筛选）' : ''}。`;
      find('#af-page-label').textContent = total ? `第 ${Math.floor(offset/limit)+1} / ${Math.ceil(total/limit)} 页` : '暂无记录';
      previous.disabled = offset === 0;
      next.disabled = offset + limit >= total;
    } catch (failure) {
      if (sequence !== listSequence) return;
      status.textContent = '读取未完成。';
      showError(failure.message || '读取反馈失败，请点击刷新重试。');
      if (!list.childElementCount) pending.textContent = '暂不可用';
    } finally {if (sequence === listSequence) list.setAttribute('aria-busy','false');}
  }
  filters.addEventListener('submit',event=>{
    event.preventDefault();
    const data = new FormData(filters);
    if (data.get('since') && data.get('until') && data.get('since') > data.get('until')) {
      showError('结束日期不能早于开始日期。');return;
    }
    applied = new URLSearchParams();
    for (const [key,value] of data) if (value) applied.set(key,value);
    offset = 0;load();
  });
  find('#af-refresh').addEventListener('click',()=>load());
  previous.addEventListener('click',()=>{offset = Math.max(0,offset-limit);load();});
  next.addEventListener('click',()=>{offset += limit;load();});

  function renderDetail(record) {
    detailBody.replaceChildren();
    const metadata = element('dl',undefined,'af-metadata');
    [['编号',record.id],['提交时间（本机）',dateLabel(record.created_at)],['类型',kindLabels[record.kind] || record.kind],['语言',record.language === 'en' ? 'English' : '简体中文']].forEach(([label,value])=>{
      metadata.append(element('dt',label),element('dd',value));
    });
    detailBody.append(metadata);
    const answers = element('dl',undefined,'af-answers');
    const fields = record.kind === 'survey' ? ['needs','rating','wish'] : ['kind','area','role','message','contact'];
    fields.forEach(key=>{
      const value = record.answers?.[key];
      const label = item=>answerValues[key]?.[item] || String(item);
      const text = Array.isArray(value) ? value.map(label).join('、') : value ? label(value) : '未填写';
      answers.append(element('dt',answerLabels[key]),element('dd',text));
    });
    detailBody.append(answers);
    const form = element('form',undefined,'af-processing');
    form.innerHTML = `<h3>处理记录</h3><label>处理状态<select name="status" id="af-detail-status"><option value="new">未处理</option><option value="in_progress">处理中</option><option value="resolved">已解决</option><option value="archived">已归档</option></select></label>
      <label>内部备注<textarea name="internal_note" id="af-detail-note" maxlength="2000" rows="4" placeholder="记录排查情况、处理方案或跟进结果"></textarea></label><small class="muted">内部备注仅管理员可见，不会发送给填写者。</small>
      <p id="af-detail-result" role="status" aria-live="polite"></p>
      <div class="row"><button type="submit" id="af-detail-save">保存处理记录</button><button type="button" class="secondary" id="af-detail-reload" hidden>重新读取最新记录</button></div>`;
    const state = form.querySelector('[name="status"]'), note = form.querySelector('[name="internal_note"]');
    state.value = record.status;note.value = record.internal_note || '';
    const result = form.querySelector('#af-detail-result'), save = form.querySelector('#af-detail-save');
    const reload = form.querySelector('#af-detail-reload');
    reload.addEventListener('click',()=>openDetail(record.id));
    form.addEventListener('submit',async event=>{
      event.preventDefault();
      if (saving || conflicted || dialogRecord !== record) return;
      const body = {status:state.value,internal_note:note.value,revision:record.revision};
      const currentSave = ++saveSequence;
      saving = true;save.disabled = true;state.disabled = true;note.disabled = true;
      result.className = 'muted';result.textContent = '正在保存…';
      try {
        const updated = await api('/admin/feedback/'+encodeURIComponent(record.id),{method:'PUT',body});
        if (dialog.open && dialogRecord === record && form.isConnected) {
          dialogRecord = updated;renderDetail(updated);
          detailBody.querySelector('#af-detail-result').textContent = '处理记录已保存。';
        }
        await load();
      } catch (failure) {
        if (!dialog.open || dialogRecord !== record || !form.isConnected) return;
        conflicted = failure.status === 409;
        result.className = 'af-error';
        result.textContent = conflicted ? '此记录已由其他操作更新，当前编辑尚未保存。请先复制需要保留的备注，再重新读取最新记录；重新读取会替换当前编辑。' : failure.message || '保存未完成，请重试。';
        reload.hidden = !conflicted;
      } finally {
        if (currentSave === saveSequence) {
          saving = false;
          if (form.isConnected) {save.disabled = conflicted;state.disabled = false;note.disabled = false;}
        }
      }
    });
    detailBody.append(form);
  }
  async function openDetail(id) {
    if (saving) return;
    const sequence = ++detailSequence;
    dialogRecord = null;conflicted = false;
    detailBody.replaceChildren(element('p','正在读取反馈详情…','muted'));
    if (!dialog.open) dialog.showModal();
    try {
      const record = await api('/admin/feedback/'+encodeURIComponent(id));
      if (sequence !== detailSequence || !dialog.open) return;
      dialogRecord = record;renderDetail(record);
    } catch (failure) {
      if (sequence !== detailSequence || !dialog.open) return;
      detailBody.replaceChildren(element('p',failure.message || '读取详情失败，请关闭后重试。','af-error'));
    }
  }
  load();
}
