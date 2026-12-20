/* 教学活动小组件 activity-kit v1（由 word-authoring 的 install_activity_kit 安装到 site/assets/js/）
 *
 * 只负责“活动状态”，不负责画什么：先判断后揭示、单步推进、基准快照与重置、可复现随机数。
 * 每个活动的计算、图形和反馈文字由各自脚本按教材写。标记契约（check_site 会自动核对）：
 *   <section data-activity="predict-reveal|step|compare|construct|classify|explore">
 *     [data-role=task]        学生这一轮要做的事（具体到改哪个输入、看什么）
 *     [data-role=controls]    可改的输入；提交后锁定，重置恢复页面加载时的基准值
 *     [data-role=prediction]  先判断：一组 radio；未选不能提交（predict-reveal）
 *     [data-role=commit]      提交判断；[data-role=next] 保留记录再来一轮；[data-role=reset] 回到基准
 *     [data-role=evidence]    提交前隐藏的证据（图、读数）；不能在提交前算好并显示
 *     [data-role=step]/[data-role=play]/[data-role=back]  单步推进（step）
 *     [data-role=feedback]    解释“为什么变、在哪个条件下成立”；[data-role=history] 跨轮记录（tbody）
 *     [data-role=legend]      图例/单位/基准值说明
 */
(function (global) {
  'use strict';
  var K = { version: 1 };

  /* ---------- 可复现随机数：与 Python 实验可逐位对照（见 rng_reference） ---------- */
  K.rng = function (seed) {
    var a = seed >>> 0;
    return function () {
      a = (a + 0x6D2B79F5) >>> 0;
      var t = a;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  };
  /* 极坐标法标准正态；成对产生，顺序固定，便于与 Python 版本对照 */
  K.gauss = function (rnd) {
    var spare = null;
    return function () {
      if (spare !== null) { var s0 = spare; spare = null; return s0; }
      var u, v, s;
      do { u = rnd() * 2 - 1; v = rnd() * 2 - 1; s = u * u + v * v; } while (s >= 1 || s === 0);
      var mul = Math.sqrt(-2 * Math.log(s) / s);
      spare = v * mul;
      return u * mul;
    };
  };

  /* ---------- 小工具 ---------- */
  function q(root, role) { return root.querySelector('[data-role="' + role + '"]'); }
  function qa(root, role) { return Array.prototype.slice.call(root.querySelectorAll('[data-role="' + role + '"]')); }
  K.q = q; K.qa = qa;
  K.controls = function (root) {
    var box = qa(root, 'controls'), list = [];
    box.forEach(function (b) {
      list = list.concat(Array.prototype.slice.call(b.querySelectorAll('input,select,textarea,button[aria-pressed]')));
    });
    return list;
  };
  function keyOf(el, i) { return el.name && el.type === 'radio' ? el.name + '=' + el.value : (el.id || el.name || ('#' + i)); }
  K.snapshot = function (root) {
    var snap = {};
    K.controls(root).forEach(function (el, i) {
      var k = keyOf(el, i);
      if (el.tagName === 'BUTTON') snap[k] = el.getAttribute('aria-pressed');
      else if (el.type === 'checkbox' || el.type === 'radio') snap[k] = el.checked;
      else snap[k] = el.value;
    });
    return snap;
  };
  K.restore = function (root, snap) {
    K.controls(root).forEach(function (el, i) {
      var k = keyOf(el, i);
      if (!(k in snap)) return;
      if (el.tagName === 'BUTTON') el.setAttribute('aria-pressed', snap[k]);
      else if (el.type === 'checkbox' || el.type === 'radio') el.checked = snap[k];
      else el.value = snap[k];
      if (el.tagName !== 'BUTTON') el.dispatchEvent(new Event('input', { bubbles: true }));
    });
  };
  /* 当前输入值：按 name 或 id 取；分段按钮组取 aria-pressed=true 的 data-value */
  K.values = function (root) {
    var v = {};
    K.controls(root).forEach(function (el) {
      if (el.tagName === 'BUTTON') { if (el.getAttribute('aria-pressed') === 'true' && el.dataset.value !== undefined) v[el.dataset.group || 'choice'] = el.dataset.value; return; }
      var k = el.name || el.id; if (!k) return;
      if (el.type === 'radio') { if (el.checked) v[k] = el.value; }
      else if (el.type === 'checkbox') v[k] = el.checked;
      else if (el.type === 'range' || el.type === 'number') v[k] = parseFloat(el.value);
      else v[k] = el.value;
    });
    return v;
  };
  /* 互斥分段按钮：<div role="group"><button aria-pressed data-group data-value> */
  K.segmented = function (group, onChange) {
    var buttons = Array.prototype.slice.call(group.querySelectorAll('button[aria-pressed]'));
    buttons.forEach(function (b) {
      b.addEventListener('click', function () {
        if (b.disabled) return;
        buttons.forEach(function (x) { x.setAttribute('aria-pressed', x === b ? 'true' : 'false'); });
        if (onChange) onChange(b.dataset.value);
      });
    });
  };
  K.bindValue = function (input, output, fmt) {
    var f = fmt || function (x) { return x; };
    function show() { output.textContent = f(input.value); }
    input.addEventListener('input', show); show();
  };
  K.feedback = function (root, html, tone) {
    var fb = q(root, 'feedback'); if (!fb) return;
    fb.innerHTML = html;
    fb.setAttribute('data-tone', tone || 'idle');
  };
  K.status = function (root, text) { var s = q(root, 'status'); if (s) s.textContent = text; };
  K.setLocked = function (root, locked) {
    K.controls(root).concat(qa(root, 'prediction').reduce(function (a, p) {
      return a.concat(Array.prototype.slice.call(p.querySelectorAll('input')));
    }, [])).forEach(function (el) { el.disabled = locked; });
    root.classList.toggle('ak-locked', locked);
  };
  K.onControls = function (root, fn) {
    qa(root, 'controls').forEach(function (box) {
      box.addEventListener('input', function () { fn(K.values(root)); });
      box.addEventListener('change', function () { fn(K.values(root)); });
      box.addEventListener('click', function (e) { if (e.target.closest('button[aria-pressed]')) fn(K.values(root)); });
    });
  };
  K.legend = function (container, items) {
    var box = document.createElement('div');
    box.className = 'ak-legend'; box.setAttribute('data-role', 'legend');
    items.forEach(function (it) {
      var s = document.createElement('span'); s.className = 'ak-legend__item';
      var sw = document.createElement('i'); sw.className = 'ak-legend__swatch';
      sw.style.borderTopColor = it.color; sw.style.borderTopStyle = it.dash ? 'dashed' : 'solid';
      if (it.shape === 'box') { sw.style.background = it.color; sw.className += ' is-box'; }
      s.appendChild(sw); s.appendChild(document.createTextNode(it.label)); box.appendChild(s);
    });
    container.appendChild(box); return box;
  };
  K.svg = function (tag, attrs, text) {
    var e = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (var k in attrs) if (Object.prototype.hasOwnProperty.call(attrs, k)) e.setAttribute(k, attrs[k]);
    if (text !== undefined) e.textContent = text;
    return e;
  };
  K.fmt = {
    pct: function (x, d) { return isFinite(x) ? (100 * x).toFixed(d === undefined ? 2 : d) + '%' : '—'; },
    fixed: function (x, d) { return isFinite(x) ? x.toFixed(d === undefined ? 2 : d) : '—'; },
    sci: function (x) {
      if (!isFinite(x)) return '—'; if (x === 0) return '0';
      var e = Math.floor(Math.log10(Math.abs(x))), m = x / Math.pow(10, e);
      var sup = { '-': '⁻', 0: '⁰', 1: '¹', 2: '²', 3: '³', 4: '⁴', 5: '⁵', 6: '⁶', 7: '⁷', 8: '⁸', 9: '⁹' };
      return m.toFixed(2) + '×10' + String(e).split('').map(function (c) { return sup[c]; }).join('');
    }
  };

  /* ---------- 先判断，再揭示，跨轮比较 ---------- */
  K.predictReveal = function (root, opt) {
    var commit = q(root, 'commit'), next = q(root, 'next'), reset = q(root, 'reset');
    var evidence = qa(root, 'evidence'), history = q(root, 'history');
    var base = K.snapshot(root), idle = (q(root, 'feedback') || {}).innerHTML || '';
    var state = { round: 0, locked: false, rows: [] };
    function prediction() {
      var p = root.querySelector('[data-role="prediction"] input:checked');
      return p ? { value: p.value, label: (p.closest('label') || p).textContent.trim() } : null;
    }
    function hide() { evidence.forEach(function (e) { e.hidden = true; }); if (opt.onHide) opt.onHide(); }
    function refresh() { if (commit) commit.disabled = state.locked || !prediction(); }
    function clearPrediction() { root.querySelectorAll('[data-role="prediction"] input').forEach(function (i) { i.checked = false; }); }
    root.addEventListener('change', function (e) { if (e.target.closest('[data-role="prediction"]')) refresh(); });
    if (commit) commit.addEventListener('click', function () {
      var p = prediction(); if (!p || state.locked) return;
      state.locked = true; state.round += 1; K.setLocked(root, true); refresh();
      K.status(root, '第 ' + state.round + ' 轮已提交，正在计算…');
      setTimeout(function () {
        var ctx = { values: K.values(root), prediction: p, round: state.round, rows: state.rows };
        var r = opt.evaluate(ctx) || {};
        evidence.forEach(function (e) { e.hidden = false; });
        if (opt.onReveal) opt.onReveal(ctx, r);
        K.feedback(root, r.feedback || '', r.tone || (r.correct ? 'good' : 'warn'));
        if (history && r.row) {
          var tr = document.createElement('tr');
          r.row.forEach(function (c) { var td = document.createElement('td'); td.innerHTML = c; tr.appendChild(td); });
          (history.tBodies[0] || history).appendChild(tr); state.rows.push(r.row);
          history.closest('[data-role="history-box"]') && (history.closest('[data-role="history-box"]').hidden = false);
        }
        K.status(root, '第 ' + state.round + ' 轮：判断已锁定。可“再来一轮”换一个条件，或“重置”回到初始。');
        if (next) next.disabled = false;
      }, opt.delay === undefined ? 30 : opt.delay);
    });
    if (next) next.addEventListener('click', function () {
      state.locked = false; K.setLocked(root, false); clearPrediction(); hide(); refresh();
      K.feedback(root, opt.nextHint || idle, 'idle'); next.disabled = true;
      K.status(root, '第 ' + state.round + ' 轮之后：已解锁。只改一个条件再判断，比较才有意义。');
    });
    if (reset) reset.addEventListener('click', function () {
      state.locked = false; state.round = 0; state.rows = []; K.setLocked(root, false);
      K.restore(root, base); clearPrediction(); hide(); refresh();
      if (history) { var tb = history.tBodies[0] || history; while (tb.firstChild) tb.removeChild(tb.firstChild);
        history.closest('[data-role="history-box"]') && (history.closest('[data-role="history-box"]').hidden = true); }
      K.feedback(root, idle, 'idle'); if (next) next.disabled = true;
      K.status(root, '已回到初始设置，记录已清空');
      if (opt.onReset) opt.onReset();
    });
    hide(); refresh(); if (next) next.disabled = true;
    root.__activity = state;
    return state;
  };

  /* ---------- 单步推进：每一步是一次真实状态更新，可回看、可重放 ---------- */
  K.stepper = function (root, opt) {
    var stepBtn = q(root, 'step'), playBtn = q(root, 'play'), backBtn = q(root, 'back'), reset = q(root, 'reset');
    var base = K.snapshot(root), idle = (q(root, 'feedback') || {}).innerHTML || '';
    var stack = [], state, timer = null;
    function stop() { if (timer) { clearInterval(timer); timer = null; } if (playBtn) playBtn.textContent = playBtn.dataset.play || '▶ 播放到结束'; }
    function sync() {
      if (stepBtn) stepBtn.disabled = !!state.done;
      if (playBtn) playBtn.disabled = !!state.done && !timer;
      if (backBtn) backBtn.disabled = !stack.length;
      opt.render(state, K.values(root));
    }
    function init(msg) {
      stop(); stack = []; state = opt.init(K.values(root));
      K.feedback(root, idle, 'idle'); sync(); if (msg) K.status(root, msg);
    }
    function step() {
      if (state.done) return false;
      stack.push(JSON.parse(JSON.stringify(state)));
      state = opt.step(state, K.values(root));
      sync();
      if (state.done && opt.onDone) opt.onDone(state, K.values(root));
      return !state.done;
    }
    if (stepBtn) stepBtn.addEventListener('click', function () { stop(); step(); });
    if (backBtn) backBtn.addEventListener('click', function () { stop(); if (stack.length) { state = stack.pop(); K.feedback(root, idle, 'idle'); sync(); } });
    if (playBtn) { playBtn.dataset.play = playBtn.textContent; playBtn.addEventListener('click', function () {
      if (timer) { stop(); return; }
      playBtn.textContent = '⏸ 暂停';
      timer = setInterval(function () { if (!step()) stop(); sync(); }, opt.interval || 500);
    }); }
    if (reset) reset.addEventListener('click', function () { K.restore(root, base); init('已回到初始设置'); if (opt.onReset) opt.onReset(); });
    K.onControls(root, function () { init(opt.changedMessage || '条件已改变，已回到第 0 步'); });
    init();
    root.__activity = { get state() { return state; } };
    return { step: step, init: init };
  };

  /* ---------- 实时参数探索/权衡：输入变化立即重算、重置精准回基准 ---------- */
  K.explore = function (root, opt) {
    var reset = q(root, 'reset');
    var base = K.snapshot(root);
    function render(isReset) {
      var values = K.values(root);
      var r = opt.render ? (opt.render(values, { isReset: !!isReset }) || {}) : {};
      if (r.feedback !== undefined) K.feedback(root, r.feedback, r.tone || (isReset ? 'idle' : 'good'));
      if (r.status !== undefined) K.status(root, r.status);
      return r;
    }
    K.onControls(root, function () { render(false); });
    if (reset) reset.addEventListener('click', function () {
      K.restore(root, base);
      var r = render(true);
      if (opt.onReset) opt.onReset(K.values(root));
      if (!r || r.status === undefined) K.status(root, '已回到初始基准设置');
    });
    render(true);
    root.__activity = { get values() { return K.values(root); }, render: render };
    return { render: render };
  };

  global.ActivityKit = K;
})(window);
