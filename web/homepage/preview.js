(() => {
  'use strict';
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
  const clamp = (n, a = 0, b = 1) => Math.max(a, Math.min(b, n));
  const smooth = n => { n = clamp(n); return n * n * (3 - 2 * n); };
  const blend = (a, b, t) => a.map((value, i) => Math.round(value + (b[i] - value) * t));
  const ink = [23, 59, 48], green = [55, 113, 93], white = [255, 255, 255];
  const core = [182, 220, 199], rim = [223, 234, 214];
  const nav = document.querySelector('#nav');
  const statement = document.querySelector('.statement');
  const statementTitle = document.querySelector('#statement-title');
  const split = document.querySelector('.split');
  const row = document.querySelector('.split-row');
  const sheet = document.querySelector('.course-sheet');
  const dialog = document.querySelector('.portal-dialog');
  let opener = null;
  function setPortalReturn(nextPath = '') {
    const suffix = nextPath ? `&next=${encodeURIComponent(nextPath)}` : '';
    const teacherLink = dialog.querySelector('.portal-option[href^="/login?portal=teacher"]');
    const studentLink = dialog.querySelector('.portal-option[href^="/login?portal=student"]');
    if (teacherLink) teacherLink.href = `/login?portal=teacher${suffix}`;
    if (studentLink) studentLink.href = `/login?portal=student${suffix}`;
  }
  function openPortalDialog(trigger = null, nextPath = '') {
    opener = trigger;
    setPortalReturn(nextPath);
    if (!dialog.open) dialog.showModal();
    document.body.classList.add('dialog-open');
  }
  window.BayesOpenPortal = openPortalDialog;
  function currentPublicReturn() {
    const pathname = location.pathname === '/' ? '/home' : location.pathname;
    if (['/home', '/classrooms', '/assignments', '/team'].includes(pathname)) {
      return pathname + location.search + location.hash;
    }
    return '/home';
  }
  document.querySelectorAll('[data-open-portal]').forEach(button => button.addEventListener('click', () => {
    openPortalDialog(button, button.dataset.portalNext || currentPublicReturn());
  }));
  document.querySelector('.dialog-close').addEventListener('click', () => dialog.close());
  dialog.addEventListener('click', event => { if (event.target === dialog) dialog.close(); });
  dialog.addEventListener('close', () => { setPortalReturn(''); if (!document.querySelector('dialog[open]')) document.body.classList.remove('dialog-open'); opener?.focus({preventScroll:true}); });

  const heroTitle = document.querySelector('#hero-title');
  const hasTunnel = Boolean(document.querySelector('#tunnel-stage'));
  if (!statement && !heroTitle) return; // The other public pages share only the portal dialog.

  // Keep one full accessible heading while animating graphemes visually.
  const segmenter = typeof Intl.Segmenter === 'function' ? new Intl.Segmenter('zh', {granularity: 'grapheme'}) : null;
  function splitCharacters(element) {
    if (!element) return [];
    const plainText = element.innerHTML.replace(/<br\s*\/?\s*>/gi, ' ').replace(/<[^>]+>/g, '');
    element.setAttribute('aria-label', plainText);
    const visual = document.createElement('span');
    visual.setAttribute('aria-hidden', 'true');
    while (element.firstChild) visual.appendChild(element.firstChild);
    element.appendChild(visual);
    const walker = document.createTreeWalker(visual, NodeFilter.SHOW_TEXT);
    const nodes = [];
    while (walker.nextNode()) nodes.push(walker.currentNode);
    const characters = [];
    for (const node of nodes) {
      const fragment = document.createDocumentFragment();
      const parts = segmenter ? [...segmenter.segment(node.textContent)].map(s => s.segment) : [...node.textContent];
      for (const text of parts) {
        if (/\s/.test(text)) { fragment.appendChild(document.createTextNode(text)); continue; }
        const char = document.createElement('span');
        char.className = 'char'; char.textContent = text;
        fragment.appendChild(char);
        characters.push({element: char, highlighted: Boolean(node.parentElement.closest('.highlight'))});
      }
      node.replaceWith(fragment);
    }
    return characters;
  }
  let heroChars = hasTunnel ? [] : splitCharacters(heroTitle);
  let statementChars = splitCharacters(statementTitle);
  let splitChars = splitCharacters(document.querySelector('#split-title'));
  function paintCharacters(chars, progress, spread, final, accent, ghost) {
    chars.forEach(({element, highlighted}, index) => {
      const t = reduced.matches ? 1 : clamp((progress * (1 + spread) - index / chars.length) / spread);
      let color, alpha = 1, blur = 0;
      const finish = highlighted ? green : final;
      if (t === 1) color = finish;
      else if (t < .35) { color = ghost; alpha = t / .35; blur = 4 * (1 - t / .35) + 1; }
      else if (t < .7) { color = blend(ghost, accent, (t - .35) / .35); blur = 1 - (t - .35) / .35; }
      else color = blend(accent, finish, (t - .7) / .3);
      element.style.color = `rgb(${color.join(',')})`;
      element.style.opacity = String(alpha);
      element.style.filter = blur > 0 && t > 0 ? `blur(${blur.toFixed(2)}px)` : 'none';
    });
  }

  const canvas = document.querySelector('#bowl');
  const context = canvas.getContext('2d', {alpha: false});
  const pixels = context?.createImageData(canvas.width, canvas.height);
  const keys = [0, .03, .08, .18, .4, .66, .87, 1.15, 1.43, 1.8];
  const values = [[.3,.34,.22],[.45,.38,.26],[.65,.38,.22],[.8,.38,.22],[.95,.38,.19],[1.05,.46,.16],[1.05,.66,.13],[1.1,.9,.1],[1.3,1.6,.1],[2.4,3,.1]];
  function bowlTarget(q) {
    if (q >= keys[keys.length - 1]) return [...values[values.length - 1]];
    let i = 0;
    while (i < keys.length - 2 && q > keys[i + 1]) i++;
    const t = clamp((q - keys[i]) / (keys[i + 1] - keys[i]));
    return values[i].map((n, c) => n + (values[i + 1][c] - n) * t);
  }
  function drawBowl(tip, half, softness) {
    if (!context) return;
    const aspect = innerWidth / innerHeight;
    const segments = [];
    // Signed distance to line segments rounds the bowl without point gaps.
    // Upscaling softens only this background, never the actual HTML text.
    for (let i = 0; i < 48; i++) {
      const y = -.3 + (tip + .3) * i / 47;
      const x = half * aspect * Math.pow(Math.max(0, 1 - y / Math.max(.001, tip)), .72);
      segments.push([x, y]);
    }
    for (let y = 0; y < canvas.height; y++) {
      const py = (y + .5) / canvas.height;
      for (let x = 0; x < canvas.width; x++) {
        const px = Math.abs((x + .5) / canvas.width - .5) * aspect;
        let minimum = Infinity;
        for (let i = 0; i < segments.length - 1; i++) {
          const [ax, ay] = segments[i], [bx, by] = segments[i + 1];
          const dx = bx - ax, dy = by - ay;
          const ratio = clamp(((px - ax) * dx + (py - ay) * dy) / Math.max(1e-10, dx * dx + dy * dy));
          const sx = px - ax - dx * ratio, sy = py - ay - dy * ratio;
          minimum = Math.min(minimum, sx * sx + sy * sy);
        }
        const inside = py < tip && px < half * aspect * Math.pow(Math.max(0, 1 - py / Math.max(.001, tip)), .72);
        const distance = Math.sqrt(minimum) * (inside ? -1 : 1) - .25;
        const g = 1 - smooth((distance + softness) / (2 * softness));
        const color = g < .38 ? blend(white, rim, smooth(g / .38)) : blend(rim, core, smooth((g - .38) / .62));
        const offset = (y * canvas.width + x) * 4;
        pixels.data[offset] = color[0]; pixels.data[offset + 1] = color[1]; pixels.data[offset + 2] = color[2]; pixels.data[offset + 3] = 255;
      }
    }
    context.putImageData(pixels, 0, 0);
  }

  let frame = null, lastTime = 0, started = performance.now();
  let current = bowlTarget(scrollY / innerHeight);
  let introCompleted = hasTunnel || reduced.matches || scrollY > 10;
  let lastHero = -1, lastStatement = -1, lastSplit = -1;
  let lastNavOn = false, lastProgress = -1;
  function start() { if (frame === null && !document.hidden) frame = requestAnimationFrame(render); }
  function render(now) {
    frame = null;
    if (document.hidden) return;
    if (now - lastTime < 30 && !reduced.matches) { start(); return; }
    lastTime = now;
    const elapsed = now - started;
    const height = innerHeight;
    const tunnelVel = Number(window.__bayesTunnelVelocity || 0);
    const q = (scrollY / height) + tunnelVel * .08;
    const target = bowlTarget(q);
    const p = clamp((q - .56) / 2.03);
    const splitTop = split ? split.getBoundingClientRect().top : height;
    const p2 = clamp((.8 - splitTop / height) / .65);
    const heroP = hasTunnel || reduced.matches ? 1 : clamp((elapsed - 150) / 1250);
    if (heroP !== lastHero) { paintCharacters(heroChars, heroP, .35, ink, green, white); lastHero = heroP; }
    if (statementChars.length && p !== lastStatement) { paintCharacters(statementChars, p, .16, ink, green, white); lastStatement = p; }
    if (splitChars.length && p2 !== lastSplit) { paintCharacters(splitChars, p2, .35, white, [190,225,173], [89,119,99]); lastSplit = p2; }
    const rise = reduced.matches ? 0 : .205 * Math.pow(1 - clamp((q - .69) / .74), 2) * height;
    if (statementTitle) statementTitle.style.transform = `translateY(${rise}px)`;
    if (statement) statement.classList.toggle('finished', reduced.matches || p >= .98);
    if (row) row.classList.toggle('visible', reduced.matches || p2 > .92);
    if (sheet) sheet.style.setProperty('--sheet-scale', reduced.matches ? '1' : String(1.08 - .08 * clamp(1 - splitTop / height)));
    const navOn = reduced.matches ? scrollY > height * .55 : p > .4;
    if (nav && navOn !== lastNavOn) {
      nav.classList.toggle('on', navOn);
      lastNavOn = navOn;
    }
    if (!introCompleted && scrollY > 10) introCompleted = true;
    if (!introCompleted) {
      const t = smooth((elapsed - 250) / 1050);
      current = [-.3 + .6 * t, .3 + .04 * t, .1 + .12 * t];
      if (t >= 1) introCompleted = true;
    } else current = current.map((value, i) => reduced.matches ? target[i] : value + (target[i] - value) * .18);
    // Pause background work when covered by the opaque panel or offscreen.
    if (splitTop > 0 || reduced.matches) {
      const drift = reduced.matches ? 0 : Math.max(0, 1 - q / 1.5);
      drawBowl(current[0] + Math.sin(now * .00033 + 1.3) * .02 * drift, current[1] + Math.sin(now * .0005) * .015 * drift, current[2]);
    }
    const settling = current.some((value, i) => Math.abs(value - target[i]) > .0005);
    const breathing = q < 1.5 && splitTop > 0;
    const progressChanged = lastProgress !== q;
    lastProgress = q;
    if (!reduced.matches && (heroP < 1 || !introCompleted || breathing || settling || progressChanged)) start();
  }
  window.addEventListener('scroll', start, {passive:true});
  window.addEventListener('resize', start);
  window.addEventListener('pageshow', start);
  document.addEventListener('visibilitychange', () => {
    if (document.hidden && frame !== null) { cancelAnimationFrame(frame); frame = null; }
    else start();
  });
  reduced.addEventListener('change', () => { lastHero = lastStatement = lastSplit = -1; introCompleted = true; start(); });
  window.addEventListener('bayes:languagechange', () => {
    heroChars = hasTunnel ? [] : splitCharacters(document.querySelector('#hero-title'));
    statementChars = splitCharacters(statementTitle);
    splitChars = splitCharacters(document.querySelector('#split-title'));
    lastHero = lastStatement = lastSplit = -1;
    start();
  });
  document.body.classList.add('js-ready', 'ready');
  start();
})();
