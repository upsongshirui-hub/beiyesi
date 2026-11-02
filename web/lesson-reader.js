/**
 * 已发布课件页内的“课文朗读”桥。
 *
 * 课件正文由服务端渲染成 HTML（公式是 MathML、代码是 <pre>），直接朗读整块文字会读出乱码，
 * 因此这里在浏览器里把每块正文拆成可朗读的段落：只取自然语言，跳过公式、表格、代码与交互组件。
 * 段落与页面元素一一对应并打上 data-aiz-read，学生点哪一段，父页面就从哪一段开始读。
 */
const TEXT_UNITS = 'p, li, td, figcaption, .lesson-paragraph';
const SKIP = 'figure, .lesson-formula, table, pre, code, .lesson-resource, [data-notebook], [data-experiment], [data-interactive-resource], .lesson-exercises, [data-lesson-answer], .lesson-nav';
const MIN_TEXT = 6;
const WHOLE_BLOCK_LIMIT = 220;

function readableText(element) {
  if (!element || element.closest(SKIP)) return '';
  const copy = element.cloneNode(true);
  copy.querySelectorAll(SKIP).forEach((node) => node.remove());
  const text = (copy.textContent || '').replace(/\s+/g, ' ').trim();
  return text.length >= MIN_TEXT ? text : '';
}

function blockView(block, index) {
  const text = readableText(block);
  if (!text) return null;
  const units = [...block.querySelectorAll(TEXT_UNITS)].filter((unit) => !unit.closest(SKIP) && readableText(unit));
  const paragraphs = [];
  // 短块整体朗读；长块按自然段与列表项逐段朗读，便于学生跟读与定位。
  if (text.length <= WHOLE_BLOCK_LIMIT || units.length < 2) {
    block.dataset.aizRead = block.id;
    paragraphs.push({ id: block.id, text });
  } else {
    units.forEach((unit, position) => {
      unit.dataset.aizRead = `${block.id}#${position}`;
      paragraphs.push({ id: unit.dataset.aizRead, text: readableText(unit) });
    });
  }
  return { id: block.id, index, text, paragraphs };
}

export function collectBlocks(root) {
  // 只朗读正文块；交互演示、实验、代码区由学生自己操作，不朗读。
  const blocks = [...root.querySelectorAll('[id^="lesson-block-"]')].filter((block) => !block.closest(SKIP));
  return blocks.map((block, index) => blockView(block, index)).filter(Boolean);
}

const READING_CLASS = 'aiz-reading';

export function mountLessonReader(root) {
  const send = (message) => {
    try { window.parent.postMessage({ source: 'jinke-lesson-reader', ...message }, location.origin); } catch {}
  };
  let blocks = [];
  let marked = null;

  const measure = ({ requestId } = {}) => {
    blocks = collectBlocks(root);
    send({ type: 'read-blocks', requestId: requestId || 'auto', blocks });
    return blocks;
  };

  const handle = (event) => {
    if (event.origin !== location.origin || event.source !== window.parent) return;
    const data = event.data || {};
    if (data.type === 'read-request') { measure({ requestId: data.requestId }); return; }
    if (data.type === 'read-state') {
      root.classList.toggle('aiz-reading-on', !!data.playing);
      if (!data.playing) { marked?.classList.remove(READING_CLASS); marked = null; }
      return;
    }
    if (data.type === 'read-clear') { marked?.classList.remove(READING_CLASS); marked = null; return; }
    if (data.type !== 'read-mark') return;
    marked?.classList.remove(READING_CLASS);
    marked = data.readerId ? root.querySelector(`[data-aiz-read="${CSS.escape(data.readerId)}"]`) : null;
    if (!marked) return;
    marked.classList.add(READING_CLASS);
    // 只在当前朗读段落不在可视范围内时滚动，避免打断学生自己的浏览。
    const main = root.querySelector('.lesson-main-scroll');
    if (!main) return;
    const box = marked.getBoundingClientRect();
    const frame = main.getBoundingClientRect();
    if (box.top < frame.top + 40 || box.bottom > frame.bottom - 60)
      main.scrollTo({ top: main.scrollTop + box.top - frame.top - frame.height * 0.32, behavior: 'smooth' });
  };

  // 可视化操作（运行代码、调实验参数、操作交互演示、播放视频）时通知父页面暂停朗读。
  const activity = (reason) => send({ type: 'read-activity', reason });
  const activityReason = (element) => {
    if (element.closest('[data-notebook-run]')) return '正在运行代码';
    if (element.closest('[data-python-notebook], [data-notebook]')) return '';
    if (element.closest('.lesson-resource') && element.closest('input, button, select, [role="button"], svg g')) return '正在操作互动实验';
    return '';
  };

  const click = (event) => {
    if (!(event.target instanceof Element)) return;
    const reason = activityReason(event.target);
    if (reason) { activity(reason); return; }
    if (!event.target.closest('.lesson-main-scroll')) return;
    if (event.target.closest('input, button, select, textarea, a, [role="button"], [contenteditable="true"]')) return;
    if (window.getSelection()?.toString().trim()) return;
    // 只在点击课件正文时收起助教，操作控件和选中文字不打断对话。
    send({ type: 'lesson-click' });
    const target = event.target.closest('[data-aiz-read]');
    if (!target) return;
    send({ type: 'read-pick', readerId: target.dataset.aizRead });
  };
  const input = (event) => {
    if (event.target instanceof Element && event.target.closest('.lesson-resource')) activity('正在操作互动实验');
  };
  const media = (event) => {
    if (event.target instanceof HTMLMediaElement) activity('正在播放视频');
  };
  const keydown = (event) => {
    // Ctrl / ⌘ + Enter 在代码编辑器内运行代码。
    if ((event.ctrlKey || event.metaKey) && event.key === 'Enter' && event.target instanceof Element && event.target.closest('[data-notebook-code]'))
      activity('正在运行代码');
  };

  let lastPosition = '';
  const scroll = () => {
    // 阅读位置跟随：父页面用它把朗读起点对齐到学生当前看的段落。
    if (!blocks.length) return;
    const main = root.querySelector('.lesson-main-scroll');
    if (!main) return;
    const frame = main.getBoundingClientRect();
    const line = frame.top + Math.min(160, frame.height / 3);
    let chosen = blocks[0];
    for (const block of blocks) {
      const element = root.querySelector(`[data-aiz-read="${CSS.escape(block.paragraphs[0]?.id || block.id)}"]`);
      if (element && element.getBoundingClientRect().top <= line) chosen = block;
    }
    if (chosen && chosen.id !== lastPosition) { lastPosition = chosen.id; send({ type: 'read-position', readerId: chosen.id }); }
  };

  window.addEventListener('message', handle);
  document.addEventListener('click', click, true);
  document.addEventListener('input', input, true);
  document.addEventListener('play', media, true);
  document.addEventListener('keydown', keydown, true);
  const main = root.querySelector('.lesson-main-scroll');
  main?.addEventListener('scroll', scroll, { passive: true });
  measure();
  return () => {
    window.removeEventListener('message', handle);
    document.removeEventListener('click', click, true);
    document.removeEventListener('input', input, true);
    document.removeEventListener('play', media, true);
    document.removeEventListener('keydown', keydown, true);
    main?.removeEventListener('scroll', scroll);
  };
}
