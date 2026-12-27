/**
 * 智商博学官网首页 · 教学讲解视频体验工坊交互逻辑
 * - 依赖登录态（由 site-ui.js 的 window.BayesHomeSession 统一同步）
 * - 支持添加参考材料（DOCX/PDF/TXT/MD）、预设/自定义时长选择、浏览器语音输入与真实视频生成
 */
(() => {
  'use strict';

  const section = document.querySelector('#video-studio');
  if (!section) return;

  const DRAFT_KEY = 'bayes-home-video-draft';
  const PRESET_SECONDS = [30, 60, 90, 120];
  const MIN_SEC = 15;
  const MAX_SEC = 120;
  const DEFAULT_VOICES = [
    {id: 'longxiaochun_v2', label: '龙小淳 · 知性女声'},
    {id: 'longwan_v2', label: '龙婉 · 温柔女声'},
    {id: 'longcheng_v2', label: '龙橙 · 阳光男声'},
    {id: 'longshu_v2', label: '龙书 · 沉稳男声'},
  ];

  const form = document.querySelector('#vs-composer-form');
  const promptInput = document.querySelector('#vs-prompt');
  const fileInput = document.querySelector('#vs-file-input');
  const attachBtn = document.querySelector('#vs-attach-btn');
  const materialBar = document.querySelector('#vs-material-bar');
  const materialNameEl = document.querySelector('#vs-material-name');
  const materialMetaEl = document.querySelector('#vs-material-meta');
  const materialRemoveBtn = document.querySelector('#vs-material-remove');

  const durationBtn = document.querySelector('#vs-duration-btn');
  const durationLabel = document.querySelector('#vs-duration-label');
  const durationPopover = document.querySelector('#vs-duration-popover');
  const dpRemaining = document.querySelector('#vs-dp-remaining');
  const dpPresetBtns = [...document.querySelectorAll('.vs-dp-preset')];
  const customInput = document.querySelector('#vs-custom-seconds');
  const customApplyBtn = document.querySelector('#vs-custom-apply');
  const dpNote = document.querySelector('#vs-dp-note');

  const speakerBtn = document.querySelector('#vs-speaker-btn');
  const speakerLabel = document.querySelector('#vs-speaker-label');
  const speakerPopover = document.querySelector('#vs-speaker-popover');
  const speakerOptionsHost = document.querySelector('#vs-speaker-options');

  const voiceBtn = document.querySelector('#vs-voice-btn');
  const voiceBanner = document.querySelector('#vs-voice-banner');
  const voiceBannerText = document.querySelector('#vs-voice-banner-text');
  const sendBtn = document.querySelector('#vs-send-btn');

  const gateLoggedOut = document.querySelector('#vs-gate-logged-out');
  const gateLoginBtn = document.querySelector('#vs-gate-login-btn');
  const gateLoggedIn = document.querySelector('#vs-gate-logged-in');
  const quotaInline = document.querySelector('#vs-quota-inline');
  const quotaTotal = document.querySelector('#vs-quota-total');
  const quotaMeterFill = document.querySelector('#vs-quota-meter-fill');
  const capabilityNote = document.querySelector('#vs-capability-note');
  const feedbackEl = document.querySelector('#vs-feedback');

  const resultStage = document.querySelector('#vs-result-stage');
  const resultCard = document.querySelector('#vs-result-card');

  const t = text => window.BayesI18n?.t(text) || text;
  const isEnglish = () => (window.BayesI18n?.language || document.documentElement.lang || 'zh-CN').toLowerCase().startsWith('en');
  const esc = value => String(value ?? '').replace(/[&<>"']/g, ch => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[ch]));

  const state = {
    session: window.BayesHomeSession?.state || {
      loaded: false,
      authenticated: false,
      user: null,
      quota: {daily_limit_seconds: 120, remaining_seconds: 120, used_seconds: 0, reserved_seconds: 0},
      capability: null
    },
    durationSeconds: 60,
    customDuration: false,
    voice: DEFAULT_VOICES[0].id,
    voices: [...DEFAULT_VOICES],
    material: null,
    uploading: false,
    submitting: false,
    jobs: [],
    selectedJobId: '',
    jobsLoadedForUser: '',
    listening: false,
    recognition: null,
    voiceBaseText: '',
    pollTimer: null,
    eventSource: null,
  };

  function formatDuration(seconds) {
    if (window.BayesHomeSession?.formatDuration) return window.BayesHomeSession.formatDuration(seconds);
    const safe = Math.max(0, Math.round(Number(seconds) || 0));
    const mins = Math.floor(safe / 60);
    const secs = safe % 60;
    if (isEnglish()) return mins ? `${mins}m ${String(secs).padStart(2, '0')}s` : `${secs}s`;
    return mins ? `${mins}分${String(secs).padStart(2, '0')}秒` : `${secs}秒`;
  }

  function formatDurationChip(seconds, isCustom) {
    const safe = Math.max(MIN_SEC, Math.min(MAX_SEC, Math.round(Number(seconds) || 60)));
    if (isEnglish()) return isCustom ? `Custom ${safe}s` : `${safe}s`;
    return isCustom ? `自定义 ${safe} 秒` : `${safe} 秒`;
  }

  function remainingSeconds() {
    const q = state.session?.quota;
    if (!state.session?.authenticated) return Number(q?.daily_limit_seconds) || MAX_SEC;
    return Math.max(0, Number(q?.remaining_seconds ?? MAX_SEC));
  }

  function dailyLimit() {
    return Math.max(MIN_SEC, Number(state.session?.quota?.daily_limit_seconds) || MAX_SEC);
  }

  function showFeedback(text, isError = false) {
    feedbackEl.textContent = text || '';
    feedbackEl.classList.toggle('is-error', Boolean(isError && text));
  }

  function saveDraft() {
    try {
      sessionStorage.setItem(DRAFT_KEY, JSON.stringify({
        prompt: promptInput.value,
        durationSeconds: state.durationSeconds,
        customDuration: state.customDuration,
        voice: state.voice
      }));
    } catch {}
  }

  function loadDraft() {
    try {
      const raw = JSON.parse(sessionStorage.getItem(DRAFT_KEY) || '{}');
      if (typeof raw.prompt === 'string' && raw.prompt) {
        promptInput.value = raw.prompt;
        autoResizeTextarea();
      }
      if (Number.isInteger(raw.durationSeconds) && raw.durationSeconds >= MIN_SEC && raw.durationSeconds <= MAX_SEC) {
        state.durationSeconds = raw.durationSeconds;
        state.customDuration = Boolean(raw.customDuration && !PRESET_SECONDS.includes(raw.durationSeconds));
      }
      if (typeof raw.voice === 'string' && raw.voice.trim()) {
        state.voice = raw.voice.trim();
      }
    } catch {}
  }

  function autoResizeTextarea() {
    promptInput.style.height = 'auto';
    promptInput.style.height = `${Math.max(92, Math.min(promptInput.scrollHeight, 220))}px`;
  }

  function authHeaders(withJson = false) {
    const user = state.session?.user;
    const headers = {};
    if (withJson) headers['Content-Type'] = 'application/json';
    if (user?.role) headers['X-Jinke-Portal'] = user.role;
    if (user?.csrf_token) headers['X-CSRF-Token'] = user.csrf_token;
    return headers;
  }

  function promptLogin(trigger, reason = '') {
    saveDraft();
    if (reason) showFeedback(reason, false);
    if (typeof window.BayesOpenPortal === 'function') {
      window.BayesOpenPortal(trigger || sendBtn, '/home#video-studio');
    } else {
      document.querySelector('.portal-dialog')?.showModal();
    }
  }

  // ---------------- Duration Picker ----------------
  function setDuration(seconds, isCustom = false) {
    const clamped = Math.max(MIN_SEC, Math.min(MAX_SEC, Math.round(Number(seconds) || 60)));
    state.durationSeconds = clamped;
    state.customDuration = Boolean(isCustom && !PRESET_SECONDS.includes(clamped));
    saveDraft();
    renderDurationUI();
    renderSpeakerUI();
  }

  function renderDurationUI() {
    const rem = remainingSeconds();
    const limit = dailyLimit();
    durationLabel.textContent = formatDurationChip(state.durationSeconds, state.customDuration);
    if (state.session?.authenticated) {
      dpRemaining.textContent = isEnglish()
        ? `Left today: ${formatDuration(rem)}`
        : `今日剩余 ${formatDuration(rem)}`;
    } else {
      dpRemaining.textContent = isEnglish()
        ? `Daily limit: ${formatDuration(limit)}`
        : `每日上限 ${formatDuration(limit)}`;
    }
    dpPresetBtns.forEach(btn => {
      const sec = Number(btn.dataset.seconds);
      const selected = !state.customDuration && state.durationSeconds === sec;
      const disabled = Boolean(state.session?.authenticated && sec > rem);
      btn.classList.toggle('is-selected', selected);
      btn.setAttribute('aria-pressed', String(selected));
      btn.disabled = disabled;
      btn.title = disabled
        ? (isEnglish() ? 'Exceeds remaining daily duration' : '超过今日剩余可生成时长')
        : '';
    });
    const maxAllowed = state.session?.authenticated ? Math.min(MAX_SEC, Math.max(0, rem)) : MAX_SEC;
    customInput.max = String(Math.max(MIN_SEC, maxAllowed));
    if (state.customDuration) customInput.value = String(state.durationSeconds);
  }

  function toggleDurationPopover(force) {
    const open = typeof force === 'boolean' ? force : durationPopover.hidden;
    if (open) toggleSpeakerPopover(false);
    durationPopover.hidden = !open;
    durationBtn.setAttribute('aria-expanded', String(open));
    dpNote.classList.remove('is-error');
    dpNote.textContent = t('支持 15–120 秒，且不超过今日剩余可生成时长');
    if (open) {
      renderDurationUI();
      if (state.customDuration) customInput.value = String(state.durationSeconds);
    }
  }

  // ---------------- Speaker / Voice Picker ----------------
  function voiceLabelFor(voiceId) {
    const found = state.voices.find(item => item.id === voiceId);
    return found?.label || state.voices[0]?.label || DEFAULT_VOICES[0].label;
  }

  function renderSpeakerUI() {
    if (!speakerBtn || !speakerLabel || !speakerOptionsHost) return;
    if (!state.voices.some(item => item.id === state.voice) && state.voices[0]) {
      state.voice = state.voices[0].id;
    }
    speakerLabel.textContent = voiceLabelFor(state.voice);
    speakerBtn.title = `${t('讲解声音')}：${voiceLabelFor(state.voice)}`;
    speakerOptionsHost.innerHTML = '';
    state.voices.forEach(item => {
      const btn = document.createElement('button');
      btn.type = 'button';
      const selected = item.id === state.voice;
      btn.className = 'vs-speaker-option' + (selected ? ' is-selected' : '');
      btn.setAttribute('role', 'option');
      btn.dataset.voice = item.id;
      btn.setAttribute('aria-selected', String(selected));
      btn.innerHTML = `<span data-no-translate>${esc(item.label)}</span><svg aria-hidden="true"><use href="#check"/></svg>`;
      btn.addEventListener('click', () => {
        state.voice = item.id;
        saveDraft();
        renderSpeakerUI();
        toggleSpeakerPopover(false);
        speakerBtn.focus({preventScroll: true});
      });
      speakerOptionsHost.appendChild(btn);
    });
  }

  function toggleSpeakerPopover(force) {
    if (!speakerPopover || !speakerBtn) return;
    const open = typeof force === 'boolean' ? force : speakerPopover.hidden;
    if (open && !durationPopover.hidden) {
      durationPopover.hidden = true;
      durationBtn.setAttribute('aria-expanded', 'false');
    }
    speakerPopover.hidden = !open;
    speakerBtn.setAttribute('aria-expanded', String(open));
    if (open) {
      renderSpeakerUI();
      const rect = speakerBtn.getBoundingClientRect();
      const spaceBelow = window.innerHeight - rect.bottom;
      const spaceAbove = rect.top;
      speakerPopover.classList.toggle('opens-up', spaceBelow < 260 && spaceAbove > spaceBelow);
    }
  }

  speakerBtn?.addEventListener('click', event => {
    event.stopPropagation();
    toggleSpeakerPopover();
  });

  durationBtn.addEventListener('click', event => {
    event.stopPropagation();
    toggleDurationPopover();
  });

  dpPresetBtns.forEach(btn => btn.addEventListener('click', () => {
    const sec = Number(btn.dataset.seconds);
    if (btn.disabled) return;
    setDuration(sec, false);
    toggleDurationPopover(false);
    durationBtn.focus({preventScroll: true});
  }));

  function applyCustomDuration() {
    const value = Number(customInput.value);
    if (!Number.isFinite(value) || !Number.isInteger(value)) {
      dpNote.textContent = t('请输入 15 到 120 之间的整数秒数。');
      dpNote.classList.add('is-error');
      customInput.focus();
      return;
    }
    if (value < MIN_SEC || value > MAX_SEC) {
      dpNote.textContent = t('视频时长需在 15 秒至 120 秒（2 分钟）之间。');
      dpNote.classList.add('is-error');
      customInput.focus();
      return;
    }
    if (state.session?.authenticated && value > remainingSeconds()) {
      dpNote.textContent = isEnglish()
        ? `Only ${remainingSeconds()}s remaining today.`
        : `今日仅剩 ${remainingSeconds()} 秒可生成，请调短自定义时长。`;
      dpNote.classList.add('is-error');
      customInput.focus();
      return;
    }
    setDuration(value, true);
    toggleDurationPopover(false);
    durationBtn.focus({preventScroll: true});
  }

  customApplyBtn.addEventListener('click', applyCustomDuration);
  customInput.addEventListener('keydown', event => {
    if (event.key === 'Enter') {
      event.preventDefault();
      applyCustomDuration();
    }
  });

  document.addEventListener('click', event => {
    if (!durationPopover.hidden && !event.target.closest('.vs-duration-anchor')) {
      toggleDurationPopover(false);
    }
    if (speakerPopover && !speakerPopover.hidden && !event.target.closest('.vs-speaker-anchor')) {
      toggleSpeakerPopover(false);
    }
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape') {
      if (!durationPopover.hidden) {
        toggleDurationPopover(false);
        durationBtn.focus({preventScroll: true});
      } else if (speakerPopover && !speakerPopover.hidden) {
        toggleSpeakerPopover(false);
        speakerBtn?.focus({preventScroll: true});
      }
    }
  });

  // ---------------- Material Upload ----------------
  function renderMaterialBar() {
    if (!state.material && !state.uploading) {
      materialBar.hidden = true;
      materialNameEl.textContent = '';
      materialMetaEl.textContent = '';
      return;
    }
    materialBar.hidden = false;
    if (state.uploading) {
      materialNameEl.textContent = state.uploading;
      materialMetaEl.textContent = t('正在解析材料…');
      materialRemoveBtn.hidden = true;
      return;
    }
    materialRemoveBtn.hidden = false;
    materialNameEl.textContent = state.material.filename;
    materialMetaEl.textContent = isEnglish()
      ? `${state.material.char_count} chars`
      : `已提取 ${state.material.char_count} 字`;
  }

  attachBtn.addEventListener('click', () => {
    if (!state.session?.authenticated) {
      promptLogin(attachBtn, t('请先登录管理员授权账号，再添加参考材料并生成视频。'));
      return;
    }
    if (state.uploading) return;
    fileInput.value = '';
    fileInput.click();
  });

  fileInput.addEventListener('change', async () => {
    const file = fileInput.files?.[0];
    if (!file) return;
    if (!state.session?.authenticated) {
      promptLogin(attachBtn, t('请先登录后再添加参考材料。'));
      return;
    }
    state.uploading = file.name;
    renderMaterialBar();
    showFeedback('');
    try {
      const formData = new FormData();
      formData.append('file', file);
      const response = await fetch('/api/v1/homepage/video-studio/materials', {
        method: 'POST',
        credentials: 'same-origin',
        headers: authHeaders(false),
        body: formData
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(payload.message || t('参考材料上传失败，请检查文件格式与大小。'));
      }
      state.material = payload;
      const warn = Array.isArray(payload.warnings) && payload.warnings.length ? `（${payload.warnings[0]}）` : '';
      showFeedback(
        isEnglish()
          ? `Attached "${payload.filename}" (${payload.char_count} chars extracted).`
          : `已添加参考材料《${payload.filename}》，共提取 ${payload.char_count} 字${warn}`,
        false
      );
    } catch (error) {
      state.material = null;
      showFeedback(error.message || t('参考材料解析失败。'), true);
    } finally {
      state.uploading = false;
      renderMaterialBar();
    }
  });

  materialRemoveBtn.addEventListener('click', () => {
    state.material = null;
    renderMaterialBar();
    showFeedback('');
  });

  // ---------------- Voice Input (Web Speech API) ----------------
  function stopVoice() {
    if (state.recognition) {
      try { state.recognition.stop(); } catch {}
    }
    state.listening = false;
    voiceBtn.classList.remove('is-listening');
    voiceBtn.setAttribute('aria-pressed', 'false');
    voiceBanner.hidden = true;
  }

  voiceBtn.addEventListener('click', () => {
    if (state.listening) {
      stopVoice();
      return;
    }
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (typeof SpeechRec !== 'function') {
      showFeedback(t('当前浏览器暂不支持语音识别，请使用 Edge / Chrome 浏览器或直接输入文字。'), true);
      return;
    }
    try {
      const recognition = new SpeechRec();
      recognition.lang = isEnglish() ? 'en-US' : 'zh-CN';
      recognition.continuous = true;
      recognition.interimResults = true;
      state.recognition = recognition;
      state.voiceBaseText = promptInput.value.trim();
      state.listening = true;
      voiceBtn.classList.add('is-listening');
      voiceBtn.setAttribute('aria-pressed', 'true');
      voiceBanner.hidden = false;
      voiceBannerText.textContent = t('正在语音输入，请开始说话（再次点击麦克风结束）');
      showFeedback('');

      let finalTranscript = '';
      recognition.onresult = event => {
        let interim = '';
        for (let i = event.resultIndex; i < event.results.length; i++) {
          const piece = event.results[i][0]?.transcript || '';
          if (event.results[i].isFinal) finalTranscript += piece;
          else interim += piece;
        }
        const combined = [state.voiceBaseText, (finalTranscript + interim).trim()].filter(Boolean).join(state.voiceBaseText ? ' ' : '');
        promptInput.value = combined.slice(0, 2000);
        autoResizeTextarea();
        saveDraft();
      };
      recognition.onerror = event => {
        const map = {
          'not-allowed': '未获取麦克风权限，请在浏览器地址栏允许麦克风后再试。',
          'no-speech': '未检测到语音输入，请靠近麦克风重试。',
          'audio-capture': '未检测到可用的麦克风设备。',
          'network': '语音识别服务暂不可用，请直接输入文字。'
        };
        showFeedback(t(map[event.error] || '语音输入已中断，请直接输入文字或重试。'), true);
        stopVoice();
      };
      recognition.onend = () => {
        stopVoice();
      };
      recognition.start();
    } catch {
      stopVoice();
      showFeedback(t('无法启动语音输入，请检查浏览器麦克风权限。'), true);
    }
  });

  // ---------------- Quick Sample Prompts ----------------
  document.querySelectorAll('.vs-sample-chip').forEach(chip => chip.addEventListener('click', () => {
    promptInput.value = chip.dataset.sample || chip.textContent.trim();
    autoResizeTextarea();
    saveDraft();
    promptInput.focus();
  }));

  promptInput.addEventListener('input', () => {
    autoResizeTextarea();
    saveDraft();
  });

  promptInput.addEventListener('keydown', event => {
    if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') {
      event.preventDefault();
      form.requestSubmit();
    }
  });

  gateLoginBtn.addEventListener('click', () => promptLogin(gateLoginBtn));

  // ---------------- Jobs & Playback Rendering ----------------
  const STATUS_LABEL = {
    queued: '排队中',
    running: '生成中',
    retrying: '重试中',
    succeeded: '已生成',
    failed: '生成失败',
    cancelled: '已停止'
  };
  const STEP_SHORT = {
    script: '脚本',
    tts: '配音',
    render: '合成',
    verify: '质检',
    publish: '保存'
  };

  function isJobActive(job) {
    return Boolean(job && ['queued', 'running', 'retrying'].includes(job.status));
  }

  function stopWatching() {
    clearTimeout(state.pollTimer);
    state.pollTimer = null;
    if (state.eventSource) {
      try { state.eventSource.close(); } catch {}
      state.eventSource = null;
    }
  }

  function selectedJob() {
    if (!state.selectedJobId || !state.jobs.length) return null;
    return state.jobs.find(item => item.job_id === state.selectedJobId) || null;
  }

  function renderResultStage() {
    const authed = Boolean(state.session?.authenticated);
    const job = authed ? selectedJob() : null;
    if (!job) {
      resultStage.hidden = true;
      resultCard.innerHTML = '';
      return;
    }
    resultStage.hidden = false;

    const existingVideo = resultCard.querySelector('video[data-job-id]');
    if (existingVideo && job.status === 'succeeded' && existingVideo.dataset.jobId === job.job_id) {
      return;
    }

    const active = isJobActive(job);
    const badgeClass = active ? 'is-running' : job.status === 'failed' ? 'is-failed' : job.status === 'cancelled' ? 'is-cancelled' : '';
    const statusText = t(STATUS_LABEL[job.status] || job.status);
    const reqDuration = formatDuration(job.duration_seconds || 60);
    const materialBadge = job.material_name ? `<span class="vs-badge" data-no-translate>${esc(job.material_name)}</span>` : '';

    let bodyHtml = '';
    if (active) {
      const nodes = Array.isArray(job.nodes) ? job.nodes : [];
      const done = nodes.filter(n => ['succeeded', 'skipped'].includes(n.status)).length;
      const pct = nodes.length ? Math.max(8, Math.round(((done + 0.35) / nodes.length) * 100)) : 16;
      const stageText = job.progress?.stage || t('正在生成教学讲解视频…');
      const stepsHtml = nodes.length
        ? `<ol class="vs-steps">${nodes.map(n => `<li class="vs-step" data-status="${esc(n.status || 'pending')}">${esc(t(STEP_SHORT[n.name] || n.label || n.name))}</li>`).join('')}</ol>`
        : '';
      bodyHtml = `
        <div class="vs-progress-block">
          <div class="vs-progress-text">
            <span>${esc(stageText)}</span>
            <strong>${pct}%</strong>
          </div>
          <div class="vs-progress-track"><div class="vs-progress-fill" style="width:${pct}%"></div></div>
          ${stepsHtml}
        </div>
        <div class="vs-result-actions">
          <span class="vs-result-meta">${esc(t('生成通常需要 1–3 分钟，停止后预占时长会自动退还。'))}</span>
          <button type="button" class="vs-action-btn" id="vs-cancel-job">${esc(t('停止制作'))}</button>
        </div>`;
    } else if (job.status === 'succeeded' && job.result?.url) {
      const actualSec = Math.round(Number(job.result.duration_seconds) || Number(job.duration_seconds) || 0);
      const sizeMb = job.result.bytes ? `${(job.result.bytes / 1048576).toFixed(1)} MB` : '';
      const metaParts = [formatDuration(actualSec), t('中文讲解与同步字幕'), sizeMb].filter(Boolean).join(' · ');
      bodyHtml = `
        <video class="vs-player" data-job-id="${esc(job.job_id)}" controls playsinline preload="metadata" src="${esc(job.result.url)}"></video>
        <div class="vs-result-actions">
          <span class="vs-result-meta">${esc(metaParts)}</span>
          <a class="vs-action-btn is-primary" href="${esc(job.result.url)}" download="${esc(job.topic || '教学讲解视频')}.mp4">${esc(t('下载 MP4'))}</a>
        </div>`;
    } else if (job.status === 'cancelled') {
      bodyHtml = `<p class="vs-result-notice">${esc(t('已停止本次视频生成，未消耗你今日的 2 分钟体验时长。'))}</p>`;
    } else {
      bodyHtml = `<p class="vs-result-notice is-error">${esc(job.error || t('视频生成未完成，未消耗你今日的体验时长，请调整描述后重试。'))}</p>`;
    }

    resultCard.innerHTML = `
      <div class="vs-result-head">
        <h3 data-no-translate>${esc(job.topic || t('教学讲解视频'))}</h3>
        <div class="vs-result-badges">
          <span class="vs-badge">${esc(reqDuration)}</span>
          ${materialBadge}
          <span class="vs-badge ${badgeClass}">${esc(statusText)}</span>
        </div>
      </div>
      ${bodyHtml}`;

    const cancelBtn = resultCard.querySelector('#vs-cancel-job');
    if (cancelBtn) {
      cancelBtn.addEventListener('click', () => cancelJob(job.job_id, cancelBtn));
    }
  }

  async function refreshSingleJob(jobId) {
    if (!state.session?.authenticated) return;
    try {
      const response = await fetch(`/api/v1/homepage/video-studio/jobs/${encodeURIComponent(jobId)}`, {
        credentials: 'same-origin',
        headers: authHeaders(false)
      });
      if (!response.ok) return;
      const data = await response.json();
      if (data.quota) window.BayesHomeSession?.updateQuota(data.quota);
      if (data.job) {
        const exists = state.jobs.some(item => item.job_id === data.job.job_id);
        state.jobs = exists
          ? state.jobs.map(item => (item.job_id === data.job.job_id ? data.job : item))
          : [data.job, ...state.jobs];
        renderResultStage();
        if (isJobActive(data.job)) {
          schedulePoll(jobId);
        } else {
          stopWatching();
          if (data.job.status === 'succeeded') {
            showFeedback(t('教学讲解视频已生成，可以直接播放或下载。'), false);
            window.dispatchEvent(new CustomEvent('bayes:homepage-videos-changed'));
          } else {
            showFeedback('');
          }
        }
      }
    } catch {}
  }

  function schedulePoll(jobId) {
    clearTimeout(state.pollTimer);
    state.pollTimer = setTimeout(() => refreshSingleJob(jobId), 2400);
  }

  function watchJob(job) {
    stopWatching();
    if (!isJobActive(job) || !state.session?.authenticated) return;
    const portal = state.session.user?.role || '';
    if (typeof EventSource === 'function') {
      try {
        const url = `/api/v1/homepage/video-studio/jobs/${encodeURIComponent(job.job_id)}/stream${portal ? `?portal=${encodeURIComponent(portal)}` : ''}`;
        const es = new EventSource(url, {withCredentials: true});
        state.eventSource = es;
        const onUpdate = () => refreshSingleJob(job.job_id);
        for (const name of ['stage_changed', 'progress', 'completed', 'failed', 'cancelled', 'end']) {
          es.addEventListener(name, onUpdate);
        }
        es.onerror = () => {
          stopWatching();
          schedulePoll(job.job_id);
        };
        return;
      } catch {}
    }
    schedulePoll(job.job_id);
  }

  async function cancelJob(jobId, button) {
    if (!state.session?.authenticated) return;
    button.disabled = true;
    try {
      const response = await fetch(`/api/v1/homepage/video-studio/jobs/${encodeURIComponent(jobId)}/cancel`, {
        method: 'POST',
        credentials: 'same-origin',
        headers: authHeaders(true),
        body: '{}'
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.message || t('停止任务失败。'));
      stopWatching();
      if (data.quota) window.BayesHomeSession?.updateQuota(data.quota);
      if (data.job) {
        state.jobs = state.jobs.map(item => (item.job_id === jobId ? data.job : item));
      }
      renderResultStage();
      showFeedback(t('已停止生成，预占时长已退还。'), false);
    } catch (error) {
      button.disabled = false;
      showFeedback(error.message || t('停止任务失败。'), true);
    }
  }

  async function loadUserJobs() {
    if (!state.session?.authenticated || !state.session.user) {
      state.jobs = [];
      state.selectedJobId = '';
      state.jobsLoadedForUser = '';
      stopWatching();
      renderResultStage();
      return;
    }
    const key = `${state.session.user.member_id}:${state.session.user.role}`;
    if (state.jobsLoadedForUser === key) return;
    state.jobsLoadedForUser = key;
    try {
      const response = await fetch('/api/v1/homepage/video-studio/jobs', {
        credentials: 'same-origin',
        headers: authHeaders(false)
      });
      if (!response.ok) return;
      const data = await response.json();
      state.jobs = Array.isArray(data.items) ? data.items : [];
      if (state.selectedJobId && !state.jobs.some(item => item.job_id === state.selectedJobId)) {
        state.selectedJobId = '';
      }
      if (data.quota) window.BayesHomeSession?.updateQuota(data.quota);
      const active = state.jobs.find(isJobActive);
      if (active) {
        state.selectedJobId = active.job_id;
        renderResultStage();
        watchJob(active);
      } else {
        renderResultStage();
      }
    } catch {}
  }

  // ---------------- Submit ----------------
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (state.submitting) return;
    if (state.listening) stopVoice();

    if (!state.session?.authenticated) {
      promptLogin(sendBtn, t('请先登录管理员授权账号，即可开始生成教学讲解视频。'));
      return;
    }
    const prompt = promptInput.value.trim();
    if (prompt.length < 2) {
      showFeedback(t('请先输入至少 2 个字的视频讲解主题或要求。'), true);
      promptInput.focus();
      return;
    }
    const rem = remainingSeconds();
    if (rem <= 0) {
      showFeedback(t('你今日 2 分钟教学讲解视频体验额度已用完，明日 00:00 自动重置。'), true);
      return;
    }
    if (state.durationSeconds > rem) {
      showFeedback(
        isEnglish()
          ? `Only ${rem}s left today; please shorten the selected duration.`
          : `今日剩余可生成时长为 ${rem} 秒，请先将时长调至 ${rem} 秒以内。`,
        true
      );
      toggleDurationPopover(true);
      return;
    }

    state.submitting = true;
    sendBtn.disabled = true;
    showFeedback(t('正在提交教学讲解视频任务…'), false);
    try {
      const response = await fetch('/api/v1/homepage/video-studio/jobs', {
        method: 'POST',
        credentials: 'same-origin',
        headers: authHeaders(true),
        body: JSON.stringify({
          prompt,
          duration_seconds: state.durationSeconds,
          voice: state.voice,
          material_id: state.material?.material_id || null,
          size: '1280*720'
        })
      });
      const data = await response.json().catch(() => ({}));
      if (response.status === 401) {
        await window.BayesHomeSession?.refresh();
        promptLogin(sendBtn, data.message || t('登录状态已失效，请重新登录。'));
        return;
      }
      if (!response.ok) {
        if (data.details?.quota) window.BayesHomeSession?.updateQuota(data.details.quota);
        throw new Error(data.message || t('提交视频任务失败，请稍后重试。'));
      }
      if (data.quota) window.BayesHomeSession?.updateQuota(data.quota);
      if (data.job) {
        state.jobs = [data.job, ...state.jobs.filter(item => item.job_id !== data.job.job_id)];
        state.selectedJobId = data.job.job_id;
        renderResultStage();
        watchJob(data.job);
      }
      showFeedback(t('已开始制作教学讲解视频，可在下方查看实时进度。'), false);
    } catch (error) {
      showFeedback(error.message || t('提交失败，请检查网络或模型配置后重试。'), true);
    } finally {
      state.submitting = false;
      sendBtn.disabled = false;
    }
  });

  // ---------------- Sync with Session & Language ----------------
  function renderSessionUI() {
    const authed = Boolean(state.session?.authenticated && state.session?.user);
    gateLoggedOut.hidden = authed;
    gateLoggedIn.hidden = !authed;

    if (authed) {
      const limit = dailyLimit();
      const rem = remainingSeconds();
      quotaInline.textContent = formatDuration(rem);
      quotaTotal.textContent = `/ ${formatDuration(limit)}`;
      quotaMeterFill.style.width = `${Math.round((rem / limit) * 100)}%`;

      // If current selection exceeds remaining quota (and remaining >= MIN_SEC), auto-fit cleanly.
      if (rem >= MIN_SEC && state.durationSeconds > rem) {
        const fittingPreset = [...PRESET_SECONDS].reverse().find(sec => sec <= rem);
        state.durationSeconds = fittingPreset || rem;
        state.customDuration = !PRESET_SECONDS.includes(state.durationSeconds);
      }

      const cap = state.session.capability;
      if (Array.isArray(cap?.voices) && cap.voices.length) {
        state.voices = cap.voices;
      }
      if (cap && cap.ready === false) {
        const missing = Array.isArray(cap.missing) && cap.missing.length ? cap.missing.join('、') : t('相关服务');
        capabilityNote.hidden = false;
        capabilityNote.textContent = isEnglish()
          ? 'Video synthesis provider is not configured on this server yet.'
          : `提示：当前本地环境尚未配置${missing}，配置后即可直接成片。`;
      } else {
        capabilityNote.hidden = true;
        capabilityNote.textContent = '';
      }
      loadUserJobs();
    } else {
      state.material = null;
      renderMaterialBar();
      loadUserJobs();
    }
    renderDurationUI();
    renderSpeakerUI();
  }

  window.addEventListener('bayes:homepage-videos-changed', () => {
    state.jobsLoadedForUser = '';
    loadUserJobs();
  });
  window.addEventListener('bayes:sessionchange', event => {
    state.session = event.detail || state.session;
    renderSessionUI();
  });

  window.addEventListener('bayes:languagechange', () => {
    renderSessionUI();
    renderMaterialBar();
    renderResultStage();
    promptInput.placeholder = t('描述你想生成的教学讲解视频主题或要求，例如：用咖啡店涨价举例，讲解需求价格弹性与收入变化…');
  });

  loadDraft();
  renderDurationUI();
  renderSessionUI();
})();
