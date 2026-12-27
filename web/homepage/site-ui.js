(() => {
  'use strict';
  const t = text => window.BayesI18n?.t(text) || text;
  const languageButton = document.querySelector('#language-trigger');
  const languageMenu = document.querySelector('#language-menu');
  const languageSearch = document.querySelector('#language-search');
  const languageOptions = [...document.querySelectorAll('[data-language]')];
  const feedback = document.querySelector('.feedback-dialog');
  const tabs = [...document.querySelectorAll('[data-feedback-tab]')];
  const forms = {feedback:document.querySelector('#feedback-form'),survey:document.querySelector('#survey-form')};
  const status = document.querySelector('#feedback-status');
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const submitButton = document.querySelector('#feedback-save');
  let mode = 'feedback', opener = null, closeTimer = null, closing = false, statusKey = '', statusReference = '', submitting = false;
  const storage = {
    read(key, fallback) {try {return JSON.parse(localStorage.getItem(key)) || fallback;} catch {return fallback;}},
    write(key, value) {try {localStorage.setItem(key, JSON.stringify(value));return true;} catch {return false;}}
  };
  function placeLanguageMenu() {
    if (!languageMenu.matches(':popover-open')) return;
    const rect = languageButton.getBoundingClientRect();
    languageMenu.style.left = `${Math.max(12,Math.min(rect.right - 245,document.documentElement.clientWidth - 257))}px`;
    languageMenu.style.top = `${rect.bottom + 17}px`;
  }
  function syncLanguage() {
    const language = window.BayesI18n?.language || 'zh-CN';
    document.querySelector('#language-code').textContent = language === 'en' ? 'EN' : '中';
    languageOptions.forEach(button => button.setAttribute('aria-pressed',String(button.dataset.language === language)));
    languageButton.setAttribute('aria-label',t('选择语言'));
    languageButton.title = t('选择语言');
    languageSearch.placeholder = t('搜索语言…');
    languageSearch.setAttribute('aria-label',t('搜索语言'));
    document.querySelector('.feedback-trigger').title = t('问卷与反馈');
    forms.feedback.elements.message.placeholder = t('可以描述发生了什么、你期待怎样，或一个新的想法。');
    forms.feedback.elements.contact.placeholder = t('邮箱或其他联系方式');
    forms.survey.elements.wish.placeholder = t('你最希望我们下一步做什么？');
    if (statusKey) renderStatus();
    placeLanguageMenu();
  }
  languageMenu.addEventListener('toggle',event => {
    const open = event.newState === 'open';
    languageButton.setAttribute('aria-expanded',String(open));
    if (open) {languageSearch.value = '';filterLanguages();placeLanguageMenu();languageSearch.focus({preventScroll:true});}
  });
  function filterLanguages() {
    const query = languageSearch.value.trim().toLowerCase();
    languageOptions.forEach(button => {button.hidden = !`${button.textContent} ${button.dataset.language}`.toLowerCase().includes(query);});
    document.querySelector('.language-empty').hidden = languageOptions.some(button => !button.hidden);
  }
  languageSearch.addEventListener('input',filterLanguages);
  languageOptions.forEach(button => button.addEventListener('click',() => {
    window.BayesI18n?.setLanguage(button.dataset.language);
    languageMenu.hidePopover();
    languageButton.focus({preventScroll:true});
  }));
  addEventListener('resize',placeLanguageMenu);
  addEventListener('scroll',placeLanguageMenu,{passive:true});
  function selectTab(next, moveFocus = false) {
    mode = next;
    tabs.forEach(tab => {const active = tab.dataset.feedbackTab === mode;tab.setAttribute('aria-selected',String(active));tab.tabIndex = active ? 0 : -1;if(active && moveFocus)tab.focus();});
    Object.entries(forms).forEach(([name, form]) => {form.hidden = name !== mode;});
    statusKey = '';statusReference = '';status.textContent = '';
  }
  tabs.forEach(tab => {
    tab.addEventListener('click',() => selectTab(tab.dataset.feedbackTab));
    tab.addEventListener('keydown',event => {
      if (!['ArrowLeft','ArrowRight','Home','End'].includes(event.key)) return;
      event.preventDefault();
      selectTab(event.key === 'Home' ? 'feedback' : event.key === 'End' ? 'survey' : mode === 'feedback' ? 'survey' : 'feedback',true);
    });
  });
  function values(form) {
    const data = new FormData(form), result = {};
    for (const name of new Set(data.keys())) result[name] = name === 'needs' ? data.getAll(name) : String(data.get(name)).trim();
    if (form === forms.survey && !result.needs) result.needs = [];
    return result;
  }
  function restore(form, data) {
    if (!data || typeof data !== 'object') return;
    [...form.elements].forEach(control => {
      if (!control.name || data[control.name] === undefined) return;
      if (control.type === 'checkbox') control.checked = Array.isArray(data[control.name]) && data[control.name].includes(control.value);
      else if (control.type === 'radio') control.checked = data[control.name] === control.value;
      else control.value = String(data[control.name]);
    });
  }
  const draft = storage.read('bayes-home-feedback-draft',{});
  Object.entries(forms).forEach(([name,form]) => {
    restore(form,draft[name]);
    form.addEventListener('submit',event => {event.preventDefault();save();});
    form.addEventListener('input',() => {
      document.querySelector('#feedback-count').textContent = forms.feedback.elements.message.value.length;
      // Typing saves only a local draft. Sending requires an explicit submit.
      const saved = saveDraft();
      statusKey = '';statusReference = '';status.textContent = '';
      if (!saved) showStatus('当前浏览器无法保存草稿，提交前请勿关闭页面，或先导出副本。');
    });
  });
  document.querySelector('#feedback-count').textContent = forms.feedback.elements.message.value.length;
  function saveDraft() {return storage.write('bayes-home-feedback-draft',{feedback:values(forms.feedback),survey:values(forms.survey)});}
  function renderStatus() {status.textContent = t(statusKey) + (statusReference ? ` ${t('反馈编号：')}${statusReference}` : '');}
  function showStatus(key, reference = '') {statusKey = key;statusReference = reference;renderStatus();}
  function validate() {
    const form = forms[mode];
    if (mode === 'feedback' && !form.elements.message.value.trim()) {form.elements.message.setCustomValidity(t('请先填写具体内容。'));form.elements.message.addEventListener('input',()=>form.elements.message.setCustomValidity(''),{once:true});}
    return form.reportValidity();
  }
  const storedSubmissions = storage.read('bayes-home-feedback-submissions',[]);
  const submissions = Array.isArray(storedSubmissions) ? storedSubmissions.filter(item => item && typeof item.fingerprint === 'string' && /^[0-9a-f-]{36}$/i.test(item.key) && ['zh-CN','en'].includes(item.language)).slice(-20) : [];
  function persistSubmissions() {storage.write('bayes-home-feedback-submissions',submissions.slice(-20));}
  function submissionKey() {
    if (crypto.randomUUID) return crypto.randomUUID();
    // getRandomValues also works on HTTP previews where randomUUID is unavailable.
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    bytes[6] = (bytes[6] & 15) | 64;bytes[8] = (bytes[8] & 63) | 128;
    return [...bytes].map((value,index) => ([4,6,8,10].includes(index) ? '-' : '') + value.toString(16).padStart(2,'0')).join('');
  }
  async function save() {
    if (submitting || !validate()) return;
    const submittedMode = mode, answers = values(forms[mode]);
    const fingerprint = JSON.stringify({kind:submittedMode,answers});
    let record = submissions.find(item => item.fingerprint === fingerprint);
    if (!record) {
      record = {fingerprint,key:submissionKey(),language:window.BayesI18n?.language || 'zh-CN'};
      submissions.push(record);persistSubmissions();
    }
    if (record.id) {showStatus('已提交给平台管理员，感谢你的分享。',record.id);return;}
    saveDraft();
    submitting = true;submitButton.disabled = true;submitButton.setAttribute('aria-busy','true');
    showStatus('正在提交，请稍候…');
    const controller = new AbortController();
    const timer = setTimeout(()=>controller.abort(),20000);
    const stillCurrent = () => mode === submittedMode && JSON.stringify({kind:mode,answers:values(forms[mode])}) === fingerprint;
    try {
      const response = await fetch('/api/v1/public/feedback',{
        method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json','Idempotency-Key':record.key},
        body:JSON.stringify({kind:submittedMode,language:record.language,answers}),signal:controller.signal
      });
      let result;
      try {result = await response.json();} catch {throw new Error('invalid-response');}
      if (![200,201].includes(response.status)) {
        const error = new Error('submission-rejected');error.status = response.status;throw error;
      }
      if (!result || typeof result.id !== 'string' || !/^[0-9a-f-]{36}$/i.test(result.id)) throw new Error('invalid-response');
      record.id = result.id;record.createdAt = result.created_at;persistSubmissions();
      if (stillCurrent()) showStatus('已提交给平台管理员，感谢你的分享。',record.id);
    } catch (error) {
      if (stillCurrent()) showStatus(error.status === 429
        ? '提交过于频繁，请稍后重试。内容仍保留在这里。'
        : error.status === 409
          ? '此次提交暂时无法确认，请保留内容并联系管理员。'
          : '尚未确认提交成功。内容仍保留在这里，请检查网络后重试，重复点击不会重复提交。');
    } finally {
      clearTimeout(timer);submitting = false;submitButton.disabled = false;submitButton.setAttribute('aria-busy','false');
    }
  }
  document.querySelector('#feedback-save').addEventListener('click',save);
  document.querySelector('#feedback-export').addEventListener('click',() => {
    if (!validate()) return;
    const payload = {title:t('智商博学 · 问卷与反馈'),type:t(mode === 'feedback' ? '反馈内容' : '使用问卷'),createdAt:new Date().toISOString(),language:window.BayesI18n?.language || 'zh-CN',answers:values(forms[mode])};
    const blob = new Blob([JSON.stringify(payload,null,2)],{type:'application/json;charset=utf-8'});
    const url = URL.createObjectURL(blob), link = document.createElement('a');
    link.href = url;link.download = `zhishangboxue-${mode}-${Date.now()}.json`;link.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
    showStatus('副本已导出；导出不会向平台提交，请点击“提交反馈”发送。');
  });
  function lockPageScroll() {
    if (!document.body.classList.contains('dialog-open')) {
      const sbw = Math.max(0, window.innerWidth - document.documentElement.clientWidth);
      document.documentElement.style.setProperty('--dialog-sbw', `${sbw}px`);
      document.body.classList.add('dialog-open');
    }
  }
  function unlockPageScroll() {
    if (!document.querySelector('dialog[open]')) {
      document.body.classList.remove('dialog-open');
      document.documentElement.style.removeProperty('--dialog-sbw');
    }
  }
  document.querySelectorAll('[data-open-feedback]').forEach(button => button.addEventListener('click',() => {
    if (closing) return;
    opener = button;selectTab(button.dataset.openFeedback || 'feedback');
    if (languageMenu.matches(':popover-open')) languageMenu.hidePopover();
    lockPageScroll();
    feedback.showModal();
  }));
  function close() {
    if (closing || !feedback.open) return;
    closing = true;
    if (reduced.matches) feedback.close();
    else {feedback.classList.add('is-closing');closeTimer=setTimeout(()=>feedback.close(),300);}
  }
  document.querySelector('.feedback-close').addEventListener('click',close);
  feedback.addEventListener('cancel',event => {event.preventDefault();close();});
  feedback.addEventListener('click',event => {
    const r = feedback.getBoundingClientRect();
    if(event.target === feedback && (event.clientX<r.left || event.clientX>r.right || event.clientY<r.top || event.clientY>r.bottom)) close();
  });
  feedback.addEventListener('close',() => {
    clearTimeout(closeTimer);closing=false;feedback.classList.remove('is-closing');
    unlockPageScroll();
    opener?.focus({preventScroll:true});
  });
  addEventListener('bayes:languagechange',syncLanguage);
  syncLanguage();

  // ---------------- Logged-in homepage account menu & daily video quota ----------------
  const PORTAL_STORAGE_KEY = 'bayes-home-active-portal';
  const loginButton = document.querySelector('.nav .login[data-open-portal]');
  const accountButton = document.querySelector('#nav-account-trigger');
  const accountMenu = document.querySelector('#nav-account-menu');
  const accountAvatar = document.querySelector('#nav-account-avatar');
  const accountName = document.querySelector('#nav-account-name');
  const menuAvatar = document.querySelector('#account-menu-avatar');
  const menuName = document.querySelector('#account-menu-name');
  const menuRole = document.querySelector('#account-menu-role');
  const metaKey = document.querySelector('#account-meta-key');
  const metaValue = document.querySelector('#account-meta-value');
  const quotaCard = document.querySelector('#account-quota-card');
  const quotaValue = document.querySelector('#account-quota-value');
  const quotaFill = document.querySelector('#account-quota-fill');
  const quotaHint = document.querySelector('#account-quota-hint');
  const sessionsHost = document.querySelector('#account-menu-sessions');
  const portalLink = document.querySelector('#account-portal-link');
  const portalLabel = document.querySelector('#account-portal-label');
  const videoLink = document.querySelector('#account-video-link');
  const myCoursesBtn = document.querySelector('#vs-my-courses-btn');
  const myCoursesCount = document.querySelector('#vs-my-courses-count');
  const switchBtn = document.querySelector('#account-switch-btn');
  const logoutBtn = document.querySelector('#account-logout-btn');

  let sessionState = {
    loaded: false,
    authenticated: false,
    active_portal: null,
    user: null,
    sessions: [],
    quota: {daily_limit_seconds: 120, used_seconds: 0, reserved_seconds: 0, remaining_seconds: 120},
    capability: null
  };

  function isEnglish() {
    return (window.BayesI18n?.language || document.documentElement.lang || 'zh-CN').toLowerCase().startsWith('en');
  }

  function formatDuration(seconds) {
    const safe = Math.max(0, Math.round(Number(seconds) || 0));
    const mins = Math.floor(safe / 60);
    const secs = safe % 60;
    if (isEnglish()) {
      if (mins === 0) return `${secs}s`;
      return `${mins}m ${String(secs).padStart(2, '0')}s`;
    }
    if (mins === 0) return `${secs}秒`;
    return `${mins}分${String(secs).padStart(2, '0')}秒`;
  }

  function avatarInitial(name, loginName) {
    const raw = String(name || loginName || '?').trim();
    return raw ? [...raw][0].toUpperCase() : '?';
  }

  function roleLabel(role) {
    const map = {teacher: '教师', student: '学生', admin: '管理员'};
    return t(map[role] || '用户');
  }

  function portalLinkLabel(role) {
    const map = {teacher: '进入教师空间', student: '进入学生空间', admin: '进入管理后台'};
    return t(map[role] || '进入工作空间');
  }

  function placeAccountMenu() {
    if (!accountMenu || !accountButton) return;
    try {
      if (!accountMenu.matches(':popover-open')) return;
    } catch { return; }
    const rect = accountButton.getBoundingClientRect();
    const width = accountMenu.offsetWidth || 276;
    const left = Math.max(12, Math.min(rect.right - width, document.documentElement.clientWidth - width - 12));
    accountMenu.style.left = `${left}px`;
    accountMenu.style.top = `${rect.bottom + 14}px`;
  }

  function preferredPortal() {
    try {
      const value = localStorage.getItem(PORTAL_STORAGE_KEY) || '';
      return ['teacher', 'student', 'admin'].includes(value) ? value : '';
    } catch { return ''; }
  }

  function rememberPortal(portal) {
    try {
      if (portal) localStorage.setItem(PORTAL_STORAGE_KEY, portal);
      else localStorage.removeItem(PORTAL_STORAGE_KEY);
    } catch {}
  }

  function renderAccountUI() {
    if (!loginButton || !accountButton || !accountMenu) return;
    const authed = Boolean(sessionState.authenticated && sessionState.user);
    loginButton.hidden = authed;
    accountButton.hidden = !authed;
    if (!authed) {
      try { if (accountMenu.matches(':popover-open')) accountMenu.hidePopover(); } catch {}
      return;
    }
    const user = sessionState.user;
    const quota = sessionState.quota || {daily_limit_seconds: 120, remaining_seconds: 120, used_seconds: 0, reserved_seconds: 0};
    const initial = avatarInitial(user.display_name, user.login_name);
    accountAvatar.textContent = initial;
    accountName.textContent = user.display_name || user.login_name;
    accountButton.setAttribute('aria-label', `${user.display_name || user.login_name} · ${t('账号与剩余时长')}`);

    menuAvatar.textContent = initial;
    menuName.textContent = user.display_name || user.login_name;
    menuRole.textContent = roleLabel(user.role);

    if (user.phone_masked) {
      metaKey.textContent = t('手机号');
      metaValue.textContent = user.phone_masked;
    } else if (user.student_number) {
      metaKey.textContent = t('学号');
      metaValue.textContent = user.student_number;
    } else {
      metaKey.textContent = t('平台账号');
      metaValue.textContent = user.login_name;
    }

    const limit = Math.max(1, Number(quota.daily_limit_seconds) || 120);
    const remaining = Math.max(0, Math.min(limit, Number(quota.remaining_seconds) ?? limit));
    const ratio = Math.round((remaining / limit) * 100);
    quotaValue.textContent = formatDuration(remaining);
    quotaFill.style.width = `${ratio}%`;
    quotaCard.classList.toggle('is-empty', remaining <= 0);
    quotaCard.classList.toggle('is-low', remaining > 0 && remaining <= 30);
    if (quota.reserved_seconds > 0) {
      quotaHint.textContent = isEnglish()
        ? `${formatDuration(quota.reserved_seconds)} in progress · resets daily at 00:00`
        : `当前生成任务预占 ${formatDuration(quota.reserved_seconds)} · 次日 00:00 重置`;
    } else {
      quotaHint.textContent = t('每日上限 2 分钟 · 次日 00:00 重置');
    }

    portalLink.href = user.role === 'teacher' ? '/teacher/#dashboard' : (user.role === 'student' ? '/student/' : (user.portal_path || '/'));
    portalLabel.textContent = portalLinkLabel(user.role);
    if (myCoursesCount) {
      const count = Math.max(0, Number(sessionState.course_count) || 0);
      myCoursesCount.textContent = String(count);
      myCoursesCount.hidden = count <= 0;
    }

    const sessions = Array.isArray(sessionState.sessions) ? sessionState.sessions : [];
    if (sessionsHost) {
      if (sessions.length > 1) {
        sessionsHost.hidden = false;
        sessionsHost.innerHTML = '';
        const cap = document.createElement('span');
        cap.className = 'account-sessions-label';
        cap.textContent = t('已登录身份');
        const row = document.createElement('div');
        row.className = 'account-sessions-row';
        sessions.forEach(item => {
          const btn = document.createElement('button');
          btn.type = 'button';
          btn.className = 'account-session-chip' + (item.active ? ' is-active' : '');
          btn.textContent = `${roleLabel(item.role)} · ${item.display_name}`;
          btn.addEventListener('click', () => {
            if (item.active) return;
            rememberPortal(item.role);
            refreshSession(item.role);
          });
          row.appendChild(btn);
        });
        sessionsHost.append(cap, row);
      } else {
        sessionsHost.hidden = true;
        sessionsHost.innerHTML = '';
      }
    }
    placeAccountMenu();
  }

  function dispatchSessionChange() {
    window.dispatchEvent(new CustomEvent('bayes:sessionchange', {detail: sessionState}));
  }

  async function refreshSession(explicitPortal = '') {
    const portal = explicitPortal || preferredPortal();
    const headers = portal ? {'X-Jinke-Portal': portal} : {};
    try {
      let response = await fetch('/api/v1/homepage/session', {credentials: 'same-origin', headers});
      if (!response.ok) throw new Error('session-failed');
      let data = await response.json();
      if (!data.authenticated && portal) {
        rememberPortal('');
        response = await fetch('/api/v1/homepage/session', {credentials: 'same-origin'});
        if (response.ok) data = await response.json();
      }
      sessionState = {loaded: true, ...data};
      if (sessionState.authenticated && sessionState.active_portal) {
        rememberPortal(sessionState.active_portal);
      }
    } catch {
      sessionState = {
        loaded: true,
        authenticated: false,
        active_portal: null,
        user: null,
        sessions: [],
        quota: {daily_limit_seconds: 120, used_seconds: 0, reserved_seconds: 0, remaining_seconds: 120},
        capability: null
      };
    }
    renderAccountUI();
    dispatchSessionChange();
    return sessionState;
  }

  function updateQuota(nextQuota) {
    if (!nextQuota || typeof nextQuota !== 'object') return;
    sessionState = {...sessionState, quota: {...(sessionState.quota || {}), ...nextQuota}};
    renderAccountUI();
    dispatchSessionChange();
  }

  if (accountMenu && accountButton) {
    accountMenu.addEventListener('toggle', event => {
      const open = event.newState === 'open';
      accountButton.setAttribute('aria-expanded', String(open));
      if (open) {
        if (languageMenu && languageMenu.matches(':popover-open')) languageMenu.hidePopover();
        placeAccountMenu();
        refreshSession();
      }
    });
    addEventListener('resize', placeAccountMenu);
    addEventListener('scroll', placeAccountMenu, {passive: true});
  }

  if (videoLink) {
    videoLink.addEventListener('click', event => {
      const target = document.querySelector('#video-studio');
      if (target) {
        event.preventDefault();
        try { if (accountMenu.matches(':popover-open')) accountMenu.hidePopover(); } catch {}
        target.scrollIntoView({behavior: reduced.matches ? 'auto' : 'smooth', block: 'start'});
      }
    });
  }

  if (switchBtn) {
    switchBtn.addEventListener('click', () => {
      try { if (accountMenu.matches(':popover-open')) accountMenu.hidePopover(); } catch {}
      const next = document.querySelector('#video-studio') ? '/home#video-studio' : location.pathname;
      if (typeof window.BayesOpenPortal === 'function') window.BayesOpenPortal(accountButton, next);
      else document.querySelector('.portal-dialog')?.showModal();
    });
  }

  if (logoutBtn) {
    logoutBtn.addEventListener('click', async () => {
      if (!sessionState.authenticated || !sessionState.user) return;
      logoutBtn.disabled = true;
      try {
        await fetch('/api/v1/auth/logout', {
          method: 'POST',
          credentials: 'same-origin',
          headers: {
            'X-Jinke-Portal': sessionState.user.role,
            'X-CSRF-Token': sessionState.user.csrf_token
          }
        });
      } catch {}
      rememberPortal('');
      try { if (accountMenu.matches(':popover-open')) accountMenu.hidePopover(); } catch {}
      logoutBtn.disabled = false;
      await refreshSession('');
    });
  }

  addEventListener('bayes:languagechange', renderAccountUI);
  addEventListener('pageshow', () => refreshSession());
  window.BayesHomeSession = {
    get state() { return sessionState; },
    refresh: refreshSession,
    updateQuota,
    formatDuration
  };

  // ---------------- My Courses floating gallery & video player ----------------
  const coursesDialog = document.querySelector('#my-courses-dialog');
  const mcGridHead = document.querySelector('#mc-grid-head');
  const mcCountPill = document.querySelector('#mc-count-pill');
  const mcPlayerHead = document.querySelector('#mc-player-head');
  const mcBackBtn = document.querySelector('#mc-back-btn');
  const mcGridTools = document.querySelector('#mc-grid-tools');
  const mcSearchInput = document.querySelector('#mc-search-input');
  const mcImportBtn = document.querySelector('#mc-import-btn');
  const mcImportLabel = document.querySelector('#mc-import-label');
  const mcImportInput = document.querySelector('#mc-import-input');
  const mcCloseBtn = document.querySelector('#mc-close-btn');
  const mcStatus = document.querySelector('#mc-status');
  const mcGridView = document.querySelector('#mc-grid-view');
  const mcLoading = document.querySelector('#mc-loading');
  const mcGrid = document.querySelector('#mc-grid');
  const mcEmpty = document.querySelector('#mc-empty');
  const mcEmptyTitle = document.querySelector('#mc-empty-title');
  const mcEmptyDesc = document.querySelector('#mc-empty-desc');
  const mcGoStudioBtn = document.querySelector('#mc-go-studio-btn');
  const mcEmptyClearBtn = document.querySelector('#mc-empty-clear-btn');
  const mcPlayerView = document.querySelector('#mc-player-view');
  const mcPlayerVideo = document.querySelector('#mc-player-video');
  const mcPlayerTitle = document.querySelector('#mc-player-title');
  const mcPlayerMeta = document.querySelector('#mc-player-meta');
  const mcPlayerPin = document.querySelector('#mc-player-pin');
  const mcPlayerPinLabel = document.querySelector('#mc-player-pin-label');
  const mcPlayerDownload = document.querySelector('#mc-player-download');
  const mcPlayerDelete = document.querySelector('#mc-player-delete');
  const mcDeleteConfirm = document.querySelector('#mc-delete-confirm');
  const mcDeleteConfirmBtn = document.querySelector('#mc-player-delete-confirm');
  const mcDeleteCancelBtn = document.querySelector('#mc-player-delete-cancel');

  let mcOpener = null, mcClosing = false, mcCloseTimer = null, mcScrollBack = 0;
  let mcItems = [], mcQuery = '', mcActiveJobId = '', mcImporting = false, mcLoadingNow = false;

  const mcEsc = value => String(value ?? '').replace(/[&<>"']/g, ch => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[ch]));

  function mcHeaders(withJson = false) {
    const user = sessionState.user;
    const headers = {};
    if (withJson) headers['Content-Type'] = 'application/json';
    if (user?.role) headers['X-Jinke-Portal'] = user.role;
    if (user?.csrf_token) headers['X-CSRF-Token'] = user.csrf_token;
    return headers;
  }

  function mcFormatDate(iso) {
    if (!iso) return '';
    const dt = new Date(iso);
    if (Number.isNaN(dt.getTime())) return '';
    const y = dt.getFullYear();
    const m = String(dt.getMonth() + 1).padStart(2, '0');
    const d = String(dt.getDate()).padStart(2, '0');
    return `${y}/${m}/${d}`;
  }

  function mcPlayableItems() {
    return mcItems.filter(item => item && item.status === 'succeeded' && item.result?.url);
  }

  function mcUpdateCount(count) {
    const safe = Math.max(0, Number(count) || 0);
    sessionState = {...sessionState, course_count: safe};
    if (myCoursesCount) {
      myCoursesCount.textContent = String(safe);
      myCoursesCount.hidden = safe <= 0;
    }
    if (mcCountPill) {
      mcCountPill.hidden = safe <= 0;
      mcCountPill.textContent = isEnglish() ? `${safe} videos` : `${safe} 个讲解视频`;
    }
  }

  function mcShowStatus(message, isError = false) {
    if (!mcStatus) return;
    if (!message) {
      mcStatus.hidden = true;
      mcStatus.textContent = '';
      mcStatus.classList.remove('is-error');
      return;
    }
    mcStatus.hidden = false;
    mcStatus.textContent = message;
    mcStatus.classList.toggle('is-error', Boolean(isError));
  }

  function mcSyncI18n() {
    if (!mcSearchInput) return;
    mcSearchInput.placeholder = t('搜索我的课程');
    mcSearchInput.setAttribute('aria-label', t('搜索我的课程'));
    if (mcCloseBtn) mcCloseBtn.setAttribute('aria-label', t('关闭我的课程'));
    if (mcImportLabel && !mcImporting) mcImportLabel.textContent = t('导入课堂');
    if (coursesDialog?.open) {
      mcUpdateCount(mcPlayableItems().length);
      if (mcActiveJobId) mcRenderPlayer();
      else mcRenderGrid();
    }
  }

  function mcCardMetaLine(job) {
    const parts = [];
    if (job.scene_count) {
      parts.push(isEnglish() ? `${job.scene_count} slides` : `${job.scene_count} 页`);
    } else if (job.origin === 'imported') {
      parts.push(t('本地导入'));
    } else {
      const sec = Math.round(Number(job.result?.duration_seconds) || Number(job.duration_seconds) || 0);
      if (sec > 0) parts.push(formatDuration(sec));
    }
    const dateStr = mcFormatDate(job.created_at);
    if (dateStr) parts.push(dateStr);
    return parts.join(' · ');
  }

  function mcDurationBadge(job) {
    const sec = Math.round(Number(job.result?.duration_seconds) || Number(job.duration_seconds) || 0);
    if (sec > 0) return formatDuration(sec);
    if (job.result?.bytes) return `${(job.result.bytes / 1048576).toFixed(1)} MB`;
    return 'MP4';
  }

  function mcRenderGrid() {
    if (!mcGrid || !mcEmpty || !mcLoading) return;
    mcGridHead.hidden = false;
    mcGridTools.hidden = false;
    mcPlayerHead.hidden = true;
    mcGridView.hidden = false;
    mcPlayerView.hidden = true;

    const playable = mcPlayableItems();
    mcUpdateCount(playable.length);
    mcLoading.hidden = !mcLoadingNow;
    if (mcLoadingNow) {
      mcGrid.innerHTML = '';
      mcEmpty.hidden = true;
      return;
    }

    const q = mcQuery.trim().toLowerCase();
    const filtered = q
      ? playable.filter(item => `${item.topic || ''} ${item.material_name || ''}`.toLowerCase().includes(q))
      : playable;

    if (!filtered.length) {
      mcGrid.innerHTML = '';
      mcEmpty.hidden = false;
      if (q && playable.length) {
        mcEmptyTitle.textContent = isEnglish() ? `No courses matching "${mcQuery.trim()}"` : `没有找到包含「${mcQuery.trim()}」的课程`;
        mcEmptyDesc.textContent = t('换个关键词试试，或清空搜索查看全部已生成的讲解视频。');
        mcGoStudioBtn.hidden = true;
        mcEmptyClearBtn.hidden = false;
      } else {
        mcEmptyTitle.textContent = t('还没有已生成的讲解视频');
        mcEmptyDesc.textContent = t('在首页「智慧讲解工坊」一句话生成教学讲解视频，或点击右上角「导入课堂」添加本地 MP4。');
        mcGoStudioBtn.hidden = false;
        mcEmptyClearBtn.hidden = true;
      }
      return;
    }

    mcEmpty.hidden = true;
    mcGrid.innerHTML = '';
    filtered.forEach(job => {
      const card = document.createElement('button');
      card.type = 'button';
      card.className = 'mc-card' + (job.pinned ? ' is-pinned' : '');
      card.setAttribute('role', 'listitem');
      card.dataset.jobId = job.job_id;
      const previewUrl = `${job.result.url}${job.result.url.includes('#') ? '' : '#t=1.2'}`;
      const originTag = job.origin === 'imported'
        ? `<span class="mc-card-origin">${mcEsc(t('已导入'))}</span>`
        : '';
      card.innerHTML = `
        <div class="mc-card-cover">
          <div class="mc-card-fallback">
            <span class="mc-card-fallback-tag">${mcEsc(t('智商博学 · 讲解视频'))}</span>
            <p class="mc-card-fallback-title" data-no-translate>${mcEsc(job.topic || t('教学讲解视频'))}</p>
          </div>
          <video class="mc-card-video" muted playsinline preload="metadata" src="${mcEsc(previewUrl)}"></video>
          ${originTag}
          <span class="mc-card-duration">${mcEsc(mcDurationBadge(job))}</span>
          <span class="mc-card-play" aria-hidden="true"><span><svg><use href="#play"/></svg></span></span>
        </div>
        <div class="mc-card-info">
          <div class="mc-card-title-row">
            <svg class="mc-card-pin-dot" aria-hidden="true"><use href="#pin"/></svg>
            <span class="mc-card-title" data-no-translate title="${mcEsc(job.topic || '')}">${mcEsc(job.topic || t('教学讲解视频'))}</span>
          </div>
          <span class="mc-card-meta">${mcEsc(mcCardMetaLine(job))}</span>
        </div>`;
      const thumbVideo = card.querySelector('.mc-card-video');
      const coverEl = card.querySelector('.mc-card-cover');
      if (thumbVideo) {
        const markReady = () => {
          thumbVideo.classList.add('is-ready');
          coverEl?.classList.add('has-thumb');
        };
        thumbVideo.addEventListener('loadeddata', markReady, {once: true});
        thumbVideo.addEventListener('seeked', markReady, {once: true});
      }
      card.addEventListener('click', () => mcOpenPlayer(job.job_id));
      mcGrid.appendChild(card);
    });
  }

  function mcResetDeleteConfirm() {
    if (mcPlayerDelete) mcPlayerDelete.hidden = false;
    if (mcDeleteConfirm) mcDeleteConfirm.hidden = true;
  }

  function mcRenderPlayer() {
    const job = mcPlayableItems().find(item => item.job_id === mcActiveJobId);
    if (!job) {
      mcActiveJobId = '';
      mcRenderGrid();
      return;
    }
    mcGridHead.hidden = true;
    mcGridTools.hidden = true;
    mcPlayerHead.hidden = false;
    mcGridView.hidden = true;
    mcPlayerView.hidden = false;
    mcResetDeleteConfirm();

    mcPlayerTitle.textContent = job.topic || t('教学讲解视频');
    const chips = [];
    const sec = Math.round(Number(job.result?.duration_seconds) || Number(job.duration_seconds) || 0);
    if (sec > 0) chips.push(formatDuration(sec));
    if (job.scene_count) chips.push(isEnglish() ? `${job.scene_count} slides` : `${job.scene_count} 页动态板书`);
    if (job.result?.bytes) chips.push(`${(job.result.bytes / 1048576).toFixed(1)} MB`);
    const dateStr = mcFormatDate(job.created_at);
    if (dateStr) chips.push(dateStr);
    if (job.origin === 'imported') chips.push(t('本地导入'));
    else if (job.material_name) chips.push(job.material_name);
    mcPlayerMeta.innerHTML = chips.map(text => `<span class="mc-player-chip">${mcEsc(text)}</span>`).join('');

    mcPlayerDownload.href = job.result.url;
    mcPlayerDownload.setAttribute('download', `${job.topic || '教学讲解视频'}.mp4`);
    mcPlayerPin.classList.toggle('is-pinned', Boolean(job.pinned));
    mcPlayerPinLabel.textContent = t(job.pinned ? '取消置顶' : '置顶');

    if (mcPlayerVideo.dataset.jobId !== job.job_id) {
      mcPlayerVideo.dataset.jobId = job.job_id;
      mcPlayerVideo.src = job.result.url;
      mcPlayerVideo.load();
    }
  }

  function mcOpenPlayer(jobId) {
    mcActiveJobId = jobId;
    mcShowStatus('');
    mcRenderPlayer();
    if (mcPlayerVideo) {
      mcPlayerVideo.play().catch(() => {});
    }
  }

  function mcBackToGrid() {
    if (mcPlayerVideo) {
      try { mcPlayerVideo.pause(); } catch {}
    }
    mcActiveJobId = '';
    mcResetDeleteConfirm();
    mcRenderGrid();
  }

  async function mcLoadJobs(showSpinner = true) {
    if (!sessionState.authenticated || !sessionState.user) {
      mcItems = [];
      mcUpdateCount(0);
      mcRenderGrid();
      return;
    }
    if (showSpinner && !mcItems.length) {
      mcLoadingNow = true;
      mcRenderGrid();
    }
    try {
      const response = await fetch('/api/v1/homepage/video-studio/jobs', {
        credentials: 'same-origin',
        headers: mcHeaders(false)
      });
      if (!response.ok) throw new Error('load-failed');
      const data = await response.json();
      mcItems = Array.isArray(data.items) ? data.items : [];
      if (data.quota) updateQuota(data.quota);
      mcLoadingNow = false;
      mcShowStatus('');
      if (mcActiveJobId) mcRenderPlayer();
      else mcRenderGrid();
    } catch {
      mcLoadingNow = false;
      mcShowStatus(t('暂时无法加载我的课程列表，请稍后重试。'), true);
      mcRenderGrid();
    }
  }

  function openMyCourses(trigger) {
    if (!coursesDialog || mcClosing) return;
    if (!sessionState.authenticated || !sessionState.user) {
      if (typeof window.BayesOpenPortal === 'function') window.BayesOpenPortal(trigger || accountButton, location.pathname);
      return;
    }
    mcOpener = trigger || accountButton;
    mcScrollBack = window.scrollY;
    try { if (accountMenu?.matches(':popover-open')) accountMenu.hidePopover(); } catch {}
    try { if (languageMenu?.matches(':popover-open')) languageMenu.hidePopover(); } catch {}
    mcActiveJobId = '';
    mcQuery = '';
    if (mcSearchInput) mcSearchInput.value = '';
    mcShowStatus('');
    mcSyncI18n();
    coursesDialog.classList.remove('is-closing');
    lockPageScroll();
    if (!coursesDialog.open) coursesDialog.showModal();
    coursesDialog.focus({preventScroll: true});
    mcLoadJobs(true);
  }

  function closeMyCourses() {
    if (!coursesDialog || mcClosing || !coursesDialog.open) return;
    mcClosing = true;
    if (mcPlayerVideo) {
      try { mcPlayerVideo.pause(); } catch {}
    }
    if (reduced.matches) {
      coursesDialog.close();
    } else {
      coursesDialog.classList.add('is-closing');
      mcCloseTimer = setTimeout(() => coursesDialog.close(), 380);
    }
  }

  if (coursesDialog) {
    myCoursesBtn?.addEventListener('click', () => openMyCourses(myCoursesBtn));
    mcCloseBtn?.addEventListener('click', closeMyCourses);
    mcBackBtn?.addEventListener('click', mcBackToGrid);
    coursesDialog.addEventListener('cancel', event => {
      event.preventDefault();
      if (mcActiveJobId) mcBackToGrid();
      else closeMyCourses();
    });
    coursesDialog.addEventListener('click', event => {
      const r = coursesDialog.getBoundingClientRect();
      if (event.target === coursesDialog && (event.clientX < r.left || event.clientX > r.right || event.clientY < r.top || event.clientY > r.bottom)) {
        closeMyCourses();
      }
    });
    coursesDialog.addEventListener('close', () => {
      clearTimeout(mcCloseTimer);
      mcClosing = false;
      coursesDialog.classList.remove('is-closing');
      if (mcPlayerVideo) {
        try { mcPlayerVideo.pause(); } catch {}
        mcPlayerVideo.removeAttribute('src');
        mcPlayerVideo.dataset.jobId = '';
      }
      mcActiveJobId = '';
      mcResetDeleteConfirm();
      unlockPageScroll();
      if (Math.abs(window.scrollY - mcScrollBack) > 1) {
        window.scrollTo({top: mcScrollBack, behavior: 'instant'});
      }
      mcOpener?.focus({preventScroll: true});
    });

    mcSearchInput?.addEventListener('input', () => {
      mcQuery = mcSearchInput.value;
      mcRenderGrid();
    });
    mcEmptyClearBtn?.addEventListener('click', () => {
      mcQuery = '';
      if (mcSearchInput) {
        mcSearchInput.value = '';
        mcSearchInput.focus();
      }
      mcRenderGrid();
    });
    mcGoStudioBtn?.addEventListener('click', () => {
      closeMyCourses();
      const target = document.querySelector('#video-studio');
      if (target) {
        setTimeout(() => target.scrollIntoView({behavior: reduced.matches ? 'auto' : 'smooth', block: 'start'}), reduced.matches ? 0 : 380);
      } else {
        location.href = '/home#video-studio';
      }
    });

    mcImportBtn?.addEventListener('click', () => {
      if (mcImporting || !mcImportInput) return;
      mcImportInput.value = '';
      mcImportInput.click();
    });
    mcImportInput?.addEventListener('change', async () => {
      const file = mcImportInput.files?.[0];
      if (!file || mcImporting) return;
      mcImporting = true;
      mcImportBtn.disabled = true;
      if (mcImportLabel) mcImportLabel.textContent = t('正在导入…');
      mcShowStatus(t('正在上传本地 MP4 课堂视频，请稍候…'), false);
      try {
        const fd = new FormData();
        fd.append('file', file);
        const response = await fetch('/api/v1/homepage/video-studio/import', {
          method: 'POST',
          credentials: 'same-origin',
          headers: mcHeaders(false),
          body: fd
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(data.message || t('导入课堂失败，请确认文件为有效 MP4。'));
        if (data.job) {
          mcItems = [data.job, ...mcItems.filter(item => item.job_id !== data.job.job_id)];
        }
        if (typeof data.course_count === 'number') mcUpdateCount(data.course_count);
        mcShowStatus(t('已成功导入到「我的课程」，点击卡片即可播放。'), false);
        mcRenderGrid();
        window.dispatchEvent(new CustomEvent('bayes:homepage-videos-changed', {detail: {source: 'my-courses'}}));
      } catch (error) {
        mcShowStatus(error.message || t('导入课堂失败，请稍后重试。'), true);
      } finally {
        mcImporting = false;
        mcImportBtn.disabled = false;
        if (mcImportLabel) mcImportLabel.textContent = t('导入课堂');
      }
    });

    mcPlayerPin?.addEventListener('click', async () => {
      if (!mcActiveJobId) return;
      mcPlayerPin.disabled = true;
      try {
        const response = await fetch(`/api/v1/homepage/video-studio/jobs/${encodeURIComponent(mcActiveJobId)}/pin`, {
          method: 'POST',
          credentials: 'same-origin',
          headers: mcHeaders(true),
          body: '{}'
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(data.message || t('置顶操作失败。'));
        if (data.job) {
          mcItems = mcItems.map(item => (item.job_id === data.job.job_id ? data.job : item));
          mcItems.sort((a, b) => Number(Boolean(b.pinned)) - Number(Boolean(a.pinned)) || String(b.created_at || '').localeCompare(String(a.created_at || '')));
        }
        mcRenderPlayer();
      } catch (error) {
        mcShowStatus(error.message || t('置顶操作失败。'), true);
      } finally {
        mcPlayerPin.disabled = false;
      }
    });

    mcPlayerDelete?.addEventListener('click', () => {
      mcPlayerDelete.hidden = true;
      mcDeleteConfirm.hidden = false;
    });
    mcDeleteCancelBtn?.addEventListener('click', mcResetDeleteConfirm);
    mcDeleteConfirmBtn?.addEventListener('click', async () => {
      if (!mcActiveJobId) return;
      mcDeleteConfirmBtn.disabled = true;
      try {
        const response = await fetch(`/api/v1/homepage/video-studio/jobs/${encodeURIComponent(mcActiveJobId)}`, {
          method: 'DELETE',
          credentials: 'same-origin',
          headers: mcHeaders(false)
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(data.message || t('移除视频失败。'));
        mcItems = mcItems.filter(item => item.job_id !== mcActiveJobId);
        if (typeof data.course_count === 'number') mcUpdateCount(data.course_count);
        mcBackToGrid();
        mcShowStatus(t('已从「我的课程」中移除该视频。'), false);
        window.dispatchEvent(new CustomEvent('bayes:homepage-videos-changed', {detail: {source: 'my-courses'}}));
      } catch (error) {
        mcShowStatus(error.message || t('移除视频失败。'), true);
      } finally {
        mcDeleteConfirmBtn.disabled = false;
      }
    });

    addEventListener('bayes:homepage-videos-changed', event => {
      if (event.detail?.source === 'my-courses') return;
      if (coursesDialog.open) mcLoadJobs(false);
      else refreshSession();
    });
    addEventListener('bayes:languagechange', mcSyncI18n);
    window.BayesOpenMyCourses = openMyCourses;
  }
  refreshSession();
})();
