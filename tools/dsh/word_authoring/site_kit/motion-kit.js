/* 教学动效与交互图表组件 motion-kit v3（由 word-authoring 的 install_activity_kit 安装到 site/assets/js/）
 *
 * 依赖本地 assets/vendor/gsap.min.js 与 assets/vendor/echarts.min.js（全离线，无外网 CDN；
 * 若未加载或用户启用 prefers-reduced-motion，自动退化为直接终态，不留透明卡死）。
 * 提供以下通用能力（智商博学浅色清爽风，不含任何特定章节硬编码）：
 *   1. MotionKit.chart(host, option, opts)   — 离线 ECharts 60fps 丝滑交互图表（自动带悬停 Tooltip、十字准星、智商博学浅色主题与响应式缩放；拖滑块调 .update(patch) 自动平滑补间）
 *   2. MotionKit.tooltip(stage)              — 通用悬停标注浮窗（支持任意 SVG 点/线/柱/区域，一行 ctx.bindTip(el, htmlFn) 绑定精准悬停提示）
 *   3. MotionKit.knowledgeGraph(host, spec)  — 从左至右（LR）分层贝塞尔曲线知识图谱（滚入视口时从左至右 GSAP 缓出描边动效、重播按钮、悬停高亮上下游路径与浮窗注释、点击跳转）
 *   4. MotionKit.scene(fig, builder) / MotionKit.formula(fig, builder) — 场景/公式原理 GSAP 动图（内置 ctx.tooltip / ctx.bindTip，可见播放、离屏暂停、暂停/重播）
 *   5. MotionKit.frame(host, cfg) / slider / seg / tween / countTo / reveal / readout / heroSwarm / svg / num — 持久化 SVG 坐标系、丝滑滑块、分段按钮、数字滚动与三行教学读数
 */
(function (global) {
  'use strict';
  var NS = 'http://www.w3.org/2000/svg';
  var reduceMQ = global.matchMedia ? global.matchMedia('(prefers-reduced-motion: reduce)') : { matches: false };

  var PALETTE = ['#0f7b6c', '#2563eb', '#d97706', '#dc2626', '#7c3aed', '#0891b2', '#15803d', '#c2410c'];

  function hasMotion() {
    return !(reduceMQ && reduceMQ.matches) && Boolean(global.gsap);
  }

  function prefersReduced() {
    return Boolean(reduceMQ && reduceMQ.matches);
  }

  function num(v, fallback) {
    var n = Number(v);
    return Number.isFinite(n) ? n : (fallback === undefined ? 0 : fallback);
  }

  function clamp(x, a, b) {
    return Math.max(a, Math.min(b, num(x, a)));
  }

  function escHtml(s) {
    return String(s === undefined || s === null ? '' : s)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;');
  }

  function safeAttrs(attrs) {
    var out = {};
    if (!attrs) return out;
    for (var k in attrs) {
      if (!Object.prototype.hasOwnProperty.call(attrs, k)) continue;
      var val = attrs[k];
      if (val === null || val === undefined) continue;
      if (typeof val === 'number' && !Number.isFinite(val)) val = 0;
      out[k] = val;
    }
    return out;
  }

  function svg(tag, attrs, parent, text) {
    var el = document.createElementNS(NS, tag);
    var clean = safeAttrs(attrs);
    for (var k in clean) el.setAttribute(k, String(clean[k]));
    if (text !== undefined && text !== null) el.textContent = String(text);
    if (parent) parent.appendChild(el);
    return el;
  }

  function tween(target, vars) {
    if (!target || !vars) return null;
    var gsap = global.gsap;
    var clean = {};
    for (var k in vars) {
      if (!Object.prototype.hasOwnProperty.call(vars, k)) continue;
      clean[k] = k === 'attr' ? safeAttrs(vars[k]) : vars[k];
    }
    if (!gsap) {
      var list = Array.isArray(target) ? target : (target.length !== undefined && !target.nodeType ? Array.prototype.slice.call(target) : [target]);
      list.forEach(function (el) {
        if (!el) return;
        if (clean.attr && el.setAttribute) {
          for (var ak in clean.attr) el.setAttribute(ak, String(clean.attr[ak]));
        }
        if (clean.opacity !== undefined && el.style) el.style.opacity = String(clean.opacity);
      });
      if (typeof clean.onUpdate === 'function') clean.onUpdate();
      if (typeof clean.onComplete === 'function') clean.onComplete();
      return null;
    }
    if (!hasMotion()) {
      var immediate = {};
      for (var ik in clean) {
        if (['duration', 'delay', 'ease', 'stagger', 'overwrite', 'onUpdate', 'onComplete', 'repeat', 'repeatDelay'].indexOf(ik) >= 0) continue;
        immediate[ik] = clean[ik];
      }
      gsap.set(target, immediate);
      if (typeof clean.onUpdate === 'function') clean.onUpdate();
      if (typeof clean.onComplete === 'function') clean.onComplete();
      return null;
    }
    if (clean.overwrite === undefined) clean.overwrite = 'auto';
    return gsap.to(target, clean);
  }

  function countTo(el, from, to, fmt, dur) {
    if (!el) return;
    var a = num(from, num(el._mkVal, 0));
    var b = num(to, 0);
    el._mkVal = b;
    var format = fmt || function (v) { return String(Math.round(v)); };
    if (!hasMotion()) {
      el.textContent = format(b);
      return;
    }
    if (el._mkTween) el._mkTween.kill();
    var proxy = { v: a };
    el._mkTween = global.gsap.to(proxy, {
      v: b,
      duration: num(dur, 0.32),
      ease: 'power2.out',
      overwrite: 'auto',
      onUpdate: function () { el.textContent = format(proxy.v); },
      onComplete: function () { el.textContent = format(b); el._mkTween = null; }
    });
  }

  function reveal(root) {
    var scope = root || document;
    var els = Array.prototype.slice.call(scope.querySelectorAll('[data-reveal]')).filter(function (el) {
      return !el.hasAttribute('data-no-reveal');
    });
    if (!els.length) return;
    if (!hasMotion() || !('IntersectionObserver' in global)) {
      els.forEach(function (el) {
        el.style.opacity = '1';
        el.style.transform = 'none';
      });
      return;
    }
    var gsap = global.gsap;
    var vh = global.innerHeight || 900;
    var pending = [];
    els.forEach(function (el) {
      var rect = el.getBoundingClientRect();
      if (rect.top < vh * 0.96) {
        gsap.set(el, { opacity: 1, y: 0 });
      } else {
        gsap.set(el, { opacity: 0, y: 18 });
        pending.push(el);
      }
    });
    if (!pending.length) return;
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (!entry.isIntersecting) return;
        io.unobserve(entry.target);
        gsap.to(entry.target, { opacity: 1, y: 0, duration: 0.55, ease: 'power2.out', overwrite: true });
      });
    }, { rootMargin: '0px 0px -6% 0px', threshold: 0.05 });
    pending.forEach(function (el) { io.observe(el); });
  }

  /* =========================================================================
   * 通用悬停标注浮窗 MotionKit.tooltip(stage)
   * ========================================================================= */
  function tooltip(stage) {
    if (!stage) {
      return { show: function () {}, hide: function () {}, bind: function () {}, el: null };
    }
    var posStyle = global.getComputedStyle ? global.getComputedStyle(stage).position : '';
    if (!posStyle || posStyle === 'static') stage.style.position = 'relative';

    var tip = stage.querySelector(':scope > .mk-tooltip');
    if (!tip) {
      tip = document.createElement('div');
      tip.className = 'mk-tooltip';
      tip.setAttribute('role', 'tooltip');
      tip.setAttribute('aria-hidden', 'true');
      stage.appendChild(tip);
    }

    function positionFrom(evOrPos) {
      var rect = stage.getBoundingClientRect();
      var x, y;
      if (evOrPos && typeof evOrPos.clientX === 'number') {
        x = evOrPos.clientX - rect.left + (stage.scrollLeft || 0);
        y = evOrPos.clientY - rect.top + (stage.scrollTop || 0);
      } else if (evOrPos && typeof evOrPos.x === 'number') {
        x = evOrPos.x;
        y = evOrPos.y;
      } else {
        x = rect.width * 0.5;
        y = rect.height * 0.35;
      }
      var tw = tip.offsetWidth || 180;
      var th = tip.offsetHeight || 56;
      var maxX = Math.max(12, stage.clientWidth + (stage.scrollLeft || 0) - tw - 12);
      var left = clamp(x + 14, 10, maxX);
      var top = y - th - 14;
      if (top < (stage.scrollTop || 0) + 8) top = y + 16;
      tip.style.left = left.toFixed(1) + 'px';
      tip.style.top = top.toFixed(1) + 'px';
    }

    function show(evOrPos, html) {
      if (!html) return;
      tip.innerHTML = String(html);
      tip.classList.add('is-visible');
      tip.setAttribute('aria-hidden', 'false');
      positionFrom(evOrPos);
    }

    function hide() {
      tip.classList.remove('is-visible');
      tip.setAttribute('aria-hidden', 'true');
    }

    function bind(el, contentOrFn, opts) {
      if (!el) return el;
      var o = opts || {};
      el.classList.add('mk-tip-target');
      if (!el.style.cursor) el.style.cursor = 'pointer';
      function getHtml(ev) {
        return typeof contentOrFn === 'function' ? contentOrFn(ev, el) : contentOrFn;
      }
      el.addEventListener('mouseenter', function (ev) {
        el.classList.add('is-hovered');
        if (o.onEnter) o.onEnter(el, ev);
        show(ev, getHtml(ev));
      });
      el.addEventListener('mousemove', function (ev) {
        if (tip.classList.contains('is-visible')) positionFrom(ev);
      });
      el.addEventListener('mouseleave', function (ev) {
        el.classList.remove('is-hovered');
        if (o.onLeave) o.onLeave(el, ev);
        hide();
      });
      el.addEventListener('focus', function () {
        var er = el.getBoundingClientRect();
        var sr = stage.getBoundingClientRect();
        show({ x: er.left - sr.left + er.width / 2, y: er.top - sr.top }, getHtml(null));
      });
      el.addEventListener('blur', hide);
      return el;
    }

    stage.addEventListener('mouseleave', hide);
    return { show: show, hide: hide, bind: bind, el: tip };
  }

  /* =========================================================================
   * 离线 ECharts 60fps 丝滑交互图表封装 MotionKit.chart(host, initialOption, opts)
   * 智商博学浅色清爽主题 + 内置悬停 Tooltip + 十字准星 + 自动自适应
   * ========================================================================= */
  function deepMerge(base, extra) {
    if (!extra || typeof extra !== 'object' || Array.isArray(extra)) return extra !== undefined ? extra : base;
    var out = {};
    var k;
    if (base && typeof base === 'object' && !Array.isArray(base)) {
      for (k in base) if (Object.prototype.hasOwnProperty.call(base, k)) out[k] = base[k];
    }
    for (k in extra) {
      if (!Object.prototype.hasOwnProperty.call(extra, k)) continue;
      var bv = out[k], ev = extra[k];
      if (ev && typeof ev === 'object' && !Array.isArray(ev) && bv && typeof bv === 'object' && !Array.isArray(bv)) {
        out[k] = deepMerge(bv, ev);
      } else {
        out[k] = ev;
      }
    }
    return out;
  }

  function bayesLightChartDefaults(option) {
    var anim = !prefersReduced();
    var hasAxis = Boolean(option && (option.xAxis || option.yAxis));
    var defaults = {
      color: PALETTE,
      backgroundColor: 'transparent',
      animation: anim,
      animationDuration: anim ? 520 : 0,
      animationEasing: 'cubicOut',
      animationDurationUpdate: anim ? 260 : 0,
      animationEasingUpdate: 'cubicOut',
      textStyle: {
        fontFamily: '"Noto Sans SC","PingFang SC","Microsoft YaHei",system-ui,sans-serif',
        color: '#203b31'
      },
      tooltip: {
        trigger: hasAxis ? 'axis' : 'item',
        confine: true,
        backgroundColor: 'rgba(255, 255, 255, 0.96)',
        borderColor: '#c7ddd3',
        borderWidth: 1,
        padding: [10, 13],
        textStyle: { color: '#173128', fontSize: 12.5 },
        extraCssText: 'box-shadow:0 10px 26px rgba(15,52,39,0.12);border-radius:10px;backdrop-filter:blur(6px);font-variant-numeric:tabular-nums;',
        axisPointer: {
          type: 'line',
          lineStyle: { color: '#0f7b6c', width: 1.4, type: 'dashed' },
          crossStyle: { color: '#0f7b6c', width: 1.2, type: 'dashed' }
        }
      },
      grid: { left: 54, right: 22, top: 38, bottom: 42, containLabel: true },
      legend: {
        top: 4,
        icon: 'roundRect',
        itemWidth: 12,
        itemHeight: 8,
        itemGap: 14,
        textStyle: { color: '#39574c', fontSize: 12 }
      }
    };
    var merged = deepMerge(defaults, option || {});
    function styleAxis(ax, isY) {
      if (!ax) return ax;
      if (Array.isArray(ax)) return ax.map(function (a) { return styleAxis(a, isY); });
      return deepMerge({
        axisLine: { lineStyle: { color: '#c4d8ce' } },
        axisTick: { lineStyle: { color: '#c4d8ce' } },
        axisLabel: { color: '#4c685d', fontSize: 11.5 },
        nameTextStyle: { color: '#3b584d', fontSize: 12, fontWeight: 600 },
        splitLine: { show: Boolean(isY), lineStyle: { color: '#e5efe9', type: 'dashed' } }
      }, ax);
    }
    if (merged.xAxis) merged.xAxis = styleAxis(merged.xAxis, false);
    if (merged.yAxis) merged.yAxis = styleAxis(merged.yAxis, true);
    return merged;
  }

  function chart(host, initialOption, opts) {
    if (!host) return null;
    var o = opts || {};
    host.classList.add('mk-chart-host');
    if (o.height && !host.style.height) {
      host.style.height = typeof o.height === 'number' ? (o.height + 'px') : String(o.height);
    } else if (!host.style.height && host.clientHeight < 120) {
      host.style.height = '310px';
    }
    var ec = global.echarts;
    if (!ec) {
      host.innerHTML = '<div class="mk-chart-fallback">图表引擎未加载，请检查本地 assets/vendor/echarts.min.js。</div>';
      return { instance: null, update: function () {}, resize: function () {}, dispose: function () {} };
    }
    var existing = ec.getInstanceByDom(host);
    if (existing) existing.dispose();
    var renderer = o.renderer || 'canvas';
    var inst = ec.init(host, null, { renderer: renderer });
    var styled = bayesLightChartDefaults(initialOption || {});
    inst.setOption(styled, true);

    var rafId = null;
    var pendingPatch = null;
    var pendingNotMerge = false;

    function flushUpdate() {
      rafId = null;
      if (!pendingPatch || inst.isDisposed()) return;
      var p = pendingPatch;
      var nm = pendingNotMerge;
      pendingPatch = null;
      pendingNotMerge = false;
      inst.setOption(nm ? bayesLightChartDefaults(p) : p, nm);
    }

    function update(patch, notMerge) {
      if (!patch || inst.isDisposed()) return;
      if (o.syncUpdate) {
        inst.setOption(notMerge ? bayesLightChartDefaults(patch) : patch, Boolean(notMerge));
        return;
      }
      pendingPatch = patch;
      pendingNotMerge = Boolean(notMerge);
      if (!rafId && global.requestAnimationFrame) {
        rafId = global.requestAnimationFrame(flushUpdate);
      } else if (!global.requestAnimationFrame) {
        flushUpdate();
      }
    }

    function resize() {
      if (!inst.isDisposed()) inst.resize();
    }

    var ro = null;
    if ('ResizeObserver' in global) {
      ro = new ResizeObserver(function () { resize(); });
      ro.observe(host);
    }
    global.addEventListener('resize', resize);

    return {
      instance: inst,
      update: update,
      setOption: update,
      resize: resize,
      dispose: function () {
        if (rafId && global.cancelAnimationFrame) global.cancelAnimationFrame(rafId);
        if (ro) ro.disconnect();
        global.removeEventListener('resize', resize);
        if (!inst.isDisposed()) inst.dispose();
      }
    };
  }

  /* =========================================================================
   * 持久化 SVG 坐标系（适合非 ECharts 的机制/几何/天平 GSAP 补间动画，避免清空重画）
   * ========================================================================= */
  function frame(host, cfg) {
    if (!host) return null;
    var c = cfg || {};
    var w = num(c.w, 600), h = num(c.h, 300);
    var padL = c.padL == null ? 50 : num(c.padL, 50);
    var padR = c.padR == null ? 20 : num(c.padR, 20);
    var padT = c.padT == null ? 20 : num(c.padT, 20);
    var padB = c.padB == null ? 40 : num(c.padB, 40);
    var xmin = num(c.xmin, 0), xmax = num(c.xmax, 1);
    var ymin = num(c.ymin, 0), ymax = num(c.ymax, 1);
    if (xmax === xmin) xmax = xmin + 1;
    if (ymax === ymin) ymax = ymin + 1;

    host.classList.add('mk-frame-host');
    host.innerHTML = '';
    var svgEl = svg('svg', { viewBox: '0 0 ' + w + ' ' + h, role: 'img', 'aria-label': c.label || '交互坐标系', 'class': 'mk-frame-svg' }, host);
    var bgLayer = svg('g', { 'class': 'mk-frame-bg' }, svgEl);
    var plotLayer = svg('g', { 'class': 'mk-frame-plot' }, svgEl);
    var fgLayer = svg('g', { 'class': 'mk-frame-fg' }, svgEl);

    function X(x) { return padL + (num(x, xmin) - xmin) / (xmax - xmin) * (w - padL - padR); }
    function Y(y) { return h - padB - (num(y, ymin) - ymin) / (ymax - ymin) * (h - padT - padB); }
    function fmtTick(v, dp) { return num(v, 0).toFixed(dp == null ? 0 : dp); }

    svg('rect', { x: padL, y: padT, width: w - padL - padR, height: h - padT - padB, rx: 4, fill: '#fbfefd' }, bgLayer);
    var nx = Math.max(1, num(c.nx, 5));
    var ny = Math.max(1, num(c.ny, 4));
    for (var i = 0; i <= nx; i++) {
      var xv = xmin + (xmax - xmin) * i / nx;
      svg('line', { x1: X(xv).toFixed(1), y1: Y(ymin).toFixed(1), x2: X(xv).toFixed(1), y2: Y(ymax).toFixed(1), stroke: '#e4efe9', 'stroke-dasharray': i === 0 ? '' : '3 3' }, bgLayer);
      if (c.xfmt !== false) {
        var xt = typeof c.xfmt === 'function' ? c.xfmt(xv) : fmtTick(xv, c.xdp);
        svg('text', { x: X(xv).toFixed(1), y: (h - padB + 17).toFixed(1), fill: '#577368', 'font-size': 10.5, 'text-anchor': 'middle' }, bgLayer, xt);
      }
    }
    for (var j = 0; j <= ny; j++) {
      var yv = ymin + (ymax - ymin) * j / ny;
      svg('line', { x1: X(xmin).toFixed(1), y1: Y(yv).toFixed(1), x2: X(xmax).toFixed(1), y2: Y(yv).toFixed(1), stroke: '#e4efe9', 'stroke-dasharray': j === 0 ? '' : '3 3' }, bgLayer);
      if (c.yfmt !== false) {
        var yt = typeof c.yfmt === 'function' ? c.yfmt(yv) : fmtTick(yv, c.ydp);
        svg('text', { x: (padL - 8).toFixed(1), y: (Y(yv) + 3.5).toFixed(1), fill: '#577368', 'font-size': 10.5, 'text-anchor': 'end' }, bgLayer, yt);
      }
    }
    svg('line', { x1: X(xmin), y1: Y(ymin), x2: X(xmax), y2: Y(ymin), stroke: '#b8cfc4', 'stroke-width': 1.2 }, bgLayer);
    svg('line', { x1: X(xmin), y1: Y(ymin), x2: X(xmin), y2: Y(ymax), stroke: '#b8cfc4', 'stroke-width': 1.2 }, bgLayer);
    if (c.xlabel) svg('text', { x: (padL + w - padR) / 2, y: h - 5, fill: '#3d5a4f', 'font-size': 11, 'font-weight': 600, 'text-anchor': 'middle' }, bgLayer, c.xlabel);
    if (c.ylabel) svg('text', { x: 14, y: (padT + h - padB) / 2, fill: '#3d5a4f', 'font-size': 11, 'font-weight': 600, 'text-anchor': 'middle', transform: 'rotate(-90 14 ' + ((padT + h - padB) / 2).toFixed(1) + ')' }, bgLayer, c.ylabel);

    var tip = tooltip(host);
    return {
      svg: svgEl, bg: bgLayer, plot: plotLayer, fg: fgLayer,
      X: X, Y: Y, w: w, h: h, padL: padL, padR: padR, padT: padT, padB: padB,
      tooltip: tip,
      bindTip: tip.bind,
      el: function (tag, attrs, parent, text) { return svg(tag, attrs, parent || plotLayer, text); }
    };
  }

  /* =========================================================================
   * 智商博学浅色丝滑控件：MotionKit.slider / MotionKit.seg
   * ========================================================================= */
  function slider(host, o) {
    if (!host || !o) return null;
    var row = document.createElement('div');
    row.className = 'mk-control';
    var id = o.id || ('mk-rng-' + Math.random().toString(36).slice(2, 8));
    var minV = num(o.min, 0), maxV = num(o.max, 1), stepV = o.step == null ? 0.01 : num(o.step, 0.01);
    var initV = clamp(o.value == null ? minV : o.value, minV, maxV);
    row.innerHTML =
      '<div class="mk-control__head"><label class="mk-control__label" for="' + escHtml(id) + '">' + escHtml(o.label || '') + '</label>' +
      '<span class="mk-control__val"></span></div>' +
      '<input id="' + escHtml(id) + '" name="' + escHtml(o.name || id) + '" class="mk-range" type="range" min="' + minV + '" max="' + maxV + '" step="' + stepV + '" value="' + initV + '">';
    host.appendChild(row);
    var input = row.querySelector('input');
    var valEl = row.querySelector('.mk-control__val');
    function paint() {
      var v = num(input.value, initV);
      var pct = maxV > minV ? ((v - minV) / (maxV - minV)) * 100 : 0;
      input.style.setProperty('--mk-pct', clamp(pct, 0, 100).toFixed(2) + '%');
      valEl.textContent = o.format ? o.format(v) : (v.toFixed(o.dp == null ? (stepV < 1 ? 2 : 0) : o.dp) + (o.unit || ''));
    }
    input.addEventListener('input', function () {
      paint();
      if (o.onInput) o.onInput(num(input.value, initV));
    });
    input.addEventListener('change', paint);
    input.paint = paint;
    paint();
    return input;
  }

  function seg(host, items, current, onPick) {
    if (!host || !Array.isArray(items) || !items.length) return null;
    var wrap = document.createElement('div');
    wrap.className = 'mk-seg';
    wrap.setAttribute('role', 'group');
    var btns = [];
    items.forEach(function (it) {
      var b = document.createElement('button');
      b.type = 'button';
      b.className = 'mk-seg__btn';
      b.textContent = it.label;
      b.dataset.value = String(it.value);
      var on = String(it.value) === String(current);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
      if (on) b.classList.add('is-active');
      b.addEventListener('click', function () {
        btns.forEach(function (x) { x.classList.remove('is-active'); x.setAttribute('aria-pressed', 'false'); });
        b.classList.add('is-active');
        b.setAttribute('aria-pressed', 'true');
        if (onPick) onPick(it.value);
      });
      wrap.appendChild(b);
      btns.push(b);
    });
    host.appendChild(wrap);
    return {
      el: wrap,
      set: function (v) {
        items.forEach(function (it, i) {
          var on = String(it.value) === String(v);
          btns[i].classList.toggle('is-active', on);
          btns[i].setAttribute('aria-pressed', on ? 'true' : 'false');
        });
      }
    };
  }

  /* =========================================================================
   * GSAP 场景 / 公式原理动图（内置 ctx.tooltip / ctx.bindTip 支持悬停标注）
   * ========================================================================= */
  function mountFigure(fig, builder, defaults) {
    if (!fig || typeof builder !== 'function') return null;
    var stage = fig.querySelector(defaults.stageSelector);
    if (!stage || stage.getAttribute('data-ready') === '1') return null;
    stage.setAttribute('data-ready', '1');

    var viewBox = stage.getAttribute('data-viewbox') || defaults.viewBox;
    var svgEl = svg('svg', { viewBox: viewBox, 'aria-hidden': 'true', 'class': defaults.svgClass }, stage);
    var tip = tooltip(stage);
    var gsap = global.gsap;
    var ctx = {
      fig: fig,
      stage: stage,
      svg: svgEl,
      gsap: gsap,
      tooltip: tip,
      bindTip: tip.bind,
      tl: null,
      static: !hasMotion(),
      finalAt: defaults.finalAt,
      el: function (tag, attrs, parent, text) { return svg(tag, attrs, parent || svgEl, text); },
      timeline: function (opts) {
        if (!gsap) return null;
        var merged = { repeat: 0, paused: true, defaults: { ease: 'power2.inOut' } };
        if (opts) for (var k in opts) merged[k] = opts[k];
        ctx.tl = gsap.timeline(merged);
        return ctx.tl;
      }
    };

    var built = builder(ctx);
    if (built && !ctx.tl) ctx.tl = built;

    var replayBtn = fig.querySelector('[data-scene-replay],[data-formula-replay],.mk-replay,.scn-replay,.fm-replay');
    var pauseBtn = fig.querySelector('[data-scene-pause],[data-formula-pause],.mk-pause,.scn-pause,.fm-pause');
    var userPaused = false;
    function setPauseLabel(label) { if (pauseBtn) pauseBtn.textContent = label; }

    if (replayBtn) {
      replayBtn.addEventListener('click', function () {
        if (!ctx.tl) return;
        if (!hasMotion()) {
          ctx.tl.progress(ctx.finalAt).pause();
          return;
        }
        ctx.tl.restart();
        userPaused = false;
        setPauseLabel('⏸ 暂停');
      });
    }
    if (pauseBtn && ctx.tl) {
      pauseBtn.addEventListener('click', function () {
        if (!ctx.tl || !hasMotion()) return;
        if (ctx.tl.progress() >= 0.999) {
          ctx.tl.restart();
          userPaused = false;
          setPauseLabel('⏸ 暂停');
        } else if (ctx.tl.paused()) {
          ctx.tl.play();
          userPaused = false;
          setPauseLabel('⏸ 暂停');
        } else {
          ctx.tl.pause();
          userPaused = true;
          setPauseLabel('▶ 播放');
        }
      });
      ctx.tl.eventCallback('onComplete', function () {
        userPaused = true;
        setPauseLabel('▶ 播放');
      });
    }

    if (ctx.static || !ctx.tl) {
      fig.classList.add('is-static');
      if (ctx.tl) ctx.tl.progress(ctx.finalAt).pause();
      return ctx;
    }

    ctx.tl.pause();
    if ('IntersectionObserver' in global) {
      var io = new IntersectionObserver(function (entries) {
        entries.forEach(function (entry) {
          if (entry.isIntersecting) {
            if (!userPaused) ctx.tl.play();
          } else {
            ctx.tl.pause();
          }
        });
      }, { threshold: 0.18 });
      io.observe(fig);
    } else {
      ctx.tl.play();
    }
    return ctx;
  }

  function scene(fig, builder) {
    return mountFigure(fig, builder, {
      stageSelector: '.mk-scene-stage,.scn-stage',
      svgClass: 'mk-scene-svg',
      viewBox: '0 0 720 300',
      finalAt: 0.95
    });
  }

  function formula(fig, builder) {
    return mountFigure(fig, builder, {
      stageSelector: '.mk-formula-stage,.fm-stage',
      svgClass: 'mk-formula-svg',
      viewBox: '0 0 720 200',
      finalAt: 0.95
    });
  }

  /* 标准化三行教学读数：你在改什么 / 图中哪一部分在动 / 学科与经济含义 */
  function readout(host, spec) {
    if (!host || !spec) return;
    var rows = [];
    if (spec.changing) rows.push('<div class="mk-readout__row"><b>你在改什么：</b><span>' + escHtml(spec.changing) + '</span></div>');
    if (spec.moving) rows.push('<div class="mk-readout__row"><b>图中哪块在动：</b><span>' + escHtml(spec.moving) + '</span></div>');
    if (spec.meaning) rows.push('<div class="mk-readout__row mk-readout__meaning"><b>机制与条件：</b><span>' + escHtml(spec.meaning) + '</span></div>');
    if (Array.isArray(spec.metrics) && spec.metrics.length) {
      rows.push('<div class="mk-readout__metrics">' + spec.metrics.map(function (m) {
        var tone = m.tone ? (' is-' + escHtml(m.tone)) : '';
        return '<span class="mk-metric' + tone + '"><small>' + escHtml(m.label) + '</small><strong>' + escHtml(m.value) + '</strong></span>';
      }).join('') + '</div>');
    }
    host.innerHTML = rows.join('');
  }

  /* 封面轻量 GSAP 粒子群动效（带重播与 prefers-reduced-motion 静止兜底） */
  function heroSwarm(host, opt) {
    if (!host) return null;
    var opts = opt || {};
    var count = Math.max(12, Math.min(48, num(opts.count, 28)));
    var colors = Array.isArray(opts.colors) && opts.colors.length ? opts.colors : ['#14533c', '#0f7b6c', '#2563eb', '#d97706'];
    var svgEl = svg('svg', { viewBox: '0 0 640 220', 'aria-hidden': 'true', 'class': 'mk-swarm-svg' });
    host.innerHTML = '';
    host.appendChild(svgEl);

    var cx = 320, cy = 110;
    svg('circle', { cx: cx, cy: cy, r: 78, fill: 'none', stroke: 'rgba(20,83,60,0.12)', 'stroke-dasharray': '4 6' }, svgEl);
    svg('circle', { cx: cx, cy: cy, r: 44, fill: 'rgba(13,148,136,0.06)', stroke: 'rgba(13,148,136,0.22)' }, svgEl);

    var dots = [];
    for (var i = 0; i < count; i++) {
      var ang = (i / count) * Math.PI * 2;
      var ring = 34 + (i % 4) * 22;
      var tx = cx + Math.cos(ang) * ring * 1.45;
      var ty = cy + Math.sin(ang) * ring * 0.78;
      var sx = cx + Math.cos(ang + 1.4) * 260;
      var sy = cy + Math.sin(ang + 1.4) * 105;
      var col = colors[i % colors.length];
      var dot = svg('circle', { cx: sx.toFixed(1), cy: sy.toFixed(1), r: (3 + (i % 3) * 1.2).toFixed(1), fill: col, opacity: 0.75 }, svgEl);
      dots.push({ el: dot, sx: sx, sy: sy, tx: tx, ty: ty });
    }

    var gsap = global.gsap;
    var tl = null;
    function setFinal() {
      dots.forEach(function (d) {
        d.el.setAttribute('cx', d.tx.toFixed(1));
        d.el.setAttribute('cy', d.ty.toFixed(1));
        d.el.setAttribute('opacity', '0.82');
      });
    }
    function play() {
      if (!hasMotion() || !gsap) { setFinal(); return; }
      if (tl) tl.kill();
      tl = gsap.timeline({ defaults: { ease: 'power2.out' } });
      dots.forEach(function (d, idx) {
        gsap.set(d.el, { attr: { cx: d.sx.toFixed(1), cy: d.sy.toFixed(1) }, opacity: 0.25 });
        tl.to(d.el, { attr: { cx: d.tx.toFixed(1), cy: d.ty.toFixed(1) }, opacity: 0.85, duration: 1.05 }, (idx % 8) * 0.05);
      });
    }
    var replayBtn = opts.replayButton || (host.parentElement && host.parentElement.querySelector('[data-swarm-replay]'));
    if (replayBtn) replayBtn.addEventListener('click', play);
    play();
    return { replay: play, setFinal: setFinal };
  }

  /* =========================================================================
   * 从左至右（LR）分层贝塞尔知识图谱 + GSAP 从左至右缓出描边动效 + 悬停高亮浮窗
   * ========================================================================= */
  function knowledgeGraph(host, spec) {
    if (!host || !spec || !Array.isArray(spec.nodes) || !spec.nodes.length) return null;
    var nodes = spec.nodes.slice(0, 24);
    var edges = Array.isArray(spec.edges) ? spec.edges : [];
    var nodeMap = {};
    nodes.forEach(function (n) { nodeMap[n.id] = n; });

    // 计算每一列的层级：优先使用 node.level / node.layer，否则按有向边做拓扑分层
    var hasExplicitLevel = nodes.some(function (n) { return n.level !== undefined || n.layer !== undefined; });
    var colOf = {};
    if (hasExplicitLevel) {
      nodes.forEach(function (n) {
        colOf[n.id] = num(n.level !== undefined ? n.level : n.layer, 1);
      });
    } else {
      var inDeg = {};
      var adj = {};
      nodes.forEach(function (n) { inDeg[n.id] = 0; adj[n.id] = []; colOf[n.id] = 0; });
      edges.forEach(function (e) {
        if (nodeMap[e.source] && nodeMap[e.target] && e.source !== e.target) {
          adj[e.source].push(e.target);
          inDeg[e.target] = (inDeg[e.target] || 0) + 1;
        }
      });
      var q = nodes.filter(function (n) { return inDeg[n.id] === 0; }).map(function (n) { return n.id; });
      if (!q.length) q = [nodes[0].id];
      var visited = {};
      while (q.length) {
        var cur = q.shift();
        visited[cur] = true;
        (adj[cur] || []).forEach(function (nxt) {
          colOf[nxt] = Math.max(colOf[nxt] || 0, (colOf[cur] || 0) + 1);
          inDeg[nxt]--;
          if (inDeg[nxt] <= 0 && !visited[nxt]) q.push(nxt);
        });
      }
    }

    var cols = {};
    nodes.forEach(function (n) {
      var lv = colOf[n.id];
      if (!cols[lv]) cols[lv] = [];
      cols[lv].push(n);
    });
    var colKeys = Object.keys(cols).map(Number).sort(function (a, b) { return a - b; });
    var numCols = colKeys.length;
    var maxRows = Math.max.apply(null, colKeys.map(function (k) { return cols[k].length; }).concat([2]));

    // 计算节点尺寸与画布尺寸（从左至右舒展排版）
    var pillH = 38;
    var rowGap = 20;
    var colW = numCols <= 3 ? 255 : (numCols === 4 ? 215 : 190);
    var padX = 28, padY = 44;
    var W = Math.max(760, padX * 2 + Math.max(1, numCols - 1) * colW + 176);
    var H = Math.max(290, padY * 2 + maxRows * pillH + Math.max(0, maxRows - 1) * rowGap);

    var pos = {};
    var colNodes = [];
    var colIndexOf = {};
    colKeys.forEach(function (lv, cIdx) {
      var arr = cols[lv];
      var colCenterX = numCols === 1 ? (W / 2) : (padX + 86 + cIdx * ((W - padX * 2 - 172) / (numCols - 1)));
      var totalH = arr.length * pillH + Math.max(0, arr.length - 1) * rowGap;
      var startY = (H - totalH) / 2 + pillH / 2;
      var bucket = [];
      arr.forEach(function (n, rIdx) {
        var labelStr = String(n.label || n.id || '');
        var rw = clamp(labelStr.length * 13 + 34, 108, 168);
        var x = colCenterX;
        var y = startY + rIdx * (pillH + rowGap);
        pos[n.id] = { x: x, y: y, w: rw, h: pillH, col: cIdx, node: n };
        colIndexOf[n.id] = cIdx;
        bucket.push(n.id);
      });
      colNodes.push(bucket);
    });

    var uid = 'kg-' + Math.random().toString(36).slice(2, 7);
    host.classList.add('mk-kg');
    host.innerHTML =
      '<div class="mk-kg__bar">' +
        '<span class="mk-kg__hint">从左至右脉络 · 悬停查看关联路径，点击节点跳转小节</span>' +
        '<button type="button" class="mk-replay mk-kg__replay" aria-label="重播知识图谱动画">↻ 重播脉络</button>' +
      '</div>' +
      '<div class="mk-kg__stage"></div>' +
      '<div class="mk-kg__detail" role="status" aria-live="polite">悬停或点击任意概念节点，查看核心定义与对应小节。</div>';

    var stage = host.querySelector('.mk-kg__stage');
    var detail = host.querySelector('.mk-kg__detail');
    var replayBtn = host.querySelector('.mk-kg__replay');
    var tip = tooltip(stage);
    var svgEl = svg('svg', { viewBox: '0 0 ' + W + ' ' + H, 'class': 'mk-kg__svg', role: 'img', 'aria-label': spec.label || '本节知识图谱' }, stage);

    // 箭头与柔光定义
    var defs = svg('defs', {}, svgEl);
    function addArrow(id, color) {
      var m = svg('marker', { id: id, viewBox: '0 0 10 10', refX: '8.5', refY: '5', markerWidth: '6.5', markerHeight: '6.5', orient: 'auto-start-reverse' }, defs);
      svg('path', { d: 'M 1 1.5 L 9 5 L 1 8.5 z', fill: color }, m);
    }
    addArrow(uid + '-arr', '#9cbeb0');
    addArrow(uid + '-arr-hi', '#0f7b6c');

    // 浅薄荷分列背景带（强化从左到右层次感）
    var bgGroup = svg('g', { 'class': 'mk-kg__cols' }, svgEl);
    var defaultColNames = ['核心概念', '方法机制', '模型结构', '实践应用', '延伸拓展'];
    var colTitles = Array.isArray(spec.columns) ? spec.columns : defaultColNames;
    colKeys.forEach(function (lv, cIdx) {
      var first = pos[colNodes[cIdx][0]];
      if (!first) return;
      var bandW = Math.min(184, (W - padX * 2) / Math.max(1, numCols) - 10);
      svg('rect', {
        x: (first.x - bandW / 2).toFixed(1), y: 12, width: bandW.toFixed(1), height: H - 24, rx: 14,
        fill: cIdx % 2 === 0 ? 'rgba(15,123,108,0.035)' : 'rgba(37,99,235,0.024)',
        stroke: 'rgba(15,123,108,0.08)'
      }, bgGroup);
      var titleText = colTitles[cIdx] || ('第 ' + (cIdx + 1) + ' 层');
      svg('text', {
        x: first.x.toFixed(1), y: 29, 'text-anchor': 'middle', 'font-size': 11, 'font-weight': 700,
        fill: '#5a786d', 'letter-spacing': '0.04em'
      }, bgGroup, titleText);
    });

    // 构建从左至右的三次贝塞尔连线
    var edgeGroup = svg('g', { 'class': 'mk-kg__edges' }, svgEl);
    var edgeEls = [];
    var adjOut = {}, adjIn = {};
    nodes.forEach(function (n) { adjOut[n.id] = []; adjIn[n.id] = []; });

    edges.forEach(function (e) {
      var a = pos[e.source], b = pos[e.target];
      if (!a || !b) return;
      adjOut[e.source].push(e.target);
      adjIn[e.target].push(e.source);
      var dStr;
      var sameCol = a.col === b.col;
      if (sameCol) {
        // 同列相邻连接：右侧柔和弧线，不穿过文字
        var sx = a.x + a.w / 2, sy = a.y;
        var tx = b.x + b.w / 2, ty = b.y;
        var bulge = Math.max(sx, tx) + 26;
        dStr = 'M ' + sx.toFixed(1) + ' ' + sy.toFixed(1) +
          ' C ' + bulge.toFixed(1) + ' ' + sy.toFixed(1) + ', ' + bulge.toFixed(1) + ' ' + ty.toFixed(1) + ', ' + tx.toFixed(1) + ' ' + ty.toFixed(1);
      } else {
        var forward = a.x <= b.x;
        var x1 = forward ? (a.x + a.w / 2) : (a.x - a.w / 2);
        var x2 = forward ? (b.x - b.w / 2 - 4) : (b.x + b.w / 2 + 4);
        var y1 = a.y, y2 = b.y;
        var dx = Math.max(36, Math.abs(x2 - x1) * 0.48);
        var c1x = forward ? (x1 + dx) : (x1 - dx);
        var c2x = forward ? (x2 - dx) : (x2 + dx);
        dStr = 'M ' + x1.toFixed(1) + ' ' + y1.toFixed(1) +
          ' C ' + c1x.toFixed(1) + ' ' + y1.toFixed(1) + ', ' + c2x.toFixed(1) + ' ' + y2.toFixed(1) + ', ' + x2.toFixed(1) + ' ' + y2.toFixed(1);
      }
      var path = svg('path', {
        d: dStr, fill: 'none', stroke: '#a9c7ba', 'stroke-width': 1.9,
        'stroke-linecap': 'round', 'marker-end': 'url(#' + uid + '-arr)',
        'class': 'mk-kg__edge'
      }, edgeGroup);
      var approxLen = 220;
      try { approxLen = Math.max(40, path.getTotalLength()); } catch (err) { /* ignore */ }
      edgeEls.push({ el: path, source: e.source, target: e.target, label: e.label || '', len: approxLen, fromCol: Math.min(a.col, b.col) });
    });

    // 构建节点卡片（按列着色柔和区分）
    var colAccents = ['#0f7b6c', '#1d6f5f', '#2563eb', '#0891b2', '#d97706'];
    var nodeGroup = svg('g', { 'class': 'mk-kg__nodes' }, svgEl);
    var nodeEls = {};
    var selectedId = null;

    function highlight(focusId) {
      if (!focusId) {
        Object.keys(nodeEls).forEach(function (id) {
          nodeEls[id].classList.remove('is-dim', 'is-related');
        });
        edgeEls.forEach(function (ed) {
          ed.el.classList.remove('is-hi', 'is-dim');
          ed.el.setAttribute('stroke', '#a9c7ba');
          ed.el.setAttribute('stroke-width', '1.9');
          ed.el.setAttribute('marker-end', 'url(#' + uid + '-arr)');
        });
        return;
      }
      var related = {};
      related[focusId] = true;
      (adjOut[focusId] || []).forEach(function (id) { related[id] = true; });
      (adjIn[focusId] || []).forEach(function (id) { related[id] = true; });
      Object.keys(nodeEls).forEach(function (id) {
        nodeEls[id].classList.toggle('is-dim', !related[id]);
        nodeEls[id].classList.toggle('is-related', Boolean(related[id]) && id !== focusId);
      });
      edgeEls.forEach(function (ed) {
        var hit = ed.source === focusId || ed.target === focusId;
        ed.el.classList.toggle('is-hi', hit);
        ed.el.classList.toggle('is-dim', !hit);
        ed.el.setAttribute('stroke', hit ? '#0f7b6c' : '#dce8e2');
        ed.el.setAttribute('stroke-width', hit ? '2.8' : '1.4');
        ed.el.setAttribute('marker-end', 'url(#' + uid + (hit ? '-arr-hi' : '-arr') + ')');
      });
    }

    function selectNode(n) {
      selectedId = n.id;
      Object.keys(nodeEls).forEach(function (id) { nodeEls[id].classList.toggle('is-selected', id === n.id); });
      highlight(n.id);
      var prevLabels = (adjIn[n.id] || []).map(function (id) { return nodeMap[id] && nodeMap[id].label; }).filter(Boolean);
      var nextLabels = (adjOut[n.id] || []).map(function (id) { return nodeMap[id] && nodeMap[id].label; }).filter(Boolean);
      var relHtml = '';
      if (prevLabels.length) relHtml += ' <span class="mk-kg__rel">前置：' + escHtml(prevLabels.join('、')) + '</span>';
      if (nextLabels.length) relHtml += ' <span class="mk-kg__rel">推导：' + escHtml(nextLabels.join('、')) + '</span>';
      var linkHtml = n.anchor ? ' <a href="#' + escHtml(String(n.anchor).replace(/^#/, '')) + '">跳转到对应小节 →</a>' : '';
      detail.innerHTML = '<strong>' + escHtml(n.label || n.id) + '</strong>' + (n.desc ? '：' + escHtml(n.desc) : '') + relHtml + linkHtml;
    }

    nodes.forEach(function (n) {
      var p = pos[n.id];
      var accent = colAccents[p.col % colAccents.length];
      var isRoot = p.col === 0;
      var g = svg('g', { 'class': 'mk-kg__node' + (isRoot ? ' is-root' : ''), tabindex: '0', role: 'button', 'aria-label': n.label || n.id, 'data-col': p.col }, nodeGroup);
      svg('rect', {
        x: (p.x - p.w / 2).toFixed(1), y: (p.y - p.h / 2).toFixed(1), width: p.w.toFixed(1), height: p.h, rx: 19,
        fill: isRoot ? '#14533c' : '#ffffff', stroke: accent, 'stroke-width': isRoot ? 1.8 : 1.6,
        'class': 'mk-kg__pill'
      }, g);
      svg('text', {
        x: p.x.toFixed(1), y: (p.y + 4.5).toFixed(1), 'text-anchor': 'middle',
        'font-size': 12.5, 'font-weight': 700, fill: isRoot ? '#ffffff' : '#14382b',
        'class': 'mk-kg__label'
      }, g, n.label || n.id);

      var tipHtml = function () {
        var outs = (adjOut[n.id] || []).map(function (id) { return nodeMap[id] && nodeMap[id].label; }).filter(Boolean);
        return '<div class="mk-tip-title">' + escHtml(n.label || n.id) + '</div>' +
          (n.desc ? '<div class="mk-tip-body">' + escHtml(n.desc) + '</div>' : '') +
          (outs.length ? '<div class="mk-tip-meta">关联：' + escHtml(outs.join(' · ')) + '</div>' : '');
      };

      tip.bind(g, tipHtml, {
        onEnter: function () { highlight(n.id); },
        onLeave: function () { highlight(selectedId); }
      });

      g.addEventListener('click', function () { selectNode(n); });
      g.addEventListener('keydown', function (ev) {
        if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); selectNode(n); }
      });
      nodeEls[n.id] = g;
    });

    // 从左至右（LR）GSAP 缓出与描边动画
    var tl = null;
    function setFinalState() {
      Object.keys(nodeEls).forEach(function (id) {
        nodeEls[id].style.opacity = '1';
        nodeEls[id].style.transform = '';
      });
      edgeEls.forEach(function (ed) {
        ed.el.style.strokeDasharray = '';
        ed.el.style.strokeDashoffset = '';
        ed.el.style.opacity = '1';
      });
    }

    function playReveal() {
      if (!hasMotion() || !global.gsap) {
        setFinalState();
        return;
      }
      if (tl) tl.kill();
      var gsap = global.gsap;
      tl = gsap.timeline({ defaults: { ease: 'power3.out' } });

      // 初始全部隐藏在左侧偏置位、连线 dashoffset 置为全长
      colNodes.forEach(function (bucket) {
        var gs = bucket.map(function (id) { return nodeEls[id]; });
        gsap.set(gs, { opacity: 0, x: -22 });
      });
      edgeEls.forEach(function (ed) {
        gsap.set(ed.el, {
          strokeDasharray: ed.len.toFixed(1),
          strokeDashoffset: ed.len.toFixed(1),
          opacity: 0.92
        });
      });

      // 逐列从左到右：本列节点滑入 → 本列出边向左→右顺滑描出 → 下一列节点滑入
      var cursor = 0;
      colNodes.forEach(function (bucket, cIdx) {
        var gs = bucket.map(function (id) { return nodeEls[id]; });
        tl.to(gs, { opacity: 1, x: 0, duration: 0.46, stagger: 0.055 }, cursor);
        var outEdges = edgeEls.filter(function (ed) { return ed.fromCol === cIdx; }).map(function (ed) { return ed.el; });
        if (outEdges.length) {
          tl.to(outEdges, { strokeDashoffset: 0, duration: 0.52, ease: 'power2.out', stagger: 0.03 }, cursor + 0.18);
          cursor += 0.34;
        } else {
          cursor += 0.24;
        }
      });
      tl.call(function () {
        // 播完清理 dasharray，避免缩放重绘出现虚线缝隙
        edgeEls.forEach(function (ed) { ed.el.style.strokeDasharray = ''; ed.el.style.strokeDashoffset = ''; });
      });
    }

    if (replayBtn) {
      replayBtn.addEventListener('click', function () { playReveal(); });
    }

    if (!hasMotion()) {
      setFinalState();
    } else if ('IntersectionObserver' in global) {
      var played = false;
      var io = new IntersectionObserver(function (entries) {
        entries.forEach(function (entry) {
          if (entry.isIntersecting && !played) {
            played = true;
            io.disconnect();
            playReveal();
          }
        });
      }, { threshold: 0.15 });
      io.observe(host);
    } else {
      playReveal();
    }

    // 默认选中第一个根节点以给出可读初始说明（不打断播放）
    if (nodes[0]) {
      var first = nodes[0];
      var linkHtml = first.anchor ? ' <a href="#' + escHtml(String(first.anchor).replace(/^#/, '')) + '">跳转到对应小节 →</a>' : '';
      detail.innerHTML = '<strong>' + escHtml(first.label || first.id) + '</strong>' + (first.desc ? '：' + escHtml(first.desc) : '') + linkHtml;
    }

    return { nodes: nodeEls, edges: edgeEls, replay: playReveal, select: function (id) { if (nodeMap[id]) selectNode(nodeMap[id]); } };
  }

  global.MotionKit = {
    version: 3,
    palette: PALETTE,
    get motionOK() { return hasMotion(); },
    num: num,
    clamp: clamp,
    safeAttrs: safeAttrs,
    svg: svg,
    tween: tween,
    countTo: countTo,
    reveal: reveal,
    tooltip: tooltip,
    chart: chart,
    frame: frame,
    slider: slider,
    seg: seg,
    scene: scene,
    formula: formula,
    readout: readout,
    heroSwarm: heroSwarm,
    knowledgeGraph: knowledgeGraph
  };
})(window);
