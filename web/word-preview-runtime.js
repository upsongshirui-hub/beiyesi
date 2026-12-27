/* Keep generated lessons in an opaque sandbox while allowing their local Workers.
 * This trusted adapter is injected before lesson scripts, only in HTTP previews.
 * It grants no access to platform pages, cookies, or authenticated API routes.
 */
(function installPreviewWorkers(scope) {
  'use strict';
  if (!scope) return;
  const root = new URL(scope);
  if (parent !== globalThis) {
    let headings = [];
    let lastAnchor = '';
    let scheduled = false;
    let explanationSections = new Map();
    let explanationDomReady = false;
    let readingAnchors = new Set();
    let indexedPositions = [];
    const explanationButtons = new Map();
    const headingSelector = 'h1,h2,h3,h4,h5,h6';
    const sendToParent = data => parent.postMessage({ source: 'jinke-word-course', ...data }, root.origin);
    const installExplanationStyles = () => {
      if (document.querySelector('[data-jinke-explanation-styles]')) return;
      const style = document.createElement('style');
      style.setAttribute('data-jinke-explanation-styles', '1');
      style.textContent = `
        [data-jinke-explain-badge] {
          display:inline-flex;flex:0 0 auto;align-items:center;justify-content:center;
          margin:0 0 0 4px;padding:1px 5px;border:0;border-radius:4px;
          font-size:10px;font-weight:700;line-height:1.5;letter-spacing:normal;
          white-space:nowrap;vertical-align:middle;writing-mode:horizontal-tb;
          background:#f8c9de!important;color:#8b2854!important;
        }
        .nav-tags [data-jinke-explain-badge] { margin-left:0; }
        [data-jinke-explain] {
          display:inline-flex;align-items:center;justify-content:center;vertical-align:middle;
          width:1.7em;height:1.7em;min-width:30px;min-height:30px;margin:0 0 0 .4em;
          padding:4px;border:1px solid #efd7a1;border-radius:50%;background:#fff6dc;
          color:#a9650a;font:inherit;font-size:.8em;line-height:1;cursor:pointer;
          box-shadow:0 1px 4px #6e4d1012;transition:background .2s,box-shadow .2s;
        }
        [data-jinke-explain]:hover { background:#ffeabb;box-shadow:0 2px 8px #6e4d1026; }
        [data-jinke-explain]:focus-visible { outline:3px solid #d58bb0;outline-offset:3px; }
        [data-jinke-explain] svg { display:block;width:1.15em;height:1.15em;pointer-events:none; }
      `;
      (document.head || document.documentElement).appendChild(style);
    };
    const headingFor = target => {
      if (!target) return null;
      if (target.matches(headingSelector)) return target;
      const inner = target.querySelector(headingSelector);
      if (inner) return inner;
      if (!target.textContent.trim() && target.nextElementSibling?.matches(headingSelector)) {
        return target.nextElementSibling;
      }
      return null;
    };
    const linkAnchor = link => {
      const href = link.getAttribute('href');
      if (href && href !== '#' && !/^javascript:/i.test(href.trim())) {
        try {
          const url = new URL(href, document.baseURI);
          const current = new URL(document.URL);
          if (url.origin !== current.origin || url.pathname !== current.pathname || url.search !== current.search) return '';
          if (url.hash.length > 1) return decodeURIComponent(url.hash.slice(1));
        } catch (_) { return ''; }
      }
      const target = link.getAttribute('data-target') || link.getAttribute('data-section') || '';
      return target.replace(/^#/, '');
    };
    const applyExplanations = () => {
      if (!explanationDomReady) return;
      // Update only this adapter's additions. The original generated document,
      // navigation links, interactions, and downloadable artifacts stay intact.
      for (const button of explanationButtons.values()) button.remove();
      explanationButtons.clear();
      document.querySelectorAll('[data-jinke-explain-badge]').forEach(badge => badge.remove());
      if (!explanationSections.size) return;
      installExplanationStyles();
      const explanationHeadings = new Map();
      for (const [anchor, title] of explanationSections) {
        const target = document.getElementById(anchor);
        const heading = headingFor(target);
        if (!heading || explanationHeadings.has(heading)) continue;
        const button = document.createElement('button');
        button.type = 'button';
        button.setAttribute('data-jinke-explain', anchor);
        button.setAttribute('aria-label', `查看本小节讲解：${title || heading.textContent.trim()}`);
        button.setAttribute('title', '查看本小节讲解');
        button.setAttribute('aria-haspopup', 'dialog');
        button.setAttribute('aria-expanded', 'false');
        // A fixed icon is used instead of inserting metadata as HTML.
        button.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 18h6m-5 3h4M8.5 14.5a6 6 0 1 1 7 0c-.9.7-1.3 1.4-1.3 2.5H9.8c0-1.1-.4-1.8-1.3-2.5Z"/><path d="M12 6v2m-3 3 1.5 1.5m4.5-1.5-1.5 1.5"/></svg>';
        button.addEventListener('click', event => {
          event.preventDefault();
          event.stopPropagation();
          for (const other of explanationButtons.values()) other.setAttribute('aria-expanded', 'false');
          button.setAttribute('aria-expanded', 'true');
          sendToParent({ type: 'explain', anchor });
        });
        heading.appendChild(button);
        explanationButtons.set(anchor, button);
        explanationHeadings.set(heading, anchor);
      }
      const navLinks = document.querySelectorAll('nav a[href], [role="navigation"] a[href], aside a[href], .toc a[href], #toc a[href], #nav a[href], .sidebar a[href], #sidebar a[href], .side-nav a[href], .sidenav a[href]');
      for (const link of navLinks) {
        const rawAnchor = linkAnchor(link);
        if (!rawAnchor) continue;
        let matchedAnchor = explanationButtons.has(rawAnchor) ? rawAnchor : '';
        if (!matchedAnchor) {
          const linkHeading = headingFor(document.getElementById(rawAnchor));
          if (linkHeading && explanationHeadings.has(linkHeading)) {
            matchedAnchor = explanationHeadings.get(linkHeading);
          }
        }
        if (!matchedAnchor || link.querySelector('[data-jinke-explain-badge]')) continue;
        const badge = document.createElement('span');
        badge.className = 'nav-tag nav-tag--jinke-explain';
        badge.setAttribute('data-jinke-explain-badge', matchedAnchor);
        badge.textContent = '讲解';
        (link.querySelector('.nav-tags') || link).appendChild(badge);
      }
    };
    const indexPositions = () => {
      // Imported pages may place the section ID on a wrapper well above the
      // heading, or put their cover outside <main>. Follow the actual targets
      // of the published table of contents, in document order.
      indexedPositions = [...readingAnchors].map(anchor => {
        const element = document.getElementById(anchor);
        if (!element) return null;
        return { anchor, element, heading: element.matches(headingSelector) ? null : element.querySelector(headingSelector) };
      }).filter(Boolean).sort((a,b) => a.element.compareDocumentPosition(b.element) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1);
    };
    const publishPosition = () => {
      scheduled = false;
      let current = '', first = '';
      // A short last section can never reach the usual top threshold. Only
      // advance to it when the document actually scrolled to its bottom.
      const scroller = document.scrollingElement;
      const atEnd = scroller && scroller.scrollTop > 0 &&
        scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight <= 2;
      const threshold = Math.min(220, Math.max(100, innerHeight * .25));
      for (const { element, heading, anchor } of (readingAnchors.size ? indexedPositions : headings)) {
        let rect = element.getBoundingClientRect();
        if ((!rect.width || !rect.height) && heading) rect = heading.getBoundingClientRect();
        if (!rect.width || !rect.height) continue;
        if (!first) first = anchor;
        if (rect.top <= threshold || (atEnd && rect.top < innerHeight)) current = anchor;
      }
      if (!current) current = first;
      if (current && current !== lastAnchor) {
        lastAnchor = current;
        sendToParent({ type: 'position', anchor: lastAnchor });
      }
    };
    const schedulePosition = () => {
      if (!scheduled) {
        scheduled = true;
        requestAnimationFrame(publishPosition);
      }
    };
    addEventListener('message', event => {
      if (event.source !== parent || event.origin !== root.origin || !event.data) return;
      if (event.data.type === 'jinke-word-course-reading-sections') {
        if (!Array.isArray(event.data.sections) || event.data.sections.length > 1000
            || event.data.sections.some(anchor => typeof anchor !== 'string' || !anchor || anchor.length > 256)) return;
        readingAnchors = new Set(event.data.sections);
        indexPositions();
        schedulePosition();
        return;
      }
      if (event.data.type === 'jinke-word-course-explanations') {
        if (!Array.isArray(event.data.sections) || event.data.sections.length > 1000) return;
        explanationSections = new Map(event.data.sections.filter(section =>
          section && typeof section.anchor === 'string' && section.anchor.length > 0 && section.anchor.length <= 256
          && typeof section.title === 'string' && section.title.length <= 1000
        ).map(section => [section.anchor, section.title]));
        applyExplanations();
        return;
      }
      if (event.data.type === 'jinke-word-course-explanation-closed') {
        const button = explanationButtons.get(event.data.anchor);
        if (button) {
          button.setAttribute('aria-expanded', 'false');
          button.focus({ preventScroll: true });
        }
        return;
      }
      if (event.data.type !== 'jinke-word-course-jump'
          || typeof event.data.anchor !== 'string' || event.data.anchor.length > 256) return;
      const target = document.getElementById(event.data.anchor);
      if (target) {
        target.scrollIntoView({ block: 'start', behavior: 'auto' });
        schedulePosition();
      }
    });
    const installExperimentLabStyles = () => {
      if (document.querySelector('[data-jinke-open-lab-styles]')) return;
      const style = document.createElement('style');
      style.setAttribute('data-jinke-open-lab-styles', '1');
      style.textContent = `
        .jinke-lab-head-editorial {
          grid-template-columns: 92px minmax(0, 1fr) auto !important;
          align-items: start !important;
        }
        .jinke-lab-head-editorial > .jinke-open-lab-wrap {
          justify-self: end;
          align-self: start;
          margin-top: 24px;
        }
        .jinke-lab-head-dark {
          flex-wrap: wrap !important;
          align-items: flex-start !important;
          opacity: 1 !important;
          visibility: visible !important;
          transform: none !important;
        }
        .jinke-lab-head-dark > .jinke-open-lab-wrap {
          margin-left: auto;
          align-self: center;
          flex: 0 0 auto;
        }
        .jinke-lab-head-ch8 {
          max-width: 100% !important;
          position: relative !important;
          opacity: 1 !important;
          visibility: visible !important;
          transform: none !important;
        }
        .jinke-lab-head-ch8 > .sec-title,
        .jinke-lab-head-ch8 > .sec-lede {
          max-width: min(740px, calc(100% - 216px));
        }
        .jinke-lab-head-ch8 > .jinke-open-lab-wrap {
          position: absolute;
          top: 26px;
          right: 0;
        }
        .jinke-open-lab-fallback {
          margin: 12px 0 18px;
          display: flex;
          justify-content: flex-start;
        }
        [data-jinke-open-lab] {
          display: inline-flex;
          align-items: center;
          gap: 10px;
          padding: 11px 18px;
          border-radius: 12px;
          border: 1px solid rgba(25, 86, 68, 0.28);
          background: linear-gradient(135deg, #1f5c49 0%, #287a61 100%);
          color: #faf8f2 !important;
          font-family: "Noto Sans SC", "PingFang SC", "Microsoft YaHei", system-ui, sans-serif;
          font-size: 14px;
          font-weight: 700;
          line-height: 1.25;
          letter-spacing: 0.02em;
          cursor: pointer;
          white-space: nowrap;
          box-shadow: 0 10px 24px -12px rgba(20, 62, 48, 0.55), inset 0 1px 0 rgba(255, 255, 255, 0.22);
          transition: transform 0.16s ease, box-shadow 0.18s ease, background 0.18s ease, border-color 0.18s ease;
        }
        [data-jinke-open-lab]:hover {
          transform: translateY(-1px);
          background: linear-gradient(135deg, #194d3d 0%, #236c55 100%);
          box-shadow: 0 14px 28px -12px rgba(20, 62, 48, 0.65), inset 0 1px 0 rgba(255, 255, 255, 0.26);
        }
        [data-jinke-open-lab]:active { transform: translateY(0) scale(0.985); }
        [data-jinke-open-lab]:focus-visible { outline: 3px solid #f37626; outline-offset: 3px; }
        [data-jinke-open-lab] .jinke-open-lab-ic {
          display: inline-grid;
          place-items: center;
          width: 26px;
          height: 26px;
          border-radius: 8px;
          background: rgba(255, 255, 255, 0.16);
          flex: none;
        }
        [data-jinke-open-lab] .jinke-open-lab-ic svg { width: 16px; height: 16px; display: block; }
        [data-jinke-open-lab] .jinke-open-lab-copy { display: grid; text-align: left; gap: 1px; }
        [data-jinke-open-lab] .jinke-open-lab-sub {
          font-size: 10.5px;
          font-weight: 600;
          opacity: 0.84;
          letter-spacing: 0.03em;
        }
        [data-jinke-open-lab][data-theme="dark"] {
          border-color: rgba(45, 212, 191, 0.55);
          background: linear-gradient(135deg, rgba(16, 61, 68, 0.94) 0%, rgba(15, 42, 54, 0.98) 100%);
          color: #ecfeff !important;
          box-shadow: 0 10px 26px -10px rgba(45, 212, 191, 0.35), inset 0 1px 0 rgba(45, 212, 191, 0.25);
        }
        [data-jinke-open-lab][data-theme="dark"]:hover {
          border-color: #2dd4bf;
          background: linear-gradient(135deg, rgba(20, 78, 86, 0.98) 0%, rgba(16, 52, 66, 1) 100%);
          box-shadow: 0 14px 30px -10px rgba(45, 212, 191, 0.48);
        }
        [data-jinke-open-lab][data-theme="dark"] .jinke-open-lab-ic {
          background: rgba(45, 212, 191, 0.18);
          color: #5eead4;
        }
        [data-jinke-open-lab][data-theme="ch8"] {
          border-color: rgba(23, 33, 31, 0.26);
          background: linear-gradient(135deg, #17211f 0%, #245748 100%);
          color: #f4f0e6 !important;
        }
        @media (max-width: 860px) {
          .jinke-lab-head-editorial {
            grid-template-columns: 1fr !important;
          }
          .jinke-lab-head-editorial > .jinke-open-lab-wrap {
            justify-self: start;
            margin-top: 8px;
          }
          .jinke-lab-head-dark > .jinke-open-lab-wrap {
            margin-left: 0;
            margin-top: 10px;
          }
          .jinke-lab-head-ch8 > .sec-title,
          .jinke-lab-head-ch8 > .sec-lede {
            max-width: 100%;
          }
          .jinke-lab-head-ch8 > .jinke-open-lab-wrap {
            position: static;
            margin-top: 14px;
          }
        }
      `;
      (document.head || document.documentElement).appendChild(style);
    };
    const findExperimentSection = () => {
      for (const id of ['lab', 'slab', 'mlab', 'experiment', 'shiyan']) {
        const found = document.getElementById(id);
        if (found && found.matches('section, article, div')) return found;
      }
      for (const sec of document.querySelectorAll('main section[id], section[id]')) {
        const heading = sec.querySelector('h1, h2');
        const text = `${sec.getAttribute('data-title') || ''} ${heading?.textContent || ''}`;
        if (/本章实验|综合实验|实验工坊|Capstone\s*Lab/i.test(text)) return sec;
      }
      return null;
    };
    const injectExperimentLabButton = () => {
      const section = findExperimentSection();
      if (!section || section.querySelector('[data-jinke-open-lab]')) return;
      installExperimentLabStyles();
      const wrap = document.createElement('div');
      wrap.className = 'jinke-open-lab-wrap';
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.setAttribute('data-jinke-open-lab', section.id || 'lab');
      btn.setAttribute('aria-label', '打开 Jupyter 实验台运行本章实验代码');
      btn.setAttribute('title', '打开本章 Jupyter Notebook 实验台');
      btn.innerHTML = '<span class="jinke-open-lab-ic" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="16 18 22 12 16 6"/><polyline points="8 6 2 12 8 18"/></svg></span><span class="jinke-open-lab-copy"><span>打开实验台</span><span class="jinke-open-lab-sub">Jupyter Notebook</span></span>';
      btn.addEventListener('click', event => {
        event.preventDefault();
        event.stopPropagation();
        sendToParent({ type: 'open-experiment-lab', anchor: section.id || 'lab' });
      });
      wrap.appendChild(btn);

      const editorialHead = section.querySelector(':scope > .wrap > header.section-head, :scope > header.section-head');
      const darkHead = section.querySelector(':scope > .v2-head, :scope > .wrap > .v2-head');
      const ch8Head = section.querySelector(':scope > .wrap > header.sec-head, :scope > header.sec-head');
      if (editorialHead) {
        editorialHead.classList.add('jinke-lab-head-editorial');
        btn.setAttribute('data-theme', 'editorial');
        editorialHead.appendChild(wrap);
      } else if (darkHead) {
        darkHead.classList.add('jinke-lab-head-dark');
        btn.setAttribute('data-theme', 'dark');
        darkHead.appendChild(wrap);
      } else if (ch8Head) {
        ch8Head.classList.add('jinke-lab-head-ch8');
        btn.setAttribute('data-theme', 'ch8');
        ch8Head.appendChild(wrap);
      } else {
        wrap.classList.add('jinke-open-lab-fallback');
        const bg = getComputedStyle(section).backgroundColor || '';
        const rgb = bg.match(/\d+/g);
        if (rgb && rgb.length >= 3 && (Number(rgb[0]) * 0.299 + Number(rgb[1]) * 0.587 + Number(rgb[2]) * 0.114) < 90) {
          btn.setAttribute('data-theme', 'dark');
        } else {
          btn.setAttribute('data-theme', 'editorial');
        }
        const firstHead = section.querySelector('header, h2, h1');
        if (firstHead && firstHead.parentNode) firstHead.insertAdjacentElement('afterend', wrap);
        else section.prepend(wrap);
      }
    };
    const startPositions = () => {
      explanationDomReady = true;
      injectExperimentLabButton();
      applyExplanations();
      const body = document.querySelector('main') || document.body;
      indexPositions();
      headings = [...(body?.querySelectorAll(headingSelector) || [])].map(element => ({
        element, anchor: (element.id ? element : element.closest('[id]'))?.id
      })).filter(heading => heading.anchor);
      document.addEventListener('scroll', schedulePosition, { passive: true, capture: true });
      addEventListener('resize', schedulePosition, { passive: true });
      addEventListener('load', () => { injectExperimentLabButton(); schedulePosition(); }, { once: true });
      schedulePosition();
      // The parent may render after the child; request its current metadata.
      sendToParent({ type: 'ready' });
    };
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', startPositions, { once: true });
    else startPositions();

    // Read the delivered webpage in place. Its opaque origin prevents the
    // platform reader from inspecting this DOM, so only paragraph text and
    // stable reading IDs cross this separately validated message channel.
    const readerSkip = 'script,style,noscript,template,nav,aside,[role="navigation"],footer,pre,code,math,mjx-container,.katex,.MathJax,.formula,.lesson-formula,table,svg,canvas,iframe,video,audio,button,input,select,textarea,[role="button"],[contenteditable="true"],.cm-editor,.monaco-editor,.teaching-demo,.interaction,.interactive,.experiment,.lab,[data-interactive-resource],[data-experiment],[data-notebook],[data-python-notebook],[data-computed-lab],.lesson-exercises,[data-lesson-answer],[data-jinke-explain],[data-jinke-explain-badge],[data-jinke-open-lab],.jinke-open-lab-wrap';
    const readerUnits = 'h1,h2,h3,h4,h5,h6,p,li,dt,dd,figcaption,blockquote,.lesson-paragraph';
    const readerControls = 'button,input,select,textarea,a,[role="button"],[role="slider"],[contenteditable="true"],.cm-editor,.monaco-editor';
    const readerWidgets = '.teaching-demo,.interaction,.interactive,.experiment,.lab,[data-interactive-resource],[data-experiment],[data-notebook],[data-python-notebook],[data-computed-lab]';
    let readerSections = [], readerBlocks = [], readerConfigured = false;
    let readerReady = false, readerPlaying = false, readerMarked = null;
    let readerTimer = 0, readerScrollPending = false, readerLastPosition = '';
    let readerSignature = '';
    const readerElements = new Map();
    const sendReader = data => parent.postMessage({ source: 'jinke-word-course-reader', ...data }, root.origin);
    const readerBody = () => document.querySelector('main') || document.body;
    const readerVisible = element => {
      if (element.closest('details:not([open])')) return false;
      if (!element.getClientRects().length) return false;
      for (let node = element; node && node instanceof Element; node = node.parentElement) {
        if (node.hidden || node.getAttribute('aria-hidden') === 'true') return false;
        const style = getComputedStyle(node);
        if (style.display === 'none' || style.visibility === 'hidden' || style.visibility === 'collapse' || style.contentVisibility === 'hidden') return false;
      }
      return true;
    };
    const readerText = element => {
      const copy = element.cloneNode(true);
      // Nested list items and paragraphs are independent units; leave their
      // parent's own inline prose intact without reading descendants twice.
      // Visibility may be supplied by generated classes rather than a hidden
      // attribute. Evaluate it against the live DOM, before reading the clone.
      const originals = element.querySelectorAll('*');
      const copies = copy.querySelectorAll('*');
      originals.forEach((node, index) => {
        if (node.matches(`${readerSkip},${readerUnits}`) || !readerVisible(node)) copies[index].replaceWith(document.createTextNode(' '));
      });
      const text = (copy.textContent || '').replace(/\s+/g, ' ').trim();
      return text.length >= 2 ? text.slice(0, 20000) : '';
    };
    const clearReaderMark = () => {
      readerMarked?.removeAttribute('data-jinke-word-reader-current');
      readerMarked = null;
    };
    const installReaderStyle = () => {
      if (document.querySelector('[data-jinke-word-reader-styles]')) return;
      const style = document.createElement('style');
      style.setAttribute('data-jinke-word-reader-styles', '1');
      // An outline has no box-model effect. No reading styles apply until the
      // student starts playback; the delivered page keeps its existing layout.
      style.textContent = 'html[data-jinke-word-reading="1"] [data-jinke-word-reader-current]{outline:2px solid #6b9c8770;outline-offset:4px}';
      (document.head || document.documentElement).appendChild(style);
    };
    const readerViewport = element => {
      let top = 0, bottom = innerHeight;
      for (let node = element.parentElement; node && node !== document.body && node !== document.documentElement; node = node.parentElement) {
        const style = getComputedStyle(node);
        if (/(auto|scroll)/.test(style.overflowY) && node.scrollHeight > node.clientHeight) {
          const rect = node.getBoundingClientRect();
          top = Math.max(top, rect.top); bottom = Math.min(bottom, rect.bottom);
        }
      }
      return { top, bottom };
    };
    const readerPosition = () => {
      readerScrollPending = false;
      if (readerPlaying || !readerBlocks.length) return;
      let chosen = null;
      for (const [id, element] of readerElements) {
        const rect = element.getBoundingClientRect();
        const view = readerViewport(element);
        if (!rect.height || rect.bottom < view.top || rect.top > view.bottom) continue;
        if (!chosen) chosen = id;
        if (rect.top <= view.top + Math.min(150, (view.bottom - view.top) / 3)) chosen = id;
        else break;
      }
      if (chosen && chosen !== readerLastPosition) {
        readerLastPosition = chosen;
        sendReader({ type: 'read-position', readerId: chosen });
      }
    };
    const scheduleReaderPosition = () => {
      if (!readerScrollPending) {
        readerScrollPending = true;
        requestAnimationFrame(readerPosition);
      }
    };
    const measureReader = (requestId = 'auto', force = false) => {
      if (!readerReady || !readerConfigured) return;
      const body = readerBody();
      const sections = readerSections.map(section => ({ ...section, element: document.getElementById(section.anchor), paragraphs: [] }))
        .filter(section => section.element && body?.contains(section.element) && !section.element.closest(readerSkip))
        .sort((left, right) => left.element === right.element ? 0 : left.element.compareDocumentPosition(right.element) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1);
      const nextElements = new Map();
      let paragraphCount = 0, totalText = 0;
      for (const element of body?.querySelectorAll(readerUnits) || []) {
        if (paragraphCount >= 10000) break;
        if (element.closest(readerSkip) || !readerVisible(element)) continue;
        const text = readerText(element);
        if (!text) continue;
        let owner = null;
        for (const section of sections) {
          if (section.element === element || section.element.contains(element) || section.element.compareDocumentPosition(element) & Node.DOCUMENT_POSITION_FOLLOWING) owner = section;
          else break;
        }
        if (!owner || owner.paragraphs.length >= 5000) continue;
        if (totalText + text.length > 2000000) break;
        const id = `${owner.id}#word-${owner.paragraphs.length}`;
        owner.paragraphs.push({ id, text });
        nextElements.set(id, element);
        paragraphCount++;
        totalText += text.length;
      }
      const nextBlocks = sections.filter(section => section.paragraphs.length).map(section => ({
        id: section.id, index: section.index, text: section.paragraphs.map(paragraph => paragraph.text).join(' '), paragraphs: section.paragraphs
      }));
      const signature = JSON.stringify(nextBlocks);
      readerElements.clear();
      for (const [id, element] of nextElements) readerElements.set(id, element);
      readerBlocks = nextBlocks;
      if (force || signature !== readerSignature) {
        readerSignature = signature;
        sendReader({ type: 'read-blocks', requestId, blocks: readerBlocks });
      }
      scheduleReaderPosition();
    };
    const scheduleReaderMeasure = () => {
      if (!readerConfigured || readerTimer) return;
      readerTimer = setTimeout(() => { readerTimer = 0; measureReader(); }, 100);
    };
    addEventListener('message', event => {
      if (event.source !== parent || event.origin !== root.origin || event.data?.type !== 'jinke-word-reader-command') return;
      const data = event.data;
      if (data.command === 'configure') {
        if (!Array.isArray(data.sections) || data.sections.length > 1000) return;
        const anchors = new Set(), ids = new Set();
        readerSections = data.sections.filter(section => {
          if (!section || typeof section.anchor !== 'string' || !section.anchor || section.anchor.length > 256
              || typeof section.id !== 'string' || !/^lesson-block-\d+$/.test(section.id)
              || !Number.isInteger(section.index) || section.index < 0 || section.index > 100000
              || section.id !== `lesson-block-${section.index}` || anchors.has(section.anchor) || ids.has(section.id)) return false;
          anchors.add(section.anchor); ids.add(section.id); return true;
        }).map(({ anchor, id, index }) => ({ anchor, id, index }));
        readerConfigured = true;
        clearReaderMark();
        measureReader('auto', true);
        return;
      }
      if (data.command === 'read-request') {
        const requestId = typeof data.requestId === 'string' && data.requestId.length <= 128 ? data.requestId : 'auto';
        measureReader(requestId, true); return;
      }
      if (data.command === 'read-state') {
        readerPlaying = data.playing === true;
        if (readerPlaying) { installReaderStyle(); document.documentElement.setAttribute('data-jinke-word-reading', '1'); }
        else { document.documentElement.removeAttribute('data-jinke-word-reading'); clearReaderMark(); }
        return;
      }
      if (data.command === 'read-clear') { clearReaderMark(); return; }
      if (data.command !== 'read-mark' || typeof data.readerId !== 'string') return;
      clearReaderMark();
      const element = readerElements.get(data.readerId);
      if (!element) return;
      readerMarked = element;
      if (readerPlaying) element.setAttribute('data-jinke-word-reader-current', '1');
      const rect = element.getBoundingClientRect(), view = readerViewport(element);
      if (rect.top < view.top + 24 || rect.bottom > view.bottom - 40) element.scrollIntoView({ block: 'center', behavior: 'smooth' });
    });
    const readerActivity = reason => sendReader({ type: 'read-activity', reason });
    const readerInteraction = target => {
      if (target.closest('[data-jinke-explain]')) return '正在播放小节讲解';
      if (target.closest('[data-notebook-run],button[data-run],.lab-run')) return '正在运行代码';
      if (target.closest(readerWidgets) && target.closest(readerControls)) return '正在操作互动实验';
      if (target.closest('.cm-editor,.monaco-editor,[data-notebook-code]')) return '正在编辑代码';
      return '';
    };
    document.addEventListener('click', event => {
      const target = event.target;
      if (!(target instanceof Element) || !readerBody()?.contains(target)) return;
      const reason = readerInteraction(target);
      if (reason) { readerActivity(reason); return; }
      if (target.closest(readerControls) || getSelection()?.toString().trim()) return;
      sendReader({ type: 'lesson-click' });
      for (const [id, element] of readerElements) {
        if (element === target || element.contains(target)) { sendReader({ type: 'read-pick', readerId: id }); break; }
      }
    }, true);
    document.addEventListener('input', event => {
      if (!(event.target instanceof Element) || !readerBody()?.contains(event.target)) return;
      const reason = readerInteraction(event.target);
      if (reason) readerActivity(reason);
    }, true);
    document.addEventListener('play', event => {
      if (event.target instanceof HTMLMediaElement) readerActivity('正在播放视频');
    }, true);
    document.addEventListener('keydown', event => {
      if ((event.ctrlKey || event.metaKey) && event.key === 'Enter' && event.target instanceof Element
          && event.target.closest('textarea,.cm-editor,.monaco-editor,[data-notebook-code]')) readerActivity('正在运行代码');
    }, true);
    const startReader = () => {
      readerReady = true;
      document.addEventListener('scroll', scheduleReaderPosition, { passive: true, capture: true });
      addEventListener('resize', scheduleReaderMeasure, { passive: true });
      addEventListener('load', scheduleReaderMeasure, { once: true });
      const observer = new MutationObserver(mutations => {
        // Python stdout, animated formulas, and interactive controls can change
        // many times per second; those regions never contribute reading text.
        if (mutations.some(mutation => {
          const target = mutation.target instanceof Element ? mutation.target : mutation.target.parentElement;
          return target && !target.closest(readerSkip);
        })) scheduleReaderMeasure();
      });
      if (readerBody()) observer.observe(readerBody(), { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ['hidden','aria-hidden','style','class','open'] });
      sendReader({ type: 'ready' });
      measureReader('auto', true);
    };
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', startReader, { once: true });
    else startReader();
  }
  const installCodeEditorNormalizer = () => {
    const looksLikeGutter = el => {
      if (!(el instanceof Element)) return false;
      const text = (el.textContent || '').trim();
      return /^(\d+\s*){3,}$/.test(text);
    };
    const isCodeTextarea = ta => {
      const style = getComputedStyle(ta);
      if (/mono|consolas|courier|fira|jetbrains/i.test(style.fontFamily)) return true;
      if (ta.closest('[class*="code"],[class*="editor"],[class*="python"],[class*="py-"],[data-notebook],[data-python-notebook]')) return true;
      const parent = ta.parentElement;
      return Boolean(parent && [...parent.children].some(ch => ch !== ta && looksLikeGutter(ch)));
    };
    const normalizeCodeEditors = () => {
      for (const ta of document.querySelectorAll('textarea')) {
        if (!isCodeTextarea(ta)) continue;
        if (ta.closest('[class*="expanded"],[class*="fullscreen"]')) continue;
        const taRect = ta.getBoundingClientRect();
        if (taRect.width <= 120 || taRect.height <= 40) continue;
        const wrapper = ta.parentElement;
        if (!wrapper) continue;
        const wrapperRect = wrapper.getBoundingClientRect();
        const wStyle = getComputedStyle(wrapper);
        const gutter = [...wrapper.children].find(ch => ch !== ta && looksLikeGutter(ch)) || null;
        const isHorizontalShell = !wStyle.flexDirection.startsWith('column') && (Boolean(gutter) || (wrapper.children.length <= 2 && (wStyle.display.includes('flex') || wStyle.display.includes('grid'))));
        const hasBlackVoid = isHorizontalShell && (wrapperRect.height - taRect.height > 24);
        const isTooTall = (isHorizontalShell && wrapperRect.height > 400) || taRect.height > 400;
        if (!hasBlackVoid && !isTooTall && !ta.dataset.jinkeEditorNormalized) continue;
        const style = getComputedStyle(ta);
        const fontSize = parseFloat(style.fontSize) || 13;
        const lineHeight = parseFloat(style.lineHeight) || Math.round(fontSize * 1.55);
        const padY = (parseFloat(style.paddingTop) || 0) + (parseFloat(style.paddingBottom) || 0);
        const lines = Math.max(1, (ta.value || '').split('\n').length);
        const targetHeight = Math.round(Math.max(168, Math.min(360, lines * lineHeight + padY + 14)));
        if (isHorizontalShell) {
          wrapper.style.height = `${targetHeight}px`;
          wrapper.style.maxHeight = `${targetHeight}px`;
          wrapper.style.minHeight = '0';
          wrapper.style.overflow = 'hidden';
          wrapper.style.alignItems = 'stretch';
          wrapper.style.boxSizing = 'border-box';
          ta.style.height = '100%';
          ta.style.maxHeight = '100%';
        } else {
          ta.style.height = `${targetHeight}px`;
          ta.style.maxHeight = `${targetHeight}px`;
        }
        ta.style.minHeight = '0';
        ta.style.overflowY = 'auto';
        ta.style.boxSizing = 'border-box';
        ta.dataset.jinkeEditorNormalized = '1';
        if (gutter) {
          ta.style.whiteSpace = 'pre';
          ta.style.overflowX = 'auto';
          gutter.style.height = '100%';
          gutter.style.maxHeight = '100%';
          gutter.style.overflow = 'hidden';
          gutter.style.flexShrink = '0';
          gutter.style.boxSizing = 'border-box';
          gutter.scrollTop = ta.scrollTop;
          if (!ta.dataset.jinkeEditorSynced) {
            ta.dataset.jinkeEditorSynced = '1';
            ta.addEventListener('scroll', () => { gutter.scrollTop = ta.scrollTop; }, { passive: true });
            ta.addEventListener('input', () => { gutter.scrollTop = ta.scrollTop; }, { passive: true });
          }
        }
      }
    };
    let timer = 0;
    const schedule = () => {
      clearTimeout(timer);
      timer = setTimeout(normalizeCodeEditors, 40);
    };
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', normalizeCodeEditors, { once: true });
    else normalizeCodeEditors();
    addEventListener('load', normalizeCodeEditors, { once: true });
    addEventListener('resize', schedule, { passive: true });
    document.addEventListener('toggle', schedule, true);
    document.addEventListener('click', schedule, true);
  };
  installCodeEditorNormalizer();
  const NativeWorker = globalThis.Worker;
  if (!NativeWorker) return;
  let PreviewWorker;
  PreviewWorker = new Proxy(NativeWorker, {
    construct(Target, args, NewTarget) {
      if (!args.length) return Reflect.construct(Target, args, NewTarget);
      const entry = new URL(String(args[0]), document.baseURI);
      // Keep native handling (including errors) for blobs and other origins/jobs.
      if (entry.origin !== root.origin || !entry.pathname.startsWith(root.pathname)) {
        return Reflect.construct(Target, args, NewTarget);
      }
      const options = args[1];
      // Native module workers need their own module-origin loading semantics.
      // This adapter targets classic Pyodide workers used by generated lessons.
      if (options && options.type === 'module') {
        return Reflect.construct(Target, args, NewTarget);
      }
      const quoted = JSON.stringify(entry.href);
      const prelude = [
        "'use strict';",
        `const previewWorkerEntry = ${quoted};`,
        // Relative imports/fetches in classic workers refer to the original file.
        "const previewResolve = value => new URL(String(value), previewWorkerEntry).href;",
        "const previewFetch = globalThis.fetch.bind(globalThis);",
        "globalThis.fetch = (input, init) => previewFetch(typeof input === 'string' || input instanceof URL ? previewResolve(input) : input, init);"
      ];
      prelude.push(
        "const previewImportScripts = globalThis.importScripts.bind(globalThis);",
        "globalThis.importScripts = (...urls) => previewImportScripts(...urls.map(previewResolve));",
        `importScripts(${quoted});`
      );
      const blob = URL.createObjectURL(new Blob([prelude.join('\n')], { type: 'text/javascript' }));
      try {
        const worker = Reflect.construct(Target, [blob, options], NewTarget === PreviewWorker ? Target : NewTarget);
        // Release the object URL when startup finishes, fails, or is cancelled.
        const release = () => URL.revokeObjectURL(blob);
        worker.addEventListener('message', release, { once: true });
        worker.addEventListener('error', release, { once: true });
        const terminate = worker.terminate;
        worker.terminate = function () {
          release();
          return Reflect.apply(terminate, this, []);
        };
        return worker;
      } catch (error) {
        URL.revokeObjectURL(blob);
        throw error;
      }
    }
  });
  globalThis.Worker = PreviewWorker;
})(__JINKE_PREVIEW_ASSET_PREFIX__);
