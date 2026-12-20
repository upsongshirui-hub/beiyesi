import {initPasswordVisibility} from './password-visibility.js';
import {BRAND} from './brand.js?v=20261031-bayes-phase1';
import {initAdminFeedback} from './admin-feedback.js?v=20261118-site-feedback';
import {wordReadinessMessage} from './word-authoring.js?v=20261208-word-readiness';

document.title = `${BRAND.name} ${BRAND.english} · 管理控制台`;
const portalLogin = '/admin/login';

let identity = null;
let preview = null;
let memberLoadSequence = 0;
let activeSection = 'overview';
let activeMemberTab = 'list';
let activeApiTab = 'core_llm';
let apiSettingsCache = null;

const SECTION_META = {
  overview: {title: '平台管理工作台', subtitle: '集中查看账号态势、官网反馈、平台接口就绪状态与近期操作记录。'},
  members: {title: '账号与名单管理', subtitle: '创建教师与学生账号、批量导入花名册、签发一次性激活码与管理状态。'},
  apis: {title: '平台 API 配置中心', subtitle: '统一调节课程生成模型、AI 助教与学苑对话、语音合成 TTS 与视觉媒体的全部外部接口。'},
  feedback: {title: '官网意见与反馈', subtitle: '查看并处理来自官网「问卷与反馈」的问题报告与改进建议。'},
  audit: {title: '系统操作审计', subtitle: '追踪账号创建、状态变更、密码修改与平台 API 配置更新记录。'},
};

const labels = {
  admin: '管理员', teacher: '教师', student: '学生',
  pending: '待激活', active: '正常', disabled: '停用',
  new: '待创建', existing: '已存在', created: '已创建', error: '有错误',
  approved: '已批准', rejected: '已拒绝', cancelled: '已取消',
};
const actionLabels = {
  'auth.login': '登录',
  'auth.logout': '退出登录',
  'auth.activated': '账号激活',
  'auth.password_changed': '修改密码',
  'teacher.created': '创建教师',
  'student.created': '创建学生',
  'activation.issued': '签发激活码',
  'member.status_changed': '变更账号状态',
  'admin.initialized': '初始化管理员',
  'platform_api.updated': '修改平台 API 配置',
};

const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
}[c]));
const message = document.querySelector('#message');
const content = document.querySelector('#content');
const sidebar = document.querySelector('#admin-sidebar');

function notify(text, error = false) {
  message.textContent = text;
  message.className = 'notice' + (error ? ' error' : '');
  message.scrollIntoView({block: 'nearest'});
}

function clearNotify() {
  message.textContent = '';
  message.className = 'notice hidden';
}

async function api(path, {body, method = 'GET', key} = {}) {
  const headers = {'X-Jinke-Portal': 'admin'};
  if (body && !(body instanceof FormData)) headers['Content-Type'] = 'application/json';
  if (method !== 'GET') {
    headers['X-CSRF-Token'] = identity?.csrf_token || '';
    headers['Idempotency-Key'] = key || crypto.randomUUID();
  }
  const response = await fetch('/api/v1' + path, {
    method,
    credentials: 'same-origin',
    headers,
    body: body instanceof FormData ? body : body ? JSON.stringify(body) : undefined,
  });
  const result = await response.json();
  if (response.status === 401) {
    location.assign(portalLogin);
    throw new Error('登录已失效。');
  }
  if (!response.ok) {
    throw Object.assign(new Error(result.message || '操作未完成，请重试。'), {
      status: response.status,
      code: result.code,
    });
  }
  return result;
}

function modal(title, html) {
  document.querySelector('#dialog-title').textContent = title;
  document.querySelector('#dialog-body').innerHTML = html;
  initPasswordVisibility(document.querySelector('#dialog-body'));
  document.querySelector('#dialog').showModal();
}

document.querySelector('#dialog-close').onclick = () => {
  document.querySelector('#dialog').close();
  document.querySelector('#dialog-body').textContent = '';
};
document.querySelector('#dialog').addEventListener('close', () => {
  if (!document.querySelector('#dialog').open) document.querySelector('#dialog-body').textContent = '';
});

async function copyActivationCode(code, button, status) {
  button.disabled = true;
  status.textContent = '';
  try {
    try {
      if (!navigator.clipboard?.writeText) throw new Error('Clipboard unavailable');
      await navigator.clipboard.writeText(code);
    } catch {
      const dialog = document.querySelector('#dialog');
      if (!dialog.open || !button.isConnected) throw new Error('Dialog closed');
      const field = document.createElement('textarea');
      field.value = code;
      field.readOnly = true;
      field.setAttribute('aria-label', '待复制的激活码');
      Object.assign(field.style, {position: 'fixed', left: '0', top: '0', width: '1px', height: '1px', opacity: '0'});
      dialog.appendChild(field);
      try {
        field.focus({preventScroll: true});
        field.select();
        field.setSelectionRange(0, code.length);
        if (!document.execCommand('copy')) throw new Error('Copy rejected');
      } finally {
        field.remove();
        if (button.isConnected) button.focus({preventScroll: true});
      }
    }
    status.textContent = '已复制';
  } catch {
    status.textContent = '自动复制未成功，请选中上方激活码原文后复制。';
  } finally {
    button.disabled = false;
  }
}

document.querySelector('#logout').onclick = async () => {
  try {
    await api('/auth/logout', {method: 'POST', body: {}});
    location.assign(portalLogin);
  } catch (e) {
    notify(e.message, true);
  }
};

document.querySelector('#password-change').onclick = () => {
  modal('修改密码', `<form id="password-form" class="stack">
    <div class="password-field"><label for="current-password">当前密码</label><input id="current-password" name="current_password" type="password" autocomplete="current-password" required></div>
    <div class="password-field"><label for="new-password">新密码</label><input id="new-password" name="new_password" type="password" autocomplete="new-password" minlength="8" maxlength="128" required></div>
    <small>至少 8 位，包含英文字母和数字。修改后需要重新登录。</small>
    <button type="submit">保存密码</button>
    <p id="password-error" role="alert"></p>
  </form>`);
  document.querySelector('#password-form').onsubmit = async e => {
    e.preventDefault();
    const button = e.target.querySelector('button[type="submit"]');
    button.disabled = true;
    try {
      await api('/auth/change-password', {method: 'POST', body: Object.fromEntries(new FormData(e.target))});
      location.assign(portalLogin);
    } catch (err) {
      document.querySelector('#password-error').textContent = err.message;
      button.disabled = false;
    }
  };
};

// ---------------- Navigation & Section Shell ----------------
function renderSidebar() {
  sidebar.innerHTML = `
    <span class="side-group-title">工作台分区</span>
    <button type="button" class="side-nav-btn" data-nav="overview"><span>总览工作台</span></button>
    <button type="button" class="side-nav-btn" data-nav="members"><span>账号与名单</span><span class="side-pill" id="nav-pill-members">—</span></button>
    <button type="button" class="side-nav-btn" data-nav="apis"><span>平台 API 配置</span><span class="side-pill" id="nav-pill-apis">—</span></button>
    <button type="button" class="side-nav-btn" data-nav="feedback"><span>意见与反馈</span><span class="side-pill" id="nav-pill-feedback">—</span></button>
    <button type="button" class="side-nav-btn" data-nav="audit"><span>操作审计</span></button>
    <div class="side-divider" aria-hidden="true"></div>
    <a class="side-nav-link" href="/admin/academy"><span>学苑内容管理</span><span aria-hidden="true">↗</span></a>
  `;
  sidebar.querySelectorAll('[data-nav]').forEach(btn => {
    btn.addEventListener('click', () => switchSection(btn.dataset.nav));
  });
}

function switchSection(section, {fromHash = false} = {}) {
  if (!SECTION_META[section]) section = 'overview';
  activeSection = section;
  clearNotify();
  document.querySelector('#title').textContent = SECTION_META[section].title;
  document.querySelector('#subtitle').textContent = SECTION_META[section].subtitle;
  sidebar.querySelectorAll('[data-nav]').forEach(btn => {
    const on = btn.dataset.nav === section;
    btn.classList.toggle('is-active', on);
    btn.setAttribute('aria-current', on ? 'page' : 'false');
  });
  document.querySelectorAll('.admin-section').forEach(sec => {
    sec.hidden = sec.dataset.section !== section;
  });
  if (section === 'apis') {
    const panel = document.querySelector('#word-readiness-status');
    if (panel) void refreshWordReadiness(panel);
  }
  if (section === 'feedback') {
    const details = document.querySelector('#admin-feedback-details');
    if (details) details.open = true;
  }
  if (!fromHash && location.hash !== '#' + section) {
    history.replaceState(null, '', '#' + section);
  }
}

function buildWorkspaceSkeleton() {
  content.innerHTML = `
    <section class="admin-section" data-section="overview">
      <div class="kpi-grid" id="overview-kpis">
        <article class="kpi-card"><span class="kpi-label">平台账号总数</span><strong class="kpi-value" id="kpi-members">—</strong><span class="kpi-meta" id="kpi-members-meta">加载中…</span></article>
        <article class="kpi-card"><span class="kpi-label">待激活账号</span><strong class="kpi-value" id="kpi-pending">—</strong><span class="kpi-meta">需签发一次性激活码</span></article>
        <article class="kpi-card"><span class="kpi-label">API 配置状态</span><strong class="kpi-value" id="kpi-apis">—</strong><span class="kpi-meta" id="kpi-apis-meta">核心模型 / 助教 / 语音 / 媒体</span></article>
        <article class="kpi-card"><span class="kpi-label">未处理官网反馈</span><strong class="kpi-value" id="kpi-feedback">—</strong><span class="kpi-meta">来自官网意见与一分钟问卷</span></article>
      </div>
      <div class="quick-grid">
        <button type="button" class="quick-card" data-jump="members:create"><strong>＋ 新建与批量导入账号</strong><span>创建教师/学生账号或上传 Excel 花名册</span></button>
        <button type="button" class="quick-card" data-jump="apis"><strong>⚙ 调整全站 API 服务</strong><span>统一管理大模型、助教、TTS 与视觉 OCR</span></button>
        <button type="button" class="quick-card" data-jump="feedback"><strong>✉ 处理官网反馈与问卷</strong><span>查看问题报告、填写内部备注并更新状态</span></button>
        <a class="quick-card" href="/admin/academy"><strong>🏛 进入学苑内容管理 ↗</strong><span>管理学者档案、经典原著书架与知识图谱</span></a>
      </div>
      <section class="card">
        <div class="row between"><h2>近期操作动态</h2><button type="button" class="secondary" data-jump="audit">查看全部日志</button></div>
        <div class="scroll" id="overview-audit-preview"><p class="muted">正在读取近期记录…</p></div>
      </section>
    </section>

    <section class="admin-section" data-section="members" hidden>
      <div class="subtabs" role="tablist" aria-label="账号管理子页">
        <button type="button" class="subtab" role="tab" data-member-tab="list" aria-selected="true">账号列表</button>
        <button type="button" class="subtab" role="tab" data-member-tab="create" aria-selected="false">新建账号与批量导入</button>
      </div>
      <div data-member-pane="list">
        <section class="card">
          <div class="row between"><h2>账号列表</h2><button id="refresh-members" class="secondary" type="button">刷新列表</button></div>
          <div class="member-filters">
            <label>搜索<input id="member-q" maxlength="80" placeholder="姓名、账号或学号"></label>
            <label>身份<select id="member-role"><option value="">全部身份</option><option value="teacher">教师</option><option value="student">学生</option><option value="admin">管理员</option></select></label>
            <label>状态<select id="member-status"><option value="">全部状态</option><option value="active">正常</option><option value="pending">待激活</option><option value="disabled">停用</option></select></label>
            <button id="member-filter" class="secondary" type="button">筛选</button>
          </div>
          <p id="member-summary" class="muted" role="status"></p>
          <div class="scroll" id="members"></div>
        </section>
      </div>
      <div data-member-pane="create" hidden>
        <div class="grid admin-create-grid">
          <section class="card"><h2>创建教师账号</h2><form id="teacher-form" class="stack"><label>教师账号<input name="login_name" pattern="[A-Za-z0-9_.-]+" maxlength="64" required placeholder="例如 teacher.wang"></label><label>姓名<input name="display_name" maxlength="100" required></label><button>创建账号</button></form></section>
          <section class="card"><h2>创建学生账号</h2><form id="student-form" class="stack"><label>学号<input name="student_number" pattern="[A-Za-z0-9_.-]{2,64}" maxlength="64" required placeholder="例如 001001"></label><label>姓名<input name="display_name" maxlength="100" required></label><button>创建学生账号</button></form><p class="aside-note">创建后仍需在账号列表中签发一次性激活码，学生不能自行注册。</p></section>
          <section class="card"><h2>导入学生名单（Excel）</h2><p class="muted">上传 Excel 文件（.xlsx），两列：学号、姓名。学号请使用文本格式，以保留开头的 0。</p><form id="roster-form" class="stack"><label>Excel 文件<input type="file" name="file" accept=".xlsx" required></label><div class="row"><button>检查名单</button><button id="template" type="button" class="secondary">下载 Excel 模板</button></div></form><p class="aside-note">先检查预览，再确认创建账号。学生由管理员导入或审核开通；使用教师发放的有效班级码加入课堂。</p></section>
        </div>
        <section class="card hidden" id="preview-card"><h2>导入预览</h2><p id="preview-summary"></p><div class="scroll" id="preview-table"></div><div class="row" style="margin-top:16px"><button id="commit">确认导入有效行</button><small>错误行将跳过，已存在的账号不会被覆盖。</small></div></section>
      </div>
    </section>

    <section class="admin-section" data-section="apis" hidden>
      <div id="api-hub"><div class="card"><div class="loading-state"><span class="loading-dot"></span>正在读取全站 API 配置…</div></div></div>
    </section>

    <section class="admin-section" data-section="feedback" hidden>
      <div id="admin-feedback-card"></div>
    </section>

    <section class="admin-section" data-section="audit" hidden>
      <section class="card" id="audit-card">
        <div class="row between"><h2>最近操作记录</h2><button id="refresh-audit" class="secondary" type="button">刷新记录</button></div>
        <div class="scroll" id="audit-logs"></div>
      </section>
    </section>
  `;

  content.querySelectorAll('[data-jump]').forEach(el => {
    el.addEventListener('click', () => {
      const [sec, sub] = el.dataset.jump.split(':');
      switchSection(sec);
      if (sec === 'members' && sub) setMemberTab(sub);
    });
  });

  content.querySelectorAll('[data-member-tab]').forEach(btn => {
    btn.addEventListener('click', () => setMemberTab(btn.dataset.memberTab));
  });
}

function setMemberTab(tab) {
  activeMemberTab = tab === 'create' ? 'create' : 'list';
  content.querySelectorAll('[data-member-tab]').forEach(btn => {
    btn.setAttribute('aria-selected', String(btn.dataset.memberTab === activeMemberTab));
  });
  content.querySelectorAll('[data-member-pane]').forEach(pane => {
    pane.hidden = pane.dataset.memberPane !== activeMemberTab;
  });
}

// ---------------- Members & Audit ----------------
function bindMemberEvents() {
  document.querySelector('#template').onclick = async () => {
    try {
      const response = await fetch('/api/v1/admin/student-roster-template', {
        credentials: 'same-origin',
        headers: {'X-Jinke-Portal': 'admin'},
      });
      if (!response.ok) throw new Error('模板下载失败，请重新登录后重试。');
      const url = URL.createObjectURL(await response.blob());
      const a = document.createElement('a');
      a.href = url;
      a.download = '学生名单模板.xlsx';
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (error) {
      notify(error.message, true);
    }
  };
  document.querySelector('#teacher-form').onsubmit = async e => {
    e.preventDefault();
    const b = e.target.querySelector('button');
    b.disabled = true;
    try {
      await api('/admin/teachers', {method: 'POST', body: Object.fromEntries(new FormData(e.target))});
      e.target.reset();
      notify('教师账号已创建。请在账号列表中签发激活码。');
      await loadMembers();
      await loadAuditLogs();
    } catch (err) {
      notify(err.message, true);
    } finally {
      b.disabled = false;
    }
  };
  document.querySelector('#student-form').onsubmit = async e => {
    e.preventDefault();
    const b = e.target.querySelector('button');
    b.disabled = true;
    try {
      await api('/admin/students', {method: 'POST', body: Object.fromEntries(new FormData(e.target))});
      e.target.reset();
      notify('学生账号已创建。请在账号列表中签发激活码。');
      await loadMembers();
      await loadAuditLogs();
    } catch (err) {
      notify(err.message, true);
    } finally {
      b.disabled = false;
    }
  };
  document.querySelector('#roster-form').onsubmit = async e => {
    e.preventDefault();
    const b = e.target.querySelector('button');
    b.disabled = true;
    try {
      preview = await api('/student-roster-imports', {method: 'POST', body: new FormData(e.target)});
      renderPreview();
    } catch (err) {
      notify(err.message, true);
    } finally {
      b.disabled = false;
    }
  };
  document.querySelector('#commit').onclick = async e => {
    e.target.disabled = true;
    try {
      preview = await api('/student-roster-imports/' + preview.import_id + '/commit', {
        method: 'POST',
        body: {preview_sha256: preview.preview_sha256},
      });
      renderPreview();
      await loadMembers();
      notify('名单处理完成。请为新账号签发激活码，线下交给对应学生。');
    } catch (err) {
      notify(err.message, true);
      e.target.disabled = false;
    }
  };
  document.querySelector('#refresh-members').onclick = () => loadMembers().catch(e => notify(e.message, true));
  document.querySelector('#refresh-audit').onclick = () => loadAuditLogs().catch(e => notify(e.message, true));
  document.querySelector('#member-filter').onclick = () => loadMembers().catch(e => notify(e.message, true));
  document.querySelector('#member-role').onchange = () => loadMembers().catch(e => notify(e.message, true));
  document.querySelector('#member-status').onchange = () => loadMembers().catch(e => notify(e.message, true));
  document.querySelector('#member-q').addEventListener('keydown', event => {
    if (event.key === 'Enter') {
      event.preventDefault();
      loadMembers().catch(e => notify(e.message, true));
    }
  });
}

function renderPreview() {
  document.querySelector('#preview-card').classList.remove('hidden');
  document.querySelector('#preview-summary').textContent = Object.entries(preview.summary).map(([s, n]) => (labels[s] || s) + ' ' + n + ' 人').join(' · ');
  const errors = {
    DUPLICATE_STUDENT_NUMBER: '本文件内学号重复',
    STUDENT_NUMBER_MUST_BE_TEXT: '学号必须是文本格式',
    INVALID_ROW: '学号或姓名格式错误',
    COLUMN_COUNT: '列数不正确',
    IDENTITY_CONFLICT: '学号与已有身份冲突',
    LOGIN_NAME_CONFLICT: '账号名称已被占用',
    ACCOUNT_DISABLED: '账号已停用',
  };
  document.querySelector('#preview-table').innerHTML = `<table><thead><tr><th>行</th><th>学号</th><th>姓名</th><th>检查结果</th></tr></thead><tbody>${preview.rows.map(r => `<tr><td>${r.row_no}</td><td>${esc(r.student_number)}</td><td>${esc(r.display_name)}</td><td>${esc(r.error_code ? (errors[r.error_code] || r.error_code) : (labels[r.validation_status] || r.validation_status))}</td></tr>`).join('')}</tbody></table>`;
  document.querySelector('#commit').disabled = preview.status !== 'preview_ready' || !(preview.summary.new || preview.summary.existing);
}

async function loadMembers() {
  const sequence = ++memberLoadSequence;
  const params = new URLSearchParams();
  const q = document.querySelector('#member-q')?.value.trim() || '';
  const role = document.querySelector('#member-role')?.value || '';
  const status = document.querySelector('#member-status')?.value || '';
  if (q) params.set('q', q);
  if (role) params.set('role', role);
  if (status) params.set('status', status);
  const query = params.toString();
  const result = await api('/admin/members' + (query ? '?' + query : ''));
  if (sequence !== memberLoadSequence) return;

  if (!query) {
    const items = result.items || [];
    const teachers = items.filter(m => m.role === 'teacher').length;
    const students = items.filter(m => m.role === 'student').length;
    const pendingCount = items.filter(m => m.status === 'pending').length;
    document.querySelector('#kpi-members').textContent = String(items.length);
    document.querySelector('#kpi-members-meta').textContent = `教师 ${teachers} · 学生 ${students}`;
    document.querySelector('#kpi-pending').textContent = String(pendingCount);
    document.querySelector('#nav-pill-members').textContent = String(items.length);
  }

  document.querySelector('#member-summary').textContent = `共 ${result.items.length} 个账号${query ? '（当前筛选）' : ''}`;
  const rows = result.items.map(m => {
    const activation = m.role !== 'admin' && m.status !== 'disabled'
      ? `<button class="secondary" data-activate="${esc(m.id)}" data-name="${esc(m.display_name)}" data-login="${esc(m.login_name)}">${m.status === 'active' ? '重置激活码' : '签发激活码'}</button>`
      : '';
    const toggle = m.role !== 'admin'
      ? `<button class="secondary" data-toggle="${esc(m.id)}" data-name="${esc(m.display_name)}" data-login="${esc(m.login_name)}" data-next="${m.status === 'disabled' ? 'active' : 'disabled'}">${m.status === 'disabled' ? '启用' : '停用'}</button>`
      : '';
    return `<tr><td>${esc(m.display_name)}</td><td>${esc(m.login_name)}</td><td>${labels[m.role]}</td><td><span class="tag">${labels[m.status] || esc(m.status)}</span></td><td><div class="row">${activation}${toggle || (!activation ? '—' : '')}</div></td></tr>`;
  }).join('');
  document.querySelector('#members').innerHTML = `<table><thead><tr><th>姓名</th><th>账号</th><th>身份</th><th>状态</th><th>账号操作</th></tr></thead><tbody>${rows || '<tr><td colspan="5">没有符合当前条件的账号。</td></tr>'}</tbody></table>`;

  document.querySelectorAll('[data-activate]').forEach(b => b.onclick = () => {
    modal('签发一次性激活码', `<p>为 ${esc(b.dataset.name)}（${esc(b.dataset.login)}）签发新码。</p><p class="muted">新码会使旧码失效，并退出该账号已有登录。请只在线下交给本人。</p><button id="issue-code">确认签发</button><p id="issue-error" role="alert"></p>`);
    document.querySelector('#issue-code').onclick = async e => {
      const issueButton = e.currentTarget, issueError = document.querySelector('#issue-error');
      issueButton.disabled = true;
      try {
        const result = await api('/admin/members/' + b.dataset.activate + '/activation', {method: 'POST', body: {}});
        if (!issueButton.isConnected || !document.querySelector('#dialog').open) {
          notify('激活码已签发，但签发窗口已关闭。请重新签发后保存新码。');
          await loadMembers();
          return;
        }
        const code = typeof result.activation_code === 'string' ? result.activation_code : '';
        document.querySelector('#dialog-body').innerHTML = `<p>账号：<strong>${esc(b.dataset.login)}</strong></p><p>一次性激活码：</p><div id="activation-code" class="credential">${esc(code || '此请求已处理。如未保存，请重新签发。')}</div><div class="row" style="margin:12px 0"><button id="copy-activation-code" type="button" class="secondary"${code ? '' : ' disabled'}>复制激活码</button><span id="copy-activation-status" class="muted" role="status" aria-live="polite"></span></div><p class="muted">有效期至 ${esc(result.expires_at ? new Date(result.expires_at).toLocaleString() : '—')}。此码只在本次显示。</p><p>请让本人在登录页选择“激活已有账号”，设置自己的密码。</p>`;
        const copyButton = document.querySelector('#copy-activation-code'), copyStatus = document.querySelector('#copy-activation-status');
        if (code) copyButton.onclick = () => copyActivationCode(code, copyButton, copyStatus);
        await loadMembers();
      } catch (err) {
        if (issueError.isConnected) issueError.textContent = err.message;
        else notify(err.message, true);
        issueButton.disabled = false;
      }
    };
  });

  document.querySelectorAll('[data-toggle]').forEach(b => b.onclick = () => {
    const disabling = b.dataset.next === 'disabled';
    modal(disabling ? '停用账号' : '启用账号', `<p>确认${disabling ? '停用' : '启用'} ${esc(b.dataset.name)}（${esc(b.dataset.login)}）？</p><p class="muted">${disabling ? '停用后，该账号现有会话会立即失效，不能继续登录。' : '启用后，已设置密码的账号可重新登录；待激活账号仍需先激活。'}</p><button id="status-confirm">确认${disabling ? '停用' : '启用'}</button><p id="status-error" role="alert"></p>`);
    document.querySelector('#status-confirm').onclick = async e => {
      e.target.disabled = true;
      try {
        const updated = await api('/admin/members/' + b.dataset.toggle + '/status', {method: 'POST', body: {status: b.dataset.next}});
        document.querySelector('#dialog').close();
        notify(updated.status === 'pending' ? '账号已启用，仍需先激活。' : `账号已${disabling ? '停用' : '启用'}。`);
        await loadMembers();
        await loadAuditLogs();
      } catch (err) {
        document.querySelector('#status-error').textContent = err.message;
        e.target.disabled = false;
      }
    };
  });
}

async function loadAuditLogs() {
  const host = document.querySelector('#audit-logs');
  const previewHost = document.querySelector('#overview-audit-preview');
  if (!host) return;
  const result = await api('/admin/audit-logs');
  const renderTable = items => items.length
    ? `<table><thead><tr><th>时间</th><th>操作</th><th>操作人</th><th>对象</th></tr></thead><tbody>${items.map(item => `<tr><td>${esc(new Date(item.created_at).toLocaleString('zh-CN'))}</td><td>${esc(actionLabels[item.action] || item.action)}</td><td>${esc(item.actor_name || '系统')}</td><td>${esc(item.target_type)}</td></tr>`).join('')}</tbody></table>`
    : '<p class="muted">还没有账号或管理员操作记录。</p>';
  host.innerHTML = renderTable(result.items);
  if (previewHost) previewHost.innerHTML = renderTable(result.items.slice(0, 6));
}

// ---------------- Platform All-API Configuration Hub ----------------
function secretPlaceholder(masked, fallback = '输入新的 API Key / Secret') {
  return masked?.set ? `已保存（${masked.hint}），留空保持不变` : fallback;
}

function secretFieldHtml({name, label, masked, clearKey, placeholder}) {
  return `
    <div>
      <label>${esc(label)}
        <input type="password" name="${esc(name)}" value="" autocomplete="new-password" spellcheck="false" data-lpignore="true" readonly data-no-autofill placeholder="${esc(secretPlaceholder(masked, placeholder))}" maxlength="500">
      </label>
      ${masked?.set && clearKey ? `<label class="api-clear-label"><input type="checkbox" data-clear-key="${esc(clearKey)}">清空已保存密钥</label>` : ''}
    </div>`;
}

function renderStatusPill(ok, warnText = '待配置') {
  return ok
    ? '<span class="status-pill is-ok">已就绪</span>'
    : `<span class="status-pill is-warn">${esc(warnText)}</span>`;
}

async function refreshWordReadiness(panel) {
  const button = panel.querySelector('[data-check-word-readiness]');
  const message = panel.querySelector('[data-word-readiness-message]');
  const title = panel.querySelector('[data-word-readiness-title]');
  if (button.disabled) return;
  button.disabled = true;
  panel.classList.remove('is-ok', 'is-warn');
  title.textContent = 'Word 教案制作 · 正在检查';
  message.textContent = '正在检查教师端所需的完整制作环境。';
  try {
    const capability = await api('/word-authoring/capabilities');
    const ready = capability?.ready === true;
    panel.classList.add(ready ? 'is-ok' : 'is-warn');
    title.textContent = ready ? 'Word 教案制作 · 本地依赖已就绪' : 'Word 教案制作 · 待修复';
    message.textContent = wordReadinessMessage(capability);
  } catch (error) {
    panel.classList.add('is-warn');
    title.textContent = 'Word 教案制作 · 检查失败';
    message.textContent = '暂时无法检查制作环境：' + error.message;
  } finally {
    button.disabled = false;
  }
}

function renderCoreTab(data) {
  const c = data.core_llm;
  const options = c.transports.map(item => `<option value="${esc(item.value)}"${item.value === c.transport ? ' selected' : ''}>${esc(item.label)}</option>`).join('');
  const apiMode = c.transport === 'api';
  return `
    <div class="card">
      <div class="api-banner ${c.status_level === 'ok' ? 'is-ok' : 'is-warn'}" role="status">${esc(c.status_message)}</div>
      <div id="word-readiness-status" class="api-banner" role="status">
        <div class="row" style="justify-content:space-between">
          <strong data-word-readiness-title>Word 教案制作 · 尚未检查</strong>
          <button type="button" class="secondary" data-check-word-readiness>刷新制作状态</button>
        </div>
        <p data-word-readiness-message style="margin:8px 0 0">检查教师端制作所需的模型配置和工具依赖。</p>
      </div>
      <form id="api-form-core_llm" class="stack" autocomplete="off">
        <div class="api-field-row">
          <label>核心运行通道
            <select name="transport" id="core-transport-select">${options}</select>
          </label>
          <label>单次模型调用超时（秒）
            <input type="number" name="request_timeout_seconds" min="30" max="3600" value="${esc(c.request_timeout_seconds)}" required>
          </label>
        </div>
        <p class="muted" style="margin:0">${esc(c.transport_note)}${!apiMode ? ' 当前为非直连模式，下方 OpenAI / DeepSeek 直连参数可预先备填，切回「OpenAI 兼容 API」通道后即启用。' : ''}</p>
        <div class="api-domain-grid">
          <div class="api-subcard">
            <div class="api-subcard-head"><h3>文本设计与主模型（OpenAI 兼容）</h3>${renderStatusPill(Boolean(c.openai_api_key?.set && c.gpt_model), apiMode ? '待填写' : '备用')}</div>
            <label>服务地址（OPENAI_BASE_URL）<input name="cfg_openai_base_url" value="${esc(c.openai_base_url)}" autocomplete="off" readonly data-no-autofill placeholder="https://dashscope.aliyuncs.com/compatible-mode/v1" maxlength="500"></label>
            <label>主模型名（GPT_MODEL）<input name="cfg_gpt_model" value="${esc(c.gpt_model)}" autocomplete="off" spellcheck="false" data-lpignore="true" readonly data-no-autofill placeholder="例如 qwen-plus / deepseek-v4-pro" maxlength="200"></label>
            ${secretFieldHtml({name: 'cfg_openai_secret', label: '主模型密钥（OPENAI_API_KEY）', masked: c.openai_api_key, clearKey: 'OPENAI_API_KEY'})}
            <div class="row"><button type="button" class="secondary" data-test-api="core_openai">测试主模型连接</button><span class="api-test-msg" data-test-msg="core_openai"></span></div>
          </div>
          <div class="api-subcard">
            <div class="api-subcard-head"><h3>互动课件实现模型（DeepSeek / 兼容端点）</h3>${renderStatusPill(Boolean(c.deepseek_api_key?.set && c.deepseek_model), apiMode ? '待填写' : '备用')}</div>
            <label>服务地址（DEEPSEEK_BASE_URL）<input name="cfg_deepseek_base_url" value="${esc(c.deepseek_base_url)}" autocomplete="off" readonly data-no-autofill placeholder="https://api.deepseek.com/v1" maxlength="500"></label>
            <label>模型名（DEEPSEEK_MODEL）<input name="cfg_deepseek_model" value="${esc(c.deepseek_model)}" autocomplete="off" spellcheck="false" data-lpignore="true" readonly data-no-autofill placeholder="例如 deepseek-v4-flash / deepseek-chat" maxlength="200"></label>
            ${secretFieldHtml({name: 'cfg_deepseek_secret', label: '实现模型密钥（DEEPSEEK_API_KEY）', masked: c.deepseek_api_key, clearKey: 'DEEPSEEK_API_KEY'})}
            <div class="row"><button type="button" class="secondary" data-test-api="core_deepseek">测试实现模型连接</button><span class="api-test-msg" data-test-msg="core_deepseek"></span></div>
          </div>
        </div>
        <div class="api-footer-bar">
          <span class="api-env-path">保存位置：${esc(data.summary.env_file)}</span>
          <button type="submit">保存核心模型配置</button>
        </div>
      </form>
    </div>`;
}

function renderTutorTab(data) {
  const t = data.tutor_llm;
  const activeHtml = t.active_providers.length
    ? t.active_providers.map(name => `<span class="chain-tag">${esc(name)}</span>`).join('')
    : '<span class="status-pill is-warn">暂无可用提供方（学生端 AI 助教 / 学苑对话不可用）</span>';
  return `
    <div class="card">
      <div class="api-banner ${t.ready ? 'is-ok' : 'is-warn'}" role="status">
        ${t.ready ? `AI 助教与学苑对话已就绪，按优先级自动容灾切换（当前生效 ${t.active_providers.length} 家）。` : '当前未配置任何可用的 AI 助教大模型密钥，请至少填写以下任意一家模型接口。'}
      </div>
      <div class="row" style="margin-bottom:16px"><span class="muted" style="font-size:13px">当前生效模型链：</span><div class="active-chain">${activeHtml}</div></div>
      <form id="api-form-tutor_llm" class="stack" autocomplete="off">
        <div class="api-field-row">
          <label>调度优先级（逗号分隔）<input name="providers_order" value="${esc(t.providers_order)}" autocomplete="off" maxlength="240"></label>
          <label>单次模型超时（秒）<input type="number" step="1" min="5" max="300" name="llm_timeout" value="${esc(t.llm_timeout)}" required></label>
        </div>
        <label class="checkbox-inline"><input type="checkbox" name="review_enabled"${t.review_enabled ? ' checked' : ''}>启用助教回答边界二次审查（提升课件口径一致性）</label>
        <div class="api-domain-grid">
          <div class="api-subcard">
            <div class="api-subcard-head"><h3>自定义 OpenAI 兼容端点</h3>${renderStatusPill(Boolean(t.custom_base_url && t.custom_model), '未启用')}</div>
            <label>服务地址（AI_ZHUJIAO_LLM_BASE_URL）<input name="custom_base_url" value="${esc(t.custom_base_url)}" autocomplete="off" readonly data-no-autofill maxlength="500"></label>
            <label>模型名（AI_ZHUJIAO_LLM_MODEL）<input name="custom_model" value="${esc(t.custom_model)}" autocomplete="off" readonly data-no-autofill maxlength="200"></label>
            ${secretFieldHtml({name: 'custom_api_key', label: '密钥（AI_ZHUJIAO_LLM_API_KEY）', masked: t.custom_api_key, clearKey: 'AI_ZHUJIAO_LLM_API_KEY'})}
            <div class="row"><button type="button" class="secondary" data-test-api="tutor_custom">测试连接</button><span class="api-test-msg" data-test-msg="tutor_custom"></span></div>
          </div>
          <div class="api-subcard">
            <div class="api-subcard-head"><h3>阿里云百炼 / 通义千问</h3>${renderStatusPill(Boolean(t.dashscope_api_key?.set), '未启用')}</div>
            <label>模型名（AI_ZHUJIAO_QWEN_MODEL）<input name="qwen_model" value="${esc(t.qwen_model)}" autocomplete="off" readonly data-no-autofill maxlength="200"></label>
            ${secretFieldHtml({name: 'dashscope_api_key', label: '百炼密钥（DASHSCOPE_API_KEY，与 TTS 共用）', masked: t.dashscope_api_key, clearKey: 'DASHSCOPE_API_KEY'})}
            <div class="row"><button type="button" class="secondary" data-test-api="tutor_qwen">测试通义千问</button><span class="api-test-msg" data-test-msg="tutor_qwen"></span></div>
          </div>
          <div class="api-subcard">
            <div class="api-subcard-head"><h3>智谱 GLM &amp; Kimi（月之暗面）</h3></div>
            <div class="api-field-row">
              <label>智谱模型（GLM）<input name="glm_model" value="${esc(t.glm_model)}" autocomplete="off" readonly data-no-autofill maxlength="200"></label>
              <label>Kimi 模型（Moonshot）<input name="kimi_model" value="${esc(t.kimi_model)}" autocomplete="off" readonly data-no-autofill maxlength="200"></label>
            </div>
            ${secretFieldHtml({name: 'zhipu_api_key', label: '智谱密钥（ZHIPU_API_KEY）', masked: t.zhipu_api_key, clearKey: 'ZHIPU_API_KEY'})}
            ${secretFieldHtml({name: 'moonshot_api_key', label: 'Kimi 密钥（MOONSHOT_API_KEY）', masked: t.moonshot_api_key, clearKey: 'MOONSHOT_API_KEY'})}
            <div class="row">
              <button type="button" class="secondary" data-test-api="tutor_glm">测智谱</button>
              <button type="button" class="secondary" data-test-api="tutor_kimi">测 Kimi</button>
              <span class="api-test-msg" data-test-msg="tutor_glm"></span>
              <span class="api-test-msg" data-test-msg="tutor_kimi"></span>
            </div>
          </div>
          <div class="api-subcard">
            <div class="api-subcard-head"><h3>豆包（火山方舟 Ark）</h3>${renderStatusPill(Boolean(t.ark_api_key?.set && t.ark_model), '未启用')}</div>
            <label>接入点 / 模型名（ARK_MODEL）<input name="ark_model" value="${esc(t.ark_model)}" autocomplete="off" readonly data-no-autofill placeholder="ep-..." maxlength="200"></label>
            ${secretFieldHtml({name: 'ark_api_key', label: '火山方舟密钥（ARK_API_KEY）', masked: t.ark_api_key, clearKey: 'ARK_API_KEY'})}
            <div class="row"><button type="button" class="secondary" data-test-api="tutor_doubao">测试豆包连接</button><span class="api-test-msg" data-test-msg="tutor_doubao"></span></div>
          </div>
        </div>
        <div class="api-footer-bar">
          <span class="muted" style="font-size:12.5px">提示：DeepSeek 助教与学苑学者对话直接共用「核心课程模型 → DeepSeek」配置；保存后立即生效。</span>
          <button type="submit">保存助教与对话接口</button>
        </div>
      </form>
    </div>`;
}

function renderTtsTab(data) {
  const tts = data.tts;
  return `
    <div class="card">
      <div class="api-banner ${tts.ready ? 'is-ok' : 'is-warn'}" role="status">
        ${tts.ready ? '语音合成服务已就绪，可用于课程智能讲解配音与学生端课文朗读。' : '尚未启用任何语音合成服务，请配置阿里云 CosyVoice 或开启 Edge TTS。'}
      </div>
      <form id="api-form-tts" class="stack" autocomplete="off">
        <div class="api-domain-grid">
          <div class="api-subcard">
            <div class="api-subcard-head"><h3>阿里云百炼 CosyVoice（讲解与女声基准）</h3>${renderStatusPill(Boolean(tts.dashscope_api_key?.set), '未配密钥')}</div>
            ${secretFieldHtml({name: 'tts_dashscope_secret', label: '百炼 API Key（DASHSCOPE_API_KEY）', masked: tts.dashscope_api_key, clearKey: 'DASHSCOPE_API_KEY'})}
            <div class="api-field-row">
              <label>语音模型（TTS_MODEL）<input name="tts_model" value="${esc(tts.tts_model)}" autocomplete="off" maxlength="200"></label>
              <label>默认女声音色（TTS_VOICE）<input name="tts_voice" value="${esc(tts.tts_voice)}" autocomplete="off" maxlength="200"></label>
            </div>
            <div class="api-field-row">
              <label>男声音色（AI_ZHUJIAO_ALIYUN_VOICE_MALE）<input name="aliyun_voice_male" value="${esc(tts.aliyun_voice_male)}" autocomplete="off" maxlength="200"></label>
              <label>自定义 WebSocket 地址（可选）<input name="dashscope_ws_url" value="${esc(tts.dashscope_ws_url)}" autocomplete="off" placeholder="留空走默认官方地址" maxlength="500"></label>
            </div>
          </div>
          <div class="api-subcard">
            <div class="api-subcard-head"><h3>Edge TTS（免密钥内置兜底）</h3>${renderStatusPill(tts.edge_tts_enabled, '已关闭')}</div>
            <label class="checkbox-inline"><input type="checkbox" name="edge_tts_enabled"${tts.edge_tts_enabled ? ' checked' : ''}>启用 Edge TTS 免费朗读合成</label>
            <div class="api-field-row">
              <label>女声音色<input name="edge_voice_female" value="${esc(tts.edge_voice_female)}" autocomplete="off" maxlength="200"></label>
              <label>男声音色<input name="edge_voice_male" value="${esc(tts.edge_voice_male)}" autocomplete="off" maxlength="200"></label>
            </div>
          </div>
          <div class="api-subcard">
            <div class="api-subcard-head"><h3>科大讯飞语音（可选）</h3>${renderStatusPill(Boolean(tts.xfyun_app_id && tts.xfyun_api_key?.set), '未启用')}</div>
            <label>AppID（XFYUN_APP_ID）<input name="xfyun_app_id" value="${esc(tts.xfyun_app_id)}" autocomplete="off" readonly data-no-autofill maxlength="200"></label>
            ${secretFieldHtml({name: 'xfyun_api_key', label: 'XFYUN_API_KEY', masked: tts.xfyun_api_key, clearKey: 'XFYUN_API_KEY'})}
            ${secretFieldHtml({name: 'xfyun_api_secret', label: 'XFYUN_API_SECRET', masked: tts.xfyun_api_secret, clearKey: 'XFYUN_API_SECRET'})}
          </div>
          <div class="api-subcard">
            <div class="api-subcard-head"><h3>腾讯云语音合成（可选）</h3>${renderStatusPill(Boolean(tts.tencent_secret_id?.set && tts.tencent_secret_key?.set), '未启用')}</div>
            <label>地域（TENCENTCLOUD_REGION）<input name="tencent_region" value="${esc(tts.tencent_region)}" autocomplete="off" maxlength="100"></label>
            ${secretFieldHtml({name: 'tencent_secret_id', label: 'TENCENTCLOUD_SECRET_ID', masked: tts.tencent_secret_id, clearKey: 'TENCENTCLOUD_SECRET_ID'})}
            ${secretFieldHtml({name: 'tencent_secret_key', label: 'TENCENTCLOUD_SECRET_KEY', masked: tts.tencent_secret_key, clearKey: 'TENCENTCLOUD_SECRET_KEY'})}
          </div>
        </div>
        <div class="api-footer-bar">
          <span class="api-env-path">保存位置：${esc(data.summary.env_file)}</span>
          <button type="submit">保存语音接口配置</button>
        </div>
      </form>
    </div>`;
}

function renderVisionTab(data) {
  const v = data.vision_media;
  return `
    <div class="card">
      <div class="api-banner ${v.ready ? 'is-ok' : 'is-warn'}" role="status">
        ${v.ready ? '视觉 OCR、教学视频与联网检索参数已就绪。' : '当前未检测到 DashScope 密钥或 CLI 通道，部分视觉/视频生成能力需配置后可用。'}
      </div>
      <form id="api-form-vision_media" class="stack" autocomplete="off">
        <div class="api-domain-grid">
          <div class="api-subcard">
            <div class="api-subcard-head"><h3>扫描文档视觉识别（OCR）</h3></div>
            <label>视觉识别模型（JINKE_OCR_MODEL）<input name="ocr_model" value="${esc(v.ocr_model)}" autocomplete="off" maxlength="200"></label>
            <label class="checkbox-inline"><input type="checkbox" name="web_search_enabled"${v.web_search_enabled ? ' checked' : ''}>允许课件/助教能力在需要时使用联网检索（JINKE_WEB_SEARCH）</label>
          </div>
          <div class="api-subcard">
            <div class="api-subcard-head"><h3>AI 教学视频生成</h3></div>
            <label>媒体执行通道（JINKE_MEDIA_TRANSPORT）
              <select name="media_transport">
                <option value="auto"${v.media_transport === 'auto' ? ' selected' : ''}>跟随平台模型通道（自动）</option>
                <option value="api"${v.media_transport === 'api' ? ' selected' : ''}>直连 API（api）</option>
                <option value="bl"${v.media_transport === 'bl' ? ' selected' : ''}>百炼 CLI（bl）</option>
              </select>
            </label>
            <div class="api-field-row">
              <label>视频模型（VIDEO_MODEL）<input name="video_model" value="${esc(v.video_model)}" autocomplete="off" maxlength="200"></label>
              <label>输出分辨率（VIDEO_SIZE）
                <select name="video_size">
                  <option value="1280*720"${v.video_size === '1280*720' ? ' selected' : ''}>1280*720（720p 横屏）</option>
                  <option value="1920*1080"${v.video_size === '1920*1080' ? ' selected' : ''}>1920*1080（1080p 横屏）</option>
                  <option value="720*1280"${v.video_size === '720*1280' ? ' selected' : ''}>720*1280（竖屏）</option>
                  <option value="1080*1920"${v.video_size === '1080*1920' ? ' selected' : ''}>1080*1920（高清竖屏）</option>
                </select>
              </label>
            </div>
          </div>
        </div>
        <div class="api-footer-bar">
          <span class="api-env-path">保存位置：${esc(data.summary.env_file)}</span>
          <button type="submit">保存视觉与媒体配置</button>
        </div>
      </form>
    </div>`;
}

function attachAntiAutofill(scope) {
  scope.querySelectorAll('input[data-no-autofill]').forEach(input => {
    const unlock = () => input.removeAttribute('readonly');
    input.addEventListener('pointerdown', unlock, {once: true});
    input.addEventListener('focus', unlock, {once: true});
  });
}

function collectClearKeys(form) {
  return [...form.querySelectorAll('input[data-clear-key]:checked')].map(el => el.dataset.clearKey);
}

function readSectionPayload(section, form) {
  const fd = new FormData(form);
  if (section === 'core_llm') {
    return {
      transport: fd.get('transport'),
      openai_base_url: fd.get('cfg_openai_base_url') || '',
      gpt_model: fd.get('cfg_gpt_model') || '',
      openai_api_key: fd.get('cfg_openai_secret') || null,
      deepseek_base_url: fd.get('cfg_deepseek_base_url') || '',
      deepseek_model: fd.get('cfg_deepseek_model') || '',
      deepseek_api_key: fd.get('cfg_deepseek_secret') || null,
      request_timeout_seconds: Number(fd.get('request_timeout_seconds') || 900),
    };
  }
  if (section === 'tutor_llm') {
    return {
      providers_order: fd.get('providers_order') || '',
      llm_timeout: Number(fd.get('llm_timeout') || 40),
      review_enabled: Boolean(form.elements.review_enabled?.checked),
      custom_base_url: fd.get('custom_base_url') || '',
      custom_model: fd.get('custom_model') || '',
      custom_api_key: fd.get('custom_api_key') || null,
      dashscope_api_key: fd.get('dashscope_api_key') || null,
      qwen_model: fd.get('qwen_model') || '',
      zhipu_api_key: fd.get('zhipu_api_key') || null,
      glm_model: fd.get('glm_model') || '',
      moonshot_api_key: fd.get('moonshot_api_key') || null,
      kimi_model: fd.get('kimi_model') || '',
      ark_api_key: fd.get('ark_api_key') || null,
      ark_model: fd.get('ark_model') || '',
    };
  }
  if (section === 'tts') {
    return {
      dashscope_api_key: fd.get('tts_dashscope_secret') || null,
      dashscope_ws_url: fd.get('dashscope_ws_url') || '',
      tts_model: fd.get('tts_model') || '',
      tts_voice: fd.get('tts_voice') || '',
      aliyun_voice_male: fd.get('aliyun_voice_male') || '',
      edge_tts_enabled: Boolean(form.elements.edge_tts_enabled?.checked),
      edge_voice_female: fd.get('edge_voice_female') || '',
      edge_voice_male: fd.get('edge_voice_male') || '',
      xfyun_app_id: fd.get('xfyun_app_id') || '',
      xfyun_api_key: fd.get('xfyun_api_key') || null,
      xfyun_api_secret: fd.get('xfyun_api_secret') || null,
      tencent_region: fd.get('tencent_region') || '',
      tencent_secret_id: fd.get('tencent_secret_id') || null,
      tencent_secret_key: fd.get('tencent_secret_key') || null,
    };
  }
  return {
    ocr_model: fd.get('ocr_model') || '',
    media_transport: fd.get('media_transport') || 'auto',
    video_model: fd.get('video_model') || '',
    video_size: fd.get('video_size') || '1280*720',
    web_search_enabled: Boolean(form.elements.web_search_enabled?.checked),
  };
}

function renderApiHub(data) {
  apiSettingsCache = data;
  const host = document.querySelector('#api-hub');
  if (!host) return;

  const readyCount = data.summary.configured_groups;
  const totalCount = data.summary.total_groups;
  document.querySelector('#kpi-apis').textContent = `${readyCount} / ${totalCount}`;
  document.querySelector('#nav-pill-apis').textContent = `${readyCount}/${totalCount}`;

  const chips = [
    {id: 'core_llm', title: '核心课程模型', ok: data.core_llm.ready, sub: data.core_llm.transport_label + ' · 模型配置'},
    {id: 'tutor_llm', title: 'AI 助教与学苑', ok: data.tutor_llm.ready, sub: data.tutor_llm.active_providers.join(' / ') || '尚未配置'},
    {id: 'tts', title: '语音合成 TTS', ok: data.tts.ready, sub: data.tts.tts_model || 'Edge / CosyVoice'},
    {id: 'vision_media', title: '视觉 OCR 与视频', ok: data.vision_media.ready, sub: data.vision_media.ocr_model},
  ];

  let bodyHtml = '';
  if (activeApiTab === 'core_llm') bodyHtml = renderCoreTab(data);
  else if (activeApiTab === 'tutor_llm') bodyHtml = renderTutorTab(data);
  else if (activeApiTab === 'tts') bodyHtml = renderTtsTab(data);
  else bodyHtml = renderVisionTab(data);

  host.innerHTML = `
    <div class="api-strip">
      ${chips.map(c => `
        <button type="button" class="api-chip-card${c.id === activeApiTab ? ' is-selected' : ''}" data-api-tab="${c.id}">
          <div class="api-chip-top"><strong>${c.title}</strong>${renderStatusPill(c.ok)}</div>
          <small>${esc(c.sub)}</small>
        </button>`).join('')}
    </div>
    <div class="subtabs" role="tablist" aria-label="平台 API 分区">
      <button type="button" class="subtab" role="tab" data-api-tab="core_llm" aria-selected="${activeApiTab === 'core_llm'}">核心课程模型</button>
      <button type="button" class="subtab" role="tab" data-api-tab="tutor_llm" aria-selected="${activeApiTab === 'tutor_llm'}">AI 助教与学苑对话</button>
      <button type="button" class="subtab" role="tab" data-api-tab="tts" aria-selected="${activeApiTab === 'tts'}">语音合成 TTS</button>
      <button type="button" class="subtab" role="tab" data-api-tab="vision_media" aria-selected="${activeApiTab === 'vision_media'}">视觉 OCR 与视频</button>
    </div>
    ${bodyHtml}`;

  host.querySelectorAll('[data-api-tab]').forEach(btn => {
    btn.addEventListener('click', () => {
      activeApiTab = btn.dataset.apiTab;
      clearNotify();
      renderApiHub(apiSettingsCache);
    });
  });

  attachAntiAutofill(host);
  const wordPanel = host.querySelector('#word-readiness-status');
  if (wordPanel) {
    wordPanel.querySelector('[data-check-word-readiness]').onclick = () => void refreshWordReadiness(wordPanel);
    if (activeSection === 'apis') void refreshWordReadiness(wordPanel);
  }

  const form = host.querySelector(`#api-form-${activeApiTab}`);
  if (form) {
    form.onsubmit = async event => {
      event.preventDefault();
      const submitBtn = form.querySelector('button[type="submit"]');
      submitBtn.disabled = true;
      try {
        const saved = await api('/admin/api-settings', {
          method: 'PUT',
          body: {
            section: activeApiTab,
            values: readSectionPayload(activeApiTab, form),
            clear_keys: collectClearKeys(form),
          },
        });
        notify(saved.restart_recommended ? 'API 配置已保存。核心通道已切换，建议重启平台服务以完成运行时切换。' : 'API 配置已保存并立即生效。');
        renderApiHub(saved);
        await loadAuditLogs();
      } catch (err) {
        notify(err.message, true);
        submitBtn.disabled = false;
      }
    };
  }

  host.querySelectorAll('[data-test-api]').forEach(btn => {
    btn.addEventListener('click', async () => {
      const target = btn.dataset.testApi;
      const msgEl = host.querySelector(`[data-test-msg="${target}"]`);
      btn.disabled = true;
      if (msgEl) {
        msgEl.textContent = '正在测试连接…';
        msgEl.className = 'api-test-msg muted';
      }
      try {
        const res = await api('/admin/api-settings/test', {method: 'POST', body: {target}});
        if (msgEl) {
          msgEl.textContent = res.message;
          msgEl.className = 'api-test-msg ' + (res.ok ? 'is-ok' : 'muted');
        }
      } catch (err) {
        if (msgEl) {
          msgEl.textContent = err.message;
          msgEl.className = 'api-test-msg is-err';
        }
      } finally {
        btn.disabled = false;
      }
    });
  });
}

async function loadApiSettings() {
  const host = document.querySelector('#api-hub');
  if (!host) return;
  try {
    const data = await api('/admin/api-settings');
    renderApiHub(data);
  } catch (error) {
    host.innerHTML = `<section class="card"><p class="error-text" role="alert">读取平台 API 配置失败：${esc(error.message)}</p></section>`;
  }
}

function wireFeedbackMirror() {
  const badge = document.querySelector('#af-pending');
  const sync = () => {
    const text = badge?.textContent || '';
    const match = text.match(/(\d+)/);
    const num = match ? match[1] : '—';
    const kpi = document.querySelector('#kpi-feedback');
    const pill = document.querySelector('#nav-pill-feedback');
    if (kpi) kpi.textContent = num;
    if (pill) {
      pill.textContent = num;
      pill.classList.toggle('is-warn', Number(num) > 0);
    }
  };
  if (badge) {
    sync();
    new MutationObserver(sync).observe(badge, {childList: true, characterData: true, subtree: true});
  }
  const details = document.querySelector('#admin-feedback-details');
  if (details && activeSection === 'feedback') details.open = true;
}

async function boot() {
  try {
    identity = await api('/auth/me');
    if (identity.role !== 'admin') {
      location.replace(identity.portal_path);
      return;
    }
    document.querySelector('#identity').textContent = identity.display_name;
    document.querySelector('#portal-label').textContent = labels[identity.role] + '工作台';

    renderSidebar();
    buildWorkspaceSkeleton();
    bindMemberEvents();

    const feedbackHost = document.querySelector('#admin-feedback-card');
    initAdminFeedback({container: feedbackHost, api});
    wireFeedbackMirror();

    const initialHash = location.hash.replace('#', '');
    switchSection(SECTION_META[initialHash] ? initialHash : 'overview', {fromHash: true});
    window.addEventListener('hashchange', () => {
      const target = location.hash.replace('#', '');
      if (SECTION_META[target]) switchSection(target, {fromHash: true});
    });

    await Promise.all([loadMembers(), loadAuditLogs(), loadApiSettings()]);
  } catch (e) {
    notify(e.message, true);
  }
}

boot();
