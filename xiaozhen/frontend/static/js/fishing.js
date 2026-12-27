/* 港湾渔房、鱼类图鉴与岸边钓鱼。 */
function createTownFishing({ S, $, API, iso, drawGait, cancelRoute, closeAll, roamTo, setMode, toast, updateRoamActions }) {
  const XZ = window.__XZ_BASE__ ?? '/xiaozhen';
  const baits = { grain: '谷物饵', shrimp: '虾形饵' };
  const waters = { river: '河流', lake: '湖泊', sea: '海洋' };
  let selected = 'grain', tab = 'gear', saving = false, catchTimer;
  const discovered = new Set();

  function openHut() {
    if (!S.pid || S.fishing) return;
    cancelRoute();
    closeAll();
    selected = S.bait || 'grain';
    $('#hutPanel').hidden = false;
    paintHut();
    updateRoamActions();
  }

  function paintHut() {
    $('#baitChoices').querySelectorAll('button').forEach(b => {
      b.setAttribute('aria-pressed', String(b.dataset.bait === selected));
      b.disabled = saving;
    });
    $('#gearClaim').textContent = S.bait ? (selected === S.bait ? '已装备' : '换用此饵') : '领取鱼竿和饵';
    $('#gearClaim').disabled = saving || selected === S.bait;
    $('#walkShore').disabled = saving || !S.bait || selected !== S.bait;
    $('#hutStatus').textContent = S.bait ? '当前装备 · 港湾手竿 / ' + baits[S.bait] : '选一枚拟饵，领好鱼竿就能去栈道抛竿。';
  }

  $('#baitChoices').onclick = e => {
    const b = e.target.closest('button[data-bait]');
    if (b) { selected = b.dataset.bait; paintHut(); }
  };
  $('#gearClaim').onclick = async () => {
    if (saving) return;
    saving = true;
    paintHut();
    let message;
    try {
      await S.moveSync;
      const r = await API('/api/fish/gear', { pid:S.pid, bait:selected });
      if (r.ok) { S.bait = r.bait; renderBag(r.inventory); message = '已装好' + baits[S.bait] + '，可以出发了。'; }
      else message = r.msg || '未能领取，请重新进入小镇。';
    } catch { message = '渔具领取未确认，请再试一次。'; }
    finally { saving = false; paintHut(); $('#hutStatus').textContent = message; }
  };
  $('#walkShore').onclick = () => {
    const tile = S.world.places.harbor_fishing_spot?.tile;
    if (!tile) return toast('港湾钓点暂未开放');
    closeAll();
    setMode('roam');
    roamTo(...tile, () => { toast('已到港湾钓点，点击水面或按 F 抛竿'); updateRoamActions(); });
  };

  function targetWater(i, j) {
    if (!S.me || i < 0 || j < 0 || i >= S.world.grid || j >= S.world.grid) return false;
    const kind = S.world.terrain_names[S.world.terrain[j * S.world.grid + i]];
    return Math.abs(i - S.me.gi) + Math.abs(j - S.me.gj) <= 2 && Object.values(waters).includes(kind);
  }

  function nearWater() {
    if (!S.me) return null;
    for (const [a,b] of [[0,-1],[1,0],[0,1],[-1,0],[0,-2],[2,0],[0,2],[-2,0],[1,1],[1,-1],[-1,1],[-1,-1]]) {
      const i = S.me.gi+a, j = S.me.gj+b;
      if (targetWater(i,j)) return [i,j];
    }
    return null;
  }

  function entry(host, name, note, quantity, image, unseen = false, quote) {
    const row = document.createElement('div');
    row.className = 'bag-entry' + (unseen ? ' unseen' : '');
    if (image) {
      const icon = document.createElement('img');
      icon.src = XZ + '/static/assets/ui/' + image + '.png';
      icon.alt = '';
      row.append(icon);
    }
    const label = document.createElement('b');
    label.textContent = name;
    const detail = document.createElement('small');
    detail.textContent = note;
    label.append(detail);
    if (quote != null) {
      const price = document.createElement('small');
      price.className = 'fish-unit';
      price.textContent = `周伯收购 ${quote} 小镇币/条`;
      label.append(price);
    }
    const count = document.createElement('span');
    count.textContent = quantity;
    row.append(label, count);
    host.append(row);
  }

  function renderBag(inv, known = []) {
    if (inv) S.inv = inv;
    for (const id of known) discovered.add(id);
    const host = $('#bagList');
    host.replaceChildren();
    $('#bagTabs').querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.kind === tab)));
    if (!S.world) return;
    for (const f of S.world.fish) if (S.inv?.[f.id]) discovered.add(f.id);
    const hut = $('#visitFishHut');
    hut.hidden = tab !== 'gear';
    hut.textContent = S.bait ? '去小渔房换饵或前往钓点 →' : '去小渔房领竿 →';
    S.market?.bagSummary();
    if (tab === 'gear' && S.bait) {
      entry(host, '港湾手竿', '已装备', '×1', 'fishing_rod');
      entry(host, baits[S.bait], '已装在鱼钩上，可重复使用', '×1', 'bait_' + S.bait);
    } else if (tab === 'book' || tab === 'fish' || tab === 'forage') {
      const isFish = tab !== 'forage';
      const list = isFish ? S.world.fish : S.world.forage;
      if (tab === 'book') {
        const header = document.createElement('p');
        header.className = 'fish-note';
        header.textContent = '已发现 ' + list.filter(f => discovered.has(f.id)).length + ' / ' + list.length + ' 种';
        host.append(header);
      }
      for (const obj of list) {
        const count = S.inv?.[obj.id] || 0;
        if (!count && tab !== 'book') continue;
        const note = isFish ? [obj.water.map(w => waters[w]).join('、'), obj.seasons, obj.time, obj.weather].filter(Boolean).join(' · ') : '小镇采集物';
        const knownFish = discovered.has(obj.id);
        entry(host, obj.name, note, count ? '×'+count : knownFish ? '已发现' : '未发现',
          (isFish ? 'fish_' : 'item_')+obj.id, !count && !knownFish, isFish ? S.market?.quote(obj.id) : null);
      }
    }
    if (!host.childElementCount) {
      const p = document.createElement('p');
      p.className = 'bag-empty';
      p.textContent = {gear:'还没有渔具。到小渔房领取一支手竿和鱼饵。',fish:'鱼篓还空着。到水边抛竿，钓上的鱼会放在这里。',forage:'还没有采集物。走近地图上的闪光物品，点采集或按 E。'}[tab];
      host.append(p);
    }
  }
  function showCatch(fish, first) {
    const note = $('#catchNote');
    const unit = S.market?.quote(fish.id);
    $('#catchIcon').src = `${XZ}/static/assets/ui/fish_${fish.id}.png`;
    $('#catchName').textContent = `钓到${fish.name} ×1${first ? ' · 首次发现' : ''}`;
    $('#catchPrice').textContent = unit == null ? '已收入背包 · 按 F 再钓一竿' :
      `已收入背包 · 本轮 ${unit} 小镇币/条`;
    const button = $('#catchMarket');
    button.hidden = unit == null;
    if (unit != null) {
      button.lastChild.textContent = S.market.sold() ? '本轮已售 · 去周伯渔市查看' : '港湾 · 去周伯渔市出售 →';
      button.onclick = () => $('#visitFishMarket').click();
    }
    note.hidden = false;
    clearTimeout(catchTimer);
    catchTimer = setTimeout(() => { if (!note.matches(':focus-within,:hover')) note.hidden = true; }, 9500);
  }
  function openBag() {
    if (S.fishing) return;
    cancelRoute();
    closeAll();
    renderBag();
    $('#bagPanel').hidden = false;
  }
  $('#bagTabs').onclick = e => {
    const b = e.target.closest('button[data-kind]');
    if (b) { tab = b.dataset.kind; renderBag(); }
  };

  function panel(title, help, action = '', disabled = false) {
    $('#fish').hidden = false;
    $('#fishTitle').textContent = title;
    $('#fishHelp').textContent = help;
    $('#fishAction').textContent = action;
    $('#fishAction').hidden = !action;
    $('#fishAction').disabled = disabled;
    $('#fishMeter').hidden = S.fishing?.phase !== 'reel';
  }
  function clearVisuals(f) {
    cancelAnimationFrame(f.frame);
    clearTimeout(f.timer);
    f.line?.destroy(); f.bob?.destroy();
    f.line = null; f.bob = null;
  }
  function dismiss() {
    const f = S.fishing;
    if (f) clearVisuals(f);
    S.fishing = null;
    $('#fish').hidden = true;
    updateRoamActions();
  }
  async function startFishing(target = nearWater()) {
    if (S.mode !== 'roam' || S.fishing || !target) return;
    if (!S.bait) return toast('先到小渔房领取手竿与鱼饵');
    cancelRoute();
    closeAll();
    const cast = Array.from(crypto.getRandomValues(new Uint32Array(3)), n => n.toString(16).padStart(8,'0')).join('');
    const f = S.fishing = {phase:'starting', cast};
    $('#fishWater').textContent = baits[S.bait];
    $('#fishCancel').textContent = '收竿离开';
    $('#fishCancel').disabled = false;
    $('#roamActions').hidden = true;
    panel('准备抛竿', '正在确认落点…');
    try {
      await S.moveSync;
      const r = await API('/api/fish/start', {pid:S.pid, cast, i:target[0], j:target[1]});
      if (!r.ok) { dismiss(); return toast(r.msg || '抛竿失败，请重新进入小镇'); }
      if (f.cancelled) return finish(false, '已收竿');
      const landing = iso(r.target[0]+.5, r.target[1]+.5);
      drawGait(S.me, 0, 0, landing);
      f.phase = 'wait';
      f.difficulty = r.difficulty;
      f.start = performance.now();
      const hand = {x:S.me.x + (landing.x >= S.me.x ? 6 : -6), y:S.me.y-26};
      f.bob = S.scene.add.image(hand.x, hand.y, 'bobber').setDepth(Math.max(S.me.depth,landing.y)+2);
      f.line = S.scene.add.graphics().setDepth(f.bob.depth-1);
      const draw = now => {
        if (S.fishing !== f || !f.bob) return;
        const t = Math.min(1,(now-f.start)/440);
        const bob = f.phase === 'bite' ? Math.sin(now/65)*4 : Math.sin(now/360);
        const x = hand.x + (landing.x-hand.x)*t;
        const y = hand.y + (landing.y-hand.y)*t - 120*t*(1-t) + t*bob;
        f.bob.setPosition(x,y);
        const tip = {x:hand.x+(landing.x>=hand.x?16:-16), y:hand.y-15};
        f.line.clear().lineStyle(3,0x815b39,1).lineBetween(hand.x,hand.y,tip.x,tip.y)
          .lineStyle(1,0xfff3d1,.95).lineBetween(tip.x,tip.y,x,y);
        f.frame = requestAnimationFrame(draw);
      };
      f.frame = requestAnimationFrame(draw);
      $('#fishWater').textContent = r.water + ' · ' + baits[S.bait];
      panel('等待咬钩', '浮标下沉时，点提竿或按空格。');
      f.timer = setTimeout(() => {
        if (S.fishing !== f || f.phase !== 'wait') return;
        f.phase = 'bite';
        panel('浮标下沉了！','趁鱼还咬着钩，立刻提竿。','提竿 · 空格');
        f.timer = setTimeout(() => finish(false,'鱼松口游走了'), r.hook_window*1000);
      },r.bite_after*1000);
    } catch {
      if (S.fishing === f) { f.phase = 'uncertain'; panel('抛竿未确认','请收竿后再试。'); }
    }
  }

  async function hook() {
    const f = S.fishing;
    if (!f || f.phase !== 'bite') return;
    clearTimeout(f.timer);
    f.phase = 'hooking';
    panel('正在提竿','握紧鱼竿…');
    try {
      const r = await API('/api/fish/hook',{pid:S.pid,cast:f.cast});
      if (S.fishing !== f || f.phase !== 'hooking') return;
      if (!r.ok) return finish(false,r.msg || '鱼松口了');
    } catch { return finish(false,'提竿未确认'); }
    f.phase = 'reel';
    f.progress = .27; f.center = .5; f.hold = false;
    f.reelStart = f.last = performance.now();
    panel('慢慢收线','按住使绿区向右，松开向左。让鱼标留在绿区内。','按住收线 · 空格');
    function reel(now) {
      if (S.fishing !== f || f.phase !== 'reel') return;
      const dt = Math.min(.08,(now-f.last)/1000), sec = (now-f.reelStart)/1000;
      f.last = now;
      const width = .44 - f.difficulty*.022;
      const fish = .5+.16*Math.sin(sec*(.85+f.difficulty*.14))+.08*Math.sin(sec*1.73);
      f.center = Math.max(width/2,Math.min(1-width/2,f.center+(f.hold ? .37 : -.27)*dt));
      f.progress += (Math.abs(fish-f.center) <= width/2 ? .26 : -.105)*dt;
      $('#fishZone').style.left = (f.center-width/2)*100+'%';
      $('#fishZone').style.width = width*100+'%';
      $('#fishMark').style.left = fish*100+'%';
      $('#fishProg').style.width = Math.max(0,Math.min(1,f.progress))*100+'%';
      if (f.progress >= 1) return finish(true,'');
      if (f.progress <= 0 || sec > 60) return finish(false,'鱼脱钩了');
      requestAnimationFrame(reel);
    }
    requestAnimationFrame(reel);
  }

  async function finish(success, message) {
    const f = S.fishing;
    if (!f || f.phase === 'ending') return;
    f.phase = 'ending';
    clearVisuals(f);
    $('#fishCancel').disabled = true;
    panel(success ? '正在入篓' : '正在收竿','');
    try {
      const r = await API('/api/fish/end', {pid:S.pid,cast:f.cast,success});
      if (S.fishing !== f) return;
      dismiss();
      if (r.caught) {
        tab = 'fish';
        renderBag(r.inventory, r.discovered);
        showCatch(r.fish, r.first);
      } else {
        toast((r.ok ? message || '已收竿' : r.msg || '这一竿已结束') + '　按 F 再抛一竿');
      }
    } catch {
      f.phase = 'retry';
      f.retry = () => finish(success,message);
      panel('收竿未确认','点击重试，继续结算这一竿。','重试');
      $('#fishCancel').disabled = true;
    }
  }

  function cancel() {
    const f = S.fishing;
    if (!f) return;
    if (f.phase === 'starting') { f.cancelled = true; return; }
    if (f.phase === 'retry') return f.retry();
    finish(false,'已收竿');
  }
  function activate() {
    const f = S.fishing;
    if (!f) return;
    if (f.phase === 'bite') return hook();
    if (f.phase === 'retry') return f.retry();
  }
  $('#fishAction').onclick = activate;
  $('#fishAction').onpointerdown = e => {
    if (S.fishing?.phase === 'reel') { S.fishing.hold = true; e.currentTarget.setPointerCapture(e.pointerId); }
  };
  const release = () => { if (S.fishing) S.fishing.hold = false; };
  for (const event of ['pointerup','pointercancel','blur']) window.addEventListener(event,release);
  $('#fishCancel').onclick = cancel;
  window.addEventListener('keydown',e => {
    if (!S.fishing) return;
    if (e.code === 'Escape') { e.preventDefault(); if (!e.repeat) cancel(); }
    if (e.code === 'Space') {
      e.preventDefault();
      if (S.fishing.phase === 'reel') S.fishing.hold = true;
      else if (!e.repeat) activate();
    }
  });
  window.addEventListener('keyup',e => { if (e.code === 'Space') release(); });
  return {openHut, openBag, startFishing, nearWater, targetWater, renderBag};
}
