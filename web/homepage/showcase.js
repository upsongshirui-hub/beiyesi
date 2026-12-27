(() => {
  'use strict';
  // Old bookmarks used to scroll to the shelf at the bottom of this page.
  function followShelfBookmark() {
    if (location.hash === '#library') location.replace('/classrooms');
  }
  window.addEventListener('hashchange', followShelfBookmark);
  followShelfBookmark();
  const media = window.BAYES_DEMO_MEDIA || {};
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const dialogs = [...document.querySelectorAll('dialog')];
  const anyDialogOpen = () => dialogs.some(dialog => dialog.open);
  const t = text => window.BayesI18n?.t(text) || text;
  window.BayesI18n?.register({'关闭功能介绍':'Close feature overview','下一步':'Next step'});
  const demoDialog = document.querySelector('.demo-dialog');
  const video = document.querySelector('#demo-video');
  const fallback = document.querySelector('.demo-fallback');
  const triggers = [...document.querySelectorAll('.workflow-steps [data-demo]')];
  const ids = triggers.map(button => button.dataset.demo);
  let currentId, closeTimer;
  video.muted = true;
  video.defaultMuted = true;
  function setDemo(id) {
    const item = media[id];
    if (!item) return;
    video.pause();
    currentId = id;
    document.querySelector('#demo-kicker').textContent = `SMART BUSINESS / ${t(item.role)}`;
    document.querySelector('#demo-title').textContent = t(item.title);
    document.querySelector('#demo-description').textContent = t(item.description);
    const points = document.querySelector('#demo-points');
    points.replaceChildren(...item.points.map(text => {const li = document.createElement('li');li.textContent = t(text);return li;}));
    document.querySelector('#demo-counter').textContent = `${String(ids.indexOf(id) + 1).padStart(2,'0')} / ${String(ids.length).padStart(2,'0')}`;
    document.querySelector('.demo-note').textContent = t(item.note || '以上短片用于介绍功能，不是真实制作任务的录屏。');
    video.hidden = false;
    fallback.hidden = true;
    video.poster = item.poster;
    document.querySelector('#demo-fallback-image').src = item.poster;
    video.src = item.src;
    video.setAttribute('aria-label', `${t(item.title)}: ${t(item.kind || '功能介绍')}`);
    video.load();
  }
  function syncWorkflowVideo() {
    if (!demoDialog.open || demoDialog.classList.contains('is-closing') || reduced.matches || document.hidden) video.pause();
    else video.play().catch(() => {});
  }
  triggers.forEach(button => button.addEventListener('click', () => {
    setDemo(button.dataset.demo);
    demoDialog.showModal();
    document.body.classList.add('dialog-open');
    syncWorkflowVideo();
  }));
  document.querySelector('#demo-next').addEventListener('click', () => {
    if (demoDialog.classList.contains('is-closing')) return;
    setDemo(ids[(ids.indexOf(currentId) + 1) % ids.length]);
    syncWorkflowVideo();
  });
  function closeWorkflow() {
    if (!demoDialog.open || demoDialog.classList.contains('is-closing')) return;
    if (reduced.matches) { demoDialog.close(); return; }
    demoDialog.classList.add('is-closing');
    video.pause();
    closeTimer = setTimeout(() => demoDialog.close(), 700);
  }
  demoDialog.addEventListener('cancel', event => {event.preventDefault();closeWorkflow();});
  demoDialog.querySelector('.demo-close').addEventListener('click', closeWorkflow);
  demoDialog.addEventListener('click', event => {
    if (event.target !== demoDialog) return;
    const r = demoDialog.getBoundingClientRect();
    if (event.clientX < r.left || event.clientX > r.right || event.clientY < r.top || event.clientY > r.bottom) closeWorkflow();
  });
  demoDialog.addEventListener('close', () => {
    clearTimeout(closeTimer);
    demoDialog.classList.remove('is-closing');
    video.pause(); video.removeAttribute('src'); video.load();
    if (!anyDialogOpen()) document.body.classList.remove('dialog-open');
  });
  video.addEventListener('error', () => {
    if (video.hasAttribute('src')) {video.hidden = true; fallback.hidden = false;}
  });
  document.addEventListener('visibilitychange', syncWorkflowVideo);
  reduced.addEventListener('change', syncWorkflowVideo);
  window.BayesI18n?.apply(demoDialog);

  const inlineDemos = [...document.querySelectorAll('[data-inline-demo]')].map(element => ({
    element,
    item:media[element.dataset.inlineDemo],
    poster:element.parentElement.querySelector('.inline-demo-fallback'),
    visible:false,
    failed:false
  }));
  function shouldPlayInline(state) {
    return state.visible && !state.failed && !reduced.matches && !document.hidden && !anyDialogOpen();
  }
  function syncInlineDemo(state) {
    const {element, item, poster} = state;
    const showPoster = state.failed || reduced.matches;
    element.hidden = showPoster;
    poster.hidden = !showPoster;
    if (!shouldPlayInline(state) || !item?.src) {
      element.pause();
      return;
    }
    // Fetch the clip only when its own video area enters the viewport.
    if (!element.getAttribute('src')) {
      element.src = item.src;
      element.load();
    }
    if (element.paused) element.play().then(() => {
      // A delayed play promise must not restart an offscreen or covered clip.
      if (!shouldPlayInline(state)) element.pause();
    }).catch(() => {});
  }
  function syncInlineDemos() {inlineDemos.forEach(syncInlineDemo);}
  inlineDemos.forEach(state => {
    if (state.item?.poster) {
      state.element.poster = state.item.poster;
      state.poster.src = state.item.poster;
    }
    state.element.muted = true;
    state.element.defaultMuted = true;
    state.element.addEventListener('error', () => {state.failed = true;syncInlineDemo(state);});
  });
  if ('IntersectionObserver' in window) {
    const inlineObserver = new IntersectionObserver(entries => {
      entries.forEach(entry => {
        const state = inlineDemos.find(item => item.element === entry.target);
        state.visible = entry.isIntersecting && entry.intersectionRatio >= .2;
        syncInlineDemo(state);
      });
    }, {threshold:[0,.2]});
    inlineDemos.forEach(state => inlineObserver.observe(state.element));
  } else {
    const updateInlineVisibility = () => {
      inlineDemos.forEach(state => {
        const rect = state.element.getBoundingClientRect();
        state.visible = rect.bottom > rect.height * .2 && rect.top < innerHeight - rect.height * .2;
      });
      syncInlineDemos();
    };
    addEventListener('scroll',updateInlineVisibility,{passive:true});
    addEventListener('resize',updateInlineVisibility);
    updateInlineVisibility();
  }
  const dialogObserver = new MutationObserver(syncInlineDemos);
  dialogs.forEach(dialog => dialogObserver.observe(dialog,{attributes:true,attributeFilter:['open']}));
  reduced.addEventListener('change',syncInlineDemos);
  syncInlineDemos();
  document.addEventListener('visibilitychange', syncInlineDemos);
})();
