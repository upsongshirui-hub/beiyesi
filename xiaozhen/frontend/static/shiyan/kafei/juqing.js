/* 林晓的两周 · 剧情实验前端：视觉小说对话 + 每章一种交互小游戏 */
(() => {
  'use strict';
  const XZ = window.__XZ_BASE__ ?? '/xiaozhen';
  // 绑定打开时的门店，另一标签页换店不能串改当前账本。
  const store = new URLSearchParams(location.search).get('store');
  const storeQuery = store ? 'store=' + encodeURIComponent(store) : '';
  const withStore = url => storeQuery ? url + (url.includes('?') ? '&' : '?') + storeQuery : url;
  const $ = (s, r = document) => r.querySelector(s);
  const h = (html) => { const t = document.createElement('template'); t.innerHTML = html.trim(); return t.content.firstElementChild; };
  const API = async (p, body) => {
    const url = p.startsWith('/') && !p.startsWith(XZ + '/') ? XZ + p : p;
    const r = await fetch(withStore(url), body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {});
    const j = await r.json().catch(() => null);
    if (!r.ok || !j) throw new Error(typeof j?.detail === 'string' ? j.detail : `未能读取剧情（${r.status}），请重新打开。`);
    return j;
  };
  const PORTRAIT = { linxiao: 'linxiao', luo: 'luolaoshi', suqing: 'suqing', mia: 'mia', laogu: 'laogu' };
  const ICON = { prologue: '序', detective: '一', bet: '二', acf: '三', alpha: '四', audition: '五', vault: '六', orders: '七', memo: '八', finale: '终' };
  const ENDINGS = [['star', '门口的长队'], ['steady', '稳稳当当的两周'], ['draw', '和老办法打了个平手'], ['waste', '倒不完的牛奶'], ['queue', '等不及的客人'], ['humble', '该信老办法的时候']];
  const S = { xh: null, view: null, dialogue: [], line: 0 };
  const C = { brand: '#2f6b55', gold: '#b8924a', copper: '#85592c', blue: '#3d5a78', red: '#b5473a', muted: '#9aa59e', line: '#dfe4da' };

  // 同一场景可回看原话；学生交单之后，立即展示反馈和下一项操作。
  function say(lines, done) {
    if (lines.length) {
      const first = S.dialogue.length;
      S.dialogue.push(...lines);
      showLine(first + (lines[0].who === 'narr' && lines[1]?.name ? 1 : 0));
    }
    if (done) done();
  }
  function showLine(index) {
    const l = S.dialogue[index];
    if (!l) return;
    S.line = index;
    const p = $('#portrait');
    p.classList.toggle('narr', !l.who || l.who === 'narr');
    if (l.who && PORTRAIT[l.who]) p.style.backgroundImage = `url(${XZ}/static/assets/placeholder-portrait.svg)`;
    $('#who').textContent = l.name || '现场';
    if (l.title) {
      const title = document.createElement('small');
      title.textContent = l.title;
      $('#who').append(title);
    }
    $('#text').classList.toggle('narr', !l.name);
    $('#text').textContent = l.text;
    $('#dialogNav').hidden = S.dialogue.length < 2;
    $('#lineNumber').textContent = `${index + 1} / ${S.dialogue.length}`;
    $('#prevLine').disabled = index === 0;
    $('#nextLine').disabled = index === S.dialogue.length - 1;
  }
  $('#prevLine').onclick = () => showLine(S.line - 1);
  $('#nextLine').onclick = () => showLine(S.line + 1);

  function toast(t) { const el = $('#toast'); el.textContent = t; el.classList.add('on'); clearTimeout(S.tt); S.tt = setTimeout(() => el.classList.remove('on'), 2200); }
  const chart = coffeeCharts.create;
  function confetti(host) {
    const cols = [C.gold, C.brand, '#e8c860', '#c84a3a', '#8fb4f0'];
    for (let k = 0; k < 40; k++) {
      const d = h(`<i class="jq-confetti"></i>`); d.style.left = Math.random() * 100 + '%'; d.style.background = cols[k % 5];
      d.style.animationDelay = Math.random() * .8 + 's'; host.appendChild(d); setTimeout(() => d.remove(), 3500);
    }
  }

  // ------------------------------------------------------------ 章节框架
  function renderMap(v) {
    $('#chMap').innerHTML = v.chapters.map(c => `<li class="${c.done ? 'done' : ''} ${c.id === v.chapter ? 'cur' : ''}" title="${c.title}">${ICON[c.id]}</li>`).join('');
    const sc = Object.values(v.scores || {});
    $('#topScore').textContent = sc.length ? `已完成 ${sc.length} 关` : '';
  }
  const METHODS = {
    prologue: ['交班小票 · 周内均值', '同一星期几的日均销量 = 该日总销量 ÷ 该日出现次数', '翻看上半年封账前的一周，再用七根柱子估计典型一周。提交后用全部训练和验证日的周均值核对形状。'],
    detective: ['查证异常 · 按段核账', '偏离率 = (选段日均 ÷ 全期日均 − 1) × 100%', '对照收银流水、活动登记与天气记录。假日与销量同时变动只是一条线索，选区需结合客群解释。'],
    bet: ['周五到周六 · 两种订法', '固定杯数：周五实售 + 历史平均杯差\n固定比例：周五实售 × 历史周六总量 ÷ 历史周五总量', '先用 2023–2024 年的成对小票定规则，再用另一批周六比较平均绝对误差（MAE）。'],
    acf: ['隔几天的忙闲最相似', 'rₖ = Σ(yₜ−ȳ)(yₜ₋ₖ−ȳ) ÷ Σ(yₜ−ȳ)²', '这里的相似度叫自相关系数。k 是两张小票相隔的天数。比较候选读数，选一个更有依据的参照日。'],
    alpha: ['给最近一天的流水定权重', 'ℓₜ = αyₜ + (1−α)ℓₜ₋₁', 'α 是当天销量的权重。每隔 14 天吸收新流水，更新水平后预测下一段；同一起点的多步预测相等。'],
    audition: ['历史核账 · 比较预测办法', 'MAE = Σ|实绩−预测| / n\nRMSE = √[Σ(实绩−预测)² / n]', '用同一批 2025 年上半年验证日作滚动比较。平均绝对误差（MAE）表示平均相差几杯。均方根误差（RMSE）给大错更高权重。两者都是越低越好。'],
    vault: ['封存信心 · 测试期', 'Brier = (p − o)²', 'p 是核账前认为所选方法误差会更小的概率。测试期误差（RMSE）严格低于照上周同日时 o=1，平手或落后时 o=0。'],
    orders: ['经营试算 · 逐日备货', '售出 = min(情景需求, 备货杯份, 人数 × 人均产能)\n经营利润 = 饮品销售收入 − 鲜奶与水果合计成本 − 排班工资', '分别按偏淡、预计或偏旺的来客量试算。偏淡与偏旺的数量来自过去测试期偏差的第 10 和第 90 百分位。供应商按订货杯份统一计价，当晚报废的原料已计入订货成本。'],
    memo: ['墙上便签 · 交给早班', '交班内容 = 怎么备 + 哪天要留意 + 何时复核', '林晓需要能在开门前执行的安排。选择和自己门店及签单决策相符的三句话。'],
    finale: ['营业对账 · 已结账', '实收 = 售价 × 实售杯数\n经营利润 = 实收 − 鲜奶与水果合计成本 − 排班工资', '点开一个营业日，查看鲜奶、水果的到货量和报废量。报废金额已经包含在当日订货成本里。'],
  };
  $('#methodToggle').onclick = e => {
    const enabled = $('#scene').classList.toggle('reading-method');
    e.currentTarget.setAttribute('aria-pressed',enabled); e.currentTarget.textContent=enabled?'收起随手查':'打开随手查';
  };
  function note(text) { $('#methodReadout').textContent = text; }
  function ingredients(cups) {
    const store = S.view.store_info;
    return `鲜奶 ${(cups * store.milk_ml / 1000).toFixed(2)} 升、水果 ${(cups * store.fruit_g / 1000).toFixed(3)} 公斤`;
  }
  function handoverCard(record) {
    const card = h('<details class="jq-handover"><summary></summary><p></p><dl></dl><small></small></details>');
    card.querySelector('summary').textContent = record.title;
    card.querySelector('p').textContent = '“' + record.letter + '”';
    for (const group of record.groups) {
      const item = h('<div><dt></dt><dd></dd></div>');
      item.querySelector('dt').textContent = group.label + ' · ' + group.days + ' 天';
      item.querySelector('dd').textContent = '日均 ' + group.mean + ' 杯，零销量 ' + group.zero + ' 天';
      card.querySelector('dl').append(item);
    }
    card.querySelector('small').textContent = record.period + ' 收银记录。各组为历史实售均值，供签单时比较。';
    return card;
  }
  function showMethod(ch, view) {
    const [name, formula, explain] = METHODS[ch];
    $('#methodStore').textContent = view.store_info.name + ' · 值班手册';
    $('#methodName').textContent = name;
    $('#methodFormula').textContent = formula;
    $('#methodExplain').textContent = explain;
    note(view.store_info.guest + '是这家店的主要客人。');
  }
  async function go(ch) {
    coffeeCharts.clear();
    const d = await API(`/api/kafei/story/chapter?xh=${S.xh}&ch=${ch}`);
    S.view = d.view; renderMap(d.view); showMethod(ch, d.view);
    const play = $('#play'); play.innerHTML = ''; play.style.animation = 'none'; void play.offsetWidth; play.style.animation = '';
    S.dialogue = [];
    $('#dialogNav').hidden = true;
    $('#who').textContent = '';
    $('#text').textContent = '';
    $('#portrait').classList.add('narr');
    $('#scene').scrollTop = 0;
    if (ch === 'finale') { $('#chTitle').textContent = '终章 · 两周之后'; return renderFinale(d); }
    $('#chTitle').innerHTML = `${d.title}`;
    RENDER[ch](d, play);
    say(d.lines || []);
  }
  async function submit(ch, ans) {
    const r = await API('/api/kafei/story/answer', { xh: S.xh, ch, ans });
    S.view = r.view; renderMap(r.view);
    return r;
  }
  function nextBtn(play, label, to) {
    const b = h(`<div class="jq-actions"><button class="jq-btn primary">${label} ▸</button></div>`);
    const button = b.querySelector('button');
    button.onclick = async () => {
      button.disabled = true;
      try { await go(to); }
      catch (error) { button.disabled = false; toast(error.message); }
    };
    play.appendChild(b);
    b.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }

  // ------------------------------------------------------------ 各章
  const RENDER = {
    // 序章：拖柱子画周曲线
    prologue(d, play) {
      const max = d.mean * 1.9;
      const box = h(`<div class="jq-card"><div class="jq-tip">上下拖动每根柱子，画出你心中“每周七天的生意高低”。不用精确，形状对就好。</div><div class="jq-bars"></div>
        <div class="jq-actions"><button class="jq-btn primary" id="pSub">就是这样！</button></div></div>`);
      const bars = box.querySelector('.jq-bars'); const vals = Array(7).fill(d.mean);
      const slip = h('<div class="jq-slip"><label>交班夹 · 上半年封账小票 <select></select></label><output></output></div>');
      box.prepend(slip);
      const handover = handoverCard(d.handover);
      handover.open = true;
      box.prepend(handover);
      const slips = slip.querySelector('select');
      slips.innerHTML = d.slips.map((s,i) => `<option value="${i}">${s.date} · ${s.week}</option>`).join('');
      function compare() {
        const s = d.slips[+slips.value], i = d.week.indexOf(s.week);
        slip.querySelector('output').textContent = '收银实售 ' + s.sales + ' 杯';
        note(`${s.date} ${s.week}结账 ${s.sales} 杯。你的典型${s.week}估计为 ${Math.round(vals[i])} 杯；训练及验证日整体日均 ${d.mean} 杯。`);
      }
      slips.onchange = compare;
      compare();
      d.week.forEach((w, i) => {
        const el = h(`<div class="jq-bar"><div class="jq-barwrap"><div class="col"></div><div class="truth" hidden></div></div><b>${w}</b></div>`);
        const col = el.querySelector('.col'), wrap = el.querySelector('.jq-barwrap');
        const set = () => { col.style.height = (vals[i] / max * 100) + '%'; col.setAttribute('aria-valuenow', Math.round(vals[i])); };
        col.tabIndex = 0; col.setAttribute('role','slider'); col.setAttribute('aria-label', w + '估计杯数');
        col.setAttribute('aria-valuemin', 0); col.setAttribute('aria-valuemax', Math.round(max)); set();
        const selectDay = () => { slips.value = d.slips.findIndex(s => s.week === w); compare(); };
        col.onkeydown = e => { if (['ArrowUp','ArrowDown'].includes(e.key)) { e.preventDefault(); vals[i] = Math.max(0, Math.min(max, vals[i] + (e.key === 'ArrowUp' ? 5 : -5))); set(); selectDay(); } };
        col.addEventListener('pointerdown', (e) => {
          col.setPointerCapture(e.pointerId);
          const mv = (ev) => { const r = wrap.getBoundingClientRect(); vals[i] = Math.max(max * .04, Math.min(max, (r.bottom - ev.clientY) / r.height * max)); set(); selectDay(); };
          col.onpointermove = mv; col.onpointerup = () => { col.onpointermove = null; };
        });
        bars.appendChild(el);
      });
      box.querySelector('#pSub').onclick = async (e) => {
        e.target.disabled = true;
        const r = await submit('prologue', { bars: vals });
        bars.inert = true;
        note(`你与历史周均曲线的相关系数 r = ${r.corr}。本店七天的真实均值为 ${r.truth.join('、')} 杯（周一至周日）。`);
        bars.querySelectorAll('.truth').forEach((t, i) => {
          t.hidden = false; t.dataset.v = r.truth[i];
          const scale = Math.max(...vals) / Math.max(...r.truth);
          setTimeout(() => t.style.bottom = Math.min(98, r.truth[i] * scale / max * 100) + '%', 80 * i);
        });
        box.querySelector('.jq-tip').innerHTML = `绿线是真实的周内形状（已按你的柱子高度缩放）。形状相似度 <b>${Math.round(r.corr * 100)}%</b>`;
        say(r.lines, () => nextBtn(play, '翻开账本', 'detective'));
      };
      play.appendChild(box);
    },

    // 第一章：框选异常段 + 选原因
    detective(d, play) {
      const box = h(`<div class="jq-card"><h3>这两段流水，明年还能照抄吗？</h3><p>打开两份交班记录，查看当时的流水，再从下方选出各自的原因。也可以在走势图上自己圈一段。</p>
        <div class="jq-rule-choices ledger-clues"></div>
        <div class="jq-chart" style="height:295px"></div>
        <div class="jq-ledger"><label>起日 <input type="date" id="from"></label><label>止日 <input type="date" id="until"></label>
        <button type="button" class="jq-btn" id="inspect">调阅这段登记</button></div><div class="jq-brush-legend"></div>
        <details class="jq-receipts" hidden><summary>逐日流水与假日登记</summary><table class="jq-alt"><thead><tr><th>营业日</th><th>实售</th><th>同星期通常卖</th><th>假日</th></tr></thead><tbody></tbody></table></details>
        <div class="jq-actions"><button class="jq-btn primary" disabled>交给林晓看</button></div></div>`);
      play.appendChild(box);
      let boxes = [];
      let locked = false;
      const c = chart(box.querySelector('.jq-chart'), {
        grid: { left: 46, right: 16, top: 30, bottom: 50 }, tooltip: { trigger: 'axis' },
        xAxis: { type: 'category', data: d.dates, axisLabel: { color: C.muted } }, yAxis: { type: 'value', axisLabel: { color: C.muted }, splitLine: { lineStyle: { color: C.line } } },
        dataZoom: [{ type: 'slider', height: 18, bottom: 8 }],
        brush: { toolbox: ['lineX', 'clear'], xAxisIndex: 0, brushStyle: { color: 'rgba(184,146,74,.22)', borderColor: C.gold } },
        toolbox: { right: 10, feature: { brush: { title: { lineX: '框选', clear: '清空' } } } },
        series: [{ type: 'line', data: d.values, showSymbol: false, lineStyle: { width: 1, color: C.brand }, areaStyle: { color: 'rgba(47,107,85,.08)' } }],
      });
      c.dispatchAction({ type: 'takeGlobalCursor', key: 'brush', brushOption: { brushType: 'lineX', brushMode: 'multiple' } });
      const legend = box.querySelector('.jq-brush-legend'), btn = box.querySelector('.jq-actions button');
      const opts = d.options.map(o => `<option value="${o.id}">${o.name}</option>`).join('');
      const from = box.querySelector('#from'), until = box.querySelector('#until');
      for (const el of [from, until]) { el.min = d.dates[0]; el.max = d.dates.at(-1); }
      from.value = d.dates[0]; until.value = d.dates[6];
      const week = ['周日','周一','周二','周三','周四','周五','周六'];
      const weekday = d.dates.map(date => new Date(date+'T00:00:00Z').getUTCDay());
      const typical = week.map((_,k) => {
        const matching = d.values.filter((v,i) => weekday[i]===k);
        return matching.reduce((sum,v)=>sum+v,0)/matching.length;
      });
      function inspect(item) {
        const a = d.dates.indexOf(item.start), b = d.dates.indexOf(item.end);
        if (a < 0 || b <= a) return;
        const n = b - a + 1, sum = xs => xs.slice(a,b + 1).reduce((x,y) => x+y,0);
        const mean = sum(d.values)/n, usual = d.values.reduce((x,y)=>x+y,0)/d.values.length;
        const wet = d.evidence.weather.slice(a,b+1).filter(w => !['晴','多云'].includes(w)).length;
        const same = weekday.slice(a,b+1).reduce((total,k)=>total+typical[k],0)/n;
        note(`${item.start} 至 ${item.end} 共 ${n} 天，实售日均 ${mean.toFixed(1)} 杯。按相同星期组成，平常约 ${same.toFixed(1)} 杯。全期日均 ${usual.toFixed(1)} 杯，选段偏离全期 ${((mean/usual-1)*100).toFixed(1)}%。假日 ${sum(d.evidence.holiday)} 天，活动 ${sum(d.evidence.promo)} 天，雨雪或台风 ${wet} 天。`);
        const receipts = box.querySelector('.jq-receipts');
        receipts.hidden=false; receipts.open=true;
        receipts.querySelector('tbody').innerHTML=d.dates.slice(a,b+1).map((date,j)=>{
          const i=a+j, k=weekday[i];
          return `<tr><td>${date} ${week[k]}</td><td>${d.values[i]} 杯</td><td>${typical[k].toFixed(1)} 杯</td><td>${d.evidence.holiday[i]?'假日':'—'}</td></tr>`;
        }).join('');
      }
      function syncChart() {
        c.dispatchAction({type:'brush', areas:boxes.map(b => ({brushType:'lineX',xAxisIndex:0,coordRange:[d.dates.indexOf(b.start),d.dates.indexOf(b.end)]}))});
      }
      box.querySelector('#inspect').onclick = () => {
        const a=d.dates.indexOf(from.value), b=d.dates.indexOf(until.value);
        if (a<0 || b<=a) return toast('请选择账期内连续两天或更长的时段');
        if (boxes.some(i=>i.start===from.value && i.end===until.value)) return toast('这段已登记');
        const item={start:from.value,end:until.value,label:''}; boxes.push(item);
        syncChart(); renderBoxes(); inspect(item);
      };
      for(const clue of d.clues) {
        const button=h(`<button class="jq-rule" type="button"><strong>${clue.name}</strong><span>${clue.text}</span><span>查 ${clue.start} 至 ${clue.end}</span></button>`);
        box.querySelector('.ledger-clues').append(button);
        button.onclick=()=>{
          if(locked) return;
          from.value=clue.start; until.value=clue.end;
          const known=boxes.find(b=>b.start===clue.start && b.end===clue.end);
          if(known) inspect(known); else box.querySelector('#inspect').click();
          const i=boxes.findIndex(b=>b.start===clue.start && b.end===clue.end);
          legend.children[i]?.querySelector('select')?.focus({preventScroll:true});
        };
      }
      c.on('brushEnd', (p) => {
        if (locked) return;
        const previous = boxes;
        boxes = (p.areas || []).map(area => {
          const [s, e] = area.coordRange;
          const start = d.dates[Math.max(0, s)], end = d.dates[Math.min(d.dates.length - 1, e)];
          const match = previous.find(b => b.start === start && b.end === end);
          return { start, end, label: match?.label || '' };
        });
        renderBoxes();
        if (boxes.length) inspect(boxes.at(-1));
      });
      function renderBoxes() {
        legend.innerHTML = '';
        boxes.forEach((b, i) => {
          const it = h(`<div class="jq-box-item">${b.start} → ${b.end}<select aria-label="事件原因"><option value="">原因？</option>${opts}</select><button class="ledger-look">查登记</button><button class="ledger-remove">移除</button></div>`);
          it.querySelector('select').value = b.label;
          it.querySelector('select').onchange = (e) => { b.label = e.target.value; inspect(b); check(); };
          it.querySelector('.ledger-look').onclick=()=>inspect(b);
          it.querySelector('.ledger-remove').onclick=()=>{boxes.splice(i,1);syncChart();renderBoxes();};
          legend.appendChild(it);
        });
        check();
      }
      const check = () => { btn.disabled = locked || boxes.length < d.need || boxes.some(b => !b.label); };
      btn.onclick = async () => {
        if (locked || btn.disabled) return;
        locked = true;
        check();
        const graph = box.querySelector('.jq-chart');
        graph.inert = legend.inert = box.querySelector('.jq-ledger').inert = true;
        btn.textContent = '正在核对账本…';
        let r;
        try {
          r = await submit('detective', { boxes });
        } catch {
          locked = false;
          graph.inert = legend.inert = box.querySelector('.jq-ledger').inert = false;
          btn.textContent = '重新提交';
          toast('提交失败，选区和原因已保留，请重试。');
          check();
          return;
        }
        btn.textContent = '已核对';
        legend.inert = false;
        legend.innerHTML = r.found.map(f => `<div class="jq-box-item">${f.hit ? '✅' : '❔'} ${f.start} → ${f.end}
          ${f.hit ? `是「${f.hit}」` : '没有对应的事件'}　<span class="jq-badge ${f.dev < 0 ? 'bad' : ''}">比平时 ${f.dev > 0 ? '+' : ''}${f.dev}%</span>
          ${f.hit ? (f.label_ok ? '<span class="jq-badge">原因猜对</span>' : '<span class="jq-badge gold">原因没猜中</span>') : ''}</div>`).join('');
        legend.appendChild(h(`<div class="jq-tip" style="width:100%">这家店真实发生过的事件：${r.events.map(e => `<span class="jq-badge gold">${e}</span>`).join('')}</div>`));
        say(r.lines, () => nextBtn(play, '去算周六该备多少', 'bet'));
      };
    },

    // 用真实的周五流水算周六，再核对整批历史小票。
    bet(d, play) {
      const record = d.case;
      const labels = { add: '每次调整固定杯数', mul: '按周五销量的固定比例备' };
      const shift = record.change < 0 ? '减' : '加';
      const box = h(`<div class="jq-card"><h3>周五收了 ${record.fri} 杯，明天该备多少？</h3>
        <p>林晓拿出 ${record.date} 这个周六的小票。先用当时已知的周五销量试算两种办法。</p>
        <table class="jq-alt"><thead><tr><th>用来定规则的旧账</th><th>连续周五、六</th><th>周五均值</th><th>周六均值</th></tr></thead>
        <tbody>${record.examples.map(e=>`<tr><td>${e.year} 年</td><td>${e.n} 对</td><td>${e.fri} 杯</td><td>${e.sat} 杯</td></tr>`).join('')}</tbody></table>
        <p>两年小票合起来，周六平均比周五${record.change<0?'少':'多'} ${Math.abs(record.change)} 杯，约为周五的 ${(record.factor*100).toFixed(1)}%。</p>
        <div class="jq-rule-choices"></div>
        <p>再核对 2025 年上半年的 ${record.n} 个周六。按固定杯数，平均相差 <b>${record.mae.add} 杯</b>；按比例，平均相差 <b>${record.mae.mul} 杯</b>。哪种办法更适合写进这家店的周六交班簿？</p>
        <div class="jq-actions"><button class="jq-btn primary" disabled>签下判断，核对小票</button></div><output class="jq-check-result"></output></div>`);
      play.appendChild(box);
      let selected = '';
      const confirm = box.querySelector('.primary');
      const choices = box.querySelector('.jq-rule-choices');
      const equations = {
        add: `${record.fri} ${shift} ${Math.abs(record.change)} ≈ ${record.forecasts.add} 杯`,
        mul: `${record.fri} × ${record.factor} ≈ ${record.forecasts.mul} 杯`,
      };
      for (const id of ['add','mul']) {
        const b = h(`<button class="jq-rule" type="button" data-rule="${id}" aria-pressed="false"><strong>${labels[id]}</strong><span>${equations[id]}</span></button>`);
        choices.append(b);
        b.onclick = () => {
          selected=id; confirm.disabled=false;
          for (const option of choices.children) option.setAttribute('aria-pressed', String(option===b));
          note(`${labels[id]}：${equations[id]}。若算出负数，按 0 杯备。另一批 ${record.n} 个周六，按这个规则平均相差 ${record.mae[id]} 杯。你可以换一种比较。`);
        };
      }
      note('点选一种订法看算式。两个历史误差都以杯计，无论多估或少估，都按相差杯数计算。');
      confirm.onclick = async () => {
        confirm.disabled=true; choices.inert=true;
        try {
          const r = await submit('bet',{rule:selected});
          const feedback = `${record.date} 实售 ${record.sat} 杯。你选“${labels[selected]}”，预计 ${record.forecasts[selected]} 杯，差 ${Math.abs(record.sat-record.forecasts[selected]).toFixed(1)} 杯。${r.correct?'整批周六核算也支持这个判断。':'整批周六的小票显示，另一种办法平均误差更小。'}`;
          box.querySelector('output').textContent=feedback; note(feedback);
          box.append(h(`<details><summary>继续看完整账本的七天季节分解</summary><p>把整段日销量拆成趋势和星期效应，加性分解的周六效应是 ${r.saturday_offset} 杯。${r.saturday_factor===null?'本店有零销量日，乘性分解要求日销量全部大于零。':'乘性分解的周六系数是 '+r.saturday_factor+'。'} 这里以每天的趋势水平为参照。上面的交班决定使用周五实售作参照，按上半年周六误差评分。</p></details>`));
          say(r.lines,()=>nextBtn(play,'去翻其他日子的小票','acf'));
        } catch(e) { confirm.disabled=false; choices.inert=false; toast(e.message); }
      };
    },

    acf(d, play) {
      const box = h(`<div class="jq-card"><h3>估今天的销量，先翻几天前的账？</h3><p>三张参照单都来自本店。相似度越接近 1，过去两天的忙闲越同步；接近 0，说明从一边较难推断另一边。</p>
        <div class="jq-rule-choices"></div><div class="jq-actions"><button class="jq-btn primary" disabled>记下参照日</button></div>
        <details><summary>看这些读数从哪来</summary><label>翻看记录 <select></select></label><div class="jq-chart"></div><p class="series-guide"></p></details>
        <output class="jq-check-result"></output></div>`);
      play.appendChild(box);
      const sales=d.cards.find(c=>c.id==='sales'), choices=box.querySelector('.jq-rule-choices'), confirm=box.querySelector('.primary');
      let lag=0;
      for (const k of d.lags) {
        const b=h(`<button class="jq-rule" type="button" data-lag="${k}" aria-pressed="false"><strong>翻 ${k} 天前的小票</strong><span>本店销量相似度 ${sales.acf[k]}</span></button>`);
        choices.append(b);
        b.onclick=()=>{
          lag=k; confirm.disabled=false;
          for(const option of choices.children) option.setAttribute('aria-pressed',String(option===b));
          note(`相隔 ${k} 天时，本店销量相似度为 ${sales.acf[k]}。三个候选读数分别是 ${d.lags.map(i=>i+' 天 '+sales.acf[i]).join('、')}。挑读数最高的参照日。`);
        };
      }
      const select=box.querySelector('select'), details=box.querySelector('details');
      for(const card of d.cards) select.add(new Option(card.name,card.id));
      const guides={sales:'每隔七天看一次，看看同一星期几是否反复出现峰值。',diff:'先算每天比昨天多卖或少卖几杯，再比较这些变化是否同步。',bean:'豆价往往和前一天接近。曲线缓慢下降与每隔七天出现一个峰不同。',noise:'这份对照记录用独立抽样产生。单个读数偶尔较高，重复的峰才值得回头核账。'};
      let graph=null;
      const plot=()=>{
        if(!details.open) return;
        const card=d.cards.find(c=>c.id===select.value);
        const options={grid:{left:45,right:18,top:20,bottom:35},tooltip:{trigger:'axis'},
          xAxis:{type:'category',name:'天',data:card.acf.slice(1).map((_,i)=>i+1)},yAxis:{min:-1,max:1},
          series:[{type:'bar',data:card.acf.slice(1).map((v,i)=>({value:v,itemStyle:{color:(i+1)%7===0?C.copper:C.brand}}))}]};
        if(!graph) graph=chart(box.querySelector('.jq-chart'),options); else graph.setOption(options,true);
        box.querySelector('.series-guide').textContent=guides[card.id];
      };
      details.ontoggle=plot;select.onchange=plot;
      confirm.onclick=async()=>{
        confirm.disabled=true;choices.inert=true;
        try {
          const result=await submit('acf',{lag});
          const feedback=`你选隔 ${lag} 天。门店近两年半记录中，隔 ${result.best} 天的销量在三者中最同步，相似度 ${sales.acf[result.best]}。下一步用真实误差检验参照日。`;
          box.querySelector('output').textContent=feedback;note(feedback);
          say(result.lines,()=>nextBtn(play,'看最近一天的流水该占几成','alpha'));
        } catch(e) {confirm.disabled=false;choices.inert=false;toast(e.message);}
      };
    },

    // 第四章：α 调音台（实时）
    alpha(d, play) {
      let tries = 0, a = .3;
      const box = h(`<div class="jq-card"><div class="jq-mixer">
        <div class="jq-knob"><small>最近一天的销量权重</small><div class="val">30%</div><input aria-label="最近一天的销量权重" type="range" min="0.02" max="0.98" step="0.02" value="0.3">
          <div class="jq-meter"><i></i></div><small>历史误差越小，指针越靠左</small><div class="jq-tries"></div>
          <div class="jq-actions"><button class="jq-btn primary">保留这个权重</button></div></div>
        <div><div class="jq-chart" style="height:290px"></div></div></div></div>`);
      play.appendChild(box);
      const rng = d.curve.map(c => c.RMSE), lo = Math.min(...rng), hi = Math.max(...rng);
      const c = chart(box.querySelector('.jq-chart'), {
        legend: { top: 0, data: ['上半年实售', '按近期流水估计'] }, grid: { left: 42, right: 12, top: 30, bottom: 30 }, tooltip: { trigger: 'axis' },
        xAxis: { type: 'category', data: d.dates, axisLabel: { color: C.muted } }, yAxis: { type: 'value', scale: true, splitLine: { lineStyle: { color: C.line } } },
        series: [{ name: '上半年实售', type: 'line', data: d.actual, showSymbol: false, lineStyle: { color: C.muted, width: 1 } },
          { name: '按近期流水估计', type: 'line', data: [], showSymbol: false, lineStyle: { color: C.copper, width: 2.2 } }],
      });
      const knob = box.querySelector('input'), val = box.querySelector('.val'), meter = box.querySelector('.jq-meter i');
      let timer = null, revision = 0;
      function weights() {
        a = +knob.value;
        val.textContent = `${Math.round(a*100)}%`;
        const matched = d.curve.find(x => x.alpha === a);
        const [first, second] = d.first_sales;
        note(`训练首日实售 ${first} 杯，以此初始化水平。次日实售 ${second} 杯，更新水平 = ${a.toFixed(2)} × ${second} + ${(1-a).toFixed(2)} × ${first} = ${(a*second + (1-a)*first).toFixed(1)} 杯。\n用同一权重滚动验证，RMSE ${matched.RMSE} 杯；照上周同日 ${d.snaive} 杯。`);
      }
      weights();
      const upd = async () => {
        const request = revision;
        const r = await API(`/api/kafei/story/ses?xh=${S.xh}&alpha=${a}`);
        if (request !== revision || knob.disabled || !box.isConnected) return;
        tries++;
        c.setOption({ series: [{}, { data: r.pred }] });
        meter.style.left = `calc(${(r.rmse - lo) / (hi - lo || 1) * 100}% - 2px)`;
        box.querySelector('.jq-tries').textContent = `当前误差 ${r.rmse.toFixed(1)} 杯 · 已尝试 ${tries} 次 · 林晓的老办法（Seasonal Naive）是 ${d.snaive} 杯`;
      };
      knob.oninput = () => { revision++; weights(); clearTimeout(timer); timer = setTimeout(upd, 120); };
      upd();
      box.querySelector('button').onclick = async (e) => {
        e.target.disabled = true; knob.disabled = true;
        const r = await submit('alpha', { alpha: a, tries });
        box.querySelector('.jq-tries').innerHTML = `最低误差 ${r.bestv} 杯（最近一天占 ${Math.round(r.best*100)}%）· 你的误差 ${r.mine} 杯（占 ${Math.round(a*100)}%）`;
        say(r.lines, () => nextBtn(play, '用上半年小票比较订法', 'audition'));
      };
    },

    // 第五章：回看历史销量，签用一种预测方法
    audition(d, play) {
      const picks = new Set();
      const last = d.history.at(-1), sameDay = d.history[0];
      const mean = d.history.reduce((sum,v) => sum+v,0)/7;
      const recipes = {
        naive: ['ŷₜ₊ₕ = yₜ', `12 月 31 日实售 ${last} 杯，第一轮向后 14 天每天预测 ${last} 杯。`],
        snaive: ['ŷₜ₊ₕ = 最近一周相同星期几的实售', `1 月 1 日是周三，上周三实售 ${sameDay} 杯。第一轮的两个周三都预测 ${sameDay} 杯。`],
        ma: ['ŷₜ₊ₕ = 最近 7 天实售之和 ÷ 7', `历史七日为 ${d.history.join('、')} 杯，第一轮每天预测 ${mean.toFixed(1)} 杯。`],
        ses: ['ŷₜ₊ₕ = ℓₜ，ℓₜ = αyₜ + (1−α)ℓₜ₋₁', '沿用上一章选定的权重。每个预测起点有一个更新后的水平，往后 14 天共享该水平。'],
        holt: ['ŷₜ₊ₕ = ℓₜ + h × bₜ', '水平加上趋势。h 是往前看的天数，b 是每日趋势，周六不会有单独的季节项。'],
        hw_add: ['ŷₜ₊ₕ = ℓₜ + h × bₜ + S同星期', '以杯数记录星期效应，每次周末都加上相应的季节差额。'],
        hw_mul: ['ŷₜ₊ₕ = (ℓₜ + h × bₜ) × S同星期', '以倍数记录星期效应。销量水平越高，相同季节系数带来的杯差越大。训练期销量须全部大于零。'],
      };
      const box = h(`<div class="jq-card"><div class="jq-tip">挑最多 ${d.slots} 种订法，拿同一批上半年收银小票核对。可以把林晓的“照上周同日”放进来作比较。</div><div class="jq-cast"></div>
        <div class="jq-chart" style="height:280px" hidden></div><div class="jq-actions"><button class="jq-btn primary" disabled>核对这几种办法</button></div></div>`);
      play.appendChild(box);
      const cast = box.querySelector('.jq-cast'), btn = box.querySelector('button'), tip = box.querySelector('.jq-tip');
      d.cast.forEach(a => {
        const el = h(`<button type="button" class="jq-actor" data-id="${a.id}"><b>${a.name}</b><small>${a.tag}</small><div class="rmse"></div></button>`);
        el.onclick = () => {
          if (S.aud === 'main') return chooseMain(a.id, el);
          if (S.aud) return;
          if (picks.has(a.id)) picks.delete(a.id); else if (picks.size < d.slots) picks.add(a.id); else toast(`最多 ${d.slots} 位`);
          $('#methodFormula').textContent = recipes[a.id][0];
          note(recipes[a.id][1] + '\n待核对：' + ([...picks].map(id => d.cast.find(c => c.id === id).name).join('、') || '尚未选模型'));
          el.classList.toggle('on', picks.has(a.id)); btn.disabled = !picks.size;
        };
        cast.appendChild(el);
      });
      S.aud = null;
      btn.onclick = async () => {
        btn.disabled = true; S.aud = 'shows';
        const r = await submit('audition', { picks: [...picks] });
        const ok = r.shows.filter(s => s.ok);
        if (!ok.length) {
          S.aud = null; btn.disabled = false;
          tip.textContent = '所选模型不能拟合这份序列。换一个候选再试。';
          note(r.shows.map(s=>s.msg).join(' ')); say(r.lines); return;
        }
        const best = Math.min(...ok.map(s => s.rmse));
        $('#methodFormula').textContent = METHODS.audition[1];
        note(ok.map(s => `${s.name} · RMSE ${s.rmse} 杯，MAE ${s.mae} 杯，周末 MAE ${s.weekend} 杯。`).join('\n'));
        cast.querySelectorAll('.jq-actor').forEach(el => {
          const s = r.shows.find(x => x.id === el.dataset.id);
          if (!s) { el.style.display = 'none'; return; }
          el.querySelector('.rmse').innerHTML = s.ok ? `RMSE <b>${s.rmse}</b> 杯<br><small>MAE · 工作日 ${s.weekday} / 周末 ${s.weekend}</small>` : '<span class="jq-badge bad">无法用于本店流水</span>';
          if (!s.ok) el.classList.add('fail');
          if (s.ok && s.rmse === best) el.appendChild(h('<span class="star">★</span>'));
        });
        if (ok.length) {
          const cel = box.querySelector('.jq-chart'); cel.hidden = false;
          const ledger = h('<div class="jq-slip"><label>翻查验证期小票 <select></select></label><output></output></div>');
          cel.after(ledger);
          const select = ledger.querySelector('select');
          ok[0].dates.forEach((date,i) => select.add(new Option(date, i)));
          const inspect = () => {
            const i = Number(select.value), actual = ok[0].actual[i];
            ledger.querySelector('output').textContent = '实售 ' + actual + ' 杯';
            note(ok.map(s => {
              const error = actual - s.pred[i];
              return `${s.name} 报 ${s.pred[i]} 杯，${error>=0?'低估':'高估'} ${Math.abs(error).toFixed(1)} 杯；验证期整体 RMSE ${s.rmse} 杯。`;
            }).join('\n'));
          };
          select.onchange = inspect; inspect();
          const cols = [C.copper, C.blue, C.gold];
          chart(cel, { legend: { top: 0 }, grid: { left: 42, right: 12, top: 30, bottom: 30 }, tooltip: { trigger: 'axis' },
            xAxis: { type: 'category', data: ok[0].dates.slice(0, 70) }, yAxis: { type: 'value', scale: true, splitLine: { lineStyle: { color: C.line } } },
            series: [{ name: '真实销量', type: 'line', data: ok[0].actual.slice(0, 70), showSymbol: false, lineStyle: { color: C.muted, width: 1.5 } },
              ...ok.map((s, k) => ({ name: s.name, type: 'line', data: s.pred.slice(0, 70), showSymbol: false, lineStyle: { color: cols[k], width: 2 } }))] });
        }
        S.aud = 'main';
        tip.innerHTML = '账核完了。对照误差杯数和周末的表现，<b>点选一种办法</b>，记入交班簿。';
        say(r.lines);
      };
      async function chooseMain(id, el) {
        if (el.classList.contains('fail') || el.style.display === 'none') return toast('这种方法无法用于本店流水');
        S.aud = 'done';
        note(`已签模型 ${d.cast.find(x=>x.id===id).name}。选择依据保存在验证期；下一步单独核对下半年。`);
        cast.querySelectorAll('.jq-actor').forEach(x => x.classList.toggle('main', x === el));
        const r = await submit('audition_main', { main: id });
        say(r.lines, () => nextBtn(play, '拆封下半年的账本', 'vault'));
      }
    },

    // 第六章：保险箱 + 信心
    vault(d, play) {
      const box = h(`<div class="jq-card"><div class="jq-vault">
        <div><div class="jq-safe"><div class="door"></div><div class="dial"></div></div></div>
        <div class="jq-conf"><small>“${d.main}”比照上周同日误差更小，你有几成把握？</small><div class="val">50%</div>
          <input type="range" min="0" max="100" step="5" value="50"><div class="ends"><span>肯定不会</span><span>说不准</span><span>肯定会</span></div>
          <div class="jq-actions"><button class="jq-btn primary">记下把握，拆封对账</button></div><div class="res"></div></div>
      </div><div class="jq-chart" style="height:260px" hidden></div></div>`);
      play.appendChild(box);
      const inp = box.querySelector('input'), val = box.querySelector('.val');
      inp.oninput = () => {
        val.textContent = inp.value + '%'; const p=inp.value/100;
        note(`你的 p=${p.toFixed(2)}。若所选办法更准，概率误差为 ${((p-1)**2).toFixed(3)}；若持平或落后，为 ${(p**2).toFixed(3)}。测试实绩在签字后揭晓。`);
      };
      inp.oninput();
      box.querySelector('button').onclick = async (e) => {
        e.target.disabled = true; inp.disabled = true;
        box.querySelector('.jq-safe').classList.add('open');
        const r = await submit('vault', { confidence: inp.value / 100 });
        note(`测试核账：所选办法 RMSE ${r.main_rmse} 杯，照上周同日 ${r.sn_rmse} 杯；概率误差 Brier = ${r.brier}。`);
        setTimeout(() => {
          box.querySelector('.res').innerHTML = `<p>${r.beat ? '所选办法更准' : r.main_rmse===r.sn_rmse ? '两者持平' : '老办法胜出'}：所选办法误差 <b>${r.main_rmse}</b> 杯，Seasonal Naive <b>${r.sn_rmse}</b> 杯</p>
            <p><span class="jq-badge gold">你的信心 ${Math.round(r.conf * 100)}%</span><span class="jq-badge">Brier ${r.brier} → 校准得分 ${r.score}</span></p>`;
          const cel = box.querySelector('.jq-chart'); cel.hidden = false;
          chart(cel, { legend: { top: 0 }, grid: { left: 42, right: 12, top: 30, bottom: 30 }, tooltip: { trigger: 'axis' },
            xAxis: { type: 'category', data: r.dates.slice(0, 60) }, yAxis: { type: 'value', scale: true, splitLine: { lineStyle: { color: C.line } } },
            series: [{ name: '2025 下半年真实销量', type: 'line', data: r.actual.slice(0, 60), showSymbol: false, lineStyle: { color: C.muted } },
              { name: '所选办法', type: 'line', data: r.pred_main.slice(0, 60), showSymbol: false, lineStyle: { color: C.copper, width: 2 } },
              { name: 'Seasonal Naive', type: 'line', data: r.pred_sn.slice(0, 60), showSymbol: false, lineStyle: { color: C.blue, type: 'dashed' } }] });
          if (r.beat) confetti(box);
          say(r.lines, () => nextBtn(play, '去后厨订货', 'orders'));
        }, 1900);
      };
    },

    // 第七章：订货板（拖柱子 + 店员加减 + 快捷策略）
    orders(d, play) {
      const {rows,history} = d.future, {price,cost,staff_cost:wage} = d.econ;
      const cap = d.cap, base = history.values.slice(-7);
      const booking = d.future.booking;
      const bookedDay = rows.findIndex(r=>r.date===booking?.date);
      const orders = d.draft?.orders.slice() || rows.map(r=>r.pred);
      const staff = d.draft?.staff.slice() || orders.map(q=>Math.max(1,Math.ceil(q/cap)));
      const ceiling = Math.max(...rows.map(r=>r.hi), ...orders, ...base) + cap;
      let day = Math.max(0,bookedDay), tick = d.draft?.tick || 0, scenario = 'pred', sealed = false;
      const box = h(`<div class="jq-card jq-ticket">
        <header><div><small>老顾 · 冷链配送单</small><h3>元旦起十四天的备料与早班</h3></div><strong id="clock"></strong></header>
        <p>18:00 发车。每次请供应商核单占用五分钟店内时间；第三次核单直接签收。可以提前发单。</p>
        <div class="jq-tools"><button data-plan="pred">按预计销量</button><button data-plan="half">取预计与偏旺的中间量</button><button data-plan="base">照上周同日</button><button data-plan="hi">按偏旺客流备</button><button data-plan="flat">每日等量</button></div>
        <div class="dispatch-days" aria-label="选择订货日"></div>
        <section class="dispatch-edit"><h3 id="dayTitle"></h3><label>备货 <output id="orderValue"></output><input aria-label="当日备货杯份" type="range" id="qty" min="0" step="1"></label>
        <label>早班 <output id="staffValue"></output><input aria-label="当日排班人数" type="range" id="crew" min="1" step="1"></label>
        <label>试算来客 <select id="scenario"><option value="pred">预计销量</option><option value="lo">偏淡客流</option><option value="hi">偏旺客流</option></select></label></section>
        <p id="delivery"></p>
        <p class="dispatch-summary"></p><div class="jq-actions"><button class="jq-btn" id="quote">请老顾核单 · 5 分钟</button><button class="jq-btn primary" id="seal">签字发单</button></div></div>`);
      play.appendChild(box);
      const dates=box.querySelector('.dispatch-days'), qty=box.querySelector('#qty'), crew=box.querySelector('#crew');
      box.querySelector('.jq-tools').before(handoverCard(d.handover));
      if (booking) box.querySelector('.jq-tools').before(coffeeBooking(booking,()=>{
        day=bookedDay; draw(); qty.focus();
      }));
      qty.max=ceiling; crew.max=Math.max(9,...staff,Math.ceil(ceiling/cap));
      const dayButtons=rows.map((r,i)=>{
        const button=h(`<button aria-label="${r.date} ${r.week}"><small>${r.date.slice(5)} ${r.week}</small><span class="day-bar"><i></i></span><b></b></button>`);
        button.onclick=()=>{day=i;draw();}; dates.appendChild(button); return button;
      });
      function draw() {
        const r=rows[day], q=orders[day], s=staff[day], extra=day===bookedDay?booking.cups:0;
        const demand=r[scenario]+extra, sold=Math.min(demand,q,s*cap);
        const sum=xs=>xs.reduce((a,b)=>a+b,0), units=sum(orders), shifts=sum(staff);
        box.querySelector('#clock').textContent=['17:45','17:50','17:55','18:00'][tick] + (sealed?' · 已签':' · 待签');
        box.querySelector('#quote').textContent=tick===2?'最后核单并发车 · 5 分钟':'请老顾核单 · 5 分钟';
        box.querySelector('#dayTitle').textContent=`${r.date} · ${r.week}　预计 ${r.pred} 杯，偏淡 ${r.lo} 杯，偏旺 ${r.hi} 杯`;
        if (extra) box.querySelector('#dayTitle').textContent += `（散客）＋ 预约 ${extra} 杯；当前试算 ${demand} 杯`;
        qty.value=q; crew.value=s;
        box.querySelector('#orderValue').textContent=q+' 杯份'; box.querySelector('#staffValue').textContent=s+' 人';
        box.querySelector('#delivery').textContent = `当日配送 ${ingredients(q)}。按本店菜单，每杯份用鲜奶 ${S.view.store_info.milk_ml} 毫升、水果 ${S.view.store_info.fruit_g} 克，两项原料合计 ${cost} 元。`;
        dayButtons.forEach((button,i)=>{
          button.setAttribute('aria-pressed',i===day);
          button.querySelector('i').style.height= Math.max(2,orders[i]/ceiling*100)+'%';
          button.querySelector('b').textContent=orders[i]+'杯';
        });
        const stock=Math.max(Math.min(demand,s*cap)-q,0), queue=Math.max(demand-s*cap,0);
        const extraStaffSales = Math.min(demand,q,(s+1)*cap)-sold;
        const extraStockSales = Math.min(demand,q+10,s*cap)-sold;
        note(`${r.date} · 情景需求 ${demand} 杯\n备料 ${q} 杯份（${ingredients(q)}）。${s} 人 × ${cap} 杯 = ${s*cap} 杯产能。可售 ${sold} 杯，余料 ${q-sold} 杯份，缺货流失 ${stock} 人，排队流失 ${queue} 人。\n预计经营利润 = ${price} × ${sold} − ${cost} × ${q} − ${wage} × ${s} = ${price*sold-cost*q-wage*s} 元。\n单独加一个班，多售 ${extraStaffSales} 杯，利润变动 ${price*extraStaffSales-wage} 元；仅多订 10 杯份，多售 ${extraStockSales} 杯，利润变动 ${price*extraStockSales-10*cost} 元。`);
        box.querySelector('.dispatch-summary').textContent=`两周备料 ${units} 杯份（${ingredients(units)}），排班 ${shifts} 人次，已计划支出 ${units*cost+shifts*wage} 元。下半年核账，“${d.model}”的误差${d.vault_gain===0?'与照上周同日持平':(d.vault_gain>0?'比照上周同日低 ':'比照上周同日高 ')+Math.abs(d.vault_gain)+'%'}。`;
      }
      qty.oninput=()=>{orders[day]=+qty.value;draw();}; crew.oninput=()=>{staff[day]=+crew.value;draw();};
      box.querySelector('#scenario').onchange=e=>{scenario=e.target.value;draw();};
      box.querySelectorAll('[data-plan]').forEach(b=>b.onclick=()=>{
        const mean=rows.reduce((a,r)=>a+r.pred,0)/rows.length;
        rows.forEach((r,i)=>{
          orders[i]=Math.round({pred:r.pred, half:(r.pred+r.hi)/2, base:base[i%7], hi:r.hi, flat:mean}[b.dataset.plan]);
          staff[i]=Math.max(1,Math.ceil(orders[i]/cap));
        }); draw();
      });
      const controls=box.querySelectorAll('button,input,select');
      async function dispatch(quote) {
        controls.forEach(el=>el.disabled=true);
        try {
          const result=await submit(quote?'order_quote':'orders',{orders,staff,tick});
          tick=result.tick; sealed=result.sealed; draw();
          if (sealed) {
            box.querySelector('.dispatch-summary').textContent += ' 老顾已收单，班表已锁定。';
            say(result.lines,()=>nextBtn(play,'给早班留便签','memo'));
          } else {
            box.querySelector('.dispatch-summary').textContent+=' 老顾已留存本版草单；可以调量或改班。';
          }
        } catch (e) { toast(e.message); }
        finally { if (!sealed) controls.forEach(el=>el.disabled=false); }
      }
      box.querySelector('#quote').onclick=()=>dispatch(true); box.querySelector('#seal').onclick=()=>dispatch(false);
      draw();
    },

    // 第八章：短语卡备忘录
    memo(d, play) {
      const sel = [];
      const box = h(`<div class="jq-note"><div><div class="jq-tip">挑 ${d.pick} 张卡贴到右边的便签上。</div><div class="jq-pcards"></div></div>
        <div><div class="jq-wall"><h3>致林晓：接下来两周</h3><div class="body"><p style="color:#b0a080">（还没贴上任何话）</p></div></div>
        <div class="jq-actions"><button class="jq-btn primary" disabled>贴到后厨墙上</button></div></div></div>`);
      play.appendChild(box);
      const pc = box.querySelector('.jq-pcards'), body = box.querySelector('.body'), btn = box.querySelector('button');
      d.cards.forEach(cd => {
        const el = h(`<div class="jq-pcard"><div class="t">${cd.tag}</div>${cd.text}</div>`);
        el.onclick = () => {
          const k = sel.indexOf(cd.id);
          if (k >= 0) sel.splice(k, 1); else if (sel.length < d.pick) sel.push(cd.id); else return toast(`最多 ${d.pick} 张`);
          el.classList.toggle('on', sel.includes(cd.id));
          body.innerHTML = sel.map((id, n) => `<p>${n + 1}. ${d.cards.find(c => c.id === id).text}</p>`).join('') || '<p style="color:#b0a080">（还没贴上任何话）</p>';
          note(`已签 14 天，合计备料 ${d.ticket.orders.reduce((s,v)=>s+v,0)} 杯，${d.ticket.staff.reduce((s,v)=>s+v,0)} 人次。便签已选 ${sel.length}/3 张：${sel.map(id=>d.cards.find(c=>c.id===id).tag).join('、')}。`);
          btn.disabled = sel.length !== d.pick;
        };
        pc.appendChild(el);
      });
      btn.onclick = async () => {
        btn.disabled = true;
        const r = await submit('memo', { picks: sel });
        say(r.lines.length ? r.lines : [{ who: 'linxiao', name: '林晓', title: '栖木咖啡店长', text: '谢谢你，我收下了。' }],
          () => nextBtn(play, '两周之后……', 'finale'));
      };
    },
  };

  // ------------------------------------------------------------ 终章
  function renderFinale(d) {
    const play = $('#play');
    const sim = d.sim, days = sim.days;
    const wx = { 晴: '☀️', 多云: '⛅', 小雨: '🌦️', 大雨: '🌧️', 雪: '🌨️', 台风: '🌀' };
    const box = h(`<div>
      <div class="jq-card"><h3>1 月 1 日—14 日结算单</h3><dl class="jq-totals"></dl><div class="jq-tip">翻开当天小票，核对天气、来客和流失原因</div><div class="jq-replay"></div><div class="shift-review"></div></div>
      <div class="jq-ending" hidden><div class="kick">结 局</div><h2></h2><p></p></div>
      <div class="jq-eval" hidden>
        <div class="jq-card" style="text-align:center"><small>综合评价</small><div class="jq-grade"></div><b class="tot"></b><p class="cm" style="text-align:left;font-size:13.5px;line-height:1.8"></p>
          <div style="text-align:left;font-size:13px;background:var(--copper-soft);border-radius:10px;padding:10px"><b>下一步建议</b><br><span class="adv"></span></div></div>
        <div class="jq-card"><h3 style="font-size:16px;margin-bottom:6px">六维评价</h3><div class="dims"></div>
          <h3 style="font-size:16px;margin:14px 0 6px">如果换一种做法……</h3><table class="jq-alt"><thead><tr><th>做法</th><th>两周利润</th><th>倒掉</th><th>流失</th></tr></thead><tbody></tbody></table>
          <h3 style="font-size:16px;margin:14px 0 6px">结局收集</h3><div class="jq-endings"></div>
          <div class="jq-actions"><button class="jq-btn" id="again">重玩，试试别的选择</button><a class="jq-btn primary" href="${withStore(`${XZ}/shiyan/kafei?xh=${encodeURIComponent(S.xh)}`)}" style="display:inline-grid;place-items:center;text-decoration:none">进入专项训练 · 预测工作台</a></div></div>
      </div></div>`);
    play.appendChild(box);
    const sums = key => days.reduce((total,day) => total + day[key],0);
    const totals = [
      ['营业收入', sums('sold') * sim.econ.price],
      ['鲜奶与水果成本', sums('order') * sim.econ.cost],
      ['排班工资', sums('staff') * sim.econ.staff_cost],
      ['两周经营利润', sim.total.profit],
    ];
    box.querySelector('.jq-totals').innerHTML = totals.map(([label,v]) => `<div><dt>${label}</dt><dd>${v.toLocaleString()} 元</dd></div>`).join('');
    box.querySelector('.jq-totals').after(h(`<p class="jq-tip">两周共到货 ${ingredients(sums('order'))}。两项原料合计每杯份 ${sim.econ.cost} 元，按全部订货量结算。</p>`));
    const rp = box.querySelector('.jq-replay');
    function reconcile(i) {
      const row=days[i], {price,cost,staff_cost:wage}=sim.econ;
      const delta = sim.total.profit - sim.baseline.profit;
      note(`${row.date} · 营业实绩\n${row.demand} 位客人，${row.staff} 人当班，最多能做 ${row.staff*sim.cap} 杯。订 ${row.order} 杯份（${ingredients(row.order)}），实售 ${row.sold} 杯。报废 ${row.waste} 杯份（${ingredients(row.waste)}）。缺料流失 ${row.lost_stock} 人，排队流失 ${row.lost_queue} 人。\n当日经营利润 = ${row.sold} × ${price} − ${row.order} × ${cost} − ${row.staff} × ${wage} = ${row.profit} 元。\n两周利润较照上周同日${delta===0?'持平':(delta>0?'增加 ':'减少 ')+ Math.abs(delta)+' 元'}。`);
      [...rp.children].forEach((el,k)=>el.setAttribute('aria-pressed',k===i));
      box.querySelector('.shift-review').replaceChildren(coffeeShiftReview(row,sim,10000));
    }
    days.forEach((dd, i) => {
      const el = h(`<button class="jq-rday"><div class="w">${wx[dd.weather] || '·'}</div>${dd.date.slice(5)}<br>${dd.week}<br>
        来客 ${dd.demand}<br>备 ${dd.order}<br><span class="p ${dd.profit < 0 ? 'neg' : ''}">${dd.profit > 0 ? '+' : ''}${dd.profit}</span>
        ${dd.waste ? `<br><span class="milk">倒 ${dd.waste}</span>` : ''}${dd.lost_stock + dd.lost_queue ? `<br><span class="q">走 ${dd.lost_stock + dd.lost_queue}</span>` : ''}</button>`);
      el.onclick=()=>reconcile(i);
      if(dd.reserved) el.append(' · 团体预约');
      rp.appendChild(el); setTimeout(() => el.classList.add('show'), 180 * i + 200);
    });
    reconcile(0);
    setTimeout(() => {
      const end = box.querySelector('.jq-ending'); end.hidden = false;
      end.querySelector('h2').textContent = d.ending.title; end.querySelector('p').textContent = d.ending.text;
      if (['star', 'steady'].includes(d.ending.id)) confetti(end);
      say(d.lines, () => {
        const ev = box.querySelector('.jq-eval'); ev.hidden = false;
        ev.querySelector('.jq-grade').textContent = d.grade;
        ev.querySelector('.tot').textContent = `${d.total} 分`;
        ev.querySelector('.cm').textContent = d.comment;
        ev.querySelector('.adv').textContent = d.advice;
        ev.querySelector('.dims').innerHTML = d.dims.map(x => `<div class="jq-dim"><span>${x.name}</span><div class="bar"><i data-w="${x.v}"></i></div><b>${x.v}</b><small>${x.why}</small></div>`).join('');
        setTimeout(() => ev.querySelectorAll('.bar i').forEach(i => i.style.width = i.dataset.w + '%'), 60);
        const mine = sim.total;
        ev.querySelector('tbody').innerHTML = `<tr class="me"><td>你的订货</td><td>${mine.profit}</td><td>${mine.waste}</td><td>${mine.lost}</td></tr>` +
          d.alternatives.map(a => `<tr><td>${a.name}</td><td>${a.profit}</td><td>${a.waste}</td><td>${a.lost}</td></tr>`).join('');
        const got = new Set((d.view.history || []).map(x => x.ending));
        ev.querySelector('.jq-endings').innerHTML = ENDINGS.map(([id, t]) => `<span class="${got.has(t) ? 'got' : ''}">${got.has(t) ? '★ ' : '？ '}${got.has(t) ? t : '未解锁'}</span>`).join('');
        ev.querySelector('a').href = $('#toBench').href;
        ev.querySelector('#again').onclick = () => start(true);
        try { window.parent?.postMessage({ type: 'kafei-story-end', ending: d.ending, grade: d.grade, total: d.total }, '*'); } catch (e) { /* 独立打开时无父窗口 */ }
      });
    }, 180 * days.length + 600);
  }

  // ------------------------------------------------------------ 入口
  async function start(restart = false) {
    const xh = (S.xh || $('#gXh').value).trim();
    try {
      const v = await API('/api/kafei/story/start', { xuehao: xh, name: $('#gName').value || '', restart });
      S.xh = xh; S.view = v;
      $('#gate').hidden = true;
      $('#topStore').textContent = `${v.store_info.name} · ${v.store_info.place}`;
      $('#toBench').href = withStore(`${XZ}/shiyan/kafei?xh=${encodeURIComponent(xh)}`);
      renderMap(v);
      await go(restart ? 'prologue' : v.chapter);
    } catch (e) {
      $('#gate').hidden = false;
      $('#gErr').textContent = e.message;
      $('#gGo').textContent = '重新读取当前进度';
    }
  }
  $('#gGo').onclick = () => start(false);
  $('#gRe').onclick = () => start(true);
  $('#gXh').onkeydown = (e) => { if (e.key === 'Enter') start(false); };
  $('#btnClose').onclick = () => { if (window.parent !== window) window.parent.postMessage({ type: 'kafei-close' }, '*'); else location.href = XZ + '/'; };
  const qs = new URLSearchParams(location.search);
  if (qs.get('xh')) { $('#gXh').value = qs.get('xh'); $('#gName').value = qs.get('name') || ''; $('#gRe').hidden = false; start(false); }
  else fetch(XZ + '/api/me', { credentials: 'same-origin' }).then(r => r.ok ? r.json() : {}).then(me => {
    if (me && me.xh) { $('#gXh').value = me.xh; $('#gName').value = me.name || ''; $('#gRe').hidden = false; start(false); }
  }).catch(() => {});
})();
