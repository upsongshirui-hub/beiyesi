/* 栖木咖啡 · 后厨工作台（原生 JS + ECharts）。所有计算在服务器上完成，前端负责操作、作图与叙事。 */
(() => {
  'use strict';
  const XZ = window.__XZ_BASE__ ?? '/xiaozhen';
  // 绑定打开时的门店，另一标签页换店不能串改当前账本。
  const store = new URLSearchParams(location.search).get('store');
  const storeQuery = store ? 'store=' + encodeURIComponent(store) : '';
  const withStore = url => storeQuery ? url + (url.includes('?') ? '&' : '?') + storeQuery : url;
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const fmt = (v, n = 1) => (v === null || v === undefined || Number.isNaN(v)) ? '—' : Number(v).toFixed(n);
  const C = { brand: '#2f6b55', deep: '#234f3f', soft: '#e3eee7', copper: '#85592c', gold: '#b8924a', bean: '#4a3324', red: '#b5473a', ink: '#1e3329', muted: '#66756c', line: '#dfe4da' };
  const PAL = ['#2f6b55', '#b8924a', '#3d5a78', '#b5473a', '#7a4b6b', '#85592c', '#5a8f7b', '#9a8a5c'];

  const S = { xh: null, st: null, data: {}, cards: null, tool: 'ledger', series: 'sales', codes: {}, lastFit: {}, results: {} };

  async function API(path, body) {
    const url = path.startsWith('/') && !path.startsWith(XZ + '/') ? XZ + path : path;
    const opt = body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
    const r = await fetch(withStore(url), opt);
    let j = null;
    try { j = await r.json(); } catch (e) { /* 非 JSON */ }
    if (!r.ok || !j) throw new Error(typeof j?.detail === 'string' ? j.detail : `未能读取账本（${r.status}），请重试。`);
    return j;
  }
  function toast(msg, bad) {
    const t = $('#toast'); t.textContent = msg; t.className = 'kf-toast' + (bad ? ' bad' : ''); t.hidden = false;
    clearTimeout(toast._t); toast._t = setTimeout(() => { t.hidden = true; }, 3200);
  }
  function modal(html, onMount) {
    $('#modalCard').innerHTML = html; $('#modal').hidden = false;
    $$('[data-close]', $('#modalCard')).forEach((b) => { b.onclick = () => { $('#modal').hidden = true; }; });
    if (onMount) onMount($('#modalCard'));
    const f = $('button, textarea, input', $('#modalCard')); if (f) f.focus();
  }
  $('#modal').addEventListener('click', (e) => { if (e.target.id === 'modal') $('#modal').hidden = true; });

  /* ---------------- 等价代码 ---------------- */
  function hl(code) {
    const KW = /\b(def|return|for|in|if|else|elif|import|from|as|lambda|None|True|False|and|or|not|with|while)\b/g;
    return code.split('\n').map((line) => {
      let out = '', i = 0;
      // 拆出注释与字符串，其余部分做关键字/数字高亮
      const tokens = [];
      const re = /(#.*$)|("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')/g; let m, last = 0;
      while ((m = re.exec(line))) { tokens.push(['p', line.slice(last, m.index)]); tokens.push([m[1] ? 'c' : 's', m[0]]); last = re.lastIndex; }
      tokens.push(['p', line.slice(last)]);
      for (const [k, t] of tokens) {
        if (k === 'p') out += esc(t).replace(KW, '<span class="k">$1</span>').replace(/\b(\d+\.?\d*)\b/g, '<span class="n">$1</span>').replace(/\b([a-zA-Z_]\w*)(?=\()/g, '<span class="f">$1</span>');
        else out += `<span class="${k}">${esc(t)}</span>`;
      }
      i++; return out;
    }).join('\n');
  }
  function showCode(key, code, flash = true) {
    if (!code) return;
    S.codes[key] = code;
    const title = (code.split('\n')[0] || '').replace(/^#\s*/, '');
    $('#codeTitle').textContent = title;
    const pre = $('#codeNow'); pre.innerHTML = `<code>${hl(code)}</code>`;
    if (flash) { pre.classList.remove('flash'); void pre.offsetWidth; pre.classList.add('flash'); }
    renderCodeList();
    const tab = $('[data-rt="code"]');
    if (flash && !tab.classList.contains('on')) { tab.textContent = '等价代码 ●'; }
  }
  function renderCodeList() {
    const keys = Object.keys(S.codes);
    $('#codeList').innerHTML = keys.length ? `<h4>已经攒进笔记本的步骤（${keys.length}）</h4>` + keys.map((k) =>
      `<button data-k="${esc(k)}">${esc((S.codes[k].split('\n')[0] || '').replace(/^#\s*/, ''))}</button>`).join('') : '';
    $$('#codeList button').forEach((b) => { b.onclick = () => showCode(b.dataset.k, S.codes[b.dataset.k], false); });
  }
  $('#btnCopy').onclick = async () => {
    const t = $('#codeNow').innerText;
    try { await navigator.clipboard.writeText(t); toast('代码已复制'); } catch (e) { toast('浏览器不允许复制，请手动选中', true); }
  };

  /* ---------------- 对话 ---------------- */
  function say(lines, kind) {
    for (const l of lines || []) {
      const d = document.createElement('div');
      d.className = 'kf-msg' + (kind ? ' ' + kind : '');
      d.innerHTML = `<span class="kf-ava" style="background:${l.color || C.brand}">${esc((l.name || '系')[0])}</span>
        <div><b>${esc(l.name || '系统')}<small>${esc(l.title || '')}</small></b><p>${esc(l.text)}</p></div>`;
      $('#feed').appendChild(d);
    }
    $('#feed').scrollTop = $('#feed').scrollHeight;
    if ((lines || []).length) {
      const tab = $('[data-rt="talk"]'); if (!tab.classList.contains('on')) tab.textContent = '对话 ●';
      if (!$('#app').classList.contains('show-right')) $('#btnSide').classList.add('unread');
    }
  }
  function sys(text, kind = 'sys') { say([{ name: '工作台', title: '', color: C.muted, text }], kind); }

  $$('.kf-tabs button').forEach((b) => {
    b.onclick = () => {
      $$('.kf-tabs button').forEach((x) => x.classList.toggle('on', x === b));
      b.textContent = b.textContent.replace(' ●', '');
      $$('.kf-rt').forEach((s) => { s.hidden = s.id !== 'rt-' + b.dataset.rt; });
    };
  });

  /* ---------------- 工具书 ---------------- */
  function renderBook(q = '') {
    const cards = (S.cards?.cards || []).filter((c) => !q || (c.title + c.text).toLowerCase().includes(q.toLowerCase()));
    $('#book').innerHTML = cards.map((c) => `<div class="kf-card"><b>${esc(c.title)}</b><p>${esc(c.text)}</p></div>`).join('') ||
      '<p class="kf-note">没找到这个词。换个说法试试，或者问问镇上的人。</p>';
  }
  $('#bookSearch').oninput = (e) => renderBook(e.target.value.trim());
  function openCard(title) {
    $('[data-rt="book"]').click(); $('#bookSearch').value = title; renderBook(title);
    setPanel('right', true);
  }

  /* ---------------- 交付清单与进度 ---------------- */
  function methodGuide() {
    const unit = S.series === 'bean' ? '元/公斤' : '杯';
    const branch = S.st.store_info.name;
    const tool = S.tool, bean = S.series === 'bean';
    const plan = S.st.protocol === 'rolling' ? '每过 14 天，纳入已经发生的观测，再预测下一段。' : S.st.protocol === 'direct' ? '固定一个起点，一次预测整个验证期，期间不更新实际值。' : '选择滚动起点或直接外推，全程使用同一协议。';
    const records = S.data[S.series];
    const count = records?.values.filter(Number.isFinite).length;
    const scope = count ? `${branch}的${SNAME[S.series]}账本中有 ${count} 天实际值可见。` : '2023–2024 年用于训练，2025 年上半年用于验证。';
    const fits = fitsOf(S.series);
    const main = fits.find(f => f.key === S.st.main[S.series]);
    const baseline = bean ? 'Naive' : 'Seasonal Naive';
    const vault = S.st.vault[S.series];
    const base = {
      ledger: ['查当班记录', '组内平均 = 组内观测之和 ÷ 有效天数', scope, '按星期、天气或节假日筛选，比较同一口径下的均值。促销、天气、节假日只供回看。'],
      trend: [bean ? '从豆价本找线索' : '打烊后核对客流', '星期均值 = 同一星期几的销量之和 ÷ 该星期几的天数', scope, bean ? '放大价格走势，再到诊断台检查每天的价格变化。' : '算描述统计，找出最忙与最清闲的星期几，再回到账本核对。'],
      decomp: ['找出旺季波动的来源', '加性 y = T + S + R\n乘性 y = T × S × R', '分解使用训练期与验证期的销量。T 是趋势，S 是季节成分，R 是剩余波动。', '对照同一周期下的残差。旺季波动如果按比例放大，试算乘性分解。'],
      diag: [bean ? '港口仓库 · 核对老顾的判断' : '观测站 · 检查隔周规律', 'Δyₜ = yₜ − yₜ₋₁\nACF(k) ≈ Corr(yₜ, yₜ₋ₖ)', 'ACF 看相隔 k 天的联系，PACF 扣除中间各阶的线性影响。', bean ? '分别诊断原价和日涨跌。价格走势相近时，日涨跌还能预测吗？' : '先看滞后 7、14、21 天的峰，再比较差分前后的 ADF 和 Ljung–Box 检验。'],
      model: ['用旧账试试会估错多少', 'e = 实际 − 预测\nRMSE = √mean(e²)', `${plan} 已保留 ${fits.length} 个验证结果。`, `先算 ${baseline} 作参照。MAE 表示平均错多少；RMSE 对偶尔估错很多的日子更敏感。用相同日期比较，数越小估得越准。`],
      vault: ['封存模型，回测半年', 'MAE = mean(|e|)\nMAPE = 100% × mean(|e / 实际|)', `${main ? '已选主模型为 ' + main.label : '请先在验证表里选定主模型'}。${plan}`, '开箱时用训练加验证期重新拟合。比较相同日期的误差，百分比误差跳过实际为零的日子。'],
      memo: ['把杯数换成订货和排班', '可供杯数 = min(订货量, 人数 × 每人产能)', `本店一人一天最多做 ${CAP[S.st.store]} 杯。鲜料折合 6 元/杯，人工 200 元/人天。`, '预测产生后，逐日调整鲜料和当班人数。区间上沿可用于估算高客流时需要的产能。'],
      answers: ['把证据交给下一班', '残差 = 实际 − 预测', `当前已保存 ${Object.values(S.st.answers || {}).filter(Boolean).length} 条作答。`, '写明日期、单位、比较的方法，以及这个差异会怎样影响订货。离开输入框后自动保存。'],
      lab: ['翻看往年同一天', '滞后散点 = (k 天前的观测, 今天的观测)', scope, '试着把 k 从 1 调到 7，查看同一个星期几是否更接近。'],
    };
    let card = base[tool];
    if (tool === 'vault' && vault) card = vaultGuide(vault, bean, unit);
    if (tool === 'memo' && S.st.sim) {
      const {total, baseline: prior, days} = S.st.sim;
      const lostStock = days.reduce((n, d) => n + d.lost_stock, 0);
      card = ['打烊结算 · 两周经营复盘', '利润 = 售出杯数 × 18 − 订货杯数 × 6 − 当班人数 × 200', `实际利润 ${total.profit} 元，上周同日订货方案 ${prior.profit} 元。倒掉 ${total.waste} 杯，原料损失 ${total.waste_money} 元。`, `缺货流失 ${lostStock} 杯，人手不足流失 ${total.lost - lostStock} 杯。翻看每日结算，区分应多订原料还是应多排人手。`];
    }
    return card;
  }
  
  function vaultGuide(vault, bean, unit) {
    const main = vault.rows.find(r => r.main);
    const ref = vault.rows.find(r => r.key === (bean ? 'naive' : 'snaive'));
    return ['保险箱 · 固定模型的成绩', 'RMSE = √mean((实际 − 预测)²)', `${vault.dates.length} 个测试日，${main.label} 的 RMSE 为 ${fmt(main.score.RMSE, 2)} ${unit}，${ref.label} 为 ${fmt(ref.score.RMSE, 2)} ${unit}。`, `主模型的 MAE 为 ${fmt(main.score.MAE, 2)} ${unit}。打开残差诊断，找出反复高估或低估的星期几。`];
  }
  
  function renderGuide(card = methodGuide()) {
    const [title, formula, reading, action] = card;
    $('#rt-method').innerHTML = `<article class="kf-method"><h2>${esc(title)}</h2><p class="kf-reading">${esc(reading)}</p><h3>当班判断</h3><p>${esc(action)}</p><details class="kf-formula" open><summary>查看计算公式</summary><pre>${esc(formula)}</pre></details></article>`;
  }

  function nextShiftAction() {
    const st = S.st, series = S.series;
    const done = key => st.done.includes(key);
    const go = (label, tool, arg) => [label, () => openTool(tool, arg)];
    const run = (label, selector, settings = []) => [label, () => {
      settings.forEach(s => $(s)?.click());
      const control = $(selector);
      if (control?.onclick && !control.disabled) control.click();
      else toast('正在读取账页，请稍等片刻。');
    }];
    const focus = (label, selector) => [label, () => {
      const control = $(selector);
      if (control) { control.scrollIntoView({block:'center'}); control.focus({preventScroll:true}); }
    }];
    switch (S.tool) {
      case 'ledger': return go('看客流走势', 'trend');
      case 'trend':
        if (series === 'bean') return go('查豆价涨跌', 'diag');
        if (!done('describe')) return run('找最忙的星期几', '#btnDesc');
        if (!done('zoom')) return run('看最近三个月', '#btnZoom');
        return go('拆开一周的起伏', 'decomp');
      case 'decomp':
        if (!done('decomp:additive:7')) return run('试算固定杯数', '#btnDec', ['[data-v=additive]','[data-v="7"]']);
        if (!done('decomp:multiplicative:7') && !done('tried:decomp:mul')) return run('再试固定比例', '#btnDec', ['[data-v=multiplicative]','[data-v="7"]']);
        return go('查上周的关联', 'diag');
      case 'diag':
        if (!done('diag:' + series + ':0')) return run('查每天的记录', '#btnDiag', ['[data-v="0"]']);
        if (!done('diag:' + series + ':1')) return run('改查每天的增减', '#btnDiag', ['[data-v="1"]']);
        return go('去试预测办法', 'model');
      case 'model': {
        if (st.vault[series]) return go('查看封存成绩', 'vault');
        if (!st.protocol) return focus('选回测方式', '[data-v=rolling]');
        if (st.main[series]) return go('去保险箱验收', 'vault');
        const baseline = series === 'bean' ? 'naive' : 'snaive';
        if (!fitsOf(series).some(f => f.spec.model === baseline)) return run(series === 'bean' ? '先照昨天报价' : '先照上周同日估', `[data-fit=${baseline}]`);
        if (fitsOf(series).length === 1) return run('用近期均值比一比', '[data-grid=ma_grid]');
        return focus('挑主模型', '#cmp [data-m]');
      }
      case 'vault':
        if (!st.main[series]) return go('回建模台选办法', 'model');
        if (!st.vault[series]) return focus('核对开箱条件', '#btnOpen');
        if (!done('resid:' + series)) return run('查哪天常估错', '#btnResid');
        return series === 'bean' ? go('写豆价结论', 'answers', 't5') : go('去开叫货单', 'memo');
      case 'memo':
        if (st.sim) return go('记录本次误差', 'answers', 't4');
        if (!st.vault.sales) return st.main.sales ? go('先验收预测', 'vault') : go('先选预测办法', 'model');
        if (!st.future) return run('算未来两周', '#btnFuture');
        if (st.memo?.submitted && !S.memoEdited) return focus('核对后开始营业', '#btnSim');
        return focus('给店长留交代', '#mStock');
      case 'answers': return go('回到当班工具', TOOL_OF_TASK[S.curTask] || 'trend');
      default: return go('回账本核对', 'ledger');
    }
  }
  
  function renderHandoff() {
    const scenes = {
      A: '学苑旁的早班要先开几桶奶？请把学生上课日和休息日分开看。',
      B: '周末游客会挤满露台吗？请先找出客流在哪些日子升高，再给吧台排班。',
      C: '码头工人赶早船，周日下午有时只卖几杯。请把冷清日单列，别按周平均叫货。',
    };
    const jobs = {
      t1: ['打烊盘账', scenes[S.st.store]], t2: ['观测站会诊', '林晓把两张周一的小票并排放好：“上周忙，这周就一定忙？帮我看看哪些间隔最值得参考。”'],
      t3: ['后厨试算', '“我一直照上周同一天订奶。”林晓翻到旧订单，“咱们只用当时知道的数，各估一遍，看谁漏掉的大单少。”'],
      t4: ['开箱验收', '林晓拿出封存的半年账：“办法定好了吗？先签字再对账。知道你常在哪天低估，我才敢按表排人。”'],
      t5: ['港口仓库 · 加分支线', '老顾把豆价本推过来：“昨天贵，明天就更贵？”先看每天涨跌，再拿预测和沿用昨日报价的办法比。'],
      memo: ['交接订货表', '供应商等着收单。把未来两周的杯数换成鲜料用量和每天要来的店员人数。'],
      sim: ['营业复盘', '翻开每日结算，找出报废最多或顾客流失最多的班次，给下一班留一句提醒。'],
    };
    const t = S.st.checklist.find(t => t.id === S.curTask) || S.st.checklist[0];
    const [name, brief] = jobs[t.id];
    let line = brief;
    if (S.tool === 'decomp') line = '“周末差的是固定几杯，还是店越忙差得越多？”林晓要据此决定旺季订奶该加几箱。先用七天作一轮比较。';
    if (S.tool === 'memo' && !S.st.sim) {
      if (S.st.memo?.submitted && !S.memoEdited) line = '“单子收到了。点开始营业，我会照这份订货和班表开店，打烊后咱们一起对账。”';
      else if (!S.st.vault.sales) line = '“货车要出发了，我还不知道用哪种办法估杯数。先选一个办法，拿封存账本验过，再开单。”';
      else if (S.st.future) line = '“先挑一个怕排长队的日子，改一改备货和人手。把最要紧的三句话留给明早接班的人。”';
    }
    const [nextLabel, proceed] = nextShiftAction();
    $('#handoff').innerHTML = `<img src="${XZ}/static/assets/placeholder-portrait.svg" alt=""><div><small>${esc(S.st.store_info.name)} · ${esc(name)}</small><p>${esc(line)}</p></div><nav aria-label="当班操作"><button type="button" class="kf-mini" id="shiftNext">${esc(nextLabel)} →</button><button type="button" class="kf-mini" id="openShift">交班清单 ${t.done}/${t.total}</button></nav>`;
    $('#shiftNext').onclick = proceed;
    $('#openShift').onclick = () => modal(`<h3>${esc(S.st.store_info.name)} · 交班清单</h3><div class="kf-shifts">${S.st.checklist.map(q => `<button data-shift="${esc(q.id)}"><b>${esc(jobs[q.id][0])} · ${q.done}/${q.total}</b><small>${esc(q.items.find(i => !i.ok)?.label || '这项已完成')}</small></button>`).join('')}</div><div class="kf-actions"><button data-close class="kf-btn">返回工作台</button></div>`, box => {
      $$('[data-shift]', box).forEach(b => b.onclick = () => {
        $('#modal').hidden = true;
        $(`.kf-task[data-t="${b.dataset.shift}"]`).click();
      });
    });
  }

  const TOOL_OF_TASK = { t1: 'trend', t2: 'diag', t3: 'model', t4: 'vault', t5: 'diag', memo: 'memo', sim: 'memo' };
  function modelGuide(spec, score, unit) {
    const m = spec.model, p = spec.params || {};
    const formula = {
      naive: 'ŷ(t+h) = y(t)', snaive: 'ŷ(t+h) = 最近一周相同星期几的实际值',
      ma: `ŷ(t+h) = 最近 ${p.k || 7} 天的均值`,
      ses: 'Lₜ = αyₜ + (1−α)Lₜ₋₁\nŷ(t+h) = Lₜ',
      holt: 'ŷ(t+h) = Lₜ + h × Bₜ',
      hw_add: 'ŷ(t+h) = Lₜ + h × Bₜ + S(对应星期)',
      hw_mul: 'ŷ(t+h) = (Lₜ + h × Bₜ) × S(对应星期)',
    };
    const meaning = {
      naive: '未来各天沿用起点当天的观测。豆价对照实验用它检验涨跌能否预测。', snaive: '重复起点前最后一周，保留每个星期几的差异。它对应林晓照上周订货的办法。',
      ma: '同一预测起点给出的各天预测相同。窗口越长，单日突增对预测的影响越小。',
      ses: `α=${p.alpha}，越大越重视最近一天。一个起点只产生一个水平预测，不能单独表达周末起伏。`,
      holt: 'L 是当前水平，B 是每天的趋势，h 是向前天数。遇到整周反复的高峰时还要检查季节项。',
      hw_add: 'L 是水平，B 是每日趋势。每个星期几在趋势上加减固定数量。α、β、γ 分别更新水平、趋势和季节。',
      hw_mul: '每个星期几按比例放大或缩小趋势水平。原序列必须全为正，零销量日会使比例模型无法拟合。',
    };
    const ref = fitsOf(S.series).find(f => f.key === (S.series === 'bean' ? 'naive' : 'snaive'));
    const comparison = ref ? `同一验证期 ${ref.label} 的 RMSE 为 ${fmt(ref.score.RMSE, 2)} ${unit}。` : '计算同序列的基准，用同一验证期对照。';
    return [MODELS.find(x => x.m === m).name, formula[m], `验证期平均绝对误差 ${fmt(score.MAE, 2)} ${unit}，RMSE ${fmt(score.RMSE, 2)} ${unit}。${comparison}`, meaning[m]];
  }
  
  function showOperation(name, r, p, s) {
    const x = r.result, unit = s === 'bean' ? '元/公斤' : '杯';
    if (r.error) {
      const card = methodGuide();
      card[2] = r.error;
      renderGuide(card);
      return;
    }
    if (!x) return;
    if (name === 'describe') {
      const week = [...x.weekday].sort((a, b) => a.mean - b.mean);
      renderGuide(['交班账 · 一周里哪天最忙', '星期均值 = 该星期几的总销量 ÷ 天数', `训练和验证合计 ${x.n} 天，日均 ${fmt(x.mean)} 杯。${week.at(-1).name}最高，平均 ${fmt(week.at(-1).mean)} 杯，${week[0].name}最低，平均 ${fmt(week[0].mean)} 杯。`, '把高峰和低谷写进特征陈述，解释相同订货量在哪天可能多、哪天可能少。']);
    } else if (name === 'weather') {
      const group = [...x].sort((a,b) => b.mean - a.mean)[0];
      renderGuide(['查看天气与销量', '天气组均值 = 该天气总销量 ÷ 记录天数', `${group.name}的 ${group.n} 天平均 ${fmt(group.mean)} 杯，在各天气组中最高。`, '客流还会随季节、星期几和促销变化。这里只解释历史现象，模型输入仍只有过去的观测值。']);
    } else if (name === 'decompose') {
      const add = x.model === 'additive';
      renderGuide(['比较分解后的波动', add ? 'R = y − T − S' : 'R = y ÷ (T × S)', `${x.period} 天周期的${add ? '加' : '乘'}性分解，高水平档残差离散度是低水平档的 ${fmt(x.spread_ratio, 2)} 倍。`, '同周期比较两种分解的高低档比值，越接近 1，残差波动随销量水平的变化越小。']);
    } else if (name === 'diagnose') {
      const weekly = x.acf[7], signal = Math.abs(weekly) > x.conf;
      const measure = x.diff ? '单日增减' : s === 'bean' ? '报价' : '销量';
      const clue = !signal ? '没有越过参考线，七天间隔的关系不明显。' : weekly > 0 ? '高过上方参考线，上周同日偏高时，本日也常偏高。' : '低过下方参考线，上周同日偏高时，本日反而常偏低。';
      renderGuide([`${SNAME[s]} · ${x.diff ? '一阶差分' : '原序列'}`, 'Δyₜ = yₜ − yₜ₋₁\nACF(k) ≈ Corr(yₜ, yₜ₋ₖ)', `比较 ${x.n} 天的${measure}，第 7 根柱子是 ${fmt(weekly, 3)}，参考线是 ±${fmt(x.conf, 3)}。${clue}`, `Ljung–Box 联合检查前 7 个间隔，${x.lb[0].p < .05 ? '发现有相关迹象' : '相关证据较弱'}。ADF 检查数值是否持续漂移（p = ${fmt(x.adf.p, 4)}）。两个检验回答的问题不同，表格中可以核对原数。`]);
    } else if (name === 'fit') {
      const card = modelGuide(x.spec, x.score, unit);
      card[2] += ` 例如 ${x.dates[0]}，预测 ${fmt(x.pred[0])} ${unit}，账上实际 ${fmt(x.actual[0])} ${unit}。`;
      renderGuide(card);
    } else if (name === 'ma_grid' || name === 'ses_grid') {
      const ma = name === 'ma_grid';
      const row = ma ? x.rows.find(v => v.k === x.best) : x.curve.find(v => v.alpha === x.best);
      const card = modelGuide(ma ? {model:'ma', params:{k:x.best}} : r.fit.spec, ma ? row : r.fit.score, unit);
      card[2] = `本次比较 ${ma ? x.rows.length : x.curve.length} 组，验证 RMSE 最低的是 ${ma ? 'k' : 'α'} = ${x.best}，误差 ${fmt(row.RMSE, 2)} ${unit}。`;
      renderGuide(card);
    } else if (name === 'resid') {
      const w = [...x.weekday_bias].sort((a, b) => Math.abs(b.v) - Math.abs(a.v))[0];
      renderGuide(['检查系统性偏差', 'eₜ = yₜ − ŷₜ', `测试期平均残差 ${fmt(x.mean)} ${unit}。按星期分组，${w.name}偏差绝对值最大，均值 ${fmt(w.v)} ${unit}。`, s === 'bean' ? '正值表示报价高于预测。用误差是否随时间相关来检验还有没有遗漏的规律。' : '残差为正，实际顾客比预测多；残差为负，按预测叫货容易剩料。把有规律的偏差写进风险提醒。']);
    }
  }
  
  function planGuide(i) {
    const f = S.st.future, row = f.rows[i], cap = CAP[S.st.store];
    const order = $(`[data-o="${i}"]`).valueAsNumber, staff = $(`[data-s="${i}"]`).valueAsNumber;
    if (!Number.isInteger(order) || order < 0 || !Number.isInteger(staff) || staff < 1 || staff > 6) {
      renderGuide(['订货与排班 · 核对输入', '可供杯数 = min(订货量, 人数 × 每人产能)', `${row.date} 的计划需要完整的整数杯数与人数。`, '订货量至少为 0 杯，排班 1 至 6 人。']);
      return;
    }
    const capacity = staff * cap, offer = Math.min(capacity, order);
    const extra = f.booking?.date===row.date ? f.booking.cups : 0;
    const lo = row.lo+extra, hi = row.hi+extra;
    renderGuide([`${row.date.slice(5)} ${row.week} · 叫货单`, '可供杯数 = min(订货量, 人数 × 产能)\n当班成本 = 订货量 × 6 + 人数 × 200',
      `常规客流预测 ${row.pred} 杯，参考区间 ${row.lo}–${row.hi} 杯。${extra ? '另加预约 '+extra+' 杯，总需求预计 '+(row.pred+extra)+' 杯，区间 '+lo+'–'+hi+' 杯。' : ''}订 ${order} 杯、排 ${staff} 人，最多供 ${offer} 杯，花费 ${order*6+staff*200} 元。`,
      offer < hi ? `若需求到达区间上沿，可能有 ${hi-offer} 杯供不上。先检查${order < capacity ? '原料库存' : order > capacity ? '吧台人手' : '原料和人手'}。` : `即使需求到达区间上沿也有 ${offer-hi} 杯余量。若只有 ${lo} 杯需求，预计剩料 ${order-lo} 杯。`]);
  }

  function renderChecklist() {
    const cl = S.st.checklist;
    const cur = S.curTask || 't1';
    $('#left').innerHTML = cl.map((t) => `<div class="kf-task ${t.id === cur ? 'on' : ''} ${t.done === t.total ? 'full' : ''}" data-t="${t.id}">
      <div class="kf-task-h"><b>${esc(t.title)}</b><small>${t.done}/${t.total}${t.points ? ` · ${t.points}分` : ''}</small></div>
      <ul>${t.items.map((i) => `<li class="${i.ok ? 'ok' : ''}">${esc(i.label)}</li>`).join('')}</ul>
      ${S.cards?.questions && Object.keys(S.cards.questions).some((k) => k.startsWith(t.id + '_')) ? `<button class="kf-mini" data-ans="${t.id}">写作答</button>` : ''}
    </div>`).join('') + `<div class="kf-left-foot">评分沿用实验指导书：任务一至四 90 分，任务五加分 10 分，备忘录 ±5 分。模拟营业只做反馈，不计分。</div>`;
    $$('.kf-task').forEach((el) => {
      el.onclick = (e) => {
        if (narrow.matches) setPanel('left', false);
        if (e.target.dataset.ans) { S.curTask = el.dataset.t; openTool('answers', e.target.dataset.ans); return; }
        S.curTask = el.dataset.t; renderChecklist();
        const tool = TOOL_OF_TASK[el.dataset.t];
        S.series = el.dataset.t === 't5' ? 'bean' : 'sales';
        openTool(tool);
      };
    });
    $('#topProgress').innerHTML = cl.filter((t) => t.total).map((t) => `<i title="${esc(t.title)}" style="--p:${Math.round(t.done / t.total * 100)}%"></i>`).join('');
    $('#eggCount').textContent = S.st.eggs.length;
    renderHandoff();
  }
  function setState(st) { if (st) { S.st = st; renderChecklist(); } }

  /* ---------------- 工具腰带 ---------------- */
  const ICON = {
    ledger: '<path d="M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3z"/><path d="M8 8h8M8 12h8M8 16h5"/>',
    trend: '<path d="M3 17l5-6 4 4 7-9"/><path d="M3 21h18"/>',
    decomp: '<path d="M3 6h18M3 12h18M3 18h18"/><path d="M5 6c3-2 5 2 8 0s5-2 6 0" />',
    diag: '<path d="M4 20V10M8 20V4M12 20v-7M16 20V8M20 20v-4"/>',
    model: '<circle cx="12" cy="12" r="8"/><path d="M12 7v5l3 3"/>',
    vault: '<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="12" cy="12" r="4"/><path d="M12 8v2"/>',
    memo: '<path d="M6 3h9l4 4v14H6z"/><path d="M9 11h7M9 15h7M14 3v5h5"/>',
    answers: '<path d="M4 5h16v11H9l-5 4z"/>',
    lab: '<path d="M9 3v6L4 19a1 1 0 0 0 1 2h14a1 1 0 0 0 1-2l-5-10V3"/><path d="M8 3h8"/>',
  };
  const TOOLS = [['ledger', '账本'], ['trend', '走势图'], ['decomp', '分解台'], ['diag', '诊断台'], ['model', '建模台'], ['vault', '保险箱'], ['memo', '备忘录'], ['answers', '作答本'], ['lab', '自由实验']];
  function renderBelt() {
    $('#belt').innerHTML = TOOLS.map(([k, n]) => `<button data-tool="${k}" class="${S.tool === k ? 'on' : ''}"><svg viewBox="0 0 24 24">${ICON[k]}</svg>${n}</button>`).join('');
    $$('#belt button').forEach((b) => { b.onclick = () => openTool(b.dataset.tool); });
  }
  const disposeCharts = coffeeCharts.clear;
  function chart(el, option) {
    return coffeeCharts.create(el, { color: PAL, ...option });
  }
  function openTool(tool, arg) {
    clearTimeout(S.manualTimer);
    if (['decomp', 'memo'].includes(tool)) S.series = 'sales';
    const task = {ledger:'t1', trend:'t1', decomp:'t1', diag:'t2', model:'t3', vault:'t4', memo:S.st.sim ? 'sim' : 'memo'};
    if (tool === 'answers' && arg) { S.curTask = arg; S.series = arg === 't5' ? 'bean' : 'sales'; }
    else if (task[tool]) S.curTask = S.series === 'bean' ? 't5' : task[tool];
    S.viewId = (S.viewId || 0) + 1;
    S.tool = tool; S.memoEdited = false; renderBelt(); disposeCharts();
    const v = $('#view'); v.scrollTop = 0; v.innerHTML = '';
    renderChecklist(); renderGuide();
    const id = S.viewId;
    const loading = VIEWS[tool](v, arg);
    if (loading) loading.catch(error => {
      if (id !== S.viewId) return;
      v.innerHTML = `<p role="alert" class="kf-note bad">${esc(error.message)}</p><button class="kf-btn">重新读取</button>`;
      v.querySelector('button').onclick = () => openTool(tool, arg);
    });
  }

  /* 统一执行一次操作：显示代码、台词、彩蛋、更新清单 */
  async function op(name, params = {}, s = S.series) {
    const viewId = S.viewId;
    let r;
    try { r = await API('/api/kafei/op', { xh: S.xh, op: name, s, params }); }
    catch (e) {
      if (viewId !== S.viewId) return {};
      toast(e.message, true);
      return {error:e.message};
    }
    if (r.code) showCode(r.code_key, r.code);
    if (r.lines?.length) say(r.lines);
    for (const g of r.eggs || []) say([{ name: '数据图鉴', title: '新发现', color: C.gold, text: `点亮「${g.name}」：${g.desc}` }], 'egg');
    if (r.notice) sys(r.notice);
    setState(r.state);
    if (viewId !== S.viewId) return {};
    if (r.error) {
      if (!r.limitation) toast(r.error, true);
      sys(r.error);
    }
    showOperation(name, r, params, s);
    return r;
  }
  function explainConstraint(node, r) {
    node.innerHTML = `<div role="status" class="kf-note"><b>本店有零销量日 · 已记录这次尝试</b>
      <p>${esc(r.error)}</p><button type="button" class="kf-mini">改用加性${S.tool === 'decomp' ? '分解' : '季节模型'}</button></div>`;
    node.querySelector('button').onclick = () => {
      if (S.tool === 'decomp') {
        $('[data-seg="model"] [data-v="additive"]').click();
        $('#btnDec').click();
      } else $('#mcards [data-fit="hw_add"]').click();
    };
    node.scrollIntoView({block:'nearest'});
  }
  async function getData(s) {
    if (!S.data[s] || S.data[s]._stale) S.data[s] = await API(`/api/kafei/data?xh=${encodeURIComponent(S.xh)}&s=${s}`);
    return S.data[s];
  }
  const VIEWS = {};

  /* ---------------- 公共小件 ---------------- */
  const WEEK = ['周一', '周二', '周三', '周四', '周五', '周六', '周日'];
  const wd = (d) => WEEK[(new Date(d + 'T00:00:00').getDay() + 6) % 7];
  const SNAME = { sales: '门店日销量', bean: '老顾豆价' };
  function seriesSeg(onchange) {
    return `<div class="kf-seg" data-seg="series">${['sales', 'bean'].map((s) => `<button data-v="${s}" class="${S.series === s ? 'on' : ''}">${SNAME[s]}</button>`).join('')}</div>`;
  }
  function bindSeg(root, name, cb) {
    $$(`[data-seg="${name}"] button`, root).forEach((b) => {
      b.onclick = () => { $$(`[data-seg="${name}"] button`, root).forEach((x) => x.classList.toggle('on', x === b)); cb(b.dataset.v); };
    });
  }
  function segVal(root, name) { return $(`[data-seg="${name}"] button.on`, root)?.dataset.v; }
  function splitAreas(d) {
    return { silent: true, data: [
      [{ xAxis: d.dates[0], itemStyle: { color: 'rgba(47,107,85,.04)' }, label: { show: true, position: 'insideTop', formatter: '训练集', color: C.muted, fontSize: 11 } }, { xAxis: d.split.train_end }],
      [{ xAxis: d.split.train_end, itemStyle: { color: 'rgba(184,146,74,.08)' }, label: { show: true, position: 'insideTop', formatter: '验证集', color: C.muted, fontSize: 11 } }, { xAxis: d.split.valid_end }],
      [{ xAxis: d.split.valid_end, itemStyle: { color: 'rgba(74,51,36,.08)' }, label: { show: true, position: 'insideTop', formatter: S.st.vault[S.series] ? '测试集' : '测试集（锁在保险箱里）', color: C.bean, fontSize: 11 } }, { xAxis: d.split.end }],
    ] };
  }
  const axisBase = { axisLine: { lineStyle: { color: C.line } }, axisLabel: { color: C.muted }, splitLine: { lineStyle: { color: '#eef0ea' } } };
  function lineOpt(dates, series, extra = {}) {
    return Object.assign({
      grid: { left: 48, right: 18, top: 28, bottom: 56 }, tooltip: { trigger: 'axis' },
      legend: { top: 0, right: 0, textStyle: { color: C.muted, fontSize: 12 } },
      xAxis: Object.assign({ type: 'category', data: dates, boundaryGap: false }, axisBase),
      yAxis: Object.assign({ type: 'value', scale: true }, axisBase),
      dataZoom: [{ type: 'inside' }, { type: 'slider', height: 18, bottom: 8, borderColor: C.line, fillerColor: 'rgba(47,107,85,.12)', handleSize: 14 }],
      series,
    }, extra);
  }
  function barAcf(el, vals, conf, title) {
    const lags = vals.map((_, i) => i);
    return chart(el, {
      title: { text: title, left: 0, top: 0, textStyle: { fontSize: 13, fontWeight: 600, color: C.ink } },
      grid: { left: 40, right: 12, top: 30, bottom: 28 }, tooltip: { trigger: 'axis', formatter: (p) => `滞后 ${p[0].name}：${p[0].value}` },
      xAxis: Object.assign({ type: 'category', data: lags }, axisBase), yAxis: Object.assign({ type: 'value', min: -1, max: 1 }, axisBase),
      series: [{ type: 'bar', data: vals.map((v, i) => ({ value: v, itemStyle: { color: i && i % 7 === 0 && Math.abs(v) > conf ? C.gold : (Math.abs(v) > conf ? C.brand : '#a9b9ae') } })), barWidth: '55%',
        markArea: { silent: true, itemStyle: { color: 'rgba(61,90,120,.08)' }, data: [[{ yAxis: -conf }, { yAxis: conf }]] } }],
    });
  }

  /* ---------------- 账本 ---------------- */
  VIEWS.ledger = async (v) => {
    v.innerHTML = `<div class="kf-head"><div><h2>账本</h2><p>林晓三年的日销量记录，和老顾每天报的豆价。先随便翻翻：哪天最忙？哪天最冷清？测试期的数字锁在保险箱里。</p></div>
      <div class="kf-actions">${seriesSeg()}</div></div>
      <div class="kf-panel"><div class="kf-filter" id="flt"></div><div class="kf-tablewrap" id="tbl"></div><div id="more" style="margin-top:8px"></div></div>
      <div class="kf-panel" id="wxPanel" ${S.series === 'bean' ? 'hidden' : ''}><h3>天气和销量有关系吗？<small>weather 列只用于事后解释，不能作为模型输入</small></h3>
        <button class="kf-btn" id="btnWx">按天气看平均销量</button><div class="kf-row" id="wxOut" style="margin-top:10px"></div></div>`;
    bindSeg(v, 'series', (s) => { S.series = s; openTool('ledger'); });
    const viewId = S.viewId, d = await getData(S.series);
    if (viewId !== S.viewId) return;
    const isS = S.series === 'sales';
    const wxs = isS ? [...new Set(d.weather.filter(Boolean))] : [];
    $('#flt').innerHTML = `<select id="fW"><option value="">全部星期</option>${WEEK.map((w, i) => `<option value="${i}">${w}</option>`).join('')}</select>
      ${isS ? `<select id="fM"><option value="">全部日子</option><option value="p">促销日</option><option value="h">节假日</option><option value="n">普通日</option></select>
      <select id="fX"><option value="">全部天气</option>${wxs.map((w) => `<option>${w}</option>`).join('')}</select>` : ''}
      <select id="fP"><option value="">全部时期</option><option value="train">训练集 2023–2024</option><option value="valid">验证集 2025 上半年</option><option value="test">测试集 2025 下半年</option></select>
      <select id="fS"><option value="d">按日期</option><option value="hi">${isS ? '销量' : '价格'}从高到低</option><option value="lo">从低到高</option></select>
      <small id="fInfo"></small>`;
    let limit = 120;
    const draw = () => {
      const w = $('#fW').value, m = isS ? $('#fM').value : '', x = isS ? $('#fX').value : '', p = $('#fP').value, so = $('#fS').value;
      let rows = d.dates.map((dt, i) => ({ i, dt, v: d.values[i], w: (new Date(dt + 'T00:00:00').getDay() + 6) % 7 }));
      rows = rows.filter((r) => (w === '' || r.w === +w) && (!p || (p === 'train' ? r.dt <= d.split.train_end : p === 'valid' ? r.dt > d.split.train_end && r.dt <= d.split.valid_end : r.dt > d.split.valid_end)));
      if (isS) rows = rows.filter((r) => (!m || (m === 'p' ? d.promo[r.i] : m === 'h' ? d.holiday[r.i] : !d.promo[r.i] && !d.holiday[r.i])) && (!x || d.weather[r.i] === x));
      const vis = rows.filter((r) => r.v !== null);
      if (so !== 'd') rows = vis.sort((a, b) => so === 'hi' ? b.v - a.v : a.v - b.v);
      const mean = vis.length ? vis.reduce((a, r) => a + r.v, 0) / vis.length : null;
      $('#fInfo').textContent = `${rows.length} 天，${vis.length} 天有观测，平均 ${fmt(mean)} ${isS ? '杯' : '元/公斤'}`;
      const card = methodGuide();
      card[2] = vis.length ? `当前筛选有 ${vis.length} 天可用，平均 ${fmt(mean)} ${isS ? '杯' : '元/公斤'}。最早 ${vis.reduce((a,b) => a.dt < b.dt ? a : b).dt}，最晚 ${vis.reduce((a,b) => a.dt > b.dt ? a : b).dt}。` : '当前筛选没有可用观测，不能计算均值。';
      renderGuide(card);
      $('#tbl').innerHTML = `<table class="kf-t"><thead><tr><th>日期</th><th>星期</th><th class="r">${isS ? '销量（杯）' : '豆价（元/公斤）'}</th>${isS ? '<th>促销</th><th>节假日</th><th>天气</th>' : ''}</tr></thead><tbody>
        ${rows.slice(0, limit).map((r) => `<tr><td>${r.dt}</td><td>${WEEK[r.w]}</td><td class="r">${r.v === null ? '<span class="kf-tag lock">锁定</span>' : fmt(r.v, isS ? 0 : 2)}</td>
        ${isS ? `<td>${d.promo[r.i] ? '<span class="kf-tag base">促销</span>' : ''}</td><td>${d.holiday[r.i] ? '<span class="kf-tag">假日</span>' : ''}</td><td>${esc(d.weather[r.i] ?? '—')}</td>` : ''}</tr>`).join('')}</tbody></table>`;
      $('#more').innerHTML = rows.length > limit ? `<button class="kf-mini" id="btnMore">再显示 120 天</button>` : '';
      if ($('#btnMore')) $('#btnMore').onclick = () => { limit += 120; draw(); };
    };
    $$('#flt select').forEach((s) => { s.onchange = () => { limit = 120; draw(); }; });
    draw();
    if ($('#btnWx')) $('#btnWx').onclick = async () => {
      const r = await op('weather', {}, 'sales'); if (!r.result) return;
      $('#wxOut').innerHTML = `<div><table class="kf-t"><thead><tr><th>天气</th><th class="r">平均销量</th><th class="r">天数</th></tr></thead><tbody>${r.result.map((x) => `<tr><td>${x.name}</td><td class="r">${fmt(x.mean)}</td><td class="r">${x.n}</td></tr>`).join('')}</tbody></table></div><div><div class="kf-chart sm" id="wxC"></div></div>`;
      chart($('#wxC'), { grid: { left: 40, right: 10, top: 10, bottom: 26 }, xAxis: Object.assign({ type: 'category', data: r.result.map((x) => x.name) }, axisBase), yAxis: Object.assign({ type: 'value' }, axisBase), tooltip: {}, series: [{ type: 'bar', data: r.result.map((x) => x.mean), itemStyle: { color: C.gold } }] });
    };
  };

  /* ---------------- 走势图（任务一） ---------------- */
  VIEWS.trend = async (v) => {
    const isS = S.series === 'sales';
    v.innerHTML = `<div class="kf-head"><div><h2>走势图</h2><p>${isS ? '先看全貌，再放大最近三个月。图上金点是促销日，红点是节假日。拖动下方滑块可以放大任意一段。' : '老顾三十年的经验，能看出豆价的涨跌吗？'}</p></div>
      <div class="kf-actions">${seriesSeg()}</div></div>
      <div class="kf-panel"><div class="kf-filter">
        ${isS ? '<label><input type="checkbox" id="cbMark" checked> 标注促销日与节假日</label><label><input type="checkbox" id="cbWx"> 叠加雨雪天</label>' : ''}
        <button class="kf-btn" id="btnZoom">放大最近三个月</button><button class="kf-btn" id="btnAll">回到全貌</button>
        ${isS ? '<button class="kf-btn primary" id="btnDesc">算每天平均卖几杯</button>' : ''}</div>
        <div class="kf-chart lg" id="tc"></div></div>
      <div id="descOut"></div>`;
    bindSeg(v, 'series', (s) => { S.series = s; openTool('trend'); });
    const viewId = S.viewId, d = await getData(S.series);
    if (viewId !== S.viewId) return;
    renderGuide();
    const build = () => {
      const mark = isS && $('#cbMark').checked, wx = isS && $('#cbWx').checked;
      const ser = [{ name: isS ? '日销量' : '豆价', type: 'line', data: d.values, showSymbol: false, lineStyle: { width: 1.1, color: isS ? C.brand : C.bean }, markArea: splitAreas(d) }];
      if (mark) {
        ser.push({ name: '促销日', type: 'scatter', symbolSize: 5, itemStyle: { color: C.gold }, data: d.values.map((y, i) => d.promo[i] && y !== null ? y : null) });
        ser.push({ name: '节假日', type: 'scatter', symbolSize: 5, itemStyle: { color: C.red }, data: d.values.map((y, i) => d.holiday[i] && y !== null ? y : null) });
      }
      if (wx) ser.push({ name: '雨雪天', type: 'scatter', symbol: 'rect', symbolSize: [3, 8], itemStyle: { color: '#3d5a78', opacity: .55 }, data: d.weather.map((w, i) => /雨|雪|台风/.test(w) && d.values[i] !== null ? d.values[i] : null) });
      return lineOpt(d.dates, ser);
    };
    const c = chart($('#tc'), build());
    if (isS) {
      const redraw = () => coffeeCharts.replace(c, { color: PAL, ...build() });
      $('#cbMark').onchange = redraw;
      $('#cbWx').onchange = () => { redraw(); if ($('#cbWx').checked) sys('雨雪天叠上去了。看看蓝色小方块多的那几段，销量是高了还是低了？'); };
      if (!S.st.done.includes('overview')) op('overview', { annotate: true }, 'sales');
    }
    $('#btnZoom').onclick = () => {
      const last = S.st.vault[S.series] ? d.dates.length - 1 : d.dates.indexOf(d.split.valid_end);
      c.dispatchAction({ type: 'dataZoom', startValue: d.dates[last - 89], endValue: d.dates[last] });
      const recent = d.values.slice(last - 89, last + 1);
      const card = methodGuide(); card[2] = `${d.dates[last-89]} 至 ${d.dates[last]} 的 90 天平均 ${fmt(recent.reduce((a,b) => a+b,0)/90)} ${isS ? '杯' : '元/公斤'}。对照全时段查看最近客流是否变了。`; renderGuide(card);
      if (isS) op('zoom', {}, 'sales');
    };
    $('#btnAll').onclick = () => { c.dispatchAction({ type: 'dataZoom', start: 0, end: 100 }); renderGuide(); };
    if (isS) $('#btnDesc').onclick = async () => {
      const r = await op('describe', {}, 'sales'); if (!r.result) return;
      const x = r.result;
      $('#descOut').innerHTML = `<div class="kf-panel"><h3>描述统计<small>训练集 + 验证集，共 ${x.n} 天</small></h3>
        <div class="kf-stat"><div><b>${fmt(x.mean)}</b><small>日均（杯）</small></div><div><b>${fmt(x.std)}</b><small>标准差</small></div><div><b>${fmt(x.min, 0)}</b><small>最低</small></div><div><b>${fmt(x.max, 0)}</b><small>最高</small></div></div>
        <div class="kf-row" style="margin-top:10px"><div><div class="kf-chart sm" id="dW"></div></div><div><div class="kf-chart sm" id="dM"></div></div></div></div>`;
      chart($('#dW'), { title: { text: '周内各日均值', textStyle: { fontSize: 13, color: C.ink } }, grid: { left: 40, right: 10, top: 34, bottom: 24 }, tooltip: {}, xAxis: Object.assign({ type: 'category', data: x.weekday.map((w) => w.name) }, axisBase), yAxis: Object.assign({ type: 'value' }, axisBase), series: [{ type: 'bar', data: x.weekday.map((w) => w.mean), itemStyle: { color: C.brand }, label: { show: true, position: 'top', color: C.muted, fontSize: 11 } }] });
      chart($('#dM'), { title: { text: '月度均值', textStyle: { fontSize: 13, color: C.ink } }, grid: { left: 40, right: 10, top: 34, bottom: 24 }, tooltip: { trigger: 'axis' }, xAxis: Object.assign({ type: 'category', data: x.monthly.map((m) => m.month) }, axisBase), yAxis: Object.assign({ type: 'value', scale: true }, axisBase), series: [{ type: 'line', data: x.monthly.map((m) => m.mean), itemStyle: { color: C.gold }, smooth: .2 }] });
    };
  };

  /* ---------------- 分解台（任务一） ---------------- */
  VIEWS.decomp = (v) => {
    v.innerHTML = `<div class="kf-head"><div><h2>分解台</h2><p>周末和工作日到底差多少？先试每周差固定杯数，再试差固定比例。把能解释的规律扣掉，剩下的就是残差。</p></div>
      <div class="kf-actions"><div class="kf-seg" data-seg="model"><button data-v="additive" class="on">固定杯数（加性）</button><button data-v="multiplicative">固定比例（乘性）</button></div>
      <div class="kf-seg" data-seg="period"><button data-v="7" class="on">周期 7</button><button data-v="365">周期 365</button></div>
      <button class="kf-btn primary" id="btnDec">分解</button><button class="kf-mini" id="cardDec">加性还是乘性？</button></div></div>
      <div id="decCmp"></div><div id="decOut"><div class="kf-note">选好分解方式，点“分解”。</div></div>`;
    bindSeg(v, 'model', () => {}); bindSeg(v, 'period', () => {});
    $('#cardDec').onclick = () => openCard('加性 vs 乘性');
    const cmp = () => {
      const rs = Object.values(S.results.decomp || {}).filter((x) => x.period === 7);
      if (!rs.length) return;
      $('#decCmp').innerHTML = `<div class="kf-panel"><h3>残差三档对比<small>按趋势高低把日子分成三档，看残差的离散程度</small></h3><table class="kf-t"><thead><tr><th>分解</th><th class="r">低水平</th><th class="r">中水平</th><th class="r">高水平</th><th class="r">高/低</th></tr></thead><tbody>
        ${rs.map((x) => `<tr><td>${x.model === 'additive' ? '加性（残差标准差，杯）' : '乘性（残差标准差，百分点）'}</td>${x.tertiles.map((t) => `<td class="r">${fmt(x.model === 'additive' ? t.sd : t.rel)}</td>`).join('')}<td class="r">${fmt(x.spread_ratio, 2)}</td></tr>`).join('')}</tbody></table>
        <small>加性分解的残差如果在高水平档明显更散，说明波动随销量水平放大。把这张表引用到你的论证里。</small></div>`;
    };
    cmp();
    $('#btnDec').onclick = async () => {
      const model = segVal(v, 'model'), period = +segVal(v, 'period');
      $('#decOut').innerHTML = '<div class="kf-note">正在分解……</div>';
      const r = await op('decompose', { model, period }, 'sales');
      if (!$('#decOut') || (!r.result && !r.error)) return;
      if (r.limitation) return explainConstraint($('#decOut'), r);
      if (!r.result) { $('#decOut').innerHTML = `<div class="kf-note bad">${esc(r.error || '分解失败')}</div>`; return; }
      const x = r.result; (S.results.decomp = S.results.decomp || {})[model + period] = x; cmp();
      $('#decOut').innerHTML = `<div class="kf-panel"><h3>${model === 'additive' ? '加性' : '乘性'}分解 · 周期 ${period}</h3>
        ${['observed', 'trend', 'seasonal', 'resid'].map((k) => `<div class="kf-chart sm" id="dc-${k}"></div>`).join('')}</div>
        ${x.week_pattern ? `<div class="kf-panel"><h3>周内季节形态</h3><div class="kf-chart sm" id="dc-wk"></div></div>` : ''}`;
      const names = { observed: '原序列', trend: '趋势', seasonal: '季节', resid: '残差' };
      const group = 'dec' + Date.now();
      ['observed', 'trend', 'seasonal', 'resid'].forEach((k, i) => {
        const c = chart($('#dc-' + k), {
          title: { text: names[k], textStyle: { fontSize: 12.5, color: C.ink } }, grid: { left: 52, right: 14, top: 26, bottom: k === 'resid' ? 50 : 18 },
          tooltip: { trigger: 'axis' }, xAxis: Object.assign({ type: 'category', data: x.dates, boundaryGap: false, axisLabel: { show: k === 'resid', color: C.muted } }, { axisLine: axisBase.axisLine }),
          yAxis: Object.assign({ type: 'value', scale: true }, axisBase),
          dataZoom: k === 'resid' ? [{ type: 'inside' }, { type: 'slider', height: 16, bottom: 6 }] : [{ type: 'inside' }],
          series: [{ type: k === 'resid' ? 'scatter' : 'line', symbolSize: 2.5, data: x[k], showSymbol: false, lineStyle: { width: 1 }, itemStyle: { color: PAL[i] } }],
        });
        c.group = group;
      });
      echarts.connect(group);
      if (x.week_pattern) chart($('#dc-wk'), { grid: { left: 46, right: 10, top: 10, bottom: 24 }, tooltip: {}, xAxis: Object.assign({ type: 'category', data: x.week_pattern.map((w) => w.name) }, axisBase), yAxis: Object.assign({ type: 'value', scale: model !== 'additive' }, axisBase), series: [{ type: 'bar', data: x.week_pattern.map((w) => w.v), itemStyle: { color: C.gold } }] });
    };
  };

  /* ---------------- 诊断台（任务二 / 任务五） ---------------- */
  VIEWS.diag = (v) => {
    const isS = S.series === 'sales';
    v.innerHTML = `<div class="kf-head"><div><h2>诊断台</h2><p>${isS ? '先看每一天卖了几杯，再看比前一天多卖或少卖几杯。第 7 根柱子对应“和上周同一天有多像”。' : '先看每天的报价，再看一天涨跌了多少。对比两张图，检验知道昨天价格对猜明天的涨跌有多少帮助。'}</p></div>
      <div class="kf-actions">${seriesSeg()}<div class="kf-seg" data-seg="diff"><button data-v="0" class="on">每天的数（原序列）</button><button data-v="1">每天的增减（一阶差分）</button></div>
      <label class="kf-slider" style="grid-template-columns:auto 120px 28px">滞后<input type="range" id="lags" min="${isS ? 35 : 20}" max="60" value="${isS ? 35 : 30}"><span id="lagsV">${isS ? 35 : 30}</span></label>
      <button class="kf-btn primary" id="btnDiag">查过去哪些天有关联</button></div></div><div id="diagOut"></div>`;
    bindSeg(v, 'series', (s) => { S.series = s; openTool('diag'); });
    bindSeg(v, 'diff', () => {});
    $('#lags').oninput = (e) => { $('#lagsV').textContent = e.target.value; };
    $('#btnDiag').onclick = async () => {
      const diff = +segVal(v, 'diff');
      const r = await op('diagnose', { diff, lags: +$('#lags').value }, S.series);
      if (!r.result) return;
      const x = r.result;
      $('#diagOut').innerHTML = `<div class="kf-panel"><h3>${diff ? '一阶差分序列' : '原序列'}<small>${x.n} 个观测</small></h3><div class="kf-chart sm" id="dgS"></div></div>
        <div class="kf-row"><div class="kf-panel"><div class="kf-chart" id="dgA"></div></div><div class="kf-panel"><div class="kf-chart" id="dgP"></div></div></div>
        <div class="kf-row"><div class="kf-panel"><h3>Ljung-Box 检验<small>原假设：是白噪声</small> <button class="kf-mini" data-card="Ljung-Box 检验">这是什么</button></h3>
          <table class="kf-t"><thead><tr><th>滞后</th><th class="r">统计量</th><th class="r">p 值</th></tr></thead><tbody>${x.lb.map((l) => `<tr><td>${l.lag}</td><td class="r">${fmt(l.stat, 2)}</td><td class="r">${l.p < 1e-4 ? l.p.toExponential(2) : fmt(l.p, 4)}</td></tr>`).join('')}</tbody></table></div>
        <div class="kf-panel"><h3>ADF 检验<small>原假设：有单位根（不平稳）</small> <button class="kf-mini" data-card="ADF 检验与平稳">这是什么</button></h3>
          <div class="kf-stat"><div><b>${fmt(x.adf.stat, 3)}</b><small>ADF 统计量</small></div><div><b>${x.adf.p < 1e-4 ? x.adf.p.toExponential(2) : fmt(x.adf.p, 4)}</b><small>p 值</small></div><div><b>${x.adf.usedlag}</b><small>使用滞后阶数</small></div></div>
          <small>临界值：1% ${x.adf.crit['1%']}，5% ${x.adf.crit['5%']}，10% ${x.adf.crit['10%']}</small></div></div>`;
      chart($('#dgS'), lineOpt(x.dates, [{ type: 'line', data: x.values, showSymbol: false, lineStyle: { width: 1, color: isS ? C.brand : C.bean } }], { legend: { show: false }, grid: { left: 48, right: 14, top: 10, bottom: 50 } }));
      barAcf($('#dgA'), x.acf, x.conf, 'ACF 自相关（金色 = 7 的倍数）');
      barAcf($('#dgP'), x.pacf, x.conf, 'PACF 偏自相关');
      $$('[data-card]', v).forEach((b) => { b.onclick = () => openCard(b.dataset.card); });
    };
  };

  /* ---------------- 建模台（任务三 / 任务五） ---------------- */
  const MODELS = [
    { m: 'snaive', name: '照上周同日估 · Seasonal Naive', auto: true, base: true },
    { m: 'naive', name: '照最后一天估 · Naive', auto: true, base: true },
    { m: 'ma', name: '取近期均值 · 移动平均', grid: 'ma_grid', gridLabel: '比 5 种天数' },
    { m: 'ses', name: '给近日加权 · SES', grid: 'ses_grid', gridLabel: '试不同的近期权重 α', manual: ['alpha'] },
    { m: 'holt', name: '沿近期趋势估 · Holt', auto: true, manual: ['alpha', 'beta'] },
    { m: 'hw_add', name: '每周加减固定量 · Holt-Winters 加性', auto: true, manual: ['alpha', 'beta', 'gamma'] },
    { m: 'hw_mul', name: '每周按比例调整 · Holt-Winters 乘性', auto: true, manual: ['alpha', 'beta', 'gamma'] },
  ];
  function modelExamples() {
    if (S.series === 'bean') return {
      naive:'假如今天报 40 元/公斤，此后每天都先估 40 元。老顾要和这个办法比。',
      snaive:'每次都抄最近一周的七个报价，按星期重复。',
      ma:'比如把最近 7 天的报价相加除以 7。用旧账试试，取几天的均值误差最小？',
      ses:'把最新报价和原来的估价混合。α 越大，今天的突涨对新估价影响越大。',
      holt:'如果近期每天贵一点，就沿这个涨势继续估，再看它能否经得住跌价的日子。',
      hw_add:'假设周五总比当时的趋势贵一个固定金额，逐周验证这种差额是否存在。',
      hw_mul:'假设周五总比当时的趋势贵一个固定百分比，看看这能否改善报价。',
    };
    const weekend = {A:'学苑学生周末少来', B:'周末游客涌上露台', C:'码头周日很少开工'}[S.st.store];
    const lower = S.st.store !== 'B';
    return {
      snaive:`林晓的老办法。比如上周六卖了 85 杯，这周六就先备 85 杯。${weekend}，这条规律有机会被保留。`,
      naive:'假如最近一天卖了 120 杯，接下来每天都估 120 杯，周几都一样。',
      ma:'比如取最近 7 天的平均日销量来订货。选更长的窗口，一天突然爆单的影响会变小。',
      ses:'把昨天的新销量和原来的估计混合。α = 0.8 表示昨天销量占新估计的八成。',
      holt:'假如今天约卖 100 杯，近期每天多 2 杯，就估三天后卖 106 杯。',
      hw_add:`${weekend}。假如周末通常${lower ? '少' : '多'} 20 杯，就在近期趋势上${lower ? '减' : '加'} 20。`,
      hw_mul:`假如周末通常是平时的 ${lower ? '60' : '150'}%，就用近期趋势乘 ${lower ? '0.6' : '1.5'}。遇到零销量时需换加性办法。`,
    };
  }
  const GREEK = { alpha: 'α', beta: 'β', gamma: 'γ' };
  function fitsOf(s) { return S.st.fits[s] || []; }
  VIEWS.model = (v) => {
    const s = S.series, locked = !!S.st.vault[s], proto = S.st.protocol;
    v.innerHTML = `<div class="kf-head"><div><h2>建模台</h2><p>${s === 'sales' ? '把日历翻回 2024 年底。用前两年的账估 2025 上半年，再跟实际销量对账。先算店长的老办法，再挑一种新办法跟它比。' : '老顾每天要报明天的价。先试沿用昨天的报价，再挑一种平滑办法，看看谁在同一组日子里估得更准。'}</p></div>
      <div class="kf-actions">${seriesSeg()}</div></div>
      <div class="kf-panel"><h3>多久更新一次预测？<small>用同一种方式评估所有办法</small> <button class="kf-mini" data-card="滚动起点 vs 直接外推">查术语</button></h3>
        <div class="kf-seg" data-seg="proto"><button data-v="rolling" class="${proto === 'rolling' ? 'on' : ''}" ${Object.keys(S.st.vault).length ? 'disabled' : ''}>每 14 天看新账（滚动起点）</button><button data-v="direct" class="${proto === 'direct' ? 'on' : ''}" ${Object.keys(S.st.vault).length ? 'disabled' : ''}>一次估完整段（直接外推）</button></div>
        <p>${Object.keys(S.st.vault).length ? '已有账本开箱，回测方式已锁定，以便各办法公平对比。' : proto ? '改选另一方式会清空两本账的旧验证成绩和主模型，需要重新计算。' : '先选一种，下面的试算按钮就能使用。每两周重新订奶，可选左边的方式。'}</p></div>
      ${locked ? `<div class="kf-note">这个序列的保险箱已经打开，验证集上的模型都冻结了。结果在“保险箱”里。</div>` : ''}
      <div class="kf-models" id="mcards"></div>
      <div id="manual"></div>
      <div id="fitOut"></div>
      <div class="kf-panel" id="cmp"></div>`;
    bindSeg(v, 'series', (x) => { S.series = x; openTool('model'); });
    const changeProtocol = async (name) => {
      const r = await op('protocol', {name});
      if (!r.state || r.error) return;
      if (S.tool === 'model' && S.series === s) openTool('model');
    };
    $$('[data-seg="proto"] button', v).forEach(button => { button.onclick = () => {
      const name = button.dataset.v;
      if (name === proto) return;
      if (!proto || !Object.values(S.st.fits).some(rows => rows.length)) { changeProtocol(name); return; }
      modal('<h3>用新方式重新试算？</h3><p>销量和豆价的验证成绩、已选候选和主模型都要重算。看图记录和作答会保留。</p><div class="kf-actions"><button class="kf-btn" data-close>继续用原方式</button><button class="kf-btn primary" id="changeProtocol">换方式并重新试算</button></div>', box => {
        $('#changeProtocol', box).onclick = () => { $('#modal').hidden = true; changeProtocol(name); };
      });
    }; });
    $$('[data-card]', v).forEach((b) => { b.onclick = () => openCard(b.dataset.card); });
    const fits = fitsOf(s);
    const bestOf = (m) => fits.filter((f) => f.spec.model === m).sort((a, b) => a.score.RMSE - b.score.RMSE)[0];
    const examples = modelExamples();
    $('#mcards').innerHTML = MODELS.map((M) => {
      const b = bestOf(M.m);
      return `<div class="kf-model ${b ? 'done' : ''}"><b>${M.name}${M.base ? ' <span class="kf-tag base">基准</span>' : ''}</b><p>${examples[M.m]}</p>
        ${b ? `<div class="kf-score">${esc(b.label)}：RMSE ${fmt(b.score.RMSE, 2)}</div>` : ''}
        <div style="display:flex;gap:6px;flex-wrap:wrap">
          ${M.grid ? `<button class="kf-btn primary" data-grid="${M.grid}" ${!proto || locked ? 'disabled' : ''}>${M.gridLabel}</button>` : ''}
          ${M.auto ? `<button class="kf-btn primary" data-fit="${M.m}" ${!proto || locked ? 'disabled' : ''}>${M.base ? '计算' : '自动拟合'}</button>` : ''}
          ${M.manual ? `<button class="kf-btn" data-man="${M.m}" ${!proto || locked ? 'disabled' : ''}>手动调参</button>` : ''}</div></div>`;
    }).join('');
    $$('[data-fit]', v).forEach((b) => { b.onclick = () => runFit({ model: b.dataset.fit }); });
    $$('[data-grid]', v).forEach((b) => { b.onclick = () => runGrid(b.dataset.grid); });
    $$('[data-man]', v).forEach((b) => { b.onclick = () => manual(b.dataset.man); });
    renderCmp();
  };
  function drawFit(f, extraTitle = '', target = '#fitOut') {
    const bd = f.breakdown;
    $(target).innerHTML = `<div class="kf-panel"><h3>${esc(f.label)}<small>验证集：实际 vs 预测 ${extraTitle}</small></h3>
      <div class="kf-stat"><div><b>${fmt(f.score.MAE, 2)}</b><small>MAE</small></div><div><b>${fmt(f.score.RMSE, 2)}</b><small>RMSE</small></div><div><b>${fmt(f.score.MAPE, 2)}%</b><small>MAPE${f.score['MAPE剔除天数'] ? `（剔除 ${f.score['MAPE剔除天数']} 天 0 值）` : ''}</small></div>
      <div><b>${fmt(bd.weekday.MAPE, 1)}% / ${fmt(bd.weekend.MAPE, 1)}%</b><small>工作日 / 周末 MAPE</small></div>
      ${Object.keys(f.params || {}).length ? `<div><b>${Object.entries(f.params).map(([k, x]) => `${GREEK[k] || k}=${fmt(x, 3)}`).join(' ')}</b><small>平滑参数</small></div>` : ''}</div>
      <div class="kf-chart" id="fitC"></div></div>`;
    chart($('#fitC'), lineOpt(f.dates, [
      { name: '实际', type: 'line', data: f.actual, showSymbol: false, lineStyle: { width: 1.2, color: C.ink } },
      { name: '预测', type: 'line', data: f.pred, showSymbol: false, lineStyle: { width: 1.6, color: C.gold } }]));
  }
  async function runFit(spec, quiet) {
    clearTimeout(S.manualTimer);
    const r = await op('fit', { spec }, S.series);
    if (r.limitation) {
      disposeCharts();
      explainConstraint($('#fitOut'), r);
    }
    if (r.result) {
      if (!quiet) { const sc = $('#view').scrollTop; disposeCharts(); VIEWS.model($('#view')); $('#view').scrollTop = sc; }
      drawFit(r.result); renderCmp();
      if (!quiet) $('#fitOut').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
    return r;
  }
  async function runGrid(g) {
    const r = await op(g, {}, S.series); if (!r.result) return;
    const x = r.result;
    disposeCharts(); VIEWS.model($('#view'));
    if (g === 'ma_grid') {
      $('#fitOut').innerHTML = `<div class="kf-panel"><h3>移动平均：窗口比较<small>验证集，最优 k = ${x.best}</small></h3>
        <div class="kf-row"><div><table class="kf-t"><thead><tr><th>k</th><th class="r">RMSE</th><th class="r">MAE</th><th class="r">偏差</th><th class="r">预测波动</th><th class="r">误差波动</th></tr></thead><tbody>
        ${x.rows.map((r_) => `<tr class="${r_.k === x.best ? 'best' : ''}"><td>${r_.k}</td><td class="r">${fmt(r_.RMSE, 2)}</td><td class="r">${fmt(r_.MAE, 2)}</td><td class="r">${fmt(r_.bias, 2)}</td><td class="r">${fmt(r_.pred_sd, 2)}</td><td class="r">${fmt(r_.err_sd, 2)}</td></tr>`).join('')}</tbody></table>
        <small>偏差 = 预测平均比实际高多少；预测波动 = 预测线自身有多抖。k 越大，预测越平稳，但对变化反应越慢。</small></div>
        <div><div class="kf-chart" id="maC"></div></div></div></div>`;
      chart($('#maC'), lineOpt(x.dates, [{ name: '实际', type: 'line', data: x.actual, showSymbol: false, lineStyle: { color: C.ink, width: 1 } }]
        .concat(Object.entries(x.preds).map(([k, p], i) => ({ name: `k=${k}`, type: 'line', data: p, showSymbol: false, lineStyle: { width: 1.2 }, color: PAL[i + 1] })))));
    } else {
      $('#fitOut').innerHTML = `<div class="kf-panel"><h3>SES：α 网格搜索<small>验证集 RMSE，最优 α = ${x.best}</small></h3><div class="kf-chart sm" id="sesC"></div></div><div id="fitOut2"></div>`;
      chart($('#sesC'), { grid: { left: 52, right: 14, top: 14, bottom: 30 }, tooltip: { trigger: 'axis' }, xAxis: Object.assign({ type: 'category', data: x.curve.map((c) => c.alpha), name: 'α' }, axisBase), yAxis: Object.assign({ type: 'value', scale: true, name: 'RMSE' }, axisBase),
        series: [{ type: 'line', data: x.curve.map((c) => c.RMSE), showSymbol: false, lineStyle: { color: C.brand }, markLine: { symbol: 'none', data: [{ xAxis: String(x.best) }], lineStyle: { color: C.gold } } }] });
      if (r.fit) drawFit(r.fit, '（最优 α）', '#fitOut2');
    }
    renderCmp();
    $('#fitOut').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }
  function manual(m) {
    const M = MODELS.find((x) => x.m === m);
    const init = { alpha: .3, beta: .02, gamma: .2 };
    $('#manual').innerHTML = `<div class="kf-panel"><h3>手动调参 · ${M.name}<small>拖动滑块，预测线会跟着变。调好的组合会自动记入对比表</small></h3>
      ${M.manual.map((k) => `<label class="kf-slider"><span>${GREEK[k]}</span><input type="range" min="0.01" max="${k === 'alpha' ? 0.99 : 0.6}" step="0.01" value="${init[k]}" data-p="${k}"><span class="num" data-pv="${k}">${init[k]}</span></label>`).join('')}
      <small>${m === 'ses' ? 'α 越大越相信最近几天。' : 'α 管水平，β 管趋势，γ 管季节。值越大，越快跟上最近的变化。'}</small></div>`;
    const go = () => {
      const params = {}; $$('#manual [data-p]').forEach((i) => { params[i.dataset.p] = +(+i.value).toFixed(2); $(`[data-pv="${i.dataset.p}"]`).textContent = (+i.value).toFixed(2); });
      clearTimeout(S.manualTimer);
      const panel = $('#manual'), series = S.series;
      S.manualTimer = setTimeout(() => {
        if (panel.isConnected && S.tool === 'model' && S.series === series) runFit({ model: m, params }, true);
      }, 350);
    };
    $$('#manual [data-p]').forEach((i) => { i.oninput = go; });
    go();
    $('#manual').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }
  function renderCmp() {
    const s = S.series, fits = [...fitsOf(s)].sort((a, b) => a.score.RMSE - b.score.RMSE), locked = !!S.st.vault[s];
    const cand = new Set(S.st.candidates[s] || []), main = S.st.main[s];
    if (!$('#cmp')) return;
    $('#cmp').innerHTML = !fits.length ? '<h3>验证集对比表</h3><div class="kf-note">跑过的每个模型都会出现在这里。</div>' :
      `<h3>验证集对比表<small>勾选进入保险箱的候选模型，并选一个主模型（备忘录用它）</small></h3>
      <table class="kf-t"><thead><tr><th>候选</th><th>主模型</th><th>方法</th><th class="r">MAE</th><th class="r">RMSE</th><th class="r">MAPE(%)</th></tr></thead><tbody>
      ${fits.map((f, i) => `<tr class="${i === 0 ? 'best' : ''} ${['naive', 'snaive'].includes(f.spec.model) ? 'base' : ''}"><td><input type="checkbox" data-c="${esc(f.key)}" ${cand.has(f.key) ? 'checked' : ''} ${locked ? 'disabled' : ''}></td>
        <td><input type="radio" name="main" data-m="${esc(f.key)}" ${main === f.key ? 'checked' : ''} ${locked ? 'disabled' : ''}></td>
        <td>${esc(f.label)}</td><td class="r">${fmt(f.score.MAE, 2)}</td><td class="r">${fmt(f.score.RMSE, 2)}</td><td class="r">${fmt(f.score.MAPE, 2)}</td></tr>`).join('')}</tbody></table>
      <div style="margin-top:10px;display:flex;gap:10px;align-items:center"><button class="kf-btn primary" id="btnCand" ${locked ? 'disabled' : ''}>确定候选与主模型</button><small>Naive 和 Seasonal Naive 会自动进入保险箱，不用勾。</small></div>`;
    $$('#cmp [data-m]').forEach((r_) => { r_.onchange = () => { const c = $(`#cmp [data-c="${CSS.escape(r_.dataset.m)}"]`); if (c) c.checked = true; }; });
    if ($('#btnCand')) $('#btnCand').onclick = async () => {
      const keys = $$('#cmp [data-c]').filter((c) => c.checked).map((c) => c.dataset.c);
      const m = $('#cmp [data-m]:checked')?.dataset.m;
      if (!m) { toast('选一个主模型', true); return; }
      try {
        setState(await API('/api/kafei/candidates', { xh: S.xh, s, keys, main: m }));
        toast('候选模型已确定，可以去开保险箱了'); renderCmp();
        if (S.tool === 'model' && S.series === s) {
          const f = fits.find(x => x.key === m), card = modelGuide(f.spec, f.score, s === 'sales' ? '杯' : '元/公斤');
          card[0] = '已选主模型 · ' + f.label; renderGuide(card);
        }
      } catch (e) { toast(e.message, true); }
    };
  }

  /* ---------------- 保险箱（任务四 / 任务五） ---------------- */
  VIEWS.vault = (v) => {
    const s = S.series, res = S.st.vault[s], fits = fitsOf(s);
    const cand = (S.st.candidates[s] || []).map((k) => fits.find((f) => f.key === k)).filter((f) => f && !['naive', 'snaive'].includes(f.spec.model)).map((f) => f.label);
    const main = fits.find((f) => f.key === S.st.main[s])?.label;
    v.innerHTML = `<div class="kf-head"><div><h2>保险箱</h2><p>测试集（2025 年 7–12 月，184 天）只能在最后用一次。所有参数、窗口、模型都必须在打开之前定好。</p></div>
      <div class="kf-actions">${seriesSeg()}</div></div>
      <div class="kf-vault ${res ? 'open' : ''}"><div class="kf-dial" id="dial"></div><div>
        <h3>${res ? `${SNAME[s]}的保险箱已于 ${res.opened_at} 打开` : `${SNAME[s]}的测试集`}</h3>
        <ul><li>评估协议：${S.st.protocol === 'rolling' ? '滚动起点，每 14 天一个起点' : S.st.protocol === 'direct' ? '直接外推' : '<b>还没选</b>'}</li>
        <li>候选模型：${cand.length ? cand.map(esc).join('、') : '<b>还没确定</b>'}（另加 Naive、Seasonal Naive 两个基准）</li>
        <li>主模型：${main ? esc(main) : '<b>还没确定</b>'}</li></ul>
        ${res ? '<p>结果已经封存。之后不能再回到验证集上调模型。</p>' : `<button class="kf-btn warn" id="btnOpen" ${main && S.st.protocol ? '' : 'disabled'}>打开保险箱</button>
        ${main ? '' : '<p>先到建模台的验证集对比表里确定候选模型和主模型。</p>'}`}</div></div>
      <div id="vOut"></div><div id="rOut"></div>`;
    bindSeg(v, 'series', (x) => { S.series = x; openTool('vault'); });
    const untried = s === 'sales' ? (S.st.checklist.find(t => t.id === 't3')?.items || [])
      .filter(item => !item.ok && !item.label.includes('思考问题')).map(item => item.label) : [];
    if ($('#btnOpen')) $('#btnOpen').onclick = () => modal(`<h3>签下 ${esc(main)}，打开封存账本？</h3><p>你会看到 2025 年下半年的真实记录。${esc(SNAME[s])}的模型选择和参数随即冻结，两本账共用的回测方式也会锁定。</p>
      ${untried.length ? `<p class="kf-note">本店还有 ${untried.length} 项建模练习没试过：${esc(untried.join('、'))}。要补做，可以先回建模台。</p>` : ''}
      <p>${s === 'bean' ? '如果比沿用昨日报价还差，就把 Naive 作为采购参照。' : '如果比照上周同日订奶还差，就把店长的老办法留作参照。'}</p>
      <div class="kf-actions"><button class="kf-btn" data-close>再想想</button>${untried.length ? '<button class="kf-btn" id="backToModels">回建模台</button>' : ''}<button class="kf-btn warn" id="okOpen">签字并开箱</button></div>`, (m) => {
      if ($('#backToModels',m)) $('#backToModels',m).onclick = () => { $('#modal').hidden = true; openTool('model'); };
      $('#okOpen', m).onclick = async () => {
        $('#modal').hidden = true;
        const dial = $('#dial');
        $('#btnOpen').disabled = true;
        dial.classList.add('spin');
        const r = await op('vault', {}, s);
        if (!dial.isConnected) return;
        dial.classList.remove('spin');
        $('#btnOpen').disabled = false;
        if (r.result) { if (S.data[s]) S.data[s]._stale = true; openTool('vault'); }
      };
    });
    if (res) drawVault(res);
  };
  function drawVault(res) {
    const s = S.series;
    const ref = res.rows.find(row => row.key === (s === 'bean' ? 'naive' : 'snaive'));
    const main = res.rows.find(row => row.main);
    const gap = main.score.RMSE - ref.score.RMSE;
    const diff = gap === 0 ? '两者 RMSE 持平。' : `主模型比基准${gap < 0 ? '低' : '高'} ${fmt(Math.abs(gap), 2)} ${s === 'bean' ? '元/公斤' : '杯'}。`;
    $('#vOut').innerHTML = `<div class="kf-panel"><h3>测试集：方法 × 指标</h3>
      <table class="kf-t"><thead><tr><th>方法</th><th class="r">MAE</th><th class="r">RMSE</th><th class="r">MAPE(%)</th><th class="r">工作日 MAPE</th><th class="r">周末 MAPE</th></tr></thead><tbody>
      ${res.rows.map((r_) => `<tr class="${r_.main ? 'best' : ''} ${r_.baseline ? 'base' : ''}"><td>${esc(r_.label)}${r_.main ? ' <span class="kf-tag">主模型</span>' : ''}</td><td class="r">${fmt(r_.score.MAE, 2)}</td><td class="r">${fmt(r_.score.RMSE, 2)}</td><td class="r">${fmt(r_.score.MAPE, 2)}</td><td class="r">${fmt(r_.breakdown.weekday.MAPE, 1)}</td><td class="r">${fmt(r_.breakdown.weekend.MAPE, 1)}</td></tr>`).join('')}</tbody></table>
      <div class="kf-note ${gap > 0 ? 'bad' : ''}">测试期与 ${esc(ref.label)} 比较，${diff}</div>
      <div class="kf-chart lg" id="vC"></div>
      <button class="kf-btn primary" id="btnResid">主模型残差诊断</button></div>`;
    const names = Object.fromEntries(res.rows.map((r_) => [r_.key, r_.label]));
    const shown = (k) => k === ref.key || k === main.key;
    const selected = Object.fromEntries(Object.keys(res.preds).map((k) => [names[k], !!shown(k)]));
    chart($('#vC'), lineOpt(res.dates, [{ name: '实际', type: 'line', data: res.actual, showSymbol: false, lineStyle: { color: C.ink, width: 1.3 } }]
      .concat(Object.entries(res.preds).map(([k, p], i) => ({ name: names[k], type: 'line', data: p, showSymbol: false, lineStyle: { width: res.rows.find((r_) => r_.key === k)?.main ? 2 : 1, type: ['naive', 'snaive'].includes(k) ? 'dashed' : 'solid' }, color: PAL[(i + 1) % PAL.length] }))),
      { legend: { top: 0, right: 0, selected, textStyle: { color: C.muted, fontSize: 12 } }, grid: { left: 48, right: 18, top: 64, bottom: 56 } }));
    $('#vC').insertAdjacentHTML('beforebegin', `<small>图中显示实际值、主模型和 ${esc(ref.label)}。点图例可以打开其他模型。</small>`);
    $('#btnResid').onclick = async () => {
      const r = await op('resid', {}, s); if (!r.result) return;
      const x = r.result;
      $('#rOut').innerHTML = `<div class="kf-panel"><h3>残差诊断 · ${esc(x.label)}<small>测试期，残差 = 实际 − 预测</small></h3>
        <div class="kf-stat"><div><b>${fmt(x.mean, 1)}</b><small>残差均值</small></div><div><b>${fmt(x.sd, 1)}</b><small>残差标准差</small></div>
        ${x.lb.map((l) => `<div><b>${l.p < 1e-4 ? l.p.toExponential(1) : fmt(l.p, 3)}</b><small>Ljung-Box p（滞后 ${l.lag}）</small></div>`).join('')}</div>
        <div class="kf-row"><div><div class="kf-chart" id="rA"></div></div><div><div class="kf-chart" id="rH"></div></div><div><div class="kf-chart" id="rW"></div></div></div></div>`;
      barAcf($('#rA'), x.acf, x.conf, '残差 ACF');
      chart($('#rH'), { title: { text: '残差直方图', textStyle: { fontSize: 13, color: C.ink } }, grid: { left: 40, right: 10, top: 30, bottom: 28 }, tooltip: {}, xAxis: Object.assign({ type: 'category', data: x.edges.slice(0, -1).map((e, i) => `${e}~${x.edges[i + 1]}`), axisLabel: { show: false } }, { axisLine: axisBase.axisLine }), yAxis: Object.assign({ type: 'value' }, axisBase), series: [{ type: 'bar', data: x.hist, itemStyle: { color: C.brand }, barWidth: '90%' }] });
      chart($('#rW'), { title: { text: '每个星期几的平均残差', textStyle: { fontSize: 13, color: C.ink } }, grid: { left: 40, right: 10, top: 30, bottom: 28 }, tooltip: {}, xAxis: Object.assign({ type: 'category', data: x.weekday_bias.map((w) => w.name) }, axisBase), yAxis: Object.assign({ type: 'value' }, axisBase), series: [{ type: 'bar', data: x.weekday_bias.map((w) => ({ value: w.v, itemStyle: { color: w.v < 0 ? C.red : C.gold } })) }] });
      sys('正的残差 = 实际比预测多（备少了），负的 = 备多了。哪个星期几总是同一个方向？');
    };
  }

  /* ---------------- 备忘录与 14 天营业 ---------------- */
  const CAP = { A: 110, B: 100, C: 80 };
  function ingredientOrder(cups) {
    if (!Number.isInteger(cups) || cups < 0) return '—';
    const store = S.st.store_info;
    return `${fmt(cups * store.milk_ml / 1000, 2)} L / ${fmt(cups * store.fruit_g / 1000, 3)} kg`;
  }
  VIEWS.memo = async (v) => {
    const f = S.st.future, m = S.st.memo || {}, sim = S.st.sim, cap = CAP[S.st.store];
    v.innerHTML = `<div class="kf-head"><div><h2>${sim ? '打烊对账 · 1 月 1 日至 14 日' : '给林晓的备忘录'}</h2><p>${sim ? '供应商按你签的订单送货，店员也按你的班表出勤。选一天查实际流水；当时提交的订货单保存在下方。' : '你负责 1 月 1 日至 14 日的叫货单。先估杯数，再把原料和人手填进表，最后告诉早班同事哪天要留心。'}</p></div></div>
      ${!S.st.vault.sales ? '<div class="kf-note">先完成任务四：在保险箱里评估过主模型，才能用它预测未来。</div>' : ''}
      ${S.st.vault.sales && !f ? '<button class="kf-btn primary" id="btnFuture">用主模型预测 1 月前 14 天</button>' : ''}
      <div id="simOut"></div><div id="memoBody"></div>`;
    if ($('#btnFuture')) $('#btnFuture').onclick = async () => { const r = await op('future', {}, 'sales'); if (r.result) openTool('memo'); };
    if (!f) return;
    const locked = !!sim;
    const booking = f.booking, bookedDay = f.rows.findIndex(row=>row.date===booking?.date);
    if (booking) $('#simOut').before(coffeeBooking(booking,()=>{
      if (locked) {
        const dayButton=$(`[data-closeout="${bookedDay}"]`);
        dayButton.click(); dayButton.focus();
      } else $(`[data-o="${bookedDay}"]`).focus();
    }));
    const orders = m.orders || f.rows.map((r_) => Math.round(r_.pred * 1.1));
    const staff = m.staff || orders.map((o) => Math.min(6, Math.max(1, Math.ceil(o / cap))));
    $('#memoBody').innerHTML = `<div class="kf-panel"><h3>未来 14 天<small>${esc(f.label)}；区间来自测试期真实误差的 10%–90% 分位</small></h3>
      <div class="kf-chart sm" id="fC"></div>
      <div class="kf-filter" style="margin-top:8px"><label class="kf-slider" style="grid-template-columns:auto 160px 44px">多备几成<input type="range" id="buf" min="0" max="40" value="10" ${locked ? 'disabled' : ''}><span id="bufV">10%</span></label>
        <button class="kf-mini" id="btnFill" ${locked ? 'disabled' : ''}>按这个比例填订货和排班</button><small>一位店员一天最多做 ${cap} 杯；原料成本 6 元/杯，售价 18 元/杯，店员 200 元/天。</small></div>
      <p>供应商按本店模拟菜单的平均配比备料，每杯折合鲜奶 ${S.st.store_info.milk_ml} 毫升、水果 ${S.st.store_info.fruit_g} 克。修改备货杯数即可重开叫货单。</p>
      <div class="kf-tablewrap"><table class="kf-t"><thead><tr><th>日期</th><th>星期</th><th class="r">预测</th><th class="r">区间</th><th class="r">订货（杯）</th><th class="r">鲜奶 / 水果</th><th class="r">排班（人）</th></tr></thead><tbody>
      ${f.rows.map((r_, i) => `<tr><td>${r_.date}${i===bookedDay?' · 另有预约 '+booking.cups+' 杯':''}</td><td>${r_.week}</td><td class="r">${r_.pred}</td><td class="r">${r_.lo}–${r_.hi}</td>
        <td class="r"><input aria-label="${r_.date} 订货杯数" type="number" min="0" data-o="${i}" value="${orders[i]}" ${locked ? 'disabled' : ''}></td><td class="r" data-ingredients="${i}">${ingredientOrder(orders[i])}</td><td class="r"><input aria-label="${r_.date} 排班人数" type="number" min="1" max="6" data-s="${i}" value="${staff[i]}" ${locked ? 'disabled' : ''}></td></tr>`).join('')}</tbody></table></div></div>
      <div class="kf-panel"><h3>写给林晓</h3>
        <div class="kf-q"><label>备货建议</label><textarea class="kf-ta" id="mStock" ${locked ? 'disabled' : ''} placeholder="例如：平时每天订约 X 杯的量，周五周六多订……">${esc(m.stock_text || '')}</textarea></div>
        <div class="kf-q"><label>排班建议</label><textarea class="kf-ta" id="mStaff" ${locked ? 'disabled' : ''}>${esc(m.staff_text || '')}</textarea></div>
        <div class="kf-q"><label>要小心的日子与误差风险</label><textarea class="kf-ta" id="mRisk" ${locked ? 'disabled' : ''} placeholder="哪几天预测可能偏得多？为什么？偏了会怎样？">${esc(m.risk_text || '')}</textarea></div>
        <div style="display:flex;gap:8px;flex-wrap:wrap">${locked ? '' : `<button class="kf-btn" id="btnPeek">先给林晓看看</button><button class="kf-btn primary" id="btnSubmit">交给林晓</button>`}
        ${m.submitted && !sim ? '<button class="kf-btn warn" id="btnSim">开始营业 14 天</button>' : ''}</div><p id="memoPreview" role="status"></p></div>`;
    chart($('#fC'), lineOpt(f.history.dates.concat(f.rows.map((r_) => r_.date)), [
      { name: '最近四周实际', type: 'line', data: f.history.values.concat(f.rows.map(() => null)), showSymbol: false, lineStyle: { color: C.ink, width: 1.2 } },
      { name: '预测', type: 'line', data: f.history.values.map(() => null).concat(f.rows.map((r_) => r_.pred)), lineStyle: { color: C.gold, width: 2 }, symbolSize: 4 },
      { name: '区间下限', type: 'line', data: f.history.values.map(() => null).concat(f.rows.map((r_) => r_.lo)), showSymbol: false, lineStyle: { opacity: 0 }, stack: 'band' },
      { name: '80% 区间', type: 'line', data: f.history.values.map(() => null).concat(f.rows.map((r_) => r_.hi - r_.lo)), showSymbol: false, lineStyle: { opacity: 0 }, areaStyle: { color: 'rgba(184,146,74,.18)' }, stack: 'band' },
    ], { dataZoom: [], grid: { left: 48, right: 18, top: 28, bottom: 30 } }));
    if (!locked) {
      let submittedUnchanged = !!m.submitted;
      const markEdited = () => {
        submittedUnchanged = false;
        if (!S.memoEdited) { S.memoEdited = true; renderHandoff(); }
        if ($('#btnSim')) { $('#btnSim').disabled = true; $('#btnSim').textContent = '计划已改，请重新交给林晓'; }
      };
      $('#memoBody').oninput = e => {
        if (e.target.id !== 'buf') markEdited();
        if (e.target.dataset.o !== undefined) $(`[data-ingredients="${e.target.dataset.o}"]`).textContent = ingredientOrder(e.target.valueAsNumber);
        const idx = e.target.dataset.o ?? e.target.dataset.s;
        if (idx !== undefined) planGuide(+idx);
      };
      $('#memoBody').onfocusin = e => {
        const idx = e.target.dataset.o ?? e.target.dataset.s;
        if (idx !== undefined) planGuide(+idx);
      };
      planGuide(Math.max(0,bookedDay));
      $('#buf').oninput = (e) => { $('#bufV').textContent = e.target.value + '%'; };
      $('#btnFill').onclick = () => {
        const b = +$('#buf').value / 100;
        f.rows.forEach((r_, i) => {
          const o = Math.round(r_.pred * (1 + b));
          $(`[data-o="${i}"]`).value = o;
          $(`[data-ingredients="${i}"]`).textContent = ingredientOrder(o);
          $(`[data-s="${i}"]`).value = Math.min(6, Math.max(1, Math.ceil(o / cap)));
        });
        markEdited(); planGuide(0);
      };
      const send = async (submit) => {
        for (const input of $$('#memoBody input[type=number]')) {
          if (input.value === '' || !input.reportValidity()) { input.focus(); toast('请补全每天的订货和排班', true); return; }
        }
        if (!submit && submittedUnchanged) markEdited();
        const body = { xh: S.xh, orders: f.rows.map((_, i) => +$(`[data-o="${i}"]`).value || 0), staff: f.rows.map((_, i) => +$(`[data-s="${i}"]`).value || 1),
          stock_text: $('#mStock').value, staff_text: $('#mStaff').value, risk_text: $('#mRisk').value, submit };
        const viewId = S.viewId;
        const controls = $$('#memoBody :is(input, textarea, button):enabled');
        controls.forEach(control => { control.disabled = true; });
        try {
          const r = await API('/api/kafei/memo', body);
          setState(r.state); say(r.lines);
          if (viewId !== S.viewId) return;
          if (submit) openTool('memo');
          if ($('#memoPreview')) $('#memoPreview').textContent = '林晓：“' + (r.lines.map(line => line.text).join(' ') || '你的三条交代我都看懂了，可以交给我。') + '”';
        } catch (e) { toast(e.message, true); }
        finally { controls.forEach(control => { control.disabled = false; }); }
      };
      $('#btnPeek').onclick = () => send(false);
      $('#btnSubmit').onclick = () => send(true);
    }
    if ($('#btnSim')) $('#btnSim').onclick = async () => {
      try { const r = await API('/api/kafei/simulate', { xh: S.xh }); say(r.lines); setState(r.state); openTool('memo'); } catch (e) { toast(e.message, true); }
    };
    if (sim) drawSim(sim);
  };
  function drawSim(sim) {
    const t = sim.total, b = sim.baseline, p = sim.perfect;
    const mx = Math.max(1, ...sim.days.map((d) => Math.max(d.demand, d.order)));
    $('#simOut').innerHTML = `<div class="kf-panel"><h3>接下来的 14 天<small>按你的订货和排班营业；顾客数量来自小镇的“真实”未来</small></h3>
      <div class="kf-stat"><div><b>${t.profit}</b><small>两周经营利润（元）</small></div><div><b>${b.profit}</b><small>照上周同一天订货（元）</small></div><div><b>${p.profit}</b><small>按实际需求备货排班（元）</small></div>
      <div><b>${t.waste}</b><small>倒掉（杯），${t.waste_money} 元</small></div><div><b>${t.lost}</b><small>没买到就走的顾客</small></div><div><b>${t.queue_days}</b><small>人手不够、排长队的天数</small></div></div>
      <p>选一个班次核对收支。深色柱是来店需求，金色柱是订货量。</p>
      <div class="kf-days" aria-label="14 个班次的经营结果">${sim.days.map((d, i) => `<button type="button" data-closeout="${i}" aria-pressed="false" class="kf-day ${d.waste > d.demand * .15 ? 'waste' : ''} ${d.lost_stock + d.lost_queue > 0 ? 'lost' : ''}">
        <b>${d.date.slice(5)} ${d.week}</b><small>${d.weather}</small>
        <div class="bar"><i style="height:${d.demand / mx * 100}%;background:${C.ink}" title="来店顾客 ${d.demand}"></i><i style="height:${d.order / mx * 100}%;background:${C.gold}" title="订货 ${d.order}"></i></div>
        利润 ${d.profit} 元</button>`).join('')}</div>
      <section id="closeout" class="kf-closeout" aria-live="polite"></section></div>`;
    const {price, cost, staff_cost: wage} = sim.econ;
    const showDay = (index) => {
      const day = sim.days[index], forecast = S.st.future.rows[index];
      const revenue = day.sold * price, stock = day.order * cost, payroll = day.staff * wage;
      const reading = `实售 ${day.sold} 杯 × ${price} 元 − 订货 ${day.order} 杯 × ${cost} 元 − ${day.staff} 人 × ${wage} 元 = ${day.profit} 元。`;
      const cause = `当天剩料够做 ${day.waste} 杯，已计入进货成本的报废金额是 ${day.waste * cost} 元。超出当班产能的 ${day.lost_queue} 杯算排队流失；吧台还能做、原料却不够的 ${day.lost_stock} 杯算缺料流失。`;
      let lesson = '这一天备料和人手都接住了来客。换个班次，看同一套办法还能不能用。';
      if (day.lost_queue && day.lost_stock) lesson = '这一天既缺人又缺料。只多叫奶或只加一人，都接不住所有顾客。';
      else if (day.lost_queue) lesson = '先看人手。顾客超过吧台产能，只增加鲜奶也来不及出杯。';
      else if (day.lost_stock) lesson = '先看订货。吧台还能做，缺的是原料；只加一个班次也接不了这部分单。';
      else if (day.waste) lesson = '这一天没有顾客流失。下次遇到类似客流，可用实际售出杯数重新估算鲜料。';
      $$('#simOut [data-closeout]').forEach((btn, i) => btn.setAttribute('aria-pressed', String(i === index)));
      $('#closeout').innerHTML = `<h3>${esc(day.date)} ${esc(day.week)} · 当班结算</h3>
        <p>${esc(day.weather)}，原先预测 ${forecast.pred} 杯，实际需求 ${day.demand} 杯。${day.staff} 人当班，最多制作 ${day.staff * sim.cap} 杯。</p>
        <dl><div><dt>营业收入</dt><dd>${revenue} 元</dd></div><div><dt>鲜料进货</dt><dd>${stock} 元</dd></div><div><dt>当班工资</dt><dd>${payroll} 元</dd></div><div><dt>经营利润</dt><dd>${day.profit} 元</dd></div></dl>
        <p>${esc(cause)}</p>`;
      $('#closeout').append(coffeeShiftReview(day,sim,6));
      renderGuide([`${day.date.slice(5)} · 收支核算`, '实售 = min(需求, 订货, 当班产能)\n经营利润 = 营业收入 − 全部进货成本 − 工资', reading, lesson]);
    };
    $$('#simOut [data-closeout]').forEach((button, i) => { button.onclick = () => showDay(i); });
    showDay(0);
  }

  /* ---------------- 作答本 ---------------- */
  VIEWS.answers = (v, focus) => {
    const Q = S.cards.questions, A = S.st.answers || {};
    const label = { t1: '任务一', t2: '任务二', t3: '任务三', t4: '任务四', t5: '任务五' };
    v.innerHTML = `<div class="kf-head"><div><h2>作答本</h2><p>指导书里的思考问题都在这里。写完离开输入框就会自动保存，导出时会放进笔记本和报告草稿。引用你在工具里看到的具体数字，会更有说服力。</p></div></div>
      <div class="kf-panel">${Object.entries(Q).map(([k, q]) => `<div class="kf-q" id="q-${k}"><label>${label[k.split('_')[0]]} · ${esc(q)}<small class="cnt" id="cnt-${k}"></small></label>
        <textarea class="kf-ta" data-q="${k}" ${k === 't1_statement' ? 'maxlength="200"' : ''}>${esc(A[k] || '')}</textarea></div>`).join('')}</div>`;
    $$('[data-q]', v).forEach((ta) => {
      const k = ta.dataset.q;
      const cnt = () => { $('#cnt-' + k).textContent = ta.value.length + (k === 't1_statement' ? ' / 200 字' : ' 字'); };
      cnt(); ta.oninput = cnt;
      ta.onblur = async () => {
        if ((A[k] || '') === ta.value) return;
        try { const r = await API('/api/kafei/answer', { xh: S.xh, key: k, text: ta.value }); A[k] = ta.value; S.st.answers[k] = ta.value; S.st.checklist = r.checklist; renderChecklist(); toast('已保存'); } catch (e) { toast(e.message, true); }
      };
    });
    if (focus) { const el = $(`#q-${Object.keys(Q).find((k) => k.startsWith(focus))}`); if (el) { el.scrollIntoView({ block: 'start' }); $('textarea', el).focus(); } }
  };

  /* ---------------- 自由实验（不评分） ---------------- */
  VIEWS.lab = async (v) => {
    v.innerHTML = `<div class="kf-head"><div><h2>自由实验</h2><p>这里不评分，也不记进笔记本。随便看看数据里还藏着什么规律。只用到保险箱外面的数据。</p></div><div class="kf-actions">${seriesSeg()}</div></div>
      <div class="kf-row"><div class="kf-panel"><h3>今天和 k 天前</h3><label class="kf-slider" style="grid-template-columns:auto 1fr 30px">k<input type="range" id="lk" min="1" max="28" value="1"><span id="lkv">1</span></label><div class="kf-chart" id="lagC"></div></div>
      <div class="kf-panel"><h3>${S.series === 'sales' ? '星期 × 月份的平均销量' : '每年同期叠在一起'}</h3><div class="kf-chart" id="hmC"></div></div></div>
      <div class="kf-panel"><h3>每年同期叠在一起</h3><div class="kf-chart" id="yC"></div></div>`;
    bindSeg(v, 'series', (x) => { S.series = x; openTool('lab'); });
    const viewId = S.viewId, d = await getData(S.series);
    if (viewId !== S.viewId) return;
    const vals = d.values, dates = d.dates;
    const lagc = chart($('#lagC'), {});
    const drawLag = (k) => {
      const pts = []; for (let i = k; i < vals.length; i++) if (vals[i] !== null && vals[i - k] !== null) pts.push([vals[i - k], vals[i]]);
      const card = methodGuide(); card[2] = `每个点是一对相隔 ${k} 天的观测，本图共有 ${pts.length} 对。点越靠近左下至右上的斜线，两天的观测越同步。`; renderGuide(card);
      coffeeCharts.replace(lagc, { grid: { left: 48, right: 12, top: 28, bottom: 40 }, tooltip: { formatter: (p) => `${k} 天前 ${p.value[0]} → 今天 ${p.value[1]}` }, xAxis: Object.assign({ type: 'value', scale: true, name: `${k} 天前`, nameLocation: 'middle', nameGap: 24 }, axisBase), yAxis: Object.assign({ type: 'value', scale: true, name: '今天' }, axisBase),
        series: [{ type: 'scatter', symbolSize: 3, data: pts, itemStyle: { color: k % 7 === 0 ? C.gold : C.brand, opacity: .55 } }] });
    };
    $('#lk').oninput = (e) => { $('#lkv').textContent = e.target.value; drawLag(+e.target.value); };
    drawLag(1);
    if (S.series === 'sales') {
      const g = {}; dates.forEach((dt, i) => { if (vals[i] === null) return; const w = (new Date(dt + 'T00:00:00').getDay() + 6) % 7, m = +dt.slice(5, 7) - 1; const key = w + '-' + m; (g[key] = g[key] || []).push(vals[i]); });
      const data = []; let lo = Infinity, hi = -Infinity;
      for (let w = 0; w < 7; w++) for (let m = 0; m < 12; m++) { const a = g[w + '-' + m]; const mean = a ? a.reduce((x, y) => x + y, 0) / a.length : null; if (mean !== null) { lo = Math.min(lo, mean); hi = Math.max(hi, mean); } data.push([m, w, mean === null ? null : Math.round(mean)]); }
      chart($('#hmC'), { tooltip: { formatter: (p) => `${p.value[0] + 1}月 ${WEEK[p.value[1]]}：${p.value[2]} 杯` }, grid: { left: 44, right: 70, top: 8, bottom: 28 },
        xAxis: { type: 'category', data: [...Array(12)].map((_, i) => i + 1 + '月'), axisLabel: { color: C.muted } }, yAxis: { type: 'category', data: WEEK, inverse: true, axisLabel: { color: C.muted } },
        visualMap: { min: Math.floor(lo), max: Math.ceil(hi), calculable: true, orient: 'vertical', right: 0, top: 'middle', itemHeight: 140, inRange: { color: ['#f4eadb', '#b8924a', '#2f6b55'] }, textStyle: { color: C.muted } },
        series: [{ type: 'heatmap', data, label: { show: false } }] });
    } else $('#hmC').closest('.kf-panel').hidden = true;
    const years = {}; dates.forEach((dt, i) => { if (vals[i] === null) return; const y = dt.slice(0, 4); (years[y] = years[y] || {})[dt.slice(5)] = vals[i]; });
    const md = []; for (let i = 0; i < 365; i++) { const t = new Date(2023, 0, 1 + i); md.push(String(t.getMonth() + 1).padStart(2, '0') + '-' + String(t.getDate()).padStart(2, '0')); }
    chart($('#yC'), lineOpt(md, Object.entries(years).map(([y, o], i) => ({ name: y + ' 年', type: 'line', data: md.map((k) => o[k] ?? null), showSymbol: false, lineStyle: { width: 1 }, color: PAL[i] }))));
  };

  /* ---------------- 图鉴、导出、求助 ---------------- */
  $('#btnEggs').onclick = () => {
    const got = new Set(S.st.eggs.map((e) => e.id));
    modal(`<h3>数据图鉴</h3><p>你自己在数据里发现的规律和坑。还没点亮的，说明还有东西没被你看见。</p>
      <div class="kf-eggs">${S.st.all_eggs.map((e) => { const g = S.st.eggs.find((x) => x.id === e.id); return `<div class="kf-egg ${got.has(e.id) ? 'got' : ''}"><b>${got.has(e.id) ? esc(e.name) : '？？？'}</b>${g ? `<small>${esc(g.desc)}</small>` : ''}</div>`; }).join('')}</div>
      <div class="kf-actions"><button class="kf-btn" data-close>关上</button></div>`);
  };
  $('#btnExport').onclick = (e) => { e.preventDefault(); window.location.href = withStore(`${XZ}/api/kafei/export?xh=${encodeURIComponent(S.xh)}`); toast('正在打包：笔记本、代码、数据和报告草稿'); };
  $('#btnHint').onclick = async () => {
    const task = S.curTask || 't1';
    try { const r = await API('/api/kafei/hint', { xh: S.xh, task }); say(r.lines); $('#hintInfo').textContent = r.total ? `这一项已求助 ${r.used} 次（会记录，但不扣分）` : ''; } catch (e) { toast(e.message, true); }
  };

  /* ---------------- 入场 ---------------- */
  async function enter(xh, name) {
    const st = await API('/api/kafei/start', { xuehao: xh, name });
    S.xh = st.xh; S.cards = await API('/api/kafei/cards');
    try { localStorage.setItem('kafei_xh', st.xh); } catch (e) { /* 无痕模式 */ }
    $('#gate').hidden = true; $('#app').hidden = false;
    $('#topStore').textContent = `${st.store_info.name} · ${st.store_info.place} · 主要客人：${st.store_info.guest}`;
    $('#topWho').textContent = `${st.name || ''} ${st.xh}`;
    setState(st); renderBook();
    Object.entries(st.codes || {}).forEach(([k, c]) => showCode(k, c, false));
    say(st.lines);
    if (st.fresh) sys('左边是交付清单，底部是工具腰带，所有工具一开始就都能用，顺序你自己定。每做一步，右侧“等价代码”里会出现对应的 Python。');
    else sys('欢迎回来。你之前的进度都在。');
    const first = st.checklist.find((t) => t.done < t.total);
    S.curTask = first ? first.id : 't1'; renderChecklist();
    if (S.curTask === 't5') S.series = 'bean';
    const story = $('#btnStory');
    if (story) story.href = withStore(XZ + '/shiyan/kafei/juqing?xh=' + encodeURIComponent(st.xh));
    if (new URLSearchParams(location.search).get('tool') === 'lab') {
      S.series = 'sales';
      openTool('lab');
    } else openTool(st.sim || st.future ? 'memo' : st.fresh ? 'trend' : (TOOL_OF_TASK[S.curTask] || 'trend'));
  }
  $('#gateForm').onsubmit = async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    $('#gateErr').textContent = '';
    try { await enter(String(fd.get('xh')).trim(), String(fd.get('name') || '').trim()); } catch (err) { $('#gateErr').textContent = err.message; }
  };
  try { const x = localStorage.getItem('kafei_xh'); if (x) $('#gateForm [name=xh]').value = x; } catch (e) { /* 忽略 */ }
  const qx = new URLSearchParams(location.search).get('xh');
  if (qx) enter(qx, new URLSearchParams(location.search).get('name') || '').catch((e) => { $('#gateErr').textContent = e.message; });
  else fetch(XZ + '/api/me', { credentials: 'same-origin' }).then(r => r.ok ? r.json() : {}).then(me => {
    if (me && me.xh) enter(me.xh, me.name || '').catch((e) => { $('#gateErr').textContent = e.message; });
  }).catch(() => {});

  // 只调整布局，避免重建正在编辑的表单或图表。窄屏抽屉与桌面分栏分别记住展开状态。
  const narrow = matchMedia('(max-width: 760px)'), compact = matchMedia('(max-width: 1180px)');
  const panels = { left: $('#btnTasks'), right: $('#btnSide') };
  const docked = { left: true, right: true };
  let drawer = null;
  const floating = side => side === 'left' ? narrow.matches : compact.matches;
  function updatePanels() {
    for (const [side, button] of Object.entries(panels)) {
      const open = floating(side) ? drawer === side : docked[side];
      $('#' + side).hidden = !open;
      $('#app').classList.toggle('show-' + side, open);
      button.setAttribute('aria-expanded', String(open));
      button.title = (open ? '收起' : '展开') + button.textContent;
      if (open) button.classList.remove('unread');
    }
  }
  function setPanel(side, open) {
    if (floating(side)) drawer = open ? side : null;
    else docked[side] = open;
    updatePanels();
  }
  for (const [side, button] of Object.entries(panels)) {
    button.onclick = () => setPanel(side, $('#' + side).hidden);
  }
  for (const media of [narrow, compact]) media.addEventListener('change', () => { drawer = null; updatePanels(); });
  document.addEventListener('pointerdown', e => {
    if (drawer && !e.target.closest('#' + drawer + ', .kf-switch, #modal')) setPanel(drawer, false);
  });
  document.addEventListener('keydown', e => {
    if (e.key !== 'Escape') return;
    if (!$('#modal').hidden) { $('#modal').hidden = true; return; }
    if (drawer) { panels[drawer].focus(); setPanel(drawer, false); }
  });
  updatePanels();
})();
