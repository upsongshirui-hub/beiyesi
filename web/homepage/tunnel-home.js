/**
 * 智商博学官网首页 · 功能插图纵深隧道 + 插图点开展开动效
 *
 * 隧道：照片沿四周“墙面”带角度摆放，自动由远及近循环穿过镜头；
 *       鼠标停在照片上整体减速，方便点击；滚轮 / 触摸可临时加速或倒退。
 * 展开：照片先从隧道里倾斜着“抽离”飞向镜头，再长成整页介绍卡片，
 *       文字最后分批浮现；关闭时原路飞回隧道里的原位置。
 * 只用 transform / opacity 做逐帧动画，展开卡片在动画期间额外改宽高（单个元素）。
 */
import { FEATURE_CARDS, TUNNEL_MOTION } from './data/feature-cards.js?v=open-motion-20261206';

(() => {
  'use strict';

  const stage = document.querySelector('#tunnel-stage');
  const world = document.querySelector('#tunnel-world');
  const overlay = document.querySelector('#photo-overlay');
  const flightStage = document.querySelector('#photo-flight-stage');
  const panel = document.querySelector('#photo-panel');
  const cursorPill = document.querySelector('#tunnel-cursor-pill');
  if (!stage || !world || !overlay || !panel || !flightStage || !FEATURE_CARDS.length) return;

  document.body.append(overlay);
  if (cursorPill) document.body.append(cursorPill);

  document.documentElement.classList.add('tunnel-home-page');

  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  const DEG = Math.PI / 180;
  const clamp = (v, min = 0, max = 1) => Math.max(min, Math.min(max, v));
  const lerp = (a, b, t) => a + (b - a) * t;
  const smoothstep = (a, b, x) => {
    const t = clamp((x - a) / (b - a));
    return t * t * (3 - 2 * t);
  };
  const easeOutCubic = t => 1 - Math.pow(1 - t, 3);
  const easeInOutCubic = t => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
  const isEnglish = () => (document.documentElement.lang || '').toLowerCase().startsWith('en');
  const escapeHtml = str =>
    String(str ?? '').replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));

  /** CSS cubic-bezier 求值（牛顿迭代 + 二分兜底） */
  function bezier(p1x, p1y, p2x, p2y) {
    const cx = 3 * p1x, bx = 3 * (p2x - p1x) - cx, ax = 1 - cx - bx;
    const cy = 3 * p1y, by = 3 * (p2y - p1y) - cy, ay = 1 - cy - by;
    const sx = t => ((ax * t + bx) * t + cx) * t;
    const sy = t => ((ay * t + by) * t + cy) * t;
    const dx = t => (3 * ax * t + 2 * bx) * t + cx;
    return x => {
      if (x <= 0) return 0;
      if (x >= 1) return 1;
      let t = x;
      for (let i = 0; i < 6; i++) {
        const d = dx(t);
        if (Math.abs(d) < 1e-6) break;
        const e = sx(t) - x;
        if (Math.abs(e) < 1e-5) return sy(t);
        t -= e / d;
      }
      let lo = 0, hi = 1;
      t = x;
      for (let i = 0; i < 20; i++) {
        const e = sx(t) - x;
        if (Math.abs(e) < 1e-5) break;
        if (e > 0) hi = t; else lo = t;
        t = (lo + hi) / 2;
      }
      return sy(t);
    };
  }
  const easePath = bezier(0.5, 0, 0.14, 1);

  /** 固定种子的伪随机，保证每次打开页面排布一致 */
  function seeded(seed) {
    let a = seed >>> 0;
    return () => {
      a = (a + 0x6d2b79f5) >>> 0;
      let t = a;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  // ---------------------------------------------------------------------------
  // 视口几何
  // ---------------------------------------------------------------------------
  const geo = { w: 0, h: 0, compact: false, vpX: 0, vpY: 0, persp: 1000, rx: 0, ry: 0, cardBase: 200 };

  function measure() {
    const w = window.innerWidth;
    const h = window.innerHeight;
    const compact = w <= 860;
    geo.w = w;
    geo.h = h;
    geo.compact = compact;
    geo.vpX = Math.round(w * (compact ? 0.5 : 0.6));
    geo.vpY = Math.round(h * (compact ? 0.62 : 0.53));
    geo.persp = compact ? 820 : 1000;
    geo.rx = w * (compact ? 0.44 : 0.36);
    geo.ry = h * (compact ? 0.26 : 0.38);
    geo.cardBase = compact ? clamp(w * 0.36, 116, 190) : clamp(w * 0.13, 150, 262);

    const origin = `${geo.vpX}px ${geo.vpY}px`;
    stage.style.perspective = `${geo.persp}px`;
    stage.style.perspectiveOrigin = origin;
    flightStage.style.perspective = `${geo.persp}px`;
    flightStage.style.perspectiveOrigin = origin;
    world.style.left = `${geo.vpX}px`;
    world.style.top = `${geo.vpY}px`;
  }
  measure();

  // ---------------------------------------------------------------------------
  // 隧道照片
  // ---------------------------------------------------------------------------
  const spacingZ = TUNNEL_MOTION.spacingZ;
  const copies = Math.max(1, TUNNEL_MOTION.copies || 1);
  const itemCount = FEATURE_CARDS.length * copies;
  const totalDepth = itemCount * spacingZ;
  const nearZ = 640;
  const farZ = nearZ - totalDepth;
  const rand = seeded(20261205);
  const GOLDEN = 137.508;

  const seeds = new Map([...world.querySelectorAll('[data-tunnel-seed]')].map(img => [Number(img.dataset.tunnelSeed),img]));
  const records = [];
  for (let i = 0; i < itemCount; i++) {
    const photoIndex = i % FEATURE_CARDS.length;
    const copy = Math.floor(i / FEATURE_CARDS.length);
    const photo = FEATURE_CARDS[photoIndex];
    const theta = (i * GOLDEN + (rand() - 0.5) * 16) * DEG;
    const radius = 0.6 + rand() * 0.48;
    const size = (copy === 0 ? 0.92 : 0.78) + rand() * 0.34;
    const roll = (rand() - 0.5) * 9;

    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'tunnel-photo';
    btn.dataset.index = String(i);
    btn.tabIndex = -1;
    const seed = seeds.get(i);
    btn.innerHTML = `
      <span class="tunnel-photo-inner">
        <img alt="" decoding="async" draggable="false">
        <span class="tunnel-photo-fog" aria-hidden="true"></span>
      </span>`;
    const thumb = btn.querySelector('img');
    const picture = seed || thumb;
    if (seed) thumb.replaceWith(seed);
    picture.style.objectPosition = photo.focus || '50% 50%';
    world.appendChild(btn);

    const rec = {
      i,
      photo,
      photoIndex,
      el: btn,
      picture,
      ready: Boolean(seed),
      inner: btn.firstElementChild,
      fog: btn.querySelector('.tunnel-photo-fog'),
      theta,
      radius,
      size,
      roll,
      baseZ: -i * spacingZ,
      z: 0,
      x: 0,
      y: 0,
      rotX: 0,
      rotY: 0,
      w: 0,
      h: 0,
      opacity: 1,
      interactive: null,
      hidden: false,
    };
    btn.addEventListener('click', () => openPhoto(rec));
    btn.addEventListener('focus', () => { focusedRec = rec; });
    btn.addEventListener('blur', () => { if (focusedRec === rec) focusedRec = null; });
    records.push(rec);
    // Let the fast photos arrive independently. Retain the tiny seed until its replacement is decoded.
    const image = seed ? new Image() : picture;
    image.decoding = 'async';
    image.style.objectPosition = photo.focus || '50% 50%';
    const ready = () => {
      if (!image.naturalWidth) return;
      if (seed) { image.alt = ''; image.draggable = false; picture.replaceWith(image); rec.picture = image; }
      rec.ready = true;
      updateTunnel();
    };
    image.addEventListener('load', () => image.decode ? image.decode().then(ready, ready) : ready(), {once: true});
    image.src = photo.thumb;
  }

  function sizeRecords() {
    for (const rec of records) {
      const w = Math.round(geo.cardBase * rec.size);
      const aspect = clamp(rec.photo.aspect || 1.5, 0.75, 1.7);
      rec.w = w;
      rec.h = Math.round(w / aspect);
      rec.el.style.width = `${rec.w}px`;
      rec.el.style.height = `${rec.h}px`;
      rec.x = Math.cos(rec.theta) * rec.radius * geo.rx;
      rec.y = Math.sin(rec.theta) * rec.radius * geo.ry;
      // 面向隧道中轴：左右墙绕 Y 轴转，上下墙绕 X 轴转
      rec.rotY = -Math.cos(rec.theta) * 34;
      rec.rotX = Math.sin(rec.theta) * 24;
    }
  }
  sizeRecords();

  function wrapZ(raw) {
    const dist = (((nearZ - raw) % totalDepth) + totalDepth) % totalDepth;
    return nearZ - dist;
  }

  function cardTransform(rec, z) {
    return `translate3d(${rec.x.toFixed(1)}px, ${rec.y.toFixed(1)}px, ${z.toFixed(1)}px) rotateY(${rec.rotY.toFixed(2)}deg) rotateX(${rec.rotX.toFixed(2)}deg) rotateZ(${rec.roll.toFixed(2)}deg) translate(-50%, -50%)`;
  }

  // ---------------------------------------------------------------------------
  // 运动状态
  // ---------------------------------------------------------------------------
  const motion = {
    travel: spacingZ * 3.2,
    speed: TUNNEL_MOTION.speed,
    frozen: false,
  };
  let hoveredRec = null;
  let focusedRec = null;
  let pointerX = -1;
  let pointerY = -1;
  let pointerInside = false;
  let pointerIsTouch = false;
  let lastHitTest = 0;
  let pillX = 0;
  let pillY = 0;
  let lastFrame = 0;
  let rafId = null;

  function updateTunnel() {
    for (const rec of records) {
      const z = wrapZ(rec.baseZ + motion.travel);
      rec.z = z;
      const emerge = smoothstep(farZ, farZ + 1500, z);
      const pass = 1 - smoothstep(250, nearZ - 30, z);
      const opacity = emerge * pass;
      const fog = (1 - smoothstep(farZ + 300, farZ + 2900, z)) * 0.82;
      rec.opacity = opacity;
      rec.el.style.transform = cardTransform(rec, z);
      rec.el.style.opacity = rec.hidden || !rec.ready ? '0' : opacity.toFixed(3);
      rec.fog.style.opacity = fog.toFixed(3);
      const interactive = !rec.hidden && rec.ready && opacity > 0.5 && z < 360 && z > farZ + 1300;
      if (interactive !== rec.interactive) {
        rec.interactive = interactive;
        rec.el.style.pointerEvents = interactive ? 'auto' : 'none';
        rec.el.tabIndex = interactive ? 0 : -1;
        if (!interactive && hoveredRec === rec) setHovered(null);
      }
    }
  }

  /** 预加载并解码详情大图 */
  const hiResCache = new Map();
  function loadHiRes(photo) {
    let entry = hiResCache.get(photo.src);
    if (entry) return entry;
    const img = new Image();
    img.decoding = 'async';
    entry = { ready: false, promise: null };
    entry.promise = new Promise(resolve => {
      img.onload = () => {
        const finish = () => { entry.ready = true; resolve(); };
        img.decode ? img.decode().then(finish, finish) : finish();
      };
      img.onerror = () => resolve();
    });
    img.src = photo.src;
    hiResCache.set(photo.src, entry);
    return entry;
  }

  function setHovered(rec) {
    if (rec) loadHiRes(rec.photo);
    if (hoveredRec === rec) return;
    hoveredRec?.el.classList.remove('is-hover');
    hoveredRec = rec;
    rec?.el.classList.add('is-hover');
    stage.classList.toggle('has-hover', !!rec);
    syncPill();
  }

  function syncPill() {
    if (!cursorPill) return;
    const show = !!hoveredRec && !pointerIsTouch && !geo.compact && !motion.frozen;
    if (show) {
      const p = hoveredRec.photo;
      cursorPill.querySelector('span').textContent = isEnglish() ? `View · ${p.titleEn}` : `查看 · ${p.title}`;
    }
    cursorPill.classList.toggle('is-visible', show);
  }

  function hitTest() {
    if (!pointerInside || motion.frozen || pointerIsTouch) return;
    const el = document.elementFromPoint(pointerX, pointerY);
    const card = el && el.closest ? el.closest('.tunnel-photo') : null;
    setHovered(card ? records[Number(card.dataset.index)] : null);
  }

  function tick(now) {
    rafId = null;
    if (document.hidden) return;
    const dt = Math.min(0.05, lastFrame ? (now - lastFrame) / 1000 : 0.016);
    lastFrame = now;

    if (heroAway) return;

    if (!motion.frozen) {
      if (now - lastHitTest > 70 && window.scrollY < 40) {
        lastHitTest = now;
        hitTest();
      }
      const slow = hoveredRec || (focusedRec && focusedRec.el === document.activeElement);
      const base = reducedMotion.matches ? 0 : TUNNEL_MOTION.speed;
      const target = slow ? base * TUNNEL_MOTION.hoverSpeedRatio : base;
      // 减速快一点（方便点击），恢复慢一点（不突兀）
      const k = target < motion.speed ? 6 : 1.6;
      motion.speed = lerp(motion.speed, target, 1 - Math.exp(-dt * k));
      motion.travel += motion.speed * dt;
      updateTunnel();
    }

    if (cursorPill && hoveredRec && !motion.frozen) {
      pillX = lerp(pillX, pointerX, 0.28);
      pillY = lerp(pillY, pointerY, 0.28);
      cursorPill.style.transform = `translate3d(${(pillX + 18).toFixed(1)}px, ${(pillY - 18).toFixed(1)}px, 0)`;
    }

    const idle = motion.frozen || (reducedMotion.matches && motion.speed < 0.5);
    if (!idle) loop();
  }

  function loop() {
    if (rafId === null && !document.hidden) rafId = requestAnimationFrame(tick);
  }

  // ---------------------------------------------------------------------------
  // 输入：指针、滚轮、触摸、键盘
  // ---------------------------------------------------------------------------
  window.addEventListener('pointermove', e => {
    pointerIsTouch = e.pointerType === 'touch';
    if (!pointerInside) {
      pillX = e.clientX;
      pillY = e.clientY;
    }
    pointerX = e.clientX;
    pointerY = e.clientY;
    pointerInside = true;
    lastHitTest = 0;
    loop();
  }, { passive: true });
  document.documentElement.addEventListener('pointerleave', () => {
    pointerInside = false;
    setHovered(null);
  });
  window.addEventListener('blur', () => {
    pointerInside = false;
    setHovered(null);
  });

  function hasBlockingModal() {
    if (document.querySelector('dialog[open]')) return true;
    for (const sel of ['#language-menu', '#nav-account-menu']) {
      const pop = document.querySelector(sel);
      try {
        if (pop && pop.matches(':popover-open')) return true;
      } catch (_) { /* 旧浏览器不支持 :popover-open */ }
    }
    return false;
  }

  // ---------------------------------------------------------------------------
  // 首屏 ⇄ 宣言页的引导滚动
  //   点击“项目介绍”或在首屏向下滚：以中等速度自动滚到宣言文字完整出现的位置；
  //   停在宣言页时向上滚一下：自动回到首屏；宣言页再往下就是普通滚动。
  // ---------------------------------------------------------------------------
  const statementEl = document.querySelector('#statement');
  const introCta = document.querySelector('#intro-cta');
  const guide = { animating: false, raf: 0, quietUntil: 0, lastWheel: 0, hardStop: 0 };
  const easeInOutSine = t => -(Math.cos(Math.PI * t) - 1) / 2;

  /** 宣言文字全部出现、底部“了解更多”亮起的位置（与 preview.js 的进度公式一致） */
  function introTarget() {
    if (!statementEl) return 0;
    const vh = window.innerHeight;
    const top = statementEl.getBoundingClientRect().top + window.scrollY;
    if (reducedMotion.matches) return Math.max(0, Math.round(top));
    const pinEnd = top + statementEl.offsetHeight - vh;
    return Math.round(Math.min(2.62 * vh, pinEnd - 8));
  }
  const zoneEps = () => window.innerHeight * 0.12;

  function guideTo(dest) {
    if (!statementEl) return;
    const from = window.scrollY;
    const dist = dest - from;
    if (Math.abs(dist) < 2) return;
    cancelAnimationFrame(guide.raf);
    setHovered(null);
    if (reducedMotion.matches) {
      window.scrollTo({ top: dest, behavior: 'instant' });
      return;
    }
    const full = Math.max(1, introTarget());
    const frac = clamp(Math.abs(dist) / full, 0.25, 1);
    // 向下：中等速度，让宣言文字逐字浮现看得清；向上：回得快一些
    const duration = (dist > 0 ? 3600 : 1900) * frac;
    const start = performance.now();
    guide.animating = true;
    document.documentElement.classList.add('is-guided-scroll');
    const step = now => {
      const p = clamp((now - start) / duration);
      const y = from + dist * (dist > 0 ? easeInOutSine(p) : easeInOutCubic(p));
      window.scrollTo({ top: Math.round(y), behavior: 'instant' });
      if (p < 1) {
        guide.raf = requestAnimationFrame(step);
      } else {
        guide.animating = false;
        document.documentElement.classList.remove('is-guided-scroll');
        // 吞掉触控板惯性带来的余量滚动，避免刚到位又被带走
        guide.quietUntil = performance.now() + 450;
        guide.hardStop = performance.now() + 1400;
      }
    };
    guide.raf = requestAnimationFrame(step);
  }

  introCta?.addEventListener('click', () => {
    if (activeRec || transitioning) return;
    guideTo(introTarget());
  });

  /** 返回 1 = 去宣言页，-1 = 回首屏，0 = 交给浏览器正常滚动 */
  function guidedDirection(dir) {
    if (!statementEl || !dir) return 0;
    const y = window.scrollY;
    const target = introTarget();
    if (y < target - 2) return dir > 0 ? 1 : -1;
    if (dir < 0 && y <= target + zoneEps()) return -1;
    return 0;
  }

  function runGuided(dir) {
    const t = dir > 0 ? introTarget() : 0;
    if (Math.abs(window.scrollY - t) > 2) guideTo(t);
  }

  window.addEventListener('wheel', e => {
    if (e.ctrlKey) return;
    if (activeRec || transitioning) {
      // 照片介绍打开时，只允许介绍卡片自己滚动
      if (!(e.target instanceof Element && e.target.closest('#pp-body'))) e.preventDefault();
      return;
    }
    if (hasBlockingModal()) return;
    const now = performance.now();
    if (guide.animating) {
      e.preventDefault();
      return;
    }
    if (now < guide.quietUntil || (now < guide.hardStop && now - guide.lastWheel < 140)) {
      guide.lastWheel = now;
      e.preventDefault();
      return;
    }
    guide.lastWheel = now;
    if (Math.abs(e.deltaY) < Math.abs(e.deltaX)) return;
    const dir = Math.sign(e.deltaY);
    const g = guidedDirection(dir);
    if (!g) return;
    e.preventDefault();
    runGuided(g);
  }, { passive: false });

  // 触摸：首屏与宣言页之间同样用引导滚动；宣言页往下是普通滑动
  let touchStartY = null;
  let touchGuided = false;
  window.addEventListener('touchstart', e => {
    touchStartY = e.touches.length === 1 ? e.touches[0].clientY : null;
    touchGuided = false;
  }, { passive: true });
  window.addEventListener('touchmove', e => {
    if (touchStartY === null) return;
    if (activeRec || transitioning) {
      if (!(e.target instanceof Element && e.target.closest('#pp-body')) && e.cancelable) e.preventDefault();
      return;
    }
    if (hasBlockingModal()) return;
    if (guide.animating) {
      if (e.cancelable) e.preventDefault();
      return;
    }
    const dy = touchStartY - e.touches[0].clientY;
    if (Math.abs(dy) < 6 && !touchGuided) return;
    if (touchGuided || guidedDirection(Math.sign(dy))) {
      touchGuided = true;
      if (e.cancelable) e.preventDefault();
    }
  }, { passive: false });
  window.addEventListener('touchend', e => {
    if (touchStartY === null) return;
    const endY = e.changedTouches[0]?.clientY ?? touchStartY;
    const dy = touchStartY - endY;
    touchStartY = null;
    if (!touchGuided || activeRec || guide.animating || Math.abs(dy) < 28) return;
    const g = guidedDirection(Math.sign(dy));
    if (g) runGuided(g);
  }, { passive: true });

  // 键盘：↓ / PageDown / 空格 进入宣言页，↑ / PageUp 回首屏
  window.addEventListener('keydown', e => {
    if (activeRec || hasBlockingModal() || e.altKey || e.ctrlKey || e.metaKey) return;
    const el = document.activeElement;
    if (el && (el.isContentEditable || /^(input|textarea|select)$/i.test(el.tagName))) return;
    let dir = 0;
    if (e.key === 'ArrowDown' || e.key === 'PageDown' || (e.key === ' ' && !e.shiftKey)) dir = 1;
    else if (e.key === 'ArrowUp' || e.key === 'PageUp' || (e.key === ' ' && e.shiftKey)) dir = -1;
    if (!dir) return;
    if (guide.animating) {
      e.preventDefault();
      return;
    }
    const g = guidedDirection(dir);
    if (!g) return;
    e.preventDefault();
    runGuided(g);
  });

  // 首屏随页面滚走：照片隧道淡出，离开视野后暂停动画
  const veil = document.querySelector('.tunnel-veil');
  let heroAway = false;
  let lastFadeKey = '';
  function syncHeroScroll() {
    const q = window.scrollY / Math.max(1, window.innerHeight);
    const fade = 1 - smoothstep(0.04, 0.5, q);
    const key = fade.toFixed(3);
    if (key !== lastFadeKey) {
      lastFadeKey = key;
      const v = fade >= 0.999 ? '' : key;
      stage.style.opacity = v;
      if (veil) veil.style.opacity = v;
    }
    stage.style.pointerEvents = q > 0.08 ? 'none' : '';
    if (q > 0.08 && hoveredRec) setHovered(null);
    const away = q > 0.98;
    if (away !== heroAway) {
      heroAway = away;
      if (!away) {
        lastFrame = 0;
        loop();
      }
    }
  }
  window.addEventListener('scroll', syncHeroScroll, { passive: true });

  window.addEventListener('keydown', e => {
    if (e.key === 'Escape' && activeRec && !hasBlockingModal()) {
      e.preventDefault();
      closePhoto();
    }
  });

  // ---------------------------------------------------------------------------
  // 展开卡片
  // ---------------------------------------------------------------------------
  let activeRec = null;
  let transitioning = false;
  let flightImg = null;
  let flight = null; // 本次展开的几何参数

  function panelRect() {
    const m = geo.compact ? 10 : clamp(geo.w * 0.022, 14, 34);
    const maxW = 1480;
    const w = Math.min(geo.w - m * 2, maxW);
    const h = geo.h - m * 2;
    return { left: Math.round((geo.w - w) / 2), top: Math.round(m), width: Math.round(w), height: Math.round(h) };
  }

  function renderPanel(rec) {
    const p = rec.photo;
    const en = isEnglish();
    const title = en ? p.titleEn : p.title;
    const subTitle = en ? p.title : p.titleEn;
    const category = en ? p.categoryEn : p.category;
    const facts = (p.facts || [])
      .map((f, idx) => `
        <div class="pp-fact pp-reveal" style="--i:${6 + idx}">
          <dt>${escapeHtml(en ? f.labelEn : f.label)}</dt>
          <dd>${escapeHtml(en ? f.valueEn : f.value)}</dd>
        </div>`)
      .join('');
    const num = String(rec.photoIndex + 1).padStart(2, '0');
    const total = String(FEATURE_CARDS.length).padStart(2, '0');
    return `
      <div class="pp-content" id="pp-content">
        <header class="pp-top pp-reveal" style="--i:0">
          <span class="pp-crumb"><b>${num} / ${total}</b>${en ? 'Bayes · Feature showcase' : '贝叶斯 · 功能示意'}</span>
          <button type="button" class="pp-close" id="pp-close" aria-label="${en ? 'Back to the tunnel' : '返回功能隧道'}">
            <svg aria-hidden="true" viewBox="0 0 24 24"><path d="M15 6l-6 6 6 6"/></svg>
            <span>${en ? 'Back' : '返回'}</span><kbd>ESC</kbd>
          </button>
        </header>
        <div class="pp-body" id="pp-body">
          <figure class="pp-media">
            <div class="photo-slot" id="photo-slot" style="--a:${(p.aspect || 1.5).toFixed(3)}"></div>
            <figcaption class="pp-caption pp-reveal" style="--i:7">${escapeHtml(category || (en ? 'Feature illustration' : '功能示意'))} · ${escapeHtml(en ? p.titleEn : p.title)}</figcaption>
          </figure>
          <article class="pp-text">
            <p class="pp-kicker pp-reveal" style="--i:1">${escapeHtml(p.kicker)}</p>
            <h2 class="pp-reveal" style="--i:2" id="pp-title">${escapeHtml(title)}</h2>
            <p class="pp-sub pp-reveal" style="--i:2">${escapeHtml(subTitle)}</p>
            <p class="pp-lead pp-reveal" style="--i:3">${escapeHtml(en ? p.leadEn : p.lead)}</p>
            <p class="pp-desc pp-reveal" style="--i:4">${escapeHtml(en ? p.bodyEn : p.body)}</p>
            ${facts ? `<dl class="pp-facts">${facts}</dl>` : ''}
          </article>
        </div>
      </div>`;
  }

  function placeRest(rect) {
    panel.style.left = `${rect.left}px`;
    panel.style.top = `${rect.top}px`;
    panel.style.width = `${rect.width}px`;
    panel.style.height = `${rect.height}px`;
    panel.style.transform = 'none';
    panel.style.borderRadius = '';
  }

  function slotRectInPanel() {
    const slot = panel.querySelector('#photo-slot');
    const s = slot.getBoundingClientRect();
    const pr = panel.getBoundingClientRect();
    return { x: s.left - pr.left, y: s.top - pr.top, w: s.width, h: s.height };
  }

  /** 展开进度 t ∈ [0,1] 时的卡片姿态（t=0 与隧道里的照片完全重合，t=1 为整页） */
  function frameAt(t) {
    const f = flight;
    const u = easePath(t);
    // 位置：二次贝塞尔曲线，先向外上方“抽离”再落到中央
    const ix = 1 - u;
    const X = ix * ix * f.X0 + 2 * ix * u * f.cX + u * u * f.X1;
    const Y = ix * ix * f.Y0 + 2 * ix * u * f.cY + u * u * f.Y1;
    // 纵深：迅速冲向镜头，并带一点前冲回弹
    const Z = f.Z0 * (1 - easeOutCubic(clamp(t / 0.82))) + f.lift * Math.sin(Math.PI * clamp(t / 0.9));
    // 角度：墙面角度很快摆正，平面内先倾斜再回正
    const flat = easeOutCubic(clamp(t / 0.5));
    const rY = f.rY0 * (1 - flat);
    const rX = f.rX0 * (1 - flat);
    const rZ = f.rZ0 * (1 - u) + f.tilt * Math.sin(Math.PI * clamp(t / 0.8));
    // 尺寸：先保持照片大小飞行，后半程长成整页
    const g = easeInOutCubic(clamp((t - 0.3) / 0.7));
    const w = lerp(f.w0, f.W1, g);
    const h = lerp(f.h0, f.H1, g);
    const radius = lerp(f.r0, f.r1, g);
    // 照片在卡片内：从铺满卡片过渡到介绍页里的照片位
    const k = easeInOutCubic(clamp((t - 0.46) / 0.54));
    const img = {
      x: lerp(0, f.slot.x, k),
      y: lerp(0, f.slot.y, k),
      w: lerp(w, f.slot.w, k),
      h: lerp(h, f.slot.h, k),
      r: lerp(radius, f.slotRadius, k),
    };
    return { X, Y, Z, rX, rY, rZ, w, h, radius, img };
  }

  function applyFrame(fr) {
    panel.style.left = `${geo.vpX}px`;
    panel.style.top = `${geo.vpY}px`;
    panel.style.width = `${fr.w.toFixed(1)}px`;
    panel.style.height = `${fr.h.toFixed(1)}px`;
    panel.style.borderRadius = `${fr.radius.toFixed(1)}px`;
    panel.style.transform = `translate3d(${fr.X.toFixed(1)}px, ${fr.Y.toFixed(1)}px, ${fr.Z.toFixed(1)}px) rotateY(${fr.rY.toFixed(2)}deg) rotateX(${fr.rX.toFixed(2)}deg) rotateZ(${fr.rZ.toFixed(2)}deg) translate(-50%, -50%)`;
    const s = flightImg.style;
    s.left = `${fr.img.x.toFixed(1)}px`;
    s.top = `${fr.img.y.toFixed(1)}px`;
    s.width = `${fr.img.w.toFixed(1)}px`;
    s.height = `${fr.img.h.toFixed(1)}px`;
    s.borderRadius = `${fr.img.r.toFixed(1)}px`;
  }

  function animate(from, to, duration, onDone) {
    const start = performance.now();
    const step = now => {
      const p = clamp((now - start) / duration);
      const t = lerp(from, to, p);
      applyFrame(frameAt(t));
      if (flight.onProgress) flight.onProgress(t);
      if (p < 1) requestAnimationFrame(step);
      else onDone();
    };
    requestAnimationFrame(step);
  }

  function setPageInert(on) {
    for (const el of [document.querySelector('#main'), document.querySelector('#nav')]) {
      if (!el) continue;
      if (on) el.setAttribute('inert', '');
      else el.removeAttribute('inert');
    }
  }

  function openPhoto(rec) {
    if (transitioning || activeRec || !rec.interactive) return;
    transitioning = true;
    activeRec = rec;
    motion.frozen = true;
    const wasHovered = hoveredRec === rec;
    setHovered(null);
    cursorPill?.classList.remove('is-visible');

    const rest = panelRect();
    panel.innerHTML = renderPanel(rec);
    panel.style.setProperty('--slot-max-h', `${Math.round(rest.height - (geo.compact ? 120 : 190))}px`);
    const content = panel.querySelector('#pp-content');
    content.style.width = `${rest.width}px`;
    content.style.height = `${rest.height}px`;

    // 先在终态布局下量出照片位，再切到起飞姿态
    overlay.classList.add('is-open', 'is-measuring');
    overlay.setAttribute('aria-hidden', 'false');
    placeRest(rest);
    const slot = slotRectInPanel();
    overlay.classList.remove('is-measuring');

    flightImg = document.createElement('img');
    flightImg.className = 'pp-photo';
    flightImg.alt = isEnglish() ? rec.photo.titleEn : rec.photo.title;
    flightImg.style.objectPosition = rec.photo.focus || '50% 50%';
    // 先用隧道里已解码的小图起飞（不会闪白），大图解码好后再无缝换上
    const hi = loadHiRes(rec.photo);
    flightImg.src = hi.ready ? rec.photo.src : rec.picture.currentSrc || rec.photo.thumb;
    panel.appendChild(flightImg);
    if (!hi.ready) {
      const mine = flightImg;
      hi.promise.then(() => { if (flightImg === mine && hi.ready) mine.src = rec.photo.src; });
    }

    const hoverScale = wasHovered ? 1.06 : 1;
    const X1 = rest.left + rest.width / 2 - geo.vpX;
    const Y1 = rest.top + rest.height / 2 - geo.vpY;
    const side = rec.x >= 0 ? 1 : -1;
    flight = {
      X0: rec.x, Y0: rec.y, Z0: rec.z,
      rX0: rec.rotX, rY0: rec.rotY, rZ0: rec.roll,
      w0: rec.w * hoverScale, h0: rec.h * hoverScale,
      X1, Y1, W1: rest.width, H1: rest.height,
      cX: lerp(rec.x, X1, 0.42) + side * geo.w * 0.07,
      cY: Math.min(rec.y, Y1) - geo.h * 0.16,
      lift: geo.compact ? 90 : 170,
      tilt: -side * 11,
      r0: 6 * hoverScale, r1: geo.compact ? 20 : 26,
      slot, slotRadius: 18,
      revealed: false,
      onProgress: t => {
        if (!flight.revealed && t > 0.8) {
          flight.revealed = true;
          panel.classList.add('is-revealed');
        }
      },
    };

    rec.hidden = true;
    rec.el.style.opacity = '0';
    document.body.classList.add('morph-active');
    overlay.classList.add('is-flying');
    panel.classList.remove('is-revealed', 'is-rest');
    applyFrame(frameAt(0));
    requestAnimationFrame(() => overlay.classList.add('is-backdrop-on'));

    const done = () => {
      placeRest(rest);
      // 落地后把照片放进照片位，跟随内容滚动
      const slotEl = panel.querySelector('#photo-slot');
      flightImg.removeAttribute('style');
      flightImg.style.objectPosition = rec.photo.focus || '50% 50%';
      slotEl.appendChild(flightImg);
      panel.classList.add('is-rest', 'is-revealed');
      overlay.classList.remove('is-flying');
      setPageInert(true);
      transitioning = false;
      panel.querySelector('#pp-close')?.addEventListener('click', closePhoto);
      panel.querySelector('#pp-close')?.focus({ preventScroll: true });
    };

    if (reducedMotion.matches) {
      done();
      return;
    }
    animate(0, 1, geo.compact ? 880 : 1050, done);
  }

  function closePhoto() {
    if (transitioning || !activeRec) return;
    transitioning = true;
    const rec = activeRec;
    setPageInert(false);

    const rest = panelRect();
    // 照片从照片位取出，回到卡片层（保留当前滚动下的位置）
    const slot = slotRectInPanel();
    flight.slot = slot;
    flight.X1 = rest.left + rest.width / 2 - geo.vpX;
    flight.Y1 = rest.top + rest.height / 2 - geo.vpY;
    flight.W1 = rest.width;
    flight.H1 = rest.height;
    flight.onProgress = null;
    panel.appendChild(flightImg);
    panel.classList.remove('is-revealed', 'is-rest');
    overlay.classList.add('is-flying');
    applyFrame(frameAt(1));
    overlay.classList.remove('is-backdrop-on');

    const finish = () => {
      rec.hidden = false;
      overlay.classList.remove('is-open', 'is-flying');
      overlay.setAttribute('aria-hidden', 'true');
      document.body.classList.remove('morph-active');
      panel.innerHTML = '';
      panel.removeAttribute('style');
      flightImg = null;
      activeRec = null;
      transitioning = false;
      motion.frozen = false;
      motion.speed = 0;
      lastFrame = 0;
      updateTunnel();
      rec.el.focus({ preventScroll: true });
      rec.el.blur();
      loop();
    };

    if (reducedMotion.matches) {
      finish();
      return;
    }
    // 文字先淡出，再整页缩回照片飞回原处
    setTimeout(() => animate(1, 0, geo.compact ? 760 : 920, finish), 140);
  }

  overlay.addEventListener('click', e => {
    if (e.target.id === 'photo-backdrop' || e.target === flightStage) closePhoto();
  });

  // ---------------------------------------------------------------------------
  // 语言、尺寸、可见性
  // ---------------------------------------------------------------------------
  function syncLanguage() {
    const en = isEnglish();
    for (const rec of records) {
      const p = rec.photo;
      rec.el.setAttribute('aria-label', en ? `View feature: ${p.titleEn}` : `查看功能：${p.title}`);
    }
    stage.setAttribute('aria-label', en ? 'Bayes · feature showcase tunnel' : '贝叶斯功能示意 · 纵深隧道');
    overlay.setAttribute('aria-label', en ? 'Feature details' : '功能示意介绍');
    syncPill();
    if (activeRec && !transitioning) {
      const img = flightImg;
      const scroll = panel.querySelector('#pp-body')?.scrollTop || 0;
      const rest = panelRect();
      panel.innerHTML = renderPanel(activeRec);
      panel.style.setProperty('--slot-max-h', `${Math.round(rest.height - (geo.compact ? 120 : 190))}px`);
      const content = panel.querySelector('#pp-content');
      content.style.width = `${rest.width}px`;
      content.style.height = `${rest.height}px`;
      panel.querySelector('#photo-slot').appendChild(img);
      panel.querySelector('#pp-body').scrollTop = scroll;
      panel.querySelector('#pp-close')?.addEventListener('click', closePhoto);
    }
  }
  window.addEventListener('bayes:languagechange', syncLanguage);

  let resizeTimer = null;
  window.addEventListener('resize', () => {
    measure();
    sizeRecords();
    if (!motion.frozen) updateTunnel();
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => {
      if (activeRec && !transitioning) {
        const rest = panelRect();
        placeRest(rest);
        panel.style.setProperty('--slot-max-h', `${Math.round(rest.height - (geo.compact ? 120 : 190))}px`);
        const content = panel.querySelector('#pp-content');
        if (content) {
          content.style.width = `${rest.width}px`;
          content.style.height = `${rest.height}px`;
        }
      }
    }, 80);
    loop();
  });

  document.addEventListener('visibilitychange', () => {
    if (document.hidden && rafId !== null) {
      cancelAnimationFrame(rafId);
      rafId = null;
    } else if (!document.hidden) {
      lastFrame = 0;
      loop();
    }
  });
  reducedMotion.addEventListener?.('change', () => loop());

  if (reducedMotion.matches) motion.speed = 0;
  syncLanguage();
  syncHeroScroll();
  updateTunnel();
  loop();

  // 供浏览器验收脚本使用
  window.__bayesPhotoTunnel = {
    records,
    motion,
    open: i => openPhoto(records[i]),
    close: closePhoto,
    state: () => ({ open: !!activeRec, transitioning, hovered: hoveredRec ? hoveredRec.i : -1, speed: motion.speed, guiding: guide.animating, scrollY: window.scrollY, target: introTarget(), heroAway }),
  };
})();
