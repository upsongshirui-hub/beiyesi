'use strict';
/* 市场操作不接入 Phaser 心跳。地图、实验大厅与正式经营共享平台会话。 */
window.createTownMarket = async function ({ S, $, fishing, toast, visitMapPlace, closeAll }) {
  const post = async (path, body = {}) => {
    const res = await fetch(`/xiaozhen/api/jingji/${path}`, {
      signal: path === 'open' ? AbortSignal.timeout(12000) : undefined,
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    });
    const value = await res.json().catch(() => null);
    if (!res.ok || !value) {
      const error = new Error(typeof value?.detail === 'string' ? value.detail : '市场暂不可用');
      error.status = res.ok ? 502 : res.status;
      throw error;
    }
    return value;
  };
  const navigate = S.openPractice;
  // 首次行情读取失败不应让五个入口消失。只重试相同账本的读取，不重发卖鱼等交易。
  const snapshot = async () => {
    try { return await post('open', {compact:true}); }
    catch (error) {
      if (error.status && error.status < 500) throw error;
      await new Promise(resolve => setTimeout(resolve, 450));
      return post('open', {compact:true});
    }
  };
  let data;
  try { data = await snapshot(); }
  catch { toast('暂时无法读取市场，仍可使用原有实验'); return; }
  const wallet = $('#townWallet');
  $('#openWallet').onclick = () => {
    if (S.fishing) return;
    const open = wallet.hidden;
    closeAll();
    if (open) {
      wallet.hidden = false;
      $('#openWallet').setAttribute('aria-expanded', 'true');
    }
  };
  const handle = $('#walletHandle');
  function move(x, y) {
    wallet.style.left = `${Math.max(0, Math.min(x, innerWidth - wallet.offsetWidth))}px`;
    wallet.style.top = `${Math.max(0, Math.min(y, innerHeight - wallet.offsetHeight))}px`;
  }
  handle.onpointerdown = e => {
    const dx = e.clientX - wallet.offsetLeft, dy = e.clientY - wallet.offsetTop;
    handle.setPointerCapture(e.pointerId);
    handle.onpointermove = event => move(event.clientX - dx, event.clientY - dy);
    handle.onlostpointercapture = () => { handle.onpointermove = null; };
  };
  window.addEventListener('resize', () => { if (!wallet.hidden) move(wallet.offsetLeft, wallet.offsetTop); });
  const shop = S.world.buildings.find(b => b.id === 'fishmarket');
  const sale = $('#sellFish');
  const quote = id => data.npcs.zhoubo.prices[id];
  const basket = () => S.world.fish.map(fish => ({...fish, price:quote(fish.id), count:S.inv?.[fish.id] || 0}));
  function total(rows) {
    const count = rows.reduce((sum,row) => sum + row.count, 0);
    const amount = rows.reduce((sum,row) => sum + row.count * row.price, 0);
    return {count, amount};
  }
  function bagSummary() {
    const {count,amount} = total(basket());
    $('#bagMarket').hidden = false;
    $('#bagTotal').textContent = data.fish_sold ? `本轮已出售 · 另存 ${count} 条` :
      count ? `${count} 条可售 · 共 ${amount} 小镇币` : '在鱼类图鉴中查看收购价';
    $('#btnBag').classList.toggle('has-catch', count>0 && !data.fish_sold);
    $('#btnBag').title = count ? `背包 · ${count} 条鱼获` : '背包';
    const roof = $('.xz-roof[data-building="fishmarket"] .res');
    if (roof) roof.textContent = data.fish_sold ? '本轮已出售' : count ? `${count} 条可售 · ${amount} 小镇币` : '查看鱼价';
  }
  function priceRow(fish, receipt) {
    const row = document.createElement('div');
    row.className = 'fish-row';
    row.dataset.species = fish.id;
    const image = document.createElement('img');
    image.src = `/xiaozhen/static/assets/ui/fish_${fish.id}.png`;
    image.alt = '';
    const title = document.createElement('b');
    title.textContent = fish.name;
    const unit = document.createElement('span');
    unit.textContent = receipt ? `${fish.count} 条 × ${fish.price}` : `${fish.price} 小镇币/条`;
    row.append(image,title,unit);
    if (receipt) {
      const line = document.createElement('strong');
      line.textContent = `${fish.count * fish.price} 小镇币`;
      row.append(line);
    }
    return row;
  }
  let selling = false, refreshNo = 0;
  function showShop(receipt) {
    const all = basket(), caught = all.filter(x => x.count);
    const {count,amount} = total(caught);
    $('#fishPrice').textContent = data.npcs.zhoubo.announcement;
    $('#fishBasket').replaceChildren(...(receipt?.lines ?? caught).map(row=>priceRow(row,true)));
    $('#fishQuoteList').replaceChildren(...all.map(row=>priceRow(row,false)));
    $('#fishBoard').open = !count && !receipt;
    const afterSale = data.current.round_no === data.current.total_rounds ? '已完成最后一轮收购。新鱼获仍可留在背包和图鉴中。' :
      '本轮已出售。完成正式经营复盘、进入下一轮后可再次出售。';
    $('#fishInventory').textContent = data.fish_sold ? afterSale :
      count ? `共 ${count} 条，合计 ${amount} 小镇币。每轮只能出售一次。` : '没有可出售的鱼获。到小渔房领取鱼竿，沿栈道去钓点。';
    $('#saleReceipt').hidden = !receipt;
    sale.disabled = selling || !count || data.fish_sold;
    sale.textContent = data.fish_sold ? '本轮已出售' : count ? `出售全部鱼获 · ${amount} 小镇币` : '暂无鱼获';
    $('#fishShop').hidden = false;
    $('#fishShop').scrollTop = 0;
  }
  sale.onclick = async () => {
    if (selling || sale.disabled) return;
    selling = sale.disabled = true;
    ++refreshNo;
    try {
      await S.moveSync;
      const result = await post('fish', {pid:S.pid, round_no:data.current.round_no});
      const coins = result.coins;
      data.wallet = result.wallet;
      data.fish_sold = true;
      fishing.renderBag(result.inventory);
      render();
      if (!$('#fishShop').hidden) {
        showShop(result);
        $('#saleReceipt').textContent = `已售出 ${result.count} 条 · 钱包 +${coins} 小镇币`;
      }
      toast(`渔获售出 · +${coins} 小镇币`);
    } catch (e) {
      selling = false;
      await S.market.refresh();
      if (!$('#fishShop').hidden) showShop();
      toast(e.message);
    } finally { selling = false; }
  };
  $('#visitFishMarket').onclick = () => { closeAll(); visitMapPlace(shop); };
  $('#savingDesk').onclick = () => navigate('bank');
  $('#marketDesk').onclick = $('#termDesk').onclick = () => navigate('solo');
  // 建筑与大厅共用项目页和同一份进度。其他地标指向所属项目，不再显示多人占位页。
  const places = {
    cafe: ['cafe', '咖啡店经营与财务', '栖木咖啡 · 经营、剧情与工作台'],
    bank: ['bank', '银行授信与风险管理', '小镇银行 · 授信、风控与柜台'],
    warehouse: ['supply', '采购、库存与国际贸易', '港口仓储 · 补货、订货与运输'],
    grocery: ['competition', '市场竞争与公共政策', '陈姐杂货铺 · 定价、抽佣与政策'],
    academy: ['digital', '数据分析', '智商博学学苑 · 消费分群、定价与预测'],
    fishmarket: [null, '周伯渔市', '港湾 · 查看鱼价、出售背包里的鱼获'],
  };
  const aliases = {accounting:'cafe', auction:'grocery', caravan:'warehouse', farmhouse:'warehouse',
    solar_office:'grocery', mining:'warehouse', observatory:'academy', institute:'academy'};
  const info = b => places[aliases[b.id] || b.id];
  S.market = {
    quote, bagSummary, sold:() => data.fish_sold,
    place: b => !!info(b),
    title: b => info(b)?.[1],
    label(b, name, detail, action) {
      const place = info(b);
      if (place) {
        name.textContent = place[1];
        detail.textContent = place[2];
        action.textContent = place[0] ? '进入实验' : '走过去';
      }
    },
    enter(b) {
      const place = info(b);
      if (!place) return false;
      if (b.id === 'fishmarket') showShop();
      else navigate(place[0]);
      return true;
    },
  };
  S.destinations = [...Object.keys(places),'fishing_hut'].map(id=>S.world.buildings.find(b=>b.id===id)).filter(Boolean);
  for (const b of S.world.buildings.filter(S.market.place)) {
    const el = $(`.xz-roof[data-building="${b.id}"]`);
    if (!el) continue;
    el.classList.remove('soonc');
    el.querySelector('em').classList.remove('soon');
    el.querySelector('em').textContent = '开放';
    const place = info(b);
    // 五个项目使用完整门牌，分支地标与渔市仍是可点的小标签。
    if (places[b.id]?.[0]) el.dataset.project = place[0];
    el.querySelector('.k span').textContent = place[0] ? '单人综合实验' : '港湾 · 鱼获收购';
    el.querySelector('b').textContent = aliases[b.id] ? b.name : place[1];
    el.querySelector('p').textContent = aliases[b.id] ? place[1] : place[2];
    el.querySelector('.go').textContent = place[0] ? '进入实验' : '走过去';
  }
  // 行情可能在地图静止后才就绪（含手动重连）。
  if (S.scene) S.scene.roofView = null;
  function render() {
    const w = data.wallet;
    $('#townRole').textContent = w.role || '小镇居民';
    $('#walletHandle').textContent = w.badge ? '⚓ 个人钱包 · 港湾鱼获纪念章' : '个人钱包';
    $('#townCoins').textContent = `${w.balance.toLocaleString('zh-CN')} 小镇币`;
    $('#walletTotal').textContent = `${$('#townCoins').textContent} · 活期 ${w.savings ?? 0} 小镇币`;
    $('#townEntries').replaceChildren(...w.entries.map(entry => {
      const li = document.createElement('li');
      const memo = document.createElement('span');
      const amount = document.createElement('strong');
      memo.textContent = entry.memo;
      amount.textContent = `${entry.amount > 0 ? '+' : ''}${entry.amount}`;
      const date = document.createElement('small');
      date.textContent = `${entry.ts}　余额 ${entry.balance}`;
      li.append(memo, amount, date);
      return li;
    }));
    $('#marketQuote').textContent = `第 ${data.current.round_no} 轮`;
    bagSummary();
    const cafe = $('.xz-roof[data-building="cafe"]');
    if (cafe) cafe.dataset.risk = data.market.arrears || data.market.credit < 300000 ? 'high' : 'normal';
    $('#marketBar').hidden = false;
    document.body.classList.add('market-on');
    $('#marketHall').hidden = false;
  }
  render();
  S.market.refresh = async () => {
    if (selling) return;
    const request = ++refreshNo;
    try {
      const current = await snapshot();
      if (!selling && request === refreshNo) {
        data = current;
        render();
        if (!$('#bagPanel').hidden) fishing.renderBag();
        if (!$('#fishShop').hidden && ($('#saleReceipt').hidden || !data.fish_sold)) showShop();
      }
    } catch { /* 地图与原实验不依赖行情刷新。 */ }
  };
  window.addEventListener('focus', () => { if (!S.experimentOpen) S.market.refresh(); });
};
