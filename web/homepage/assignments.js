import {subjects} from './subjects.js';
import {figure, figureParts, ACCENT, SERIF, SANS, esc, tint} from './gallery-figures.js?v=feed-2';

// 作业展示：学生在学生端提交、教师在教师端审核通过的作品，在这里公开。
// 只读取 /api/v1/public/gallery（只含审核通过的作品）；还没有通过的作品时显示空状态，不展出示例作品。
// gallery-data.js 里的示例作品暂不展出（文件保留，以后需要时可重新接回）。
// 点赞、收藏、评论通过 /api/v1/public/gallery/{id}/social 持久化到服务器数据库，全站访客可见。
const $ = selector => document.querySelector(selector);
const reduced = matchMedia('(prefers-reduced-motion: reduce)');
const narrow = matchMedia('(max-width: 760px)');
const VISITOR_STORAGE_KEY = 'bayes-gallery-visitor-id';
const NICKNAME_STORAGE_KEY = 'bayes-gallery-nickname';
const bySubject = new Map(subjects.map(s => [s.id, s]));
const ART = '/portal-assets/homepage/assets/subject-art.svg';
let works = [], byWork = new Map(), number = new Map();
function useWorks(list) {
  works = list;
  byWork = new Map(works.map(w => [w.id, w]));
  number = new Map(works.map((w, i) => [w.id, String(i + 1).padStart(2, '0')]));
}
useWorks([]);
// Approved student uploads arrive as one HTML page or Jupyter notebook; they are viewed in a sandboxed frame.
// Works kept as files in works/ (w.file) behave the same way. "查看详情" opens the whole work full-page at /assignments/view.
const WORKS = '/portal-assets/homepage/works/';
const uploaded = w => w.kind === 'upload' || !!w.file;
const contentUrl = w => w.file ? WORKS + encodeURIComponent(w.file.view) : `/api/v1/public/gallery/${encodeURIComponent(w.id)}/content`;
// A static page under /portal-assets works as soon as the file exists, without restarting the backend.
const detailUrl = w => `/assignments/view?work=${encodeURIComponent(w.id)}`;
const FRAME = 'sandbox="allow-scripts allow-popups allow-modals allow-downloads" allow="fullscreen"';
// A slow server or network is not the same as "nothing published": the list is retried, and if it still cannot
// be fetched the page says so and offers to try again, instead of claiming there is no work.
let loadFailed = false;
async function loadApproved() {
  for (const wait of [15000, 20000]) {
    try {
      const response = await fetch('/api/v1/public/gallery', {credentials: 'omit', signal: AbortSignal.timeout(wait)});
      if (!response.ok || !response.headers.get('content-type')?.includes('application/json')) throw new Error(String(response.status));
      const items = (await response.json()).items;
      loadFailed = false;
      if (!Array.isArray(items) || !items.length) return false;
      useWorks(items.filter(w => bySubject.has(w.subject) || w.subject === 'other').map(w => ({...w, kind: 'upload'})));
      return works.length > 0;
    } catch { loadFailed = true; }
  }
  return false;
}
const en = () => window.BayesI18n?.language === 'en';
const t = (zh, enText) => en() ? enText : zh;
const OTHER = {id: 'other', title: '其他', en: 'Other'};
const subjectOf = w => bySubject.get(w.subject) || OTHER;
const subjectName = s => en() ? s.en : s.title;
const accent = w => ACCENT[w.subject] || '#1f3a2f';

window.BayesI18n?.register({
  '学生提交，教师审核通过后展出': 'Submitted by students, shown once a teacher approves', '当前为示例作品': 'Sample work for now', '正在加载作品…': 'Loading work…', '搜索作品标题、作者或班级': 'Search titles, authors or classes', '全部作品': 'All work',
  '作品如何来到这里': 'How work gets here', '学生端提交': 'Submitted by students', '教师端审核': 'Reviewed by teachers', '通过后公开展出': 'Shown once approved',
  '示例作品': 'Sample work', '当前作品与数据均为演示示例，正式开放后替换为已获授权的学生作业。': 'All work and data shown are samples. They will be replaced by student work published with permission.',
  '教师推荐': 'Teachers’ picks', '展厅 · 全部作品': 'The hall · All work',
  '每件作品都按「研究问题 → 方法与证据 → 主要发现」展开，并附任课教师的点评。': 'Each piece reads as question → method and evidence → findings, with a note from the teacher who reviewed it.',
  '按学科筛选': 'Filter by subject', '搜索作品': 'Search work', '搜索研究问题、作者或班级': 'Search questions, authors or classes', '查看全部学科': 'Show all subjects',
  '上一页': 'Previous page', '下一页': 'Next page', '页面缩略图': 'Pages', '关闭': 'Close', '教师点评': 'Teacher’s note',
  '读者互动': 'Reader responses',
  '全站互动：点赞、收藏与评论实时保存在服务器，所有访客都可见。': 'Site-wide responses: likes, saves and comments are stored on the server for all visitors.',
  '署名（选填）': 'Name (optional)',
  '署名（选填，默认显示为「访客」）': 'Name (optional, defaults to Visitor)',
  '复制链接': 'Copy link', '作品翻页': 'Pages of work', '经教师审核通过的学生作品': 'Student work approved by teachers', '写下你的看法': 'Your thoughts', '比如：哪一页的证据最有说服力？': 'For example: which page has the most convincing evidence?', '发表评论': 'Post comment',
});
window.BayesI18n?.apply($('.gallery')); window.BayesI18n?.apply($('#work-dialog'));

// ---------- Site-wide persisted responses ----------
function getVisitorId() {
  try {
    let existing = localStorage.getItem(VISITOR_STORAGE_KEY) || '';
    if (/^[A-Za-z0-9_-]{16,64}$/.test(existing)) return existing;
    const next = typeof crypto?.randomUUID === 'function'
      ? crypto.randomUUID().replace(/-/g, '')
      : [...crypto.getRandomValues(new Uint8Array(16))].map(b => b.toString(16).padStart(2, '0')).join('');
    localStorage.setItem(VISITOR_STORAGE_KEY, next);
    return next;
  } catch {
    return '';
  }
}
const visitorId = getVisitorId();
const socialCache = new Map();
let socialSeq = 0, reactionBusy = false, commentBusy = false;

function readSavedNickname() {
  try { return localStorage.getItem(NICKNAME_STORAGE_KEY) || ''; } catch { return ''; }
}
function saveNickname(name) {
  try {
    if (name) localStorage.setItem(NICKNAME_STORAGE_KEY, name);
    else localStorage.removeItem(NICKNAME_STORAGE_KEY);
  } catch {}
}
function socialStateFor(work) {
  if (!work) return {like_count: 0, save_count: 0, comment_count: 0, liked: false, saved: false, comments: [], viewer: null, loading: false};
  if (!socialCache.has(work.id)) {
    const s = work.social || {};
    socialCache.set(work.id, {
      like_count: Number(s.likes) || 0,
      save_count: Number(s.saves) || 0,
      comment_count: Number(s.comments) || 0,
      liked: false,
      saved: false,
      comments: [],
      viewer: null,
      loading: false,
      loaded: false,
    });
  }
  return socialCache.get(work.id);
}
async function socialFetch(path, options = {}) {
  const headers = {'Accept': 'application/json', ...(options.headers || {})};
  if (visitorId) headers['X-Gallery-Visitor'] = visitorId;
  const response = await fetch(path, {credentials: 'same-origin', ...options, headers});
  let body = null;
  try { body = await response.json(); } catch {}
  if (!response.ok) {
    const err = new Error(body?.message || `HTTP ${response.status}`);
    err.status = response.status;
    err.code = body?.code || '';
    throw err;
  }
  return body;
}
function formatDate(iso, short = false) {
  const [y, m, d] = String(iso || '').slice(0, 10).split('-').map(Number);
  if (!y || !m || !d) return '';
  if (en()) return new Date(y, m - 1, d).toLocaleDateString('en-GB', short ? {day: 'numeric', month: 'short'} : {day: 'numeric', month: 'short', year: 'numeric'});
  return short ? `${m}月${d}日` : `${y}年${m}月${d}日`;
}
function formatCommentTime(iso) {
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return formatDate(iso);
  if (en()) return dt.toLocaleDateString('en-GB', {day: 'numeric', month: 'short', year: 'numeric'});
  return `${dt.getFullYear()}年${dt.getMonth() + 1}月${dt.getDate()}日 ${String(dt.getHours()).padStart(2, '0')}:${String(dt.getMinutes()).padStart(2, '0')}`;
}

// ---------- Pages: laid out from the work's own question, method, figure and findings ----------
const words = typeof Intl.Segmenter === 'function' ? new Intl.Segmenter('zh', {granularity: 'word'}) : null;
const unit = ch => /[\x00-\x7f]/.test(ch) ? .55 : 1;
// Break text at natural points, count Latin letters as half a Chinese character, and never start a line with punctuation.
function wrap(text, size) {
  const out = []; let rest = text;
  while ([...rest].reduce((n, ch) => n + unit(ch), 0) > size) {
    let width = 0, fit = 0;
    while (fit < rest.length && width + unit(rest[fit]) <= size) width += unit(rest[fit++]);
    let cut = -1;
    for (let i = fit; i >= Math.ceil(fit * .5); i--) if (/[，、：；？！。]/.test(rest[i - 1]) || /[“《（]/.test(rest[i])) { cut = i; break; }
    if (cut < 0) for (let i = fit; i >= Math.ceil(fit * .5); i--) if (rest[i - 1] === ' ') { cut = i; break; }
    if (cut < 0 && words) {
      const ends = [...words.segment(rest)].map(seg => seg.index + seg.segment.length).filter(e => e <= fit && e >= fit * .5);
      if (ends.length) cut = ends.at(-1);
    }
    if (cut < 0) cut = fit;
    while (cut < rest.length && /[，、。？！：；”》）%]/.test(rest[cut])) cut++;
    out.push(rest.slice(0, cut).trim()); rest = rest.slice(cut).trim();
  }
  if (rest) out.push(rest);
  return out;
}
const INK = '#1f3a2f', MUTED = '#6b7d70';
const T = (x, y, s, size, fill = INK, more = '') => `<text x="${x}" y="${y}" font-family="${more.includes('serif') ? SERIF : SANS}" font-size="${size}" fill="${fill}" ${more.replace('serif', '')}>${esc(s)}</text>`;
const PAGES = [
  {key: 'cover'}, {key: 'question', chapter: 0}, {key: 'method', chapter: 1}, {key: 'figure', chapter: 1}, {key: 'findings', chapter: 2},
];
const chapterName = i => [t('研究问题', 'Question'), t('方法与证据', 'Method & evidence'), t('主要发现', 'Findings')][i];
function embed(work, x, y, w, h) {
  // A <g> transform rather than a nested <svg>: the site stylesheet sizes every svg element, which would override a nested viewport.
  const p = figureParts(work), k = Math.min(w / p.w, h / p.h), dx = x + (w - p.w * k) / 2, dy = y + (h - p.h * k) / 2;
  return `<g transform="translate(${dx.toFixed(1)} ${dy.toFixed(1)}) scale(${k.toFixed(4)})"><rect width="${p.w}" height="${p.h}" fill="#fbfaf5"/>${p.body}</g>`;
}
function slide(work, index) {
  const s = bySubject.get(work.subject), acc = accent(work), kind = PAGES[index].key;
  const head = (n, label) => T(56, 74, n, 22, acc, 'font-weight="700"') + T(96, 74, label, 22, INK, 'font-weight="600"') + `<rect x="56" y="92" width="44" height="3" fill="${acc}"/>`;
  let body = '';
  if (kind === 'cover') {
    const lines = wrap(work.title, 9).slice(0, 4), top = 150, tagW = en() ? 64 : 48;
    body = `<rect x="0" y="0" width="800" height="10" fill="${acc}"/>` +
      `<rect x="56" y="61" width="${tagW}" height="24" rx="12" fill="${tint('#b23a2c', .85)}"/>` + T(56 + tagW / 2, 78, t('示例', 'Sample'), 14, '#9c3326', 'text-anchor="middle" font-weight="600"') +
      T(56 + tagW + 12, 79, `${subjectName(s)} · ${work.type}`, 18, MUTED) +
      lines.map((l, i) => T(56, top + i * 54, l, 40, INK, 'serif font-weight="700"')).join('') +
      `<rect x="56" y="${top + lines.length * 54 - 20}" width="56" height="4" fill="${acc}"/>` +
      T(56, 410, `${work.author} · ${work.className}`, 19, INK) +
      T(56, 440, t(`${work.teacher}老师审核通过 · ${formatDate(work.approvedAt)}`, `Approved by ${work.teacher} · ${formatDate(work.approvedAt)}`), 16, MUTED) +
      `<rect x="452" y="96" width="304" height="320" rx="10" fill="#fff" stroke="#dfe5da"/>` + embed(work, 464, 108, 280, 296);
  } else if (kind === 'question') {
    const q = wrap(work.question.text, 22).slice(0, 4), c = wrap(work.question.context, 30).slice(0, 4), cy = 136 + q.length * 46 + 30;
    body = head('01', chapterName(0)) + q.map((l, i) => T(56, 150 + i * 46, l, 31, INK, 'serif font-weight="600"')).join('') +
      `<rect x="56" y="${cy}" width="688" height="${54 + c.length * 32}" rx="10" fill="${tint(acc, .9)}"/>` +
      T(80, cy + 34, t('为什么研究', 'Why it matters'), 16, acc, 'font-weight="700"') + c.map((l, i) => T(80, cy + 68 + i * 32, l, 20, INK)).join('');
  } else if (kind === 'method') {
    let y = 154;
    body = head('02', chapterName(1)) + T(56, 140, work.method.summary, 22, INK, 'font-weight="600"');
    body += work.method.items.slice(0, 5).map((item, i) => {
      const lines = wrap(item, 30).slice(0, 2), top = y + 40; y = top + (lines.length - 1) * 30 + 22;
      return `<circle cx="72" cy="${top - 7}" r="14" fill="${acc}"/>` + T(72, top - 1, i + 1, 15, '#fffdf2', 'text-anchor="middle" font-weight="700"') + lines.map((l, k) => T(100, top + k * 30, l, 21, INK)).join('');
    }).join('');
  } else if (kind === 'figure') {
    body = head('02', t('证据 · 成果图', 'Evidence · figure')) + embed(work, 56, 112, 688, 316) + T(400, 462, work.figure.caption, 16, MUTED, 'text-anchor="middle"');
  } else {
    let y = 120;
    body = head('03', chapterName(2)) + work.findings.slice(0, 3).map((f, i) => {
      const lines = wrap(f, 27).slice(0, 3), top = y + 46; y = top + (lines.length - 1) * 32 + 30;
      return T(56, top + 4, `0${i + 1}`, 32, acc, 'serif font-weight="700"') + lines.map((l, k) => T(116, top + k * 32, l, 22, INK)).join('');
    }).join('');
  }
  return `<svg class="slide" viewBox="0 0 800 500" aria-hidden="true" focusable="false"><rect width="800" height="500" fill="#fbfaf5"/>${body}
    ${T(744, 476, `${index + 1} / ${PAGES.length}`, 15, MUTED, 'text-anchor="end"')}</svg>`;
}
const seal = (work, cls = 'seal') => `<span class="${cls}" title="${esc(t(`${work.teacher}老师审核通过`, `Approved by ${work.teacher}`))}" aria-hidden="true">${esc(work.teacher)}</span>`;
const sampleTag = w => w.sample ? `<span class="sample-tag">${t('示例作品', 'Sample')}</span>` : '';

// ---------- Filters ----------
const params = new URLSearchParams(location.search);
let subject = bySubject.has(params.get('subject')) ? params.get('subject') : 'all', query = '', pageNo = Math.max(1, Number(params.get('page')) || 1);
const browsing = () => subject === 'all' && !query.trim();
function visible() {
  const q = query.trim().toLowerCase();
  return works.filter(w => (subject === 'all' || w.subject === subject) &&
    (!q || [w.title, w.author, w.className, w.type, subjectOf(w).title, subjectOf(w).en].some(f => String(f || '').toLowerCase().includes(q))));
}
function renderSubjects() {
  const count = id => works.filter(w => id === 'all' || w.subject === id).length;
  $('#gallery-subjects').innerHTML = [['all', t('全部', 'All'), null], ...subjects.map(s => [s.id, subjectName(s), ACCENT[s.id]])]
    .filter(([id]) => count(id))
    .map(([id, label, color]) => `<button type="button" data-subject="${id}" aria-pressed="${id === subject}">${color ? `<i style="background:${color}"></i>` : ''}${esc(label)}</button>`).join('');
}

// ---------- Cards: a thumbnail and a title. Everything else waits until the work is opened. ----------
// The thumbnail is the work's own figure set on a 16:10 page, so every card is the same size whatever the figure's shape.
function cover(w) {
  const acc = accent(w), lines = wrap(w.title, 11).slice(0, 3), s = subjectOf(w), label = w.file_kind === 'ipynb' ? 'Jupyter' : 'HTML';
  return `<svg class="fig" viewBox="0 0 800 500" aria-hidden="true" focusable="false"><rect width="800" height="500" fill="${tint(acc, .9)}"/>
    <rect x="24" y="24" width="752" height="452" rx="6" fill="#fbfaf5"/><rect x="24" y="24" width="752" height="8" fill="${acc}"/>
    ${bySubject.has(s.id) ? `<g color="${acc}" opacity=".85"><use href="${ART}#${s.id}" x="470" y="150" width="270" height="176"/></g>` : ''}
    <rect x="64" y="${70}" width="${label.length * 13 + 30}" height="30" rx="15" fill="${acc}"/>${T(79, 91, label, 17, '#fffdf2', 'font-weight="700"')}
    ${lines.map((l, i) => T(64, 170 + i * 54, l, 40, INK, 'serif font-weight="700"')).join('')}
    ${T(64, 430, `${w.author} · ${w.className}`, 20, MUTED)}</svg>`;
}
function thumb(w) {
  if (w.thumb) return `<img class="fig shot" src="${WORKS + encodeURIComponent(w.thumb)}" alt="" loading="lazy" decoding="async">`;
  if (uploaded(w)) return cover(w);
  const p = figureParts(w), k = Math.min(752 / p.w, 452 / p.h), dx = (800 - p.w * k) / 2, dy = 24 + (452 - p.h * k) / 2;
  return `<svg class="fig" viewBox="0 0 800 500" aria-hidden="true" focusable="false"><rect width="800" height="500" fill="${tint(accent(w), .9)}"/>
    <g transform="translate(${dx.toFixed(1)} ${dy.toFixed(1)}) scale(${k.toFixed(4)})"><rect width="${p.w}" height="${p.h}" rx="6" fill="#fbfaf5"/>${p.body}</g></svg>`;
}
const chip = w => `<span class="chip"><i style="background:${accent(w)}"></i>${esc(subjectName(subjectOf(w)))}${w.live_domains?.length ? ' · 实时数据' : ''}</span>`;
const pagesBadge = w => `<span class="badge"><svg viewBox="0 0 20 20" aria-hidden="true"><path d="M6 3.5h6l3 3v10H6z"/><path d="M12 3.5v3h3"/></svg>${w && uploaded(w) ? (w.file_kind === 'ipynb' ? 'ipynb' : 'html') : PAGES.length}</span>`;
function card(w, i = 0) {
  return `<article class="card" style="--acc:${accent(w)};--i:${i}" data-no-translate>
    <div class="card-thumb">${thumb(w)}${chip(w)}${pagesBadge(w)}</div>
    <h3 title="${esc(w.title)}"><button type="button" class="work-open" data-work="${w.id}">${esc(w.title)}</button></h3>
  </article>`;
}

// ---------- Featured: one teacher's pick at a time, larger, with dots and arrows ----------
let picks = [], pickIndex = 0, pickTimer = 0;
function hero(w) {
  return `<article class="card feat" style="--acc:${accent(w)}" data-no-translate>
    <div class="card-thumb">${thumb(w)}<span class="feat-tag">${t('教师推荐', 'Teacher’s pick')}</span>${chip(w)}${pagesBadge(w)}${seal(w)}</div>
    <div class="feat-foot">
      <h3 title="${esc(w.title)}"><button type="button" class="work-open" data-work="${w.id}">${esc(w.title)}</button></h3>
      <div class="feat-nav">
        <span class="feat-dots">${picks.map((p, i) => `<button type="button" data-pick="${i}" aria-label="${esc(t(`第 ${i + 1} 件推荐`, `Pick ${i + 1}`))}" aria-current="${i === pickIndex}"></button>`).join('')}</span>
        <button type="button" class="pager-btn" data-pick-step="-1" aria-label="${t('上一件推荐', 'Previous pick')}"><svg viewBox="0 0 20 20" aria-hidden="true"><path d="M12 4 6 10l6 6"/></svg></button><button type="button" class="pager-btn" data-pick-step="1" aria-label="${t('下一件推荐', 'Next pick')}"><svg viewBox="0 0 20 20" aria-hidden="true"><path d="m8 4 6 6-6 6"/></svg></button>
      </div>
    </div>
  </article>`;
}
// Four rows per page. On the first page the featured card takes a 2×2 block (or a full row on narrower screens).
const ROWS = 4;
const columns = () => getComputedStyle($('#gallery-grid')).gridTemplateColumns.split(' ').filter(Boolean).length || 4;
function pages(list, featured) {
  const cols = columns(), full = cols * ROWS, first = featured ? full - (cols >= 4 ? 4 : cols) : full;
  const rest = Math.max(0, list.length - first);
  return {first, full, count: 1 + Math.ceil(rest / full)};
}
function pagerHtml(count) {
  const nums = [];
  for (let n = 1; n <= count; n++) if (n === 1 || n === count || Math.abs(n - pageNo) <= 1) nums.push(n); else if (nums.at(-1) !== '…') nums.push('…');
  const arrow = (step, label, path, off) => `<button type="button" class="pager-btn" data-page-step="${step}" aria-label="${label}"${off ? ' disabled' : ''}><svg viewBox="0 0 20 20" aria-hidden="true"><path d="${path}"/></svg></button>`;
  return arrow(-1, t('上一页', 'Previous page'), 'M12 4 6 10l6 6', pageNo <= 1) +
    `<span class="pager-nums">${nums.map(n => n === '…' ? '<span class="pager-gap">…</span>' : `<button type="button" data-page-no="${n}"${n === pageNo ? ' aria-current="page"' : ''} aria-label="${esc(t(`第 ${n} 页`, `Page ${n}`))}">${n}</button>`).join('')}</span>` +
    arrow(1, t('下一页', 'Next page'), 'm8 4 6 6-6 6', pageNo >= count);
}
function renderGrid() {
  const list = visible();
  $('#gallery-count').textContent = en() ? `${list.length} pieces` : `${list.length} 件`;
  picks = works.filter(w => w.featured);
  pickIndex = Math.min(pickIndex, Math.max(0, picks.length - 1));
  // The large card rotates through the picks; the grid beside it stays put (only the first pick is left out of it).
  const wantsFeature = browsing() && picks.length > 0;
  const pool = list.filter(w => !wantsFeature || w !== picks[0]);
  $('#gallery-grid').classList.toggle('has-feat', wantsFeature && pageNo === 1);
  const plan = pages(pool, wantsFeature);
  pageNo = Math.min(Math.max(1, pageNo), plan.count);
  const featured = wantsFeature && pageNo === 1 ? picks[pickIndex] : null;
  $('#gallery-grid').classList.toggle('has-feat', !!featured);
  const start = pageNo === 1 ? 0 : plan.first + (pageNo - 2) * plan.full, size = pageNo === 1 ? plan.first : plan.full;
  $('#gallery-grid').innerHTML = (featured ? hero(featured) : '') + pool.slice(start, start + size).map((w, i) => card(w, i + (featured ? 1 : 0))).join('');
  $('#gallery-pager').innerHTML = list.length ? pagerHtml(plan.count) : '';
  const empty = !list.length; $('#gallery-empty').hidden = !empty;
  $('#gallery-retry').hidden = !(empty && loadFailed);
  if (empty && loadFailed) $('#gallery-empty-text').textContent = t('作品列表暂时没有加载出来，可能是网络较慢。请稍后重新加载。', 'The list of work could not be loaded, possibly because the connection is slow. Please try again.');
  else if (empty) $('#gallery-empty-text').textContent = query.trim()
    ? t(`没有找到与“${query.trim()}”相关的作品。换个关键词，或查看全部学科。`, `Nothing matches “${query.trim()}”. Try another word or show all subjects.`)
    : works.length ? t('这个学科还没有公开的作品。学生提交、教师审核通过后，作品会出现在这里。', 'No published work in this subject yet. Work appears here once a teacher approves it.')
      : t('还没有公开的作品。学生在学生端提交、任课教师审核通过后，作品会出现在这里。', 'No published work yet. Work appears here once a student submits it and a teacher approves it.');
  $('#gallery-reset').hidden = !works.length || browsing() || loadFailed;
}
function goPage(n) {
  pageNo = n; renderGrid(); syncUrl();
  const grid = $('#gallery-grid'), bar = $('.gallery-bar').getBoundingClientRect().height;
  const top = grid.getBoundingClientRect().top + scrollY - bar - 16;
  if (scrollY > top + 4) scrollTo({top, behavior: reduced.matches ? 'instant' : 'smooth'});
  if (!reduced.matches) grid.animate([{opacity: 0, transform: 'translateY(10px)'}, {opacity: 1, transform: 'none'}], {duration: 380, easing: 'cubic-bezier(.2,.8,.2,1)'});
}
$('#gallery-pager').addEventListener('click', e => {
  const n = e.target.closest('[data-page-no]'), step = e.target.closest('[data-page-step]');
  if (n) goPage(Number(n.dataset.pageNo)); else if (step && !step.disabled) goPage(pageNo + Number(step.dataset.pageStep));
});
let lastColumns = 0;
addEventListener('resize', () => { const c = columns(); if (c !== lastColumns) { lastColumns = c; renderGrid(); } }, {passive: true});
const renderPicks = renderGrid;
function render() { renderSubjects(); renderGrid(); }
function showPick(i) {
  pickIndex = (i + picks.length) % picks.length;
  const el = $('.feat'); if (!el) return renderGrid();
  el.outerHTML = hero(picks[pickIndex]);
  if (!reduced.matches) $('.feat .card-thumb')?.animate([{opacity: .4}, {opacity: 1}], {duration: 360, easing: 'ease-out'});
}
function schedulePicks() {
  clearInterval(pickTimer);
  if (reduced.matches) return;
  pickTimer = setInterval(() => {
    const h = $('.feat');
    if (!h || h.matches(':hover') || h.contains(document.activeElement) || dialog.open || document.hidden) return;
    showPick(pickIndex + 1);
  }, 8000);
}

$('#gallery-subjects').addEventListener('click', e => {
  const b = e.target.closest('[data-subject]'); if (!b) return;
  subject = b.dataset.subject; pageNo = 1; render(); syncUrl();
});
let typing = 0;
$('#gallery-query').addEventListener('input', e => { clearTimeout(typing); typing = setTimeout(() => { query = e.target.value; pageNo = 1; renderGrid(); syncUrl(); }, 120); });
$('#gallery-reset').addEventListener('click', () => { subject = 'all'; query = ''; pageNo = 1; $('#gallery-query').value = ''; render(); syncUrl(); });
document.querySelector('.gallery').addEventListener('click', e => {
  const dot = e.target.closest('[data-pick]'), step = e.target.closest('[data-pick-step]');
  if (dot || step) { showPick(dot ? Number(dot.dataset.pick) : pickIndex + Number(step.dataset.pickStep)); $(dot ? `.feat [data-pick="${pickIndex}"]` : `.feat [data-pick-step="${step.dataset.pickStep}"]`)?.focus({preventScroll: true}); return; }
  const b = e.target.closest('.work-open'); if (b) openWork(byWork.get(b.dataset.work), b.closest('.card'));
});

// ---------- Warming up: resting on a card starts fetching its work, so it is (partly) there when opened ----------
const warmed = new Set();
let warmTimer = 0;
$('#gallery-grid').addEventListener('pointerover', e => {
  const btn = e.target.closest('.card')?.querySelector('[data-work]'), w = btn && byWork.get(btn.dataset.work);
  clearTimeout(warmTimer);
  if (!w || !uploaded(w) || warmed.has(w.id) || navigator.connection?.saveData) return;
  warmTimer = setTimeout(() => {
    warmed.add(w.id);
    const link = document.createElement('link'); link.rel = 'prefetch'; link.as = 'document'; link.href = contentUrl(w);
    document.head.append(link);
  }, 200);
});

// ---------- Reading a work ----------
const dialog = $('#work-dialog');
let current = null, page = 0, origin = null, closing = false, scrollBack = 0;
function syncUrl() {
  const p = new URLSearchParams();
  if (subject !== 'all') p.set('subject', subject);
  if (pageNo > 1) p.set('page', pageNo);
  if (current && dialog.open && !closing) p.set('work', current.id);
  history.replaceState(null, '', location.pathname + (p.size ? '?' + p : ''));
}
function showPage(i) {
  if (uploaded(current)) return;
  page = Math.max(0, Math.min(PAGES.length - 1, i));
  $('#work-stage').innerHTML = slide(current, page);
  $('#work-page').textContent = `${page + 1} / ${PAGES.length}`;
  $('#work-prev').disabled = page === 0; $('#work-next').disabled = page === PAGES.length - 1;
  for (const b of document.querySelectorAll('#work-thumbs button')) b.setAttribute('aria-current', String(Number(b.dataset.page) === page));
  const chapter = PAGES[page].chapter;
  for (const li of document.querySelectorAll('#work-chapters > li')) li.classList.toggle('is-current', Number(li.dataset.chapter) === chapter);
}
function renderInfo() {
  const w = current, s = subjectOf(w), up = uploaded(w);
  $('.work-panel').style.setProperty('--acc', accent(w));
  $('.work-panel').classList.toggle('is-embed', up);
  $('.work-pager').hidden = $('#work-thumbs').hidden = up;
  $('#work-meta').innerHTML = `<b>No.${number.get(w.id)}</b><i style="background:${accent(w)}"></i>${esc(subjectName(s))}<span>${esc(w.type)}</span>${sampleTag(w)}${w.live_domains?.length ? `<span>实时数据 · 内容来自 ${w.live_domains.map(esc).join('、')}，未经逐条审核</span>` : ''}`;
  $('#work-title').textContent = w.title;
  $('#work-author').textContent = `${w.author} · ${w.className}`;
  $('#work-go').hidden = !up;
  if (up) $('#work-go').innerHTML = `<a class="work-detail" href="${detailUrl(w)}"><span><b>${t('查看详情', 'View full work')}</b><small>${w.file_kind === 'ipynb'
    ? t('进入完整笔记本，可在浏览器里运行代码', 'Open the whole notebook and run its code in the browser')
    : t('进入完整作品，所有交互都可以使用', 'Open the whole work with every interaction')}</small></span><svg viewBox="0 0 20 20" aria-hidden="true"><path d="M7 4h9v9M16 4 5 15"/></svg></a>`;
  $('#work-process').innerHTML = `<li>${t('学生端提交', 'Submitted')} <time>${formatDate(w.submittedAt, true)}</time></li><li>${esc(t(`${w.teacher}老师审核通过`, `Approved by ${w.teacher}`))} <time>${formatDate(w.approvedAt, true)}</time></li><li>${t('公开展出', 'On show')}</li>`;
  if (up) {
    const block = (n, text) => text ? `<li data-chapter="${n}"><div class="chapter-head"><b>0${n + 1}</b>${chapterName(n)}</div><p class="chapter-lead">${esc(text).replace(/\n/g, '<br>')}</p></li>` : '';
    $('#work-chapters').innerHTML = block(0, w.question) + block(1, w.method) + block(2, w.findings);
  } else {
    const jump = (n, p) => `<button type="button" class="chapter-head" data-page="${p}"><b>0${n + 1}</b>${chapterName(n)}<span>${t(`看第 ${p + 1} 页`, `Page ${p + 1}`)}</span></button>`;
    $('#work-chapters').innerHTML = `
    <li data-chapter="0">${jump(0, 1)}<p class="chapter-lead">${esc(w.question.text)}</p><p>${esc(w.question.context)}</p></li>
    <li data-chapter="1">${jump(1, 2)}<p class="chapter-lead">${esc(w.method.summary)}</p><ul>${w.method.items.map(x => `<li>${esc(x)}</li>`).join('')}</ul>
      <button type="button" class="chapter-fig" data-page="3">${figure(w)}<span>${t('图', 'Fig.')} · ${esc(w.figure.caption)}</span></button></li>
    <li data-chapter="2">${jump(2, 4)}<ol>${w.findings.map(x => `<li>${esc(x)}</li>`).join('')}</ol></li>`;
  }
  const rv = (cls, label, text) => text ? `<div class="${cls}"><dt>${label}</dt><dd>${esc(text)}</dd></div>` : '';
  $('#work-review').hidden = !(w.review?.highlight || w.review?.improve);
  $('#work-review').innerHTML = `<header>${seal(w, 'seal seal-lg')}<div><b>${esc(t(`${w.teacher}老师点评`, `Note from ${w.teacher}`))}</b><small>${t('审核通过并公开', 'Approved for the gallery')} · ${formatDate(w.approvedAt)}</small></div></header>
    <dl data-no-translate>${rv('rv-good', t('亮点', 'Strength'), w.review.highlight)}${rv('rv-next', t('可改进', 'To improve'), w.review.improve)}</dl>`;
}
let slowTimer = 0;
function renderStage() {
  clearTimeout(slowTimer);
  if (uploaded(current)) {
    const stage = $('#work-stage');
    stage.classList.remove('is-ready');
    stage.innerHTML = `<iframe src="${contentUrl(current)}" title="${esc(current.title)}" ${FRAME} referrerpolicy="no-referrer" loading="eager"></iframe>
      <div class="stage-loading" role="status"><span class="stage-spinner" aria-hidden="true"></span><b>${t('正在加载作品…', 'Loading the work…')}</b><small></small></div>
      <a class="stage-detail" href="${detailUrl(current)}"><svg viewBox="0 0 20 20" aria-hidden="true"><path d="M4 8V4h4M16 12v4h-4M4 4l5 5M16 16l-5-5"/></svg>${t('全屏查看', 'Full page')}</a>`;
    // The loading card stays over the frame until the work has arrived, so the visitor never stares at a blank page.
    stage.querySelector('iframe').addEventListener('load', () => { clearTimeout(slowTimer); stage.classList.add('is-ready'); }, {once: true});
    slowTimer = setTimeout(() => { const note = stage.querySelector('.stage-loading small'); if (note) note.textContent = t('作品文件较大，还在加载，请稍候', 'This is a large work and is still loading'); }, 6000);
    $('#work-thumbs').innerHTML = '';
  } else {
    $('#work-thumbs').innerHTML = PAGES.map((p, i) => `<button type="button" data-page="${i}" aria-label="${esc(t(`第 ${i + 1} 页`, `Page ${i + 1}`))}">${slide(current, i)}</button>`).join('');
    showPage(0);
  }
}
function renderActions() {
  const state = socialStateFor(current);
  $('#act-like').setAttribute('aria-pressed', String(state.liked));
  $('#like-label').textContent = state.liked ? t('已点赞', 'Liked') : t('点赞', 'Like');
  $('#like-count').textContent = state.like_count ? String(state.like_count) : '';
  $('#act-save').setAttribute('aria-pressed', String(state.saved));
  $('#save-label').textContent = state.saved ? t('已收藏', 'Saved') : t('收藏', 'Save');
  $('#save-count').textContent = state.save_count ? String(state.save_count) : '';
}
function roleLabel(role) {
  if (role === 'teacher' || role === 'admin') return t('教师', 'Teacher');
  if (role === 'student') return t('同学', 'Student');
  return '';
}
function renderComments() {
  const state = socialStateFor(current);
  const list = state.comments || [];
  const total = state.comment_count || list.length;
  $('#comment-count').textContent = total ? `· ${total}` : '';
  if (state.loading && !state.loaded) {
    $('#comment-list').innerHTML = `<li class="comment-empty">${t('正在加载读者讨论…', 'Loading responses…')}</li>`;
    return;
  }
  if (!list.length) {
    $('#comment-list').innerHTML = `<li class="comment-empty">${t('还没有人发表评论，欢迎写下你的第一条阅读感受。', 'No comments yet. Share the first response.')}</li>`;
    return;
  }
  $('#comment-list').innerHTML = list.map(c => {
    const badge = roleLabel(c.author_role);
    const delBtn = c.can_delete
      ? `<button type="button" class="c-delete" data-delete-comment="${esc(c.id)}">${t('删除', 'Delete')}</button>`
      : '';
    return `<li data-comment-id="${esc(c.id)}">
      <p class="c-head">
        <b>${esc(c.author_name || t('访客', 'Visitor'))}</b>
        ${badge ? `<span class="c-role">${esc(badge)}</span>` : ''}
        <time>${esc(formatCommentTime(c.created_at))}</time>
        ${delBtn}
      </p>
      <p>${esc(c.content).replace(/\n/g, '<br>')}</p>
    </li>`;
  }).join('');
}
function syncAuthorPlaceholder() {
  const input = $('#comment-author');
  if (!input) return;
  const state = socialStateFor(current);
  if (state.viewer?.authenticated && state.viewer.display_name) {
    input.placeholder = t(`署名（选填，当前默认：${state.viewer.display_name}）`, `Name (optional, default: ${state.viewer.display_name})`);
  } else {
    input.placeholder = t('署名（选填，默认显示为「访客」）', 'Name (optional, defaults to Visitor)');
  }
}
async function loadWorkSocial(work) {
  if (!work || work.file) return;
  const seq = ++socialSeq;
  const state = socialStateFor(work);
  state.loading = true;
  renderComments();
  try {
    const data = await socialFetch(`/api/v1/public/gallery/${encodeURIComponent(work.id)}/social`);
    socialCache.set(work.id, {...data, loading: false, loaded: true});
    work.social = {likes: data.like_count, saves: data.save_count, comments: data.comment_count};
    if (seq === socialSeq && current?.id === work.id && dialog.open) {
      renderActions(); renderComments(); syncAuthorPlaceholder();
    }
  } catch {
    state.loading = false;
    if (seq === socialSeq && current?.id === work.id && dialog.open) {
      renderComments();
      $('#comment-hint').textContent = t('互动数据暂时未能同步，请稍后再试。', 'Could not load server responses.');
    }
  }
}
function openWork(work, from) {
  if (!work) return;
  current = work; origin = from || null; closing = false; scrollBack = scrollY;
  renderInfo(); renderStage();
  $('#comment-text').value = '';
  $('#comment-chars').textContent = '0 / 300';
  $('#comment-hint').textContent = '';
  const authorInput = $('#comment-author');
  if (authorInput && !authorInput.value) authorInput.value = readSavedNickname();
  renderActions(); renderComments(); syncAuthorPlaceholder();
  loadWorkSocial(work);
  dialog.showModal(); document.body.classList.add('dialog-open'); $('.work-info').scrollTop = 0; dialog.scrollTop = 0;
  syncUrl();
  if (reduced.matches) return;
  // The clicked figure grows into the page viewer; the rest of the panel settles in around it.
  const stage = $('#work-stage'), to = stage.getBoundingClientRect(), fromBox = origin?.querySelector('.card-thumb')?.getBoundingClientRect();
  if (fromBox?.width && fromBox.bottom > 0 && fromBox.top < innerHeight) {
    const k = fromBox.width / to.width;
    stage.animate([{transform: `translate(${fromBox.left - to.left}px,${fromBox.top - to.top}px) scale(${k})`, opacity: .6}, {transform: 'none', opacity: 1}], {duration: 520, easing: 'cubic-bezier(.66,0,.2,1)'});
  }
  $('.work-veil').animate([{opacity: 0}, {opacity: 1}], {duration: 360, easing: 'ease-out'});
  $('.work-paper').animate([{opacity: 0}, {opacity: 1}], {duration: 360, delay: 120, easing: 'ease-out', fill: 'backwards'});
  for (const el of [$('.work-info'), $('.work-pager'), $('#work-thumbs')]) el.animate([{opacity: 0, transform: 'translateY(10px)'}, {opacity: 1, transform: 'none'}], {duration: 420, delay: 260, easing: 'cubic-bezier(.2,.8,.2,1)', fill: 'backwards'});
}
function closeWork() {
  if (!dialog.open || closing) return;
  closing = true; syncUrl();
  const finish = () => dialog.close();
  if (reduced.matches) return finish();
  for (const el of [$('.work-info'), $('.work-pager'), $('#work-thumbs'), $('.work-paper'), $('#work-stage')]) el.animate([{opacity: 1}, {opacity: 0}], {duration: 220, fill: 'forwards'});
  $('.work-veil').animate([{opacity: 1}, {opacity: 0}], {duration: 320, delay: 60, fill: 'forwards'}).finished.then(finish, finish);
}
dialog.addEventListener('close', () => {
  for (const el of dialog.querySelectorAll('*')) el.getAnimations().forEach(a => a.cancel());
  closing = false; if (!document.querySelector('dialog[open]')) document.body.classList.remove('dialog-open');
  syncUrl();
  // Return the visitor to exactly where they were browsing, with focus on the work they opened.
  const back = origin?.isConnected ? origin.querySelector('h3 .work-open') : document.querySelector(`.work-open[data-work="${current?.id}"]`);
  back?.focus({preventScroll: true});
  if (Math.abs(scrollY - scrollBack) > 2) scrollTo({top: scrollBack, behavior: 'instant'});
});
dialog.addEventListener('cancel', e => { e.preventDefault(); closeWork(); });
$('#work-close').addEventListener('click', closeWork);
$('.work-veil').addEventListener('click', closeWork);
$('#work-prev').addEventListener('click', () => showPage(page - 1));
$('#work-next').addEventListener('click', () => showPage(page + 1));
$('#work-thumbs').addEventListener('click', e => { const b = e.target.closest('[data-page]'); if (b) showPage(Number(b.dataset.page)); });
$('#work-chapters').addEventListener('click', e => {
  const b = e.target.closest('[data-page]'); if (!b) return;
  showPage(Number(b.dataset.page));
  if (narrow.matches) $('#work-stage').scrollIntoView({block: 'start', behavior: reduced.matches ? 'instant' : 'smooth'});
});
dialog.addEventListener('keydown', e => {
  if (e.target.matches('textarea,input')) return;
  if (e.key === 'ArrowRight') { e.preventDefault(); showPage(page + 1); }
  else if (e.key === 'ArrowLeft') { e.preventDefault(); showPage(page - 1); }
});
async function toggleReaction(kind) {
  if (!current || current.file || reactionBusy) return;
  reactionBusy = true;
  $('#act-like').disabled = $('#act-save').disabled = true;
  const work = current;
  try {
    const data = await socialFetch(`/api/v1/public/gallery/${encodeURIComponent(work.id)}/reactions`, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({kind}),
    });
    const prev = socialStateFor(work);
    socialCache.set(work.id, {...prev, ...data, loading: false, loaded: true});
    work.social = {likes: data.like_count, saves: data.save_count, comments: data.comment_count};
    if (current?.id === work.id) {
      renderActions();
      if (kind === 'like' && data.liked && !reduced.matches) {
        $('#act-like svg').animate([{transform: 'scale(1)'}, {transform: 'scale(1.35)'}, {transform: 'scale(1)'}], {duration: 360, easing: 'ease-out'});
      }
      $('#comment-hint').textContent = '';
    }
  } catch (err) {
    if (current?.id === work.id) {
      $('#comment-hint').textContent = err.status === 429
        ? t('操作太频繁，请稍后再试。', 'Too many actions. Please wait a moment.')
        : t('保存失败，请检查网络连接后重试。', 'Could not save right now. Please try again.');
    }
  } finally {
    reactionBusy = false;
    $('#act-like').disabled = $('#act-save').disabled = false;
  }
}
$('#act-like').addEventListener('click', () => toggleReaction('like'));
$('#act-save').addEventListener('click', () => toggleReaction('save'));
let linkTimer = 0;
$('#act-link').addEventListener('click', async () => {
  const url = `${location.origin}/assignments?work=${current.id}`, label = $('#link-label');
  try { await navigator.clipboard.writeText(url); label.textContent = t('已复制链接', 'Link copied'); }
  catch { label.textContent = t('复制失败，请手动复制地址栏', 'Copy failed. Copy the address bar instead.'); }
  clearTimeout(linkTimer); linkTimer = setTimeout(() => { label.textContent = t('复制链接', 'Copy link'); }, 2200);
});
$('#comment-text').addEventListener('input', e => {
  $('#comment-chars').textContent = `${e.target.value.length} / 300`;
});
$('#comment-form').addEventListener('submit', async e => {
  e.preventDefault();
  if (!current || current.file || commentBusy) return;
  const work = current;
  const box = $('#comment-text'), text = box.value.trim(), hint = $('#comment-hint');
  const authorName = ($('#comment-author')?.value || '').trim();
  if (!text) { hint.textContent = t('先写点内容再发表。', 'Write something before posting.'); box.focus(); return; }
  commentBusy = true;
  const submitBtn = $('#comment-submit');
  submitBtn.disabled = true;
  hint.textContent = t('正在发表…', 'Posting…');
  try {
    const data = await socialFetch(`/api/v1/public/gallery/${encodeURIComponent(work.id)}/comments`, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({content: text, author_name: authorName}),
    });
    const prev = socialStateFor(work);
    const nextComments = [data.comment, ...(prev.comments || [])];
    socialCache.set(work.id, {...prev, comments: nextComments, comment_count: data.comment_count, loaded: true});
    work.social = {likes: prev.like_count, saves: prev.save_count, comments: data.comment_count};
    if (authorName) saveNickname(authorName);
    if (current?.id === work.id) {
      box.value = '';
      $('#comment-chars').textContent = '0 / 300';
      hint.textContent = t('已发表，全站访客可见。', 'Published for all visitors.');
      renderComments();
    }
  } catch (err) {
    if (current?.id === work.id) {
      hint.textContent = err.status === 429
        ? t('评论发送太频繁，请稍后再试。', 'Too many comments. Please wait a moment.')
        : err.status === 409
          ? t('这条评论刚刚已经发表过了。', 'You already posted this comment just now.')
          : t(err.message || '发表失败，请稍后重试。', 'Could not post comment. Please try again.');
    }
  } finally {
    commentBusy = false;
    submitBtn.disabled = false;
  }
});
$('#comment-list').addEventListener('click', async e => {
  const btn = e.target.closest('[data-delete-comment]');
  if (!btn || !current || current.file || btn.disabled) return;
  const commentId = btn.dataset.deleteComment;
  const work = current;
  btn.disabled = true;
  try {
    const data = await socialFetch(`/api/v1/public/gallery/${encodeURIComponent(work.id)}/comments/${encodeURIComponent(commentId)}`, {
      method: 'DELETE',
    });
    const prev = socialStateFor(work);
    const nextComments = (prev.comments || []).filter(c => c.id !== commentId);
    socialCache.set(work.id, {...prev, comments: nextComments, comment_count: data.comment_count});
    work.social = {likes: prev.like_count, saves: prev.save_count, comments: data.comment_count};
    if (current?.id === work.id) {
      renderComments();
      $('#comment-hint').textContent = t('已删除该条评论。', 'Comment deleted.');
    }
  } catch {
    btn.disabled = false;
    if (current?.id === work.id) $('#comment-hint').textContent = t('无法删除该条评论。', 'Unable to delete comment.');
  }
});
window.addEventListener('bayes:languagechange', () => {
  render();
  if (dialog.open && current) { const p = page; renderInfo(); renderActions(); renderComments(); syncAuthorPlaceholder(); if (!uploaded(current)) { $('#work-thumbs').innerHTML = PAGES.map((x, i) => `<button type="button" data-page="${i}">${slide(current, i)}</button>`).join(''); showPage(p); } }
});

// Entrance: the header, filters and cards rise in turn, as on the homepage and the classroom shelf.
// While the request is in flight the page already shows skeleton cards (static in assignments.html), never a blank area.
const real = await loadApproved();
$('#gallery-retry').addEventListener('click', async () => {
  const button = $('#gallery-retry'); button.disabled = true; $('#gallery-empty-text').textContent = t('正在重新加载…', 'Loading again…');
  const ok = await loadApproved(); button.disabled = false;
  if (ok) { $('#sample-note').hidden = false; $('#sample-note').textContent = t('经教师审核通过的学生作品', 'Student work approved by teachers'); $('#sample-note').className = 'real-tag'; $('#sample-note').removeAttribute('data-i18n'); }
  render(); schedulePicks();
});
$('#gallery-loading')?.remove();
$('#gallery-grid').classList.remove('is-loading'); $('#gallery-grid').removeAttribute('aria-busy');
$('#gallery-grid').classList.add('is-entering');
setTimeout(() => $('#gallery-grid').classList.remove('is-entering'), 2400);
if (real) { $('#sample-note').hidden = false; $('#sample-note').textContent = t('经教师审核通过的学生作品', 'Student work approved by teachers'); $('#sample-note').className = 'real-tag'; $('#sample-note').removeAttribute('data-i18n'); }
render(); schedulePicks(); lastColumns = columns();
if (byWork.has(params.get('work'))) openWork(byWork.get(params.get('work')), null);
