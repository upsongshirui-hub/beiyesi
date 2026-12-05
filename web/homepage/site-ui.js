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
    const payload = {title:t('贝叶斯 · 问卷与反馈'),type:t(mode === 'feedback' ? '反馈内容' : '使用问卷'),createdAt:new Date().toISOString(),language:window.BayesI18n?.language || 'zh-CN',answers:values(forms[mode])};
    const blob = new Blob([JSON.stringify(payload,null,2)],{type:'application/json;charset=utf-8'});
    const url = URL.createObjectURL(blob), link = document.createElement('a');
    link.href = url;link.download = `bayes-${mode}-${Date.now()}.json`;link.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
    showStatus('副本已导出；导出不会向平台提交，请点击“提交反馈”发送。');
  });
  document.querySelectorAll('[data-open-feedback]').forEach(button => button.addEventListener('click',() => {
    if (closing) return;
    opener = button;selectTab(button.dataset.openFeedback || 'feedback');
    if (languageMenu.matches(':popover-open')) languageMenu.hidePopover();
    feedback.showModal();document.body.classList.add('dialog-open');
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
    if (!document.querySelector('dialog[open]')) document.body.classList.remove('dialog-open');
    opener?.focus({preventScroll:true});
  });
  addEventListener('bayes:languagechange',syncLanguage);
  syncLanguage();
})();
