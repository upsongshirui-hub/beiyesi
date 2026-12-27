import {subjects} from './subjects.js';
import {courseIntros} from './course-intros.js?v=course-guide-1';

// Endless subject shelf. Every frame derives each book's pose from one continuous scroll value,
// so books never jump between copies (no CSS transitions on positions) and wrapping happens off-screen.
const $ = selector => document.querySelector(selector);
const viewport = $('#subject-viewport'), track = $('#subject-track'), dialog = $('.subject-dialog');
const probe = $('.shelf-probe'), live = $('#caption-live');
const reduced = matchMedia('(prefers-reduced-motion: reduce)');
const pad = n => String(n).padStart(2, '0');
const groups = {all:['全部科目','All subjects'], economics:['经济与金融','Economics & finance'], management:['管理与会计','Business & management'], data:['数据与方法','Data & methods']};
const en = () => window.BayesI18n.language === 'en';
const name = subject => en() ? subject.en : subject.title;
const byId = new Map(subjects.map(s => [s.id, s]));
const mod = (a, n) => ((a % n) + n) % n;
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
const smooth = x => x * x * (3 - 2 * x);
const ART = '/portal-assets/homepage/assets/subject-art.svg';
const LOOP_MIN = 6; // shorter lists stand still and centred, without repeated copies

window.BayesI18n.register({
  ...Object.fromEntries(Object.values(groups)), '科目分类':'Subject categories', '商科书架':'Business subject shelf',
  '从书架上选一门科目，进入你的课堂。':'Choose a volume to enter its classroom.', '上一本':'Previous volume', '下一本':'Next volume',
  '进入这门课':'Enter classroom', '选择身份':'Choose your role', '进入课堂':'Enter workspace',
  '学生登录':'Student sign-in', '教师登录':'Teacher sign-in',
  '进入学习空间':'Enter learning space', '进入教师空间':'Enter teacher space', '进入管理后台':'Enter admin console', '关闭':'Close',
  '返回书架':'Back to shelf', '课程介绍':'About the courses', '课程介绍翻页':'Course guide pages',
  '书架上的每一册，对应一门课程：它研究什么，你将学到什么。':'Each volume on the shelf is one course: what it studies, and what you will learn.',
});
window.BayesI18n.apply($('.course-library')); window.BayesI18n.apply($('.course-guide')); window.BayesI18n.apply(dialog);

// ---------- Markup for one bound volume (spine on the front, cover on the right-hand side) ----------
function art(s, cls) { return `<svg class="${cls}" aria-hidden="true" viewBox="0 0 200 130"><use href="${ART}#${s.id}"></use></svg>`; }
// Shelf covers use the same plate as the large entry cover, only scaled down, so the two always match.
function cover(s) { return `<span class="volume-face" aria-hidden="true">${poster(s)}<i class="shade"></i></span>`; }
// Cloth texture and binding light, defined once and shared by every cover.
document.body.insertAdjacentHTML('beforeend', `<svg aria-hidden="true" focusable="false" style="position:absolute;width:0;height:0;overflow:hidden"><defs>
  <pattern id="pv-cloth" width="4" height="4" patternUnits="userSpaceOnUse"><path d="M0 .5h4M.5 0v4" stroke="#000" stroke-opacity=".07" stroke-width="1"/><path d="M0 2.5h4" stroke="#fff" stroke-opacity=".06"/></pattern>
  <linearGradient id="pv-bind" x1="0" x2="1"><stop offset="0" stop-color="#000" stop-opacity=".3"/><stop offset=".05" stop-color="#000" stop-opacity="0"/><stop offset=".07" stop-color="#fff" stop-opacity=".14"/><stop offset=".1" stop-color="#fff" stop-opacity="0"/><stop offset=".95" stop-color="#000" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity=".16"/></linearGradient>
</defs></svg>`);
function makeBook(s) {
  const el = document.createElement('button');
  el.type = 'button'; el.className = 'subject-book'; el.tabIndex = -1; el.dataset.subject = s.id;
  el.setAttribute('data-no-translate', ''); el.setAttribute('aria-haspopup', 'dialog'); el.setAttribute('aria-controls', 'classroom-entry');
  el.style.setProperty('--book-color', s.color); el.style.setProperty('--book-ink', s.ink);
  el.innerHTML = `<span class="volume-spine" aria-hidden="true"><span class="spine-index">${s.vol}</span>${art(s,'spine-art')}<b class="spine-title" lang="zh-CN">${s.title}</b><span class="spine-foot">ZSBX</span><i class="shade"></i></span>${cover(s)}`;
  el.lift = 0; el.pose = '';
  return el;
}

// ---------- State ----------
let filtered = subjects;
let s = Math.max(0, subjects.findIndex(x => x.id === 'international-trade')), T = s; // scroll value / target, in book units
let H = 300, ws = 60, d = 200, gap = 6, P = 2200, W = innerWidth, range = 12, win = 1000, fade = 90, loops = true, coverX = 0;
const pool = new Map();            // virtual index -> element
let activeId = null, captionDir = 1, manualCaption = false;
let hovered = null, pointer = {x: -1e4, y: -1e4, inside: false};
let tiltX = 0, tiltY = 0, onCover = false;
let drag = null, ignoreClickUntil = 0, wheelTimer = 0;
let autoplay = !reduced.matches, autoFactor = 0, idleUntil = 0, hoverLeftAt = 0;
let pendingOpen = null, shelfButton = null, openState = null, closingSheet = false;

function measure() {
  const cs = getComputedStyle(probe);
  H = probe.offsetHeight; ws = parseFloat(cs.width); d = parseFloat(cs.paddingLeft); gap = parseFloat(cs.paddingRight);
  W = viewport.clientWidth || innerWidth; P = parseFloat(getComputedStyle(viewport).perspective) || 2200;
  track.style.setProperty('--h', H + 'px'); track.style.setProperty('--ws', ws + 'px'); track.style.setProperty('--d', d + 'px');
  // Books are shown inside the content column only and fade out just beyond it.
  win = Math.min($('.shelf-legend').clientWidth || W, W - 16); fade = clamp(W * .06, 28, 110);
  viewport.style.setProperty('--win', win + 'px'); viewport.style.setProperty('--fade', fade + 'px');
  range = Math.ceil((win / 2 + fade + d) / (ws + gap)) + 2;
}

// Books stand side by side according to how much room each one takes *right now*: a spine is narrow,
// a half-turned book is wider, the open cover widest. Neighbours make way continuously, so nothing overlaps mid-turn.
const zPull = o => o * (d / 2 - ws / 2 + .035 * H);
function footprint(r) {
  const o = openOf(r), a = o * Math.PI / 2, c = Math.cos(a), sn = Math.sin(a);
  const front = zPull(o) + (ws * sn + d * c) / 2;          // nearest edge of the turning box
  const grow = (P - d / 2) / Math.max(P * .5, P - front);  // perspective enlargement relative to the spines
  return (ws * c + d * sn) * grow + .1 * H * o;            // plus room for the slight lean of an open cover
}
function layout(lo, hi) {
  const xs = new Map(); let acc = 0, prev = null;
  for (let v = lo; v <= hi; v++) { const w = footprint(v - s); if (prev !== null) acc += prev / 2 + gap + w / 2; xs.set(v, acc); prev = w; }
  const n0 = Math.floor(s), f = s - n0, a = xs.get(n0) ?? 0, b = xs.get(n0 + 1) ?? a;
  const origin = a + (b - a) * f;
  for (const [v, x] of xs) xs.set(v, x - origin);
  return xs;
}
const openOf = r => smooth(Math.max(0, 1 - Math.abs(r)));
const subjectAt = v => filtered[mod(v, filtered.length)];
const activeIndex = () => mod(Math.round(s), filtered.length);
const interacted = (ms = 3200) => { idleUntil = performance.now() + ms; pendingOpen = null; };

function syncPool() {
  const lo = loops ? Math.floor(s) - range : 0, hi = loops ? Math.ceil(s) + range : filtered.length - 1;
  for (const [v, el] of pool) if (v < lo || v > hi) { if (el === hovered) hovered = null; el.remove(); pool.delete(v); }
  for (let v = lo; v <= hi; v++) if (!pool.has(v)) { const el = makeBook(subjectAt(v)); el.v = v; pool.set(v, el); track.append(el); el.pose = ''; }
}

function render(dt) {
  syncPool();
  const target = Math.round(T), n = filtered.length, limit = win / 2 + fade + d * .6;
  const keys = [...pool.keys()], xs = layout(Math.min(...keys), Math.max(...keys));
  let shift = 0;
  if (!loops) { // keep the short row centred as a group
    const left = xs.get(0) - footprint(-s) / 2, right = xs.get(n - 1) + footprint(n - 1 - s) / 2;
    shift = -(left + right) / 2;
  }
  for (const [v, el] of pool) {
    const r = v - s, x = xs.get(v) + shift;
    if (Math.abs(x) > limit) { if (!el.hidden) el.hidden = true; continue; }
    if (el.hidden) el.hidden = false;
    if (v === Math.round(s)) coverX = x;
    const o = openOf(r);
    const want = el === hovered && Math.abs(r) > .5 ? 1 : 0;
    el.lift += (want - el.lift) * (reduced.matches ? 1 : 1 - Math.exp(-12 * dt));
    if (Math.abs(want - el.lift) < .002) el.lift = want;
    const y = -o * .03 * H - el.lift * .05 * H, z = zPull(o);
    // Turn about the book's centre (not its bottom edge) so the lean stays symmetric between neighbours.
    const pose = `translate3d(${x.toFixed(2)}px,${(y - H / 2).toFixed(2)}px,${z.toFixed(2)}px) rotateZ(${(-3.2 * o).toFixed(3)}deg) rotateX(${(tiltX * o).toFixed(3)}deg) rotateY(${(-90 * o + tiltY * o).toFixed(3)}deg) translateY(${(H / 2).toFixed(2)}px)`;
    if (pose !== el.pose) {
      el.pose = pose; el.style.transform = pose; el.style.zIndex = String(Math.round(200 - Math.abs(r) * 4));
      el.style.setProperty('--spine-shade', (o * .55).toFixed(3)); el.style.setProperty('--cover-shade', ((1 - o) * .5).toFixed(3));
    }
    const isActive = v === target;
    if (isActive !== el.classList.contains('active')) {
      el.classList.toggle('active', isActive); el.tabIndex = isActive ? 0 : -1;
      if (isActive) { const sub = subjectOf(el); el.removeAttribute('aria-hidden'); el.setAttribute('aria-label', en() ? `Open ${sub.en}` : `翻开《${sub.title}》`); }
      else { el.setAttribute('aria-hidden', 'true'); el.removeAttribute('aria-label'); }
    }
  }
}
const subjectOf = el => byId.get(el.dataset.subject);

// ---------- Caption: each line slides through its own mask ----------
function swapLine(line, text, dir) {
  let sizer = line.querySelector('.cap-sizer');
  if (!sizer) { line.textContent = ''; sizer = document.createElement('span'); sizer.className = 'cap-sizer'; line.append(sizer); }
  if (sizer.textContent === text && line.querySelector('.cap-text:not(.leaving)')) return;
  sizer.textContent = text;
  const span = document.createElement('span'); span.className = 'cap-text'; span.textContent = text; line.append(span);
  if (reduced.matches || !dir) { for (const old of line.querySelectorAll('.cap-text')) if (old !== span) old.remove(); return; }
  const opts = {duration: 620, easing: 'cubic-bezier(.2,.8,.2,1)', fill: 'both'};
  span.animate([{transform: `translateY(${dir * 105}%)`}, {transform: 'translateY(0)'}], opts);
  for (const old of line.querySelectorAll('.cap-text:not(.leaving)')) {
    if (old === span) continue;
    old.classList.add('leaving');
    const from = getComputedStyle(old).transform;
    old.getAnimations().forEach(a => a.cancel());
    old.animate([{transform: from === 'none' ? 'translateY(0)' : from}, {transform: `translateY(${-dir * 105}%)`}], opts).finished.then(() => old.remove(), () => old.remove());
  }
}
function updateCaption(force = false) {
  const subject = filtered[activeIndex()];
  if (!force && subject.id === activeId) return;
  const dir = force && activeId === null ? 0 : captionDir;
  activeId = subject.id;
  const count = filtered.length, label = `VOL. ${subject.vol}  /  ${groups[subject.group][en() ? 1 : 0]}`;
  $('#volume-count').textContent = en() ? `${pad(count)} VOLUMES` : `${pad(count)} 册`;
  $('#volume-number').textContent = `${pad(activeIndex() + 1)} / ${pad(count)}`;
  swapLine($('#subject-category'), label, dir);
  swapLine($('#subject-name'), name(subject), dir);
  swapLine($('#subject-blurb'), subject.description[en() ? 1 : 0], dir);
  // Announce only changes the visitor asked for; the automatic drift stays silent.
  live.setAttribute('aria-live', manualCaption ? 'polite' : 'off');
  live.textContent = `${name(subject)}，${subject.description[en() ? 1 : 0]}`;
  manualCaption = false;
}

// ---------- Main loop ----------
let last = performance.now();
function frame(now) {
  const dt = Math.min(.05, (now - last) / 1000); last = now;
  // Automatic right-to-left drift: lingers on each cover, glides between them.
  const focusVisible = viewport.contains(document.activeElement) && document.activeElement.matches(':focus-visible');
  const hoverHold = hovered || now - hoverLeftAt < 260;
  const running = loops && autoplay && !reduced.matches && !drag && !hoverHold && !focusVisible && !dialog.open && now > idleUntil && pendingOpen === null;
  autoFactor += ((running ? 1 : 0) - autoFactor) * (1 - Math.exp(-(running ? 2.2 : hoverHold ? 14 : 9) * dt));
  if (autoFactor > .004) {
    // Slow while a cover faces the visitor, quicker between covers (about 3.6 s per volume).
    const f = mod(s, 1), ds = (.075 + 1.0 * Math.sin(Math.PI * f) ** 2) * autoFactor * dt;
    s += ds; T += ds; captionDir = 1;
  } else if (!running && !drag && !wheelTimer && Math.abs(T - Math.round(T)) > 1e-6) {
    T = Math.round(T); // came to rest between two books: settle on the nearer one
  }
  const k = reduced.matches ? 1e3 : drag ? 18 : 5.2;
  s += (T - s) * Math.min(1, 1 - Math.exp(-k * dt));
  if (Math.abs(T - s) < 1e-4) s = T;
  if (Math.abs(T - s) > 1e-3) captionDir = Math.sign(T - s);
  // Keep the numbers small; shifting by whole loops changes nothing visible.
  const loop = filtered.length * 40;
  if (loops && Math.abs(s) > loop) {
    const shift = Math.sign(s) * loop, moved = [...pool]; s -= shift; T -= shift; pool.clear();
    for (const [v, el] of moved) { el.v = v - shift; pool.set(el.v, el); }
    if (pendingOpen !== null) pendingOpen -= shift;
  }
  // The open cover leans gently toward the pointer.
  const settled = Math.abs(T - s) < .3;
  const vr = viewport.getBoundingClientRect(), cx = vr.left + W / 2 + coverX, cy = vr.top + track.offsetTop - H / 2;
  onCover = pointer.inside && settled && !dialog.open && Math.abs(pointer.x - cx) < d * .55 && Math.abs(pointer.y - cy) < H * .55;
  const ty = onCover ? clamp((pointer.x - cx) / (d * .55), -1, 1) * 8 : 0, tx = onCover ? -clamp((pointer.y - cy) / (H / 2), -1, 1) * 5 : 0;
  const e = reduced.matches ? 1 : 1 - Math.exp(-7 * dt);
  tiltY += (ty - tiltY) * e; tiltX += (tx - tiltX) * e;
  viewport.classList.toggle('on-cover', onCover);
  render(dt);
  updateCaption();
  if (pendingOpen !== null && Math.abs(T - s) < .02) { const v = pendingOpen; pendingOpen = null; s = T; render(0); openSubject(pool.get(v)); }
  requestAnimationFrame(frame);
}

// ---------- Navigation ----------
const fit = t => loops ? t : clamp(t, 0, filtered.length - 1);
function goTo(target, focus = false) {
  manualCaption = true; interacted(); T = loops ? target : mod(Math.round(target), filtered.length);
  if (focus) requestAnimationFrame(() => pool.get(Math.round(T))?.focus({preventScroll: true}));
}
const step = (delta, focus = false) => goTo(Math.round(T) + delta, focus);

function activeAt(x, y) {
  const el = pool.get(Math.round(s)), r = el && !el.hidden && el.querySelector('.volume-face').getBoundingClientRect();
  return r && x >= r.left && x <= r.right && y >= r.top && y <= r.bottom ? el : null;
}
viewport.addEventListener('click', event => {
  if (performance.now() < ignoreClickUntil) return;
  // The turned-out cover always wins, even where a neighbour's edge is technically under the pointer.
  const el = activeAt(event.clientX, event.clientY) || event.target.closest('.subject-book');
  if (!el) return;
  if (el.v === Math.round(s) && Math.abs(T - s) < .5) { s = T = el.v; openSubject(el); return; }
  // A spine first slides to the centre and turns out, then its sheet opens.
  goTo(el.v); pendingOpen = el.v;
});
$('.shelf-filters').addEventListener('click', event => {
  const button = event.target.closest('[data-group]'); if (!button) return;
  for (const filter of document.querySelectorAll('.shelf-filters button')) filter.setAttribute('aria-pressed', String(filter === button));
  const current = filtered[activeIndex()];
  filtered = button.dataset.group === 'all' ? subjects : subjects.filter(x => x.group === button.dataset.group);
  const keep = filtered.indexOf(current); setLoops();
  for (const el of pool.values()) el.remove(); pool.clear(); hovered = null;
  s = T = keep < 0 ? 0 : keep; activeId = null; manualCaption = true; interacted();
  render(0); updateCaption(true); guidePage = 1; renderGuide(true);
  if (!reduced.matches) track.animate([{transform: `translateX(${W * .12}px)`}, {transform: 'none'}], {duration: 700, easing: 'cubic-bezier(.2,.8,.2,1)'});
});
for (const btn of document.querySelectorAll('[data-browse]')) btn.addEventListener('click', () => step(Number(btn.dataset.browse)));
$('#enter-subject').addEventListener('click', () => { s = T = Math.round(T); render(0); openSubject(pool.get(Math.round(T))); });
function setLoops() { loops = filtered.length >= LOOP_MIN; }
viewport.addEventListener('keydown', event => {
  if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') { event.preventDefault(); step(event.key === 'ArrowRight' ? 1 : -1, true); }
  else if (event.key === 'Home' || event.key === 'End') {
    event.preventDefault(); const base = Math.round(T) - activeIndex();
    goTo(event.key === 'Home' ? base : base + filtered.length - 1, true);
  }
});
viewport.addEventListener('wheel', event => {
  if (event.ctrlKey || dialog.open) return;
  const delta = (Math.abs(event.deltaX) > Math.abs(event.deltaY) ? event.deltaX : event.deltaY) * (event.deltaMode === 1 ? 16 : 1);
  if (!delta) return; event.preventDefault();
  manualCaption = true; interacted(); T = fit(T + delta / (ws + gap) * .45);
  clearTimeout(wheelTimer); wheelTimer = setTimeout(() => { wheelTimer = 0; T = Math.round(T); }, 160);
}, {passive: false});

// Pointer: hover pauses the drift; dragging scrubs the shelf continuously.
viewport.addEventListener('pointerover', event => { const el = event.target.closest('.subject-book'); if (el) hovered = el; });
viewport.addEventListener('pointerout', event => {
  const el = event.target.closest('.subject-book');
  if (el && el === hovered && !el.contains(event.relatedTarget)) { hovered = null; hoverLeftAt = performance.now(); }
});
viewport.addEventListener('pointermove', event => {
  pointer = {x: event.clientX, y: event.clientY, inside: true};
  if (!drag || event.pointerId !== drag.id) return;
  const dx = event.clientX - drag.x, dy = event.clientY - drag.y;
  if (!drag.shifted) {
    if (Math.abs(dy) > 10 && Math.abs(dy) > Math.abs(dx)) { drag = null; return; }
    if (Math.abs(dx) < 8) return;
    drag.shifted = true; viewport.setPointerCapture(event.pointerId); viewport.classList.add('is-dragging');
  }
  manualCaption = true; interacted(); T = fit(drag.T - dx / (ws + gap));
});
viewport.addEventListener('pointerleave', () => { pointer.inside = false; if (hovered) { hovered = null; hoverLeftAt = performance.now(); } });
viewport.addEventListener('pointerdown', event => {
  if (!event.isPrimary || event.button !== 0) return;
  drag = {id: event.pointerId, x: event.clientX, y: event.clientY, T, shifted: false};
  if (event.pointerType !== 'mouse') interacted(4000);
});
function endDrag(event) {
  if (!drag || drag.id !== event.pointerId) return;
  if (drag.shifted) { ignoreClickUntil = performance.now() + 220; T = Math.round(T); interacted(); }
  drag = null; viewport.classList.remove('is-dragging');
}
window.addEventListener('pointerup', endDrag); window.addEventListener('pointercancel', endDrag);
addEventListener('resize', () => { measure(); setLoops(); for (const el of pool.values()) el.pose = ''; });

// ---------- Opening a volume: a sheet of paper grows out of its cover ----------
function poster(subject) {
  const t = subject.title, size = Math.min(54, Math.floor(286 / t.length));
  const enSize = subject.en.length > 18 ? 17 : 20;
  return `<svg class="poster" viewBox="0 0 393 600" aria-hidden="true" fill="none" stroke="none" style="color:${subject.ink}">
<g>
  <rect width="393" height="600" rx="7" fill="${subject.color}"/><rect width="393" height="600" rx="7" fill="url(#pv-cloth)"/><rect width="393" height="600" rx="7" fill="url(#pv-bind)"/>
  <rect x="33" y="24" width="338" height="552" fill="none" stroke="currentColor" stroke-opacity=".45"/>
  <g fill="currentColor" text-anchor="middle">
    <path d="M74 52h246M74 79h246" stroke="currentColor" stroke-width="1"/>
    <text x="197" y="70" font-family="ui-monospace,Consolas,monospace" font-size="10.5" letter-spacing="1.6">SMART BUSINESS · VOL. ${subject.vol}</text>
    <text x="202" y="${170 + size * .2}" font-family="Georgia,'Songti SC','STSong','SimSun',serif" font-weight="600" font-size="${size}" letter-spacing="${size * .06}" lang="zh-CN">${t}</text>
    <text x="202" y="${222 + size * .1}" font-family="Georgia,serif" font-style="italic" font-size="${enSize}">${subject.en}</text>
    <text x="202" y="550" font-family="ui-monospace,Consolas,monospace" font-size="11" letter-spacing="2">SCHOOL OF BUSINESS</text>
  </g>
  <use href="${ART}#${subject.id}" x="44" y="262" width="316" height="206"/>
</g></svg>`;
}
function coverRect(el) {
  // The un-rotated rectangle of the turned-out cover, centred where it appears on screen.
  // A w×h box turned by θ has a bounding box of (w·cosθ + h·sinθ) × (h·cosθ + w·sinθ).
  const face = el?.querySelector('.volume-face'), r = face?.getBoundingClientRect();
  if (!r || !r.width) return {left: innerWidth / 2 - 60, right: innerWidth / 2 + 60, top: innerHeight / 2 - 90, bottom: innerHeight / 2 + 90};
  const a = 3.2 * Math.PI / 180, ratio = d / H, h = r.height / (Math.cos(a) + ratio * Math.sin(a)), w = h * ratio;
  const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
  return {left: cx - w / 2, right: cx + w / 2, top: cy - h / 2, bottom: cy + h / 2};
}
function syncEntryActions(subject) {
  if (!subject) return;
  const studentLink = $('#subject-student');
  const teacherLink = $('#subject-teacher');
  const roleLabelEl = dialog.querySelector('.role-label span');
  const linksWrap = dialog.querySelector('.role-links > span');
  const sess = window.BayesHomeSession?.state;
  const authed = Boolean(sess?.authenticated && sess?.user);
  const role = authed ? sess.user.role : '';
  const t = key => window.BayesI18n?.t(key) || key;

  if (authed && role === 'student') {
    if (roleLabelEl) { roleLabelEl.dataset.i18n = '进入课堂'; roleLabelEl.textContent = t('进入课堂'); }
    studentLink.hidden = false;
    studentLink.classList.add('primary');
    studentLink.href = '/student/';
    const stuSpan = studentLink.querySelector('span');
    if (stuSpan) { stuSpan.dataset.i18n = '进入学习空间'; stuSpan.textContent = t('进入学习空间'); }
    teacherLink.hidden = true;
    teacherLink.classList.remove('primary');
    linksWrap?.classList.add('is-single');
  } else if (authed && role === 'teacher') {
    if (roleLabelEl) { roleLabelEl.dataset.i18n = '进入课堂'; roleLabelEl.textContent = t('进入课堂'); }
    studentLink.hidden = true;
    studentLink.classList.remove('primary');
    teacherLink.hidden = false;
    teacherLink.classList.add('primary');
    teacherLink.href = '/teacher/#dashboard';
    const teaSpan = teacherLink.querySelector('span');
    if (teaSpan) { teaSpan.dataset.i18n = '进入教师空间'; teaSpan.textContent = t('进入教师空间'); }
    linksWrap?.classList.add('is-single');
  } else if (authed && role === 'admin') {
    if (roleLabelEl) { roleLabelEl.dataset.i18n = '进入课堂'; roleLabelEl.textContent = t('进入课堂'); }
    studentLink.hidden = false;
    studentLink.classList.add('primary');
    studentLink.href = '/admin/';
    const admSpan = studentLink.querySelector('span');
    if (admSpan) { admSpan.dataset.i18n = '进入管理后台'; admSpan.textContent = t('进入管理后台'); }
    teacherLink.hidden = true;
    teacherLink.classList.remove('primary');
    linksWrap?.classList.add('is-single');
  } else {
    if (roleLabelEl) { roleLabelEl.dataset.i18n = '选择身份'; roleLabelEl.textContent = t('选择身份'); }
    studentLink.hidden = false;
    studentLink.classList.add('primary');
    studentLink.href = '/login?' + new URLSearchParams({portal: 'student', subject: subject.id});
    const stuSpan = studentLink.querySelector('span');
    if (stuSpan) { stuSpan.dataset.i18n = '学生登录'; stuSpan.textContent = t('学生登录'); }
    teacherLink.hidden = false;
    teacherLink.classList.remove('primary');
    teacherLink.href = '/login?' + new URLSearchParams({portal: 'teacher', subject: subject.id});
    const teaSpan = teacherLink.querySelector('span');
    if (teaSpan) { teaSpan.dataset.i18n = '教师登录'; teaSpan.textContent = t('教师登录'); }
    linksWrap?.classList.remove('is-single');
  }
}

function openSubject(el) {
  if (!el || dialog.open) return;
  const subject = subjectOf(el); shelfButton = el;
  $('#subject-specimen').innerHTML = poster(subject);
  $('#sheet-number').textContent = `PLATE Nº ${subject.vol}`;
  $('#subject-dialog-kicker').textContent = `VOL. ${subject.vol}  /  ${groups[subject.group][en() ? 1 : 0]}`;
  $('#subject-dialog-title').textContent = name(subject);
  $('#subject-dialog-en').textContent = en() ? subject.title : subject.en;
  $('#subject-dialog-note').textContent = subject.description[en() ? 1 : 0];
  syncEntryActions(subject);
  const from = coverRect(el);
  dialog.showModal(); document.body.classList.add('dialog-open'); dialog.scrollTop = 0;
  openState = {subject};
  if (reduced.matches) return;
  // The cover lifts off the shelf and grows into the large plate while the paper sheet fades in behind it.
  const book = $('#subject-specimen'), to = book.getBoundingClientRect();
  const scale = (from.right - from.left) / book.offsetWidth;
  const dx = (from.left + from.right - to.left - to.right) / 2, dy = (from.top + from.bottom - to.top - to.bottom) / 2;
  el.classList.add('landing');
  $('.sheet-paper').animate([{opacity: 0}, {opacity: 1}], {duration: 560, easing: 'ease-in-out', fill: 'both'});
  $('.sheet-bar').animate([{opacity: 0}, {opacity: 1}], {duration: 400, delay: 420, fill: 'both'});
  dialog.querySelectorAll('.rise > *').forEach((line, i) => {
    line.animate([{transform: 'translateY(115%)'}, {transform: 'translateY(0)'}], {duration: 900, delay: 480 + i * 75, easing: 'cubic-bezier(.2,.8,.2,1)', fill: 'both'});
  });
  book.animate([{transform: `translate(${dx}px,${dy}px) scale(${scale}) rotate(-3.2deg)`}, {transform: 'rotate(-1.4deg)'}],
    {duration: 900, easing: 'cubic-bezier(.66,0,.2,1)', fill: 'both'}).finished.then(() => el.classList.remove('landing'), () => {});
}
function closeSubject() {
  if (!dialog.open || closingSheet) return;
  closingSheet = true;
  const target = shelfButton?.isConnected ? shelfButton : pool.get(Math.round(T));
  for (const node of [dialog, ...dialog.querySelectorAll('*')]) node.getAnimations().forEach(a => a.cancel());
  if (reduced.matches || !target) { dialog.close(); return; }
  // The large cover shrinks and flies back onto its place on the shelf while the paper sheet fades away.
  const book = $('#subject-specimen'), from = book.getBoundingClientRect(), to = coverRect(target);
  const scale = (to.right - to.left) / book.offsetWidth;
  const dx = (to.left + to.right - from.left - from.right) / 2, dy = (to.top + to.bottom - from.top - from.bottom) / 2;
  target.classList.add('landing');
  dialog.querySelectorAll('.rise > *').forEach(line => {
    line.getAnimations().forEach(a => a.cancel());
    line.animate([{transform: 'translateY(0)'}, {transform: 'translateY(115%)'}], {duration: 300, easing: 'cubic-bezier(.5,0,.75,0)', fill: 'both'});
  });
  $('.sheet-bar').animate([{opacity: 1}, {opacity: 0}], {duration: 260, fill: 'both'});
  $('.sheet-paper').animate([{opacity: 1}, {opacity: 0}], {duration: 520, delay: 140, easing: 'ease-in-out', fill: 'both'});
  book.animate([{transform: 'rotate(-1.4deg)'}, {transform: `translate(${dx}px,${dy}px) scale(${scale}) rotate(-3.2deg)`}], {duration: 820, easing: 'cubic-bezier(.62,0,.22,1)', fill: 'both'}).finished.then(() => dialog.close(), () => dialog.close());
}
$('.sheet-close').addEventListener('click', closeSubject);
dialog.addEventListener('cancel', event => { event.preventDefault(); closeSubject(); });
dialog.addEventListener('close', () => {
  closingSheet = false; openState = null;
  for (const node of [dialog, ...dialog.querySelectorAll('*')]) node.getAnimations().forEach(a => a.cancel());
  for (const el of pool.values()) el.classList.remove('landing');
  if (!document.querySelector('dialog[open]')) document.body.classList.remove('dialog-open');
  const target = shelfButton?.isConnected ? shelfButton : pool.get(Math.round(T));
  target?.focus({preventScroll: true}); interacted(1800);
});
window.addEventListener('bayes:sessionchange', () => { if (openState?.subject) syncEntryActions(openState.subject); });
window.addEventListener('bayes:languagechange', () => { updateCaption(true); renderGuide(); if (openState?.subject) syncEntryActions(openState.subject); for (const el of pool.values()) el.classList.remove('active'); });
reduced.addEventListener?.('change', () => { autoplay = !reduced.matches; });

// ---------- Course guide below the shelf: the book on the left, what the course is about on the right ----------
// Ten volumes to a page; it follows the shelf's subject filter. Information only, no links into the platform.
const GUIDE_PAGE = 10;
const guideList = $('#guide-list'), guidePager = $('#guide-pager');
let guidePage = 1;
const L = pair => pair?.[en() ? 1 : 0] ?? '';
function guideEntry(subject, i) {
  const info = courseIntros[subject.id] || {}, other = en() ? subject.title : subject.en;
  return `<article class="guide-entry" style="--i:${i}" aria-labelledby="guide-${subject.id}">
    <div class="guide-book" aria-hidden="true"><div class="guide-cover">${poster(subject)}</div></div>
    <div class="guide-text">
      <p class="guide-kicker">VOL. ${subject.vol} &nbsp;/&nbsp; ${groups[subject.group][en() ? 1 : 0]}</p>
      <h3 id="guide-${subject.id}">${name(subject)}<span lang="${en() ? 'zh-CN' : 'en'}">${other}</span></h3>
      ${info.question ? `<p class="guide-question">${L(info.question)}</p>` : ''}
      <p class="guide-intro">${L(info.intro) || subject.description[en() ? 1 : 0]}</p>
      ${info.topics ? `<p class="guide-topics-label">${en() ? 'Core topics' : '核心主题'}</p><ul class="guide-topics">${L(info.topics).map(x => `<li>${x}</li>`).join('')}</ul>` : ''}
    </div>
  </article>`;
}
function renderGuide(animate = false) {
  const count = Math.max(1, Math.ceil(filtered.length / GUIDE_PAGE));
  guidePage = clamp(guidePage, 1, count);
  const start = (guidePage - 1) * GUIDE_PAGE;
  guideList.innerHTML = filtered.slice(start, start + GUIDE_PAGE).map(guideEntry).join('');
  guideList.setAttribute('data-no-translate', '');
  $('#guide-count').innerHTML = `<i aria-hidden="true"></i>${en() ? `${pad(filtered.length)} COURSES` : `${pad(filtered.length)} 门课程`}`;
  guidePager.hidden = count < 2;
  guidePager.innerHTML = count < 2 ? '' : `<button type="button" data-guide-step="-1" aria-label="${en() ? 'Previous page' : '上一页'}"${guidePage <= 1 ? ' disabled' : ''}>←</button>`
    + `<span>${pad(guidePage)} / ${pad(count)}</span>`
    + `<button type="button" data-guide-step="1" aria-label="${en() ? 'Next page' : '下一页'}"${guidePage >= count ? ' disabled' : ''}>→</button>`;
  if (animate && !reduced.matches) guideList.animate([{opacity: 0, transform: 'translateY(12px)'}, {opacity: 1, transform: 'none'}], {duration: 520, easing: 'cubic-bezier(.2,.8,.2,1)'});
  revealGuide();
}
guidePager.addEventListener('click', event => {
  const b = event.target.closest('[data-guide-step]'); if (!b || b.disabled) return;
  guidePage += Number(b.dataset.guideStep); renderGuide(true);
  const top = $('.course-guide').getBoundingClientRect().top + scrollY - 90;
  scrollTo({top, behavior: reduced.matches ? 'instant' : 'smooth'});
});
// Each entry rises into place the first time it scrolls into view.
const guideSeen = 'IntersectionObserver' in window && !reduced.matches
  ? new IntersectionObserver(entries => { for (const e of entries) if (e.isIntersecting) { e.target.classList.add('seen'); guideSeen.unobserve(e.target); } }, {rootMargin: '0px 0px -8% 0px'})
  : null;
function revealGuide() {
  for (const el of guideList.children) { if (guideSeen && !el.classList.contains('seen')) { el.classList.add('pending'); guideSeen.observe(el); } else el.classList.add('seen'); }
}

measure(); setLoops(); render(0); updateCaption(true); renderGuide();
idleUntil = performance.now() + 1600; // let the first cover settle before the shelf starts to drift
requestAnimationFrame(t => { last = t; frame(t); });
