/* 经管实验 · 前端（Phaser 3）
 * 等角 2:1：世界格 (i, j) → 屏幕 x = OX + (i − j)·32，y = OY + (i + j)·16
 * 图层：地面分块（四季）→ 物件/人物按 y 排序 → 昼夜色调 → 灯光（ADD 混合）→ 天气粒子
 */
(() => {
  'use strict';
  const XZ = window.__XZ_BASE__ ?? '/xiaozhen';
  const $ = (s) => document.querySelector(s);
  const setText = (el, value) => { if (el.textContent !== value) el.textContent = value; };
  const escapeText = value => String(value ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const API = (p, body) => fetch((p.startsWith('/') && !p.startsWith(XZ + '/') ? XZ + p : p), body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {}).then(r => r.json());
  const HW = 32, HH = 16;
  // 顺序对应人物图集的八行，顺时针从正右开始。
  const FACINGS = ['right', 'downRight', 'down', 'downLeft', 'left', 'upLeft', 'up', 'upRight'];
  const WALK_SPEED = 3.8, RUN_SPEED = 6.4; // 地图格 / 秒
  const SNAPSHOT_DELAY = 330; // 覆盖 250ms 广播间隔及其抖动

  const S = {
    receipts: {},
    world: null, season: 'summer', player: null, pid: null, mode: 'guide', lookIdx: 0, state: null,
    npcSprites: {}, forageSprites: {}, follow: null, chatNpc: null, fishing: null,
    keys: null, routeVersion: 0, roamPath: [], moveSync: Promise.resolve(), hour: 12,
  };

  // ------------------------------------------------------------ 坐标
  const iso = (i, j) => ({ x: S.world.origin[0] + (i - j) * HW, y: S.world.origin[1] + (i + j) * HH });
  const gridPoint = (x, y) => {
    const a = (x - S.world.origin[0]) / HW, b = (y - S.world.origin[1]) / HH;
    return { i: (a + b) / 2, j: (b - a) / 2 };
  };
  function toGrid(x, y) {
    const p = gridPoint(x, y);
    return { i: Math.floor(p.i), j: Math.floor(p.j) };
  }
  function inTown(i, j) {
    const { edge, grid } = S.world;
    return i >= edge && j >= edge && i < grid - edge && j < grid - edge;
  }
  const walkable = (i, j) => inTown(i, j) && !S.world.collision[j * S.world.grid + i];

  // 矩形视口的四个角都必须落在菱形地形上，且镜头中心不能越过开放边线。
  function centerOnTown(cam, x, y) {
    const { grid, edge, scenery = 0 } = S.world;
    const extent = grid + 2 * scenery;
    const halfSpan = ((cam.width + 4) / HW + (cam.height + 4) / HH) / 4;
    const zoom = Math.max(S.mapZoom, 2 * halfSpan / extent);
    if (cam.zoom !== zoom) cam.setZoom(zoom);
    const inset = Math.min(grid / 2, Math.max(edge, halfSpan / zoom - scenery));
    const p = gridPoint(x, y);
    const bounded = iso(Phaser.Math.Clamp(p.i, inset, grid - inset), Phaser.Math.Clamp(p.j, inset, grid - inset));
    cam.centerOn(bounded.x, bounded.y);
  }

  function drawTownBoundary(scene) {
    const lo = S.world.edge, hi = S.world.grid - lo;
    const corners = [[lo, lo], [hi, lo], [hi, hi], [lo, hi]];
    const line = scene.add.graphics().setDepth(-4);
    const points = corners.map(([i, j]) => iso(i, j));
    line.lineStyle(5, 0x41382a, .85).strokePoints(points, true);
    line.lineStyle(2, 0xf5cf7a, 1).strokePoints(points, true);
    for (let side = 0; side < corners.length; side++) {
      const a = corners[side], b = corners[(side + 1) % corners.length];
      const count = Math.ceil((hi - lo) / 12);
      for (let n = 0; n < count; n++) {
        const t = (n + .5) / count;
        const i = Phaser.Math.Linear(a[0], b[0], t), j = Phaser.Math.Linear(a[1], b[1], t);
        const p = iso(i, j);
        const townSide = side % 2 === 1;
        scene.add.text(p.x, p.y, townSide ? '经管实验' : '模拟实验', {
          fontFamily: 'Microsoft YaHei, sans-serif', fontSize: '16px', fontStyle: 'bold',
          color: '#fff4cf', backgroundColor: townSide ? '#34483d' : '#534432', padding: { x: 9, y: 3 },
          resolution: 2,
        }).setOrigin(.5).setRotation(Math.atan(townSide ? -.5 : .5)).setDepth(-3);
      }
    }
  }

  // 距最外可走界线三格开始缓行。只削减朝外的分量，沿边和折返均以正常速度行走。
  function outwardScale(position, direction) {
    const distance = direction < 0 ? position - S.world.edge : S.world.grid - S.world.edge - position;
    const u = Phaser.Math.Clamp(distance / 3, 0, 1);
    return .25 + .75 * u * u * (3 - 2 * u);
  }

  function groundChunks(world) {
    if (world.ground_chunks) return world.ground_chunks;
    const cols = Math.ceil(world.image[0] / world.chunk), rows = Math.ceil(world.image[1] / world.chunk);
    return Array.from({ length: cols * rows }, (_, n) => [n % cols, Math.floor(n / cols)]);
  }

  // 每个子步小于一格。只截断撞墙的分量，让剩余位移沿障碍边缘继续。
  function slideStep(me, dx, dy) {
    let x = me.gridX + dx, y = me.gridY + dy;
    const i = Math.floor(x), j = Math.floor(y);
    const edge = (cell, delta) => delta > 0 ? cell + 1 - 1e-6 : cell + 1e-6;
    if (i !== me.gi && !walkable(i, me.gj)) x = edge(me.gi, dx);
    if (j !== me.gj && !walkable(me.gi, j)) y = edge(me.gj, dy);
    if (!walkable(Math.floor(x), Math.floor(y))) {
      // 两个侧邻格均可走、对角格被占时，按穿过第一条格线的先后决定贴哪一边。
      const hitX = (edge(me.gi, dx) - me.gridX) / dx;
      const hitY = (edge(me.gj, dy) - me.gridY) / dy;
      if (hitX < hitY) y = edge(me.gj, dy);
      else x = edge(me.gi, dx);
    }
    return { x, y };
  }

  // ------------------------------------------------------------ 昼夜：按小时插值色调与亮度
  const LIGHT_KEYS = [
    [0, 0x2a3a66, .58], [4.5, 0x2a3a66, .55], [5.5, 0x8a6a8a, .35], [6.5, 0xffc89a, .18], [8, 0xffffff, 0],
    [16, 0xffffff, 0], [17.3, 0xffb070, .2], [18.6, 0xe0705a, .3], [19.6, 0x4a3a78, .45], [21, 0x2a3a66, .56], [24, 0x2a3a66, .58],
  ];
  function mixColor(a, b, t) {
    const ch = shift => Math.round(((a >> shift) & 255) * (1 - t) + ((b >> shift) & 255) * t);
    return (ch(16) << 16) | (ch(8) << 8) | ch(0);
  }
  function lightAt(h) {
    for (let k = 0; k < LIGHT_KEYS.length - 1; k++) {
      const [h0, c0, a0] = LIGHT_KEYS[k], [h1, c1, a1] = LIGHT_KEYS[k + 1];
      if (h >= h0 && h <= h1) {
        const t = (h - h0) / (h1 - h0 || 1);
        return { color: mixColor(c0, c1, t), alpha: a0 + (a1 - a0) * t };
      }
    }
    return { color: 0xffffff, alpha: 0 };
  }
  const nightness = (h) => (h >= 19 || h < 5.5) ? 1 : (h >= 17.5 ? (h - 17.5) / 1.5 : (h < 7 ? (7 - h) / 1.5 : 0));
  const periodIcon = { 黎明: '🌅', 上午: '☀', 中午: '☀', 下午: '🌤', 傍晚: '🌇', 夜晚: '🌙' };

  // ------------------------------------------------------------ Phaser 场景
  class Town extends Phaser.Scene {
    constructor() { super('town'); }

    preload() {
      const w = S.world;
      const bar = (v, t) => { $('#loadingBar').style.width = (v * 100).toFixed(0) + '%'; if (t) $('#loadingText').textContent = t; };
      this.load.on('progress', (v) => bar(v));
      this.loadSeason(S.season, false);
      for (const n of S.npcList) {
        this.load.spritesheet('c_' + n.id, `${XZ}/static/assets/chars/${n.id}.png?v=walk8`, { frameWidth: 32, frameHeight: 48 });
        this.load.image('p_' + n.id, `${XZ}/static/assets/chars/${n.id}_portrait.png`);
      }
      for (let k = 0; k < 4; k++) this.load.spritesheet('c_player_' + k, `${XZ}/static/assets/chars/player_${k}.png?v=walk8`, { frameWidth: 32, frameHeight: 48 });
      for (const n of ['glow', 'marker', 'bobber', 'tile_cursor', 'p_snow', 'p_rain', 'p_petal', 'p_leaf', 'p_sand', 'p_firefly'])
        this.load.image(n, `${XZ}/static/assets/ui/${n}.png`);
      for (const f of w.forage) this.load.image('item_' + f.id, `${XZ}/static/assets/ui/item_${f.id}.png`);
    }

    /** 按季节加载地面分块与精灵（四季切换时调用） */
    loadSeason(season, start = true) {
      const w = S.world;
      for (const [cx, cy] of groundChunks(w)) {
        const key = `g_${season}_${cx}_${cy}`;
        if (!this.textures.exists(key)) this.load.image(key, `${XZ}/static/assets/ground/${season}_${cx}_${cy}.png?v=${w.version}`);
      }
      for (const [k, m] of Object.entries(w.sprites)) {
        const key = `s_${k}_${season}`;
        const revision = k.startsWith('b_') || k === 'plaza_sign' ? '?v=signs1' : '';
        if (!this.textures.exists(key)) this.load.spritesheet(key, `${XZ}/static/assets/sprites/${k}_${season}.png${revision}`, { frameWidth: m.w, frameHeight: m.h });
      }
      if (start) {
        this.load.once('complete', (_loader, _loaded, failed) => {
          S.loadingSeason = false;
          if (!failed && S.state?.clock.season === season) {
            const previous = S.season;
            this.applySeason(season);
            this.releaseSeason(previous);
          } else {
            this.releaseSeason(season);
            if (failed) this.seasonRetryAt = performance.now() + 3000;
          }
        });
        this.load.start();
      }
    }

    releaseSeason(season) {
      for (const [cx, cy] of groundChunks(S.world)) {
        const key = `g_${season}_${cx}_${cy}`;
        if (this.textures.exists(key)) this.textures.remove(key);
      }
      for (const id of Object.keys(S.world.sprites)) {
        const key = `s_${id}_${season}`;
        if (this.textures.exists(key)) this.textures.remove(key);
      }
    }

    create() {
      const w = S.world;
      this.cameras.main.setBackgroundColor('#2f6b55');
      this.cameras.main.setBounds(0, 0, w.image[0], w.image[1]);
      // 地面
      this.groundTiles = [];
      for (const [cx, cy] of groundChunks(w)) {
        const key = `g_${S.season}_${cx}_${cy}`;
        if (!this.textures.exists(key) || this.textures.get(key).key === '__MISSING') continue;
        const img = this.add.image(cx * w.chunk, cy * w.chunk, key).setOrigin(0).setDepth(-10);
        img.cx = cx; img.cy = cy;
        this.groundTiles.push(img);
      }
      this.waterShimmer();
      // 物件
      this.objs = [];
      for (const o of w.objects) {
        const key = `s_${o.key}_${S.season}`;
        const spr = this.add.image(o.x, o.y, key, 0).setOrigin(0).setDepth(o.d);
        spr.okey = o.key; spr.meta = o;
        if (o.anim === 'sway') { spr.phase = Math.random() * 6; }
        if (o.anim === 'bob') { spr.baseY = o.y; spr.phase = Math.random() * 6; }
        this.objs.push(spr);
      }
      // 房顶悬浮卡片（DOM 层，随镜头定位）：点卡片 / 点房子 / 漫游时靠近门口，三种方式都能触发
      this.roofs = buildRoofs();
      // 光源（夜间）
      this.lights_ = w.lights.map(L => {
        const g = this.add.image(L.x, L.y, 'glow').setDepth(8e5).setBlendMode(Phaser.BlendModes.ADD).setAlpha(0);
        g.setScale(L.r / 48);
        g.kind = L.kind; g.base = L.kind === 'window' ? .55 : L.kind === 'beacon' ? .9 : .8;
        g.flick = Math.random() * 10;
        if (L.kind !== 'window') g.setTint(L.kind === 'fire' ? 0xffa050 : 0xffd890);
        return g;
      });
      // 昼夜覆盖层（固定在镜头上）
      this.tint = this.add.rectangle(0, 0, 2, 2, 0x000000, 0).setOrigin(.5).setScrollFactor(0).setDepth(7e5).setBlendMode(Phaser.BlendModes.MULTIPLY);
      this.skyWash = this.textures.createCanvas('sky-wash', 2, 128);
      this.tint2 = this.add.image(0, 0, 'sky-wash').setScrollFactor(0).setDepth(7e5 + 1);
      // 天气
      this.weather = this.add.particles(0, 0, 'p_snow', {
        x: { min: 0, max: 2200 }, y: -20, lifespan: 9000, speedY: { min: 40, max: 90 }, speedX: { min: -20, max: 20 },
        quantity: 2, frequency: 60, scale: { min: .8, max: 1.6 }, alpha: { start: .95, end: .7 }, emitting: false,
      }).setScrollFactor(0).setDepth(9.5e5);
      this.fireflies = this.add.particles(0, 0, 'p_firefly', {
        x: { min: 0, max: 2200 }, y: { min: 0, max: 1400 }, lifespan: 4000, speed: { min: 4, max: 16 }, quantity: 1, frequency: 260,
        alpha: { start: 0, end: 0, ease: 'Sine.easeInOut' }, blendMode: 'ADD', emitting: false,
      }).setScrollFactor(0).setDepth(9.4e5);
      this.indexScenery();
      // 鼠标格子光标
      this.cursor = this.add.image(0, 0, 'tile_cursor').setDepth(-5).setAlpha(0);
      this.routePin = this.add.image(0, 0, 'marker').setOrigin(.5, 1).setDepth(8e5).setVisible(false);
      // 输入
      this.keys = this.input.keyboard.addKeys('W,A,S,D,UP,DOWN,LEFT,RIGHT,E,F,SPACE,SHIFT', false);
      this.input.keyboard.on('keydown-E', () => roamAction('E'));
      this.input.keyboard.on('keydown-F', () => roamAction('F'));
      drawTownBoundary(this);
      S.mapZoom = window.innerWidth < 900 ? .8 : 1.15;
      this.setupCamera();
      this.input.on('pointermove', (p) => {
        if (p.isDown && this.dragMoved) return;
        const g = toGrid(p.worldX, p.worldY);
        if (S.me && walkable(g.i, g.j)) { const c = iso(g.i + .5, g.j + .5); this.cursor.setPosition(c.x, c.y).setAlpha(.9); }
        else this.cursor.setAlpha(0);
      });
      this.input.on('pointerup', (p) => {
        if (this.dragMoved || p.button > 0 || busy() || S.fishing || !S.me) return;
        const hit = this.hitNpc(p.worldX, p.worldY);
        if (hit) return onNpcClick(hit);
        const bh = hitBuilding(p.worldX, p.worldY);
        if (bh) return visitMapPlace(bh);
        const g = toGrid(p.worldX, p.worldY);
        if (fishing.targetWater(g.i, g.j)) {
          setMode('roam');
          return fishing.startFishing([g.i, g.j]);
        }
        roamTo(g.i, g.j);
      });
      const start = iso(S.world.start[0], S.world.start[1]);
      centerOnTown(this.cameras.main, start.x, start.y - 60);
      this.t0 = performance.now();
      $('#loading').classList.add('done');
      buildMinimap();
    }

    waterShimmer() {
      // 在水面格上随机闪烁的高光短线（动画水面）
      const w = S.world, G = w.grid; this.glints = [];
      const waterIdx = new Set([10, 11, 12]);
      const cand = [];
      for (let j = 0; j < G; j++) for (let i = 0; i < G; i++) if (waterIdx.has(w.terrain[j * G + i])) cand.push([i, j]);
      for (let k = 0; k < Math.min(520, cand.length); k++) {
        const [i, j] = cand[Math.floor(Math.random() * cand.length)];
        const p = iso(i + Math.random(), j + Math.random());
        const g = this.add.rectangle(p.x, p.y, 6 + Math.random() * 6, 2, 0xe8f6ff).setAlpha(0).setDepth(-9);
        g.ph = Math.random() * 8; g.sp = .6 + Math.random() * .8; g.ox = p.x;
        this.glints.push(g);
      }
    }

    setupCamera() {
      const cam = this.cameras.main;
      this.scale.on('resize', () => centerOnTown(cam, cam.midPoint.x, cam.midPoint.y));
      let drag = null;
      this.panVelocity = { x: 0, y: 0 };
      const stop = () => { this.panVelocity.x = 0; this.panVelocity.y = 0; };
      const mapTarget = el => el instanceof Element && el.closest('#game, .xz-roof');
      window.addEventListener('pointerdown', e => {
        if (!mapTarget(e.target) || !e.isPrimary || e.button !== 0 || !S.me || busy() || S.fishing) return;
        if (!$('#bagPanel').hidden) closeAll();
        stop();
        drag = { id: e.pointerId, x: e.clientX, y: e.clientY, at: e.timeStamp };
        this.dragMoved = false;
      }, true);
      window.addEventListener('pointermove', e => {
        if (drag?.id !== e.pointerId) return;
        const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
        if (!this.dragMoved && Math.hypot(dx, dy) > 5) {
          this.dragMoved = true;
          setMode('guide');
        }
        if (this.dragMoved) {
          const dt = Math.max(4, e.timeStamp - drag.at);
          const vx = -dx / cam.zoom, vy = -dy / cam.zoom;
          centerOnTown(cam, cam.scrollX + cam.width / 2 + vx, cam.scrollY + cam.height / 2 + vy);
          const blend = 1 - Math.exp(-dt / 28);
          this.panVelocity.x += (Phaser.Math.Clamp(vx / dt, -2, 2) - this.panVelocity.x) * blend;
          this.panVelocity.y += (Phaser.Math.Clamp(vy / dt, -2, 2) - this.panVelocity.y) * blend;
          drag.x = e.clientX; drag.y = e.clientY; drag.at = e.timeStamp;
          this.cursor.setAlpha(0);
        }
      }, true);
      const release = e => {
        if (drag?.id !== e.pointerId) return;
        if (e.type === 'pointercancel' || e.timeStamp - drag.at > 80 ||
            window.matchMedia('(prefers-reduced-motion: reduce)').matches) stop();
        drag = null;
      };
      window.addEventListener('pointerup', release, true);
      window.addEventListener('pointercancel', release, true);
      window.addEventListener('wheel', e => {
        if (!mapTarget(e.target) || !S.me || busy() || S.fishing || e.ctrlKey) return;
        e.preventDefault();
        setMode('guide');
        stop();
        const unit = e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? cam.height : 1;
        centerOnTown(cam, cam.scrollX + cam.width / 2 + e.deltaX * unit / cam.zoom,
          cam.scrollY + cam.height / 2 + e.deltaY * unit / cam.zoom);
      }, { passive: false });
      window.addEventListener('blur', () => { drag = null; stop(); });
      this.coastCamera = delta => {
        if (drag) return;
        const v = this.panVelocity;
        if (S.follow || Math.abs(v.x) + Math.abs(v.y) < .015) { stop(); return; }
        const decay = Math.exp(-Math.min(64, delta) / 105);
        centerOnTown(cam, cam.scrollX + cam.width / 2 + v.x * 105 * (1 - decay),
          cam.scrollY + cam.height / 2 + v.y * 105 * (1 - decay));
        v.x *= decay; v.y *= decay;
      };
    }

    hitNpc(x, y) {
      let best = null, bd = 30;
      for (const [id, s] of Object.entries(S.npcSprites)) {
        if (!s.visible) continue;
        const d = Math.hypot(s.x - x, (s.y - 22) - y);
        if (!s.data_?.indoors && d < bd) { best = id; bd = d; }
      }
      return best;
    }

    applySeason(season) {
      S.season = season;
      for (const g of this.groundTiles) g.setTexture(`g_${season}_${g.cx}_${g.cy}`);
      for (const o of this.objs) { const f = o.frame.name; o.setTexture(`s_${o.okey}_${season}`, Math.min(f, o.meta.frames - 1)); }
      this._wea = null;
      this.setWeather(S.state?.clock?.weather);
      buildMinimap();
    }

    setWeather(wea) {
      const e = this.weather;
      if (wea === this._wea && this._weatherSeason === S.season) return;
      this._wea = wea;
      this._weatherSeason = S.season;
      const cfg = {
        小雪: ['p_snow', 2, 70, [40, 90], [-20, 20], 9000], 大雪: ['p_snow', 5, 30, [60, 120], [-40, 10], 8000],
        小雨: ['p_rain', 4, 20, [520, 680], [-60, -40], 1600], 雷阵雨: ['p_rain', 8, 10, [700, 900], [-90, -60], 1300],
        落叶风: ['p_leaf', 1, 160, [30, 70], [40, 90], 12000], 花瓣风: ['p_petal', 1, 140, [25, 60], [30, 70], 12000],
        沙尘: ['p_sand', 6, 20, [-10, 20], [180, 300], 6000],
      }[wea];
      let tex = null;
      if (!cfg) {
        // 季节默认点缀：秋落叶、春花瓣、冬零星雪
        tex = { autumn: ['p_leaf', 1, 420, [25, 55], [30, 70], 12000], spring: ['p_petal', 1, 480, [20, 50], [20, 60], 12000],
          winter: ['p_snow', 1, 220, [30, 60], [-15, 15], 12000] }[S.season];
      }
      const c = cfg || tex;
      if (!c) { e.stop(); this._weaTex = null; return; }
      e.setTexture(c[0]); this._weaTex = c[0];
      e.setConfig({ x: { min: -200, max: 2400 }, y: c[0] === 'p_sand' ? { min: 0, max: 1300 } : -20, lifespan: c[5], quantity: c[1], frequency: c[2],
        speedY: { min: c[3][0], max: c[3][1] }, speedX: { min: c[4][0], max: c[4][1] }, rotate: c[0] === 'p_rain' ? 0 : { min: 0, max: 360 },
        scale: { min: .8, max: 1.6 }, alpha: c[0] === 'p_sand' ? { start: .5, end: 0 } : { start: .95, end: .75 } });
      e.start();
    }

    // 静态景物按其完整包围盒入桶。镜头跨桶才更新显示列表，避免离屏精灵参与绘制和深度排序。
    indexScenery() {
      this.sceneryCells = new Map();
      this.activeScenery = new Set();
      for (const obj of [...this.groundTiles, ...this.objs, ...this.glints, ...this.lights_]) {
        const b = obj.getBounds();
        for (let j = Math.floor((b.top - 4) / 512); j <= Math.floor((b.bottom + 4) / 512); j++) {
          for (let i = Math.floor((b.left - 4) / 512); i <= Math.floor((b.right + 4) / 512); i++) {
            const key = j * 1024 + i;
            if (!this.sceneryCells.has(key)) this.sceneryCells.set(key, []);
            this.sceneryCells.get(key).push(obj);
          }
        }
        this.children.remove(obj);
      }
    }

    updateScenery(cam) {
      const halfW = cam.width / (2 * cam.zoom), halfH = cam.height / (2 * cam.zoom);
      const x = cam.scrollX + cam.width / 2, y = cam.scrollY + cam.height / 2;
      const left = Math.floor((x - halfW) / 512), right = Math.floor((x + halfW) / 512);
      const top = Math.floor((y - halfH) / 512), bottom = Math.floor((y + halfH) / 512);
      const prev = this.sceneryView;
      if (prev && left === prev.left && top === prev.top && right === prev.right && bottom === prev.bottom) return;
      this.sceneryView = { left, top, right, bottom };
      const next = new Set();
      for (let j = top; j <= bottom; j++) {
        for (let i = left; i <= right; i++) {
          const cell = this.sceneryCells.get(j * 1024 + i);
          if (cell) for (const obj of cell) next.add(obj);
        }
      }
      for (const obj of this.activeScenery) if (!next.has(obj)) this.children.remove(obj);
      this.nearAnimated = []; this.nearGlints = []; this.nearLights = [];
      for (const obj of next) {
        if (!this.activeScenery.has(obj)) this.children.add(obj);
        if (obj.meta?.anim) this.nearAnimated.push(obj);
        else if (obj.ox !== undefined) this.nearGlints.push(obj);
        else if (obj.kind) this.nearLights.push(obj);
      }
      this.activeScenery = next;
    }

    // -------------------------------------------------------- 每帧
    update(time, delta) {
      const t = time / 1000;
      // 风吹树草（3 帧来回）、风车、篝火、船只起伏
      const cam = this.cameras.main;
      this.coastCamera(delta);
      const renderAt = performance.now() - SNAPSHOT_DELAY;
      for (const s of Object.values(S.npcSprites)) {
        if (!s.visible) continue;
        renderNetworkActor(s, renderAt);
        if (s.lastDrawX === s.x && s.lastDrawY === s.y && !s.bubbleBox) continue;
        s.lastDrawX = s.x; s.lastDrawY = s.y;
        if (s.depth !== s.y + 8) s.setDepth(s.y + 8);
        s.label.setPosition(s.x, s.y - 52);
        if (s.bubbleBox) s.bubbleBox.setPosition(s.x, s.y - 64);
        if (s.emo) s.emo.setPosition(s.x + 14, s.y - 58);
      }
      // 玩家
      if (S.me) this.updatePlayer(delta);
      if (S.follow) {
        const s = S.follow === 'me' ? S.me : S.npcSprites[S.follow];
        if (s) {
          const pan = S.follow === 'me' && this.modePan;
          if (pan) {
            pan.elapsed += delta;
            const t = Math.min(1, pan.elapsed / pan.duration);
            const ease = t * t * (3 - 2 * t);
            centerOnTown(cam, Phaser.Math.Linear(pan.x, s.x, ease), Phaser.Math.Linear(pan.y, s.y - 40, ease));
            if (t === 1) this.modePan = null;
          } else {
            const blend = 1 - Math.exp(-delta / 100);
            centerOnTown(cam, cam.midPoint.x + (s.x - cam.midPoint.x) * blend, cam.midPoint.y + (s.y - 40 - cam.midPoint.y) * blend);
          }
        }
      }
      this.updateScenery(cam);
      const windF = Math.sin(t * 1.3);
      for (const o of this.nearAnimated) {
        let frame = o.frame.name;
        if (o.meta.anim === 'sway') {
          const v = Math.sin(t * 1.6 + o.phase) + windF * .4;
          frame = v > .55 ? 2 : v < -.55 ? 0 : 1;
        } else if (o.meta.anim === 'loop') frame = Math.floor(t * 6 + o.meta.x) % o.meta.frames;
        else if (o.meta.anim === 'bob') o.y = o.baseY + Math.sin(t * 1.8 + o.phase) * 1.5;
        if (frame !== o.frame.name) o.setFrame(frame);
      }
      for (const g of this.nearGlints) {
        const v = Math.sin(t * g.sp + g.ph);
        g.setAlpha(v > .75 ? (v - .75) * 3 : 0);
        g.x = g.ox + Math.sin(t * .5 + g.ph) * 3;
      }
      // 昼夜
      const h = S.hour;
      // 固定图层同样受相机中心缩放。以视口中心对齐，四边各留一像素抵消取整。
      if (this.tintWidth !== cam.width || this.tintHeight !== cam.height || this.tintZoom !== cam.zoom) {
        this.tintWidth = cam.width; this.tintHeight = cam.height; this.tintZoom = cam.zoom;
        for (const layer of [this.tint, this.tint2]) {
          layer.setPosition(cam.width / 2, cam.height / 2)
            .setDisplaySize((cam.width + 2) / cam.zoomX, (cam.height + 2) / cam.zoomY);
        }
      }
      const night = nightness(h);
      if (h !== this.tintHour) {
        this.tintHour = h;
        const L = lightAt(h);
        this.tint.setFillStyle(L.color, 1).setAlpha(Math.min(1, L.alpha * 1.25)).setVisible(L.alpha > 0);
        const dawn = Math.max(0, 1 - Math.abs(h - 6.5) / 1.6);
        const dusk = Math.max(0, 1 - Math.abs(h - 18.2) / 1.8);
        const glow = Math.max(dawn, dusk);
        const skyColor = mixColor(0x0a183b, dawn > dusk ? 0xffc6ae : 0xffa466, glow);
        const skyAlpha = Math.max(night * .23, glow * .24);
        if (skyAlpha && this.skyColor !== skyColor) {
          this.skyColor = skyColor;
          const ctx = this.skyWash.context, gradient = ctx.createLinearGradient(0, 0, 0, 128);
          const color = '#' + skyColor.toString(16).padStart(6, '0');
          gradient.addColorStop(0, color); gradient.addColorStop(1, color + '20');
          ctx.clearRect(0, 0, 2, 128); ctx.fillStyle = gradient; ctx.fillRect(0, 0, 2, 128);
          this.skyWash.refresh();
        }
        this.tint2.setAlpha(skyAlpha).setVisible(skyAlpha > 0);
      }
      for (const g of this.nearLights) {
        if (!night) { if (g.alpha) g.setAlpha(0); continue; }
        const fl = g.kind === 'fire' ? .25 * Math.sin(t * 13 + g.flick) : g.kind === 'beacon' ? .3 * Math.sin(t * 2) : .05 * Math.sin(t * 3 + g.flick);
        g.setAlpha(Math.max(0, night * (g.base + fl)));
      }
      if (night > .6 && S.season === 'summer' && !this.fireflies.emitting) {
        this.fireflies.setConfig({ x: { min: 0, max: 2200 }, y: { min: 100, max: 1300 }, lifespan: 4000, speed: { min: 4, max: 14 }, quantity: 1, frequency: 240,
          alpha: { start: 1, end: 0 }, scale: { min: 1, max: 1.6 }, blendMode: 'ADD' });
        this.fireflies.start();
      } else if ((night <= .6 || S.season !== 'summer') && this.fireflies.emitting) this.fireflies.stop();
      placeRoofs(this);
      for (const f of Object.values(S.forageSprites)) { f.y = f.baseY + Math.sin(t * 3 + f.x) * 2; f.glow.setAlpha(.4 + .3 * Math.sin(t * 4 + f.x)); }
      if (this._mini === undefined || time - this._mini > 500) { this._mini = time; drawMinimapDots(); }
    }

    updatePlayer(delta) {
      const me = S.me;
      const keys = this.keys;
      const dt = Math.min(delta, 80) / 1000;
      const active = !S.fishing && !busy();
      const h = active ? Number(keys.D.isDown || keys.RIGHT.isDown) - Number(keys.A.isDown || keys.LEFT.isDown) : 0;
      const v = active ? Number(keys.S.isDown || keys.DOWN.isDown) - Number(keys.W.isDown || keys.UP.isDown) : 0;
      if ((h || v) && !$('#bagPanel').hidden) closeAll();
      if ((h || v) && (this.lastH !== h || this.lastV !== v)) setMode('roam');
      this.lastH = h; this.lastV = v;
      const wasRouting = S.roamPath.length > 0;
      const startX = me.x, startY = me.y;
      if ((h || v) && (S.waitingPath || S.roamPath.length || S.arrive)) cancelRoute();
      if (active && S.approach?.version === S.routeVersion) {
        const target = S.npcSprites[S.approach.id]?.data_;
        if (target && (target.indoors || Math.abs(target.i - me.gi) + Math.abs(target.j - me.gj) <= 2)) {
          approachNpc(target.id);
          return;
        }
      }
      const walking = active && (h || v || S.roamPath.length);
      const targetSpeed = walking ? (keys.SHIFT.isDown ? RUN_SPEED : WALK_SPEED) : 0;
      const change = dt * (walking ? 42 : 65);
      me.speed += Phaser.Math.Clamp(targetSpeed - me.speed, -change, change);
      if (!active) me.speed = 0;
      let budget = me.speed * dt;
      // 小步碰撞检查同时保留跨格的剩余距离，长按、转弯不在格心停顿。
      while (budget > .00001) {
        let di, dj, distance;
        if (h || v) {
          di = h / HW + v / HH;
          dj = -h / HW + v / HH;
          distance = Math.hypot(di, dj);
        } else if (active && S.roamPath.length) {
          const [i, j] = S.roamPath[0];
          di = i + .5 - me.gridX; dj = j + .5 - me.gridY;
          distance = Math.hypot(di, dj);
          if (distance < .00001) { S.roamPath.shift(); continue; }
        } else if (!wasRouting && me.keyboardMotion && !S.waitingPath) {
          di = me.keyboardMotion.i; dj = me.keyboardMotion.j; distance = 1;
        } else break;
        const routing = !h && !v && S.roamPath.length > 0;
        const step = Math.min(.15, budget);
        const vi = di / distance, vj = dj / distance;
        if (routing) me.keyboardMotion = null;
        // 寻路保持前进方向，使边界附近的路线也能准确到达格心。
        const si = outwardScale(me.gridX, vi), sj = outwardScale(me.gridY, vj);
        const scale = Math.min(vi ? si : 1, vj ? sj : 1);
        const travel = routing ? Math.min(distance, step * scale) : step;
        const dx = vi * travel * (routing ? 1 : si);
        const dy = vj * travel * (routing ? 1 : sj);
        const { x: gx, y: gy } = slideStep(me, dx, dy);
        if (gx === me.gridX && gy === me.gridY) {
          if (routing) cancelRoute();
          if (!h && !v) me.speed = 0;
          me.keyboardMotion = null;
          break;
        }
        // 松键的惯性沿实际滑动方向衰减，不再向已碰到的墙面施加位移。
        if (!routing) {
          const moved = Math.hypot(gx - me.gridX, gy - me.gridY);
          me.keyboardMotion = { i: (gx - me.gridX) / moved, j: (gy - me.gridY) / moved };
        }
        const i = Math.floor(gx), j = Math.floor(gy);
        const end = iso(gx, gy);
        const dir = facing(end.x - me.x, end.y - me.y);
        me.gridX = gx; me.gridY = gy;
        me.setPosition(end.x, end.y);
        if (routing && Math.hypot(di - dx, dj - dy) < .00001) S.roamPath.shift();
        if (i !== me.gi || j !== me.gj) {
          me.gi = i; me.gj = j;
          S.moveSync = S.moveSync.then(() => API('/api/move', { pid: S.pid, i, j, dir })).catch(() => toast('位置同步中断，请重新进入小镇'));
          updateRegion(i,j);
          if (!S.arrive && !S.roamPath.length) checkDoor(i,j);
          updateRoamActions();
          if (busy()) { me.speed = 0; me.keyboardMotion = null; break; }
        }
        budget -= routing ? travel / scale : step;
      }
      drawGait(me, me.x - startX, me.y - startY, S.npcSprites[S.chatNpc]);
      if (me.depth !== me.y + 8) me.setDepth(me.y + 8);
      me.label.setPosition(me.x, me.y - 52);
      if (me.bubbleBox) me.bubbleBox.setPosition(me.x, me.y - 64);
      if (this.routePin.visible && !S.roamPath.length) this.routePin.setVisible(false);
      if (active && !S.roamPath.length && S.arrive) {
        const arrive = S.arrive;
        S.arrive = null;
        arrive();
      }
    }
  }

  function facing(dx, dy) {
    return FACINGS[(Math.round(Math.atan2(dy, dx) / (Math.PI / 4)) + 8) % 8];
  }

  function drawGait(s, dx, dy, lookAt) {
    const moving = Math.abs(dx) + Math.abs(dy) > .001;
    let column = 0;
    if (moving) {
      s.dir = facing(dx, dy);
      // 用地面距离推进步相。同一只脚在转弯或切换跑步时继续完成当前一步。
      const a = dx / HW, b = dy / HH;
      s.stride = (s.stride + Math.hypot(a + b, b - a) / 4) % 1;
      column = 1 + Math.floor(8 * s.stride);
    } else if (lookAt && Math.hypot(lookAt.x - s.x, lookAt.y - s.y) > 1) {
      s.dir = facing(lookAt.x - s.x, lookAt.y - s.y);
    }
    const frame = FACINGS.indexOf(s.dir) * 9 + column;
    if (s.frame.name !== frame) s.setFrame(frame);
  }

  function busy() {
    return !$('#welcome').hidden || !$('#exp').hidden || !$('#run').hidden || !$('#chat').hidden ||
      !$('#hutPanel').hidden || !$('#fishShop').hidden ||
      document.activeElement?.matches('input, textarea');
  }

  function networkMotion(s, x, y, now, tile) {
    const p = iso(x + .5, y + .5);
    const samples = s.samples;
    const last = samples[samples.length - 1];
    if (!last || now - last.t > 1500) {
      samples.length = 0;
      s.setPosition(p.x, p.y);
    } else if (tile && last.tile && (tile.i !== last.tile.i || tile.j !== last.tile.j)) {
      // 两次广播之间可能经过路口，在实际经过的格心转身。
      const corner = iso(tile.i + .5, tile.j + .5);
      const before = Math.hypot(last.x - corner.x, last.y - corner.y);
      const after = Math.hypot(p.x - corner.x, p.y - corner.y);
      if (before > .01 && after > .01) {
        samples.push({ ...corner, t: last.t + (now - last.t) * before / (before + after) });
      }
    }
    samples.push({ ...p, t: now, tile });
    if (samples.length > 20) samples.splice(0, samples.length - 20);
  }

  function renderNetworkActor(s, time) {
    const samples = s.samples;
    if (!samples.length) return;
    while (samples.length > 1 && samples[1].t <= time) samples.shift();
    const a = samples[0], b = samples[1];
    const u = b ? Phaser.Math.Clamp((time - a.t) / (b.t - a.t), 0, 1) : 0;
    const x = b ? Phaser.Math.Linear(a.x, b.x, u) : a.x;
    const y = b ? Phaser.Math.Linear(a.y, b.y, u) : a.y;
    const partner = S.chatNpc === s.data_?.id && S.chatNpc ? S.me : S.npcSprites[s.data_?.chatting_with];
    drawGait(s, x - s.x, y - s.y, partner);
    s.setPosition(x, y);
  }

  // ------------------------------------------------------------ 角色
  function makeChar(scene, key, name, i, j, isNpc) {
    const p = iso(i + .5, j + .5);
    const s = scene.add.sprite(p.x, p.y, key, FACINGS.indexOf('down') * 9).setOrigin(.5, .94);
    s.gi = i; s.gj = j; s.gridX = i + .5; s.gridY = j + .5;
    s.dir = 'down'; s.stride = 0; s.speed = 0; s.samples = [];
    s.label = scene.add.text(p.x, p.y - 52, name, { fontFamily: 'Noto Sans SC, Microsoft YaHei', fontSize: '11px', color: '#fbf8f0',
      backgroundColor: isNpc ? 'rgba(30,51,41,.72)' : 'rgba(133,89,44,.9)', padding: { x: 4, y: 1 } }).setOrigin(.5, 1).setDepth(9.2e5);
    s.shadow = null;
    return s;
  }
  function bubble(scene, s, text) {
    if (s.bubbleBox) { s.bubbleBox.destroy(); s.bubbleBox = null; }
    s.bubbleText = text;
    if (!text) return;
    const t = text.length > 34 ? text.slice(0, 33) + '…' : text;
    const txt = scene.add.text(0, 0, t, { fontFamily: 'Noto Sans SC, Microsoft YaHei', fontSize: '12px', color: '#1e3329', wordWrap: { width: 170, useAdvancedWrap: true }, lineSpacing: 2 }).setOrigin(.5, 1);
    const b = txt.getBounds();
    const g = scene.add.graphics();
    g.fillStyle(0xfbf8f0, .97).lineStyle(1.5, 0x2f6b55, .9);
    g.fillRoundedRect(-b.width / 2 - 8, -b.height - 10, b.width + 16, b.height + 8, 8).strokeRoundedRect(-b.width / 2 - 8, -b.height - 10, b.width + 16, b.height + 8, 8);
    g.fillTriangle(-5, -2, 5, -2, 0, 5);
    txt.setPosition(0, -6);
    s.bubbleBox = scene.add.container(s.x, s.y - 64, [g, txt]).setDepth(9.3e5);
    s.bubbleText = text;
  }

  // ------------------------------------------------------------ 状态同步
  function onState(st) {
    S.state = st;
    const scene = S.scene;
    if (!scene || !scene.objs || S.experimentOpen) return;
    const c = st.clock;
    S.hour = c.hour;
    const period = c.phase;
    setText($('#clockPeriod'), `周${c.weekday_cn} · ${period}`);
    setText($('#clockSeason'), c.season_cn + '季');
    setText($('#clockWeather'), c.weather);
    const phase = $('#phaseIcon');
    if (phase.dataset.period !== period) {
      phase.dataset.period = period;
      setText(phase, periodIcon[period] || '☀');
    }
    if (c.season !== S.season && !S.loadingSeason && performance.now() >= (scene.seasonRetryAt || 0)) {
      S.loadingSeason = true;
      scene.loadSeason(c.season);
    }
    scene.setWeather(c.weather);
    const sampleTime = performance.now();
    // NPC
    for (const n of st.npcs) {
      let s = S.npcSprites[n.id];
      if (!s) { s = S.npcSprites[n.id] = makeChar(scene, 'c_' + n.id, n.name, n.i, n.j, true); s.emo = scene.add.text(0, 0, '', { fontSize: '14px' }).setOrigin(.5).setDepth(9.2e5); }
      networkMotion(s, n.x, n.y, sampleTime, { i: n.i, j: n.j });
      if (s.indoors !== n.indoors) {
        const parts = [s, s.label, s.emo];
        if (s.indoors === undefined) {
          for (const part of parts) part.setVisible(!n.indoors).setAlpha(n.indoors ? 0 : 1);
        } else {
          scene.tweens.killTweensOf(parts);
          for (const part of parts) part.setVisible(true);
          scene.tweens.add({ targets: parts, alpha: n.indoors ? 0 : 1, duration: 320,
            onComplete: () => parts.forEach(part => part.setVisible(!s.indoors)) });
        }
        s.indoors = n.indoors;
      }
      const extra = (n.id === 'linxiao' && S.cafeLine && !n.bubble && n.place === '栖木咖啡' && Math.random() < .004) ? S.cafeLine : null;
      if (extra) { n.bubble = extra; setTimeout(() => bubble(scene, s, ''), 5000); }
      if (n.bubble !== (s.bubbleText || '')) bubble(scene, s, n.bubble);
      s.bubbleBox?.setVisible(!n.indoors);
      const emoji = n.bubble ? '' : n.emoji;
      if (s.emo.text !== emoji) s.emo.setText(emoji);
      s.data_ = n;
    }
    // 单人地图：自己的角色由 join 创建；心跳只同步环境和居民。
    // 采集物
    const fseen = new Set();
    for (const f of st.forage) {
      fseen.add(f.id);
      if (!S.forageSprites[f.id]) {
        const p = iso(f.i + .5, f.j + .5);
        const glow = scene.add.image(p.x, p.y - 6, 'glow').setScale(.4).setBlendMode('ADD').setDepth(p.y + 2);
        const s = scene.add.image(p.x, p.y - 8, 'item_' + f.item).setDepth(p.y + 3).setScale(.9);
        s.baseY = p.y - 8; s.glow = glow; s.f = f;
        S.forageSprites[f.id] = s;
      }
    }
    for (const [id, s] of Object.entries(S.forageSprites)) if (!fseen.has(id)) { s.glow.destroy(); s.destroy(); delete S.forageSprites[id]; }
    if (S.mode === 'roam') updateRoamActions();
    if (!$('#npcPanel').hidden && S.panelNpc) {
      const n = S.npcSprites[S.panelNpc]?.data_;
      const now = $('#npcNow .now span');
      if (n && now) setText(now, n.emoji + ' ' + n.place + ' · ' + n.activity + (n.indoors ? '（在家）' : ''));
    }
  }

  // ------------------------------------------------------------ 交互
  function focusNpc(id) {
    const s = S.npcSprites[id]; if (!s) return;
    S.follow = id;
  }

  function onNpcClick(id) {
    if (S.mode === 'roam' && S.me) return approachNpc(id);
    return openNpcPanel(id);
  }

  function approachNpc(id) {
    const s = S.npcSprites[id];
    const d = Math.abs(s.data_.i - S.me.gi) + Math.abs(s.data_.j - S.me.gj);
    if (s.data_.indoors) { cancelRoute(); return toast(s.data_.name + '已经回家，明早再来吧'); }
    if (d <= 2) { cancelRoute(); return openChat(id); }
    roamTo(s.data_.i, s.data_.j, () => approachNpc(id));
    S.approach = { id, version: S.routeVersion };
  }

  async function openNpcPanel(id) {
    closeAll();
    S.panelNpc = id;
    const session = S.panelSession = {};
    $('#npcPortrait').src = `${XZ}/static/assets/chars/${id}_portrait.png`;
    $('#npcName').textContent = S.npcName(id);
    $('#npcJob').textContent = '正在读取居民资料…';
    for (const field of ['npcPersona', 'npcNow', 'npcSch', 'npcMem']) $('#' + field).replaceChildren();
    $('#npcTalk').disabled = true;
    $('#npcFollow').onclick = () => focusNpc(id);
    document.querySelector('.xz-tabs [data-tab="now"]').click();
    show('npcPanel');
    let d;
    try { d = await API('/api/npc/' + id + (S.pid ? '?pid=' + encodeURIComponent(S.pid) : '')); } catch { /* 由当前面板显示失败状态 */ }
    if (S.panelSession !== session || S.panelNpc !== id) return;
    if (!d?.name) { $('#npcJob').textContent = '资料暂时未载入，请重新点击居民'; return; }
    $('#npcName').textContent = d.name;
    $('#npcJob').textContent = `${d.age}岁 · ${d.job}`;
    $('#npcPersona').textContent = d.personality;
    $('#npcNow').innerHTML = `<div class="row now"><b>此刻</b><span>${d.emoji} 在${d.place}：${d.activity}</span></div>
      <div class="row"><b>接下来</b><span>${d.next}</span></div>
      <div class="row"><b>兴趣</b><span>${d.interests.join('、')}</span></div>
      ${Object.entries(d.relations).map(([k, v]) => `<div class="row"><b>人际</b><span>${S.npcName(k)}：${v}</span></div>`).join('')}`;
    const h = S.hour;
    $('#npcSch').innerHTML = d.schedule.map((r, k) => {
      const [hh, mm] = r[0].split(':').map(Number);
      const nx = d.schedule[k + 1];
      const end = nx ? (+nx[0].split(':')[0] + nx[0].split(':')[1] / 60) : 24;
      const on = h >= hh + mm / 60 && h < end;
      return `<div class="row ${on ? 'now' : ''}"><b>${r[0]}</b><span>${r[1]} · ${r[2]}</span></div>`;
    }).join('');
    $('#npcMem').innerHTML = d.memories.map(m => `<div class="mem"><i>${m.t} ${({ observe: '观察', chat: '对话', reflect: '反思', player: '学生' })[m.kind]}</i>${escapeText(m.text)}</div>`).join('') || '<small>还没有记忆</small>';
    $('#npcTalk').onclick = () => { closeAll(); setMode('roam'); onNpcClick(id); };
    $('#npcTalk').disabled = false;
  }

  async function openChat(id) {
    closeAll();
    S.chatNpc = id;
    const session = S.chatSession = {};
    $('#chatPortrait').src = `${XZ}/static/assets/chars/${id}_portrait.png`;
    $('#chatName').textContent = S.npcName(id);
    $('#chatJob').textContent = ''; $('#chatHeart').textContent = '';
    $('#chatNow').textContent = '正在打招呼…';
    $('#chatText').value = '';
    $('#chatBody').replaceChildren();
    $('#chatForm button').disabled = true;
    show('chat');
    let r;
    try {
      await S.moveSync;
      if (S.chatSession !== session) return;
      r = await API('/api/greet', { pid: S.pid, npc: id, text: '' });
    } catch { /* 由当前会话显示失败状态 */ }
    if (S.chatSession !== session) return;
    if (!r?.npc) { closeAll(); return toast(r?.detail || '暂时无法和这位居民交谈，请稍后再试'); }
    $('#chatName').textContent = r.npc.name;
    $('#chatJob').textContent = r.npc.job;
    $('#chatHeart').textContent = '♥'.repeat(Math.round(r.npc.friendship / 20)) + '♡'.repeat(5 - Math.round(r.npc.friendship / 20));
    $('#chatNow').textContent = `${r.npc.emoji} 正在${r.npc.place}：${r.npc.activity}`;
    const body = $('#chatBody'); body.innerHTML = '';
    for (const h of r.history) addMsg(h.role === 'user' ? 'me' : 'npc', h.text);
    addMsg('npc', r.greeting);
    $('#chatForm button').disabled = false;
    if (window.matchMedia('(pointer: fine)').matches) $('#chatText').focus({ preventScroll: true });
  }
  function addMsg(who, text) {
    const d = document.createElement('div'); d.className = 'xz-msg ' + who; d.textContent = text;
    $('#chatBody').appendChild(d); $('#chatBody').scrollTop = 1e6; return d;
  }
  $('#chatForm').onsubmit = async (e) => {
    e.preventDefault();
    const send = $('#chatForm button'), session = S.chatSession;
    const t = $('#chatText').value.trim(); if (!t || !session || send.disabled) return;
    send.disabled = true;
    $('#chatText').value = '';
    addMsg('me', t);
    bubble(S.scene, S.me, t);
    clearTimeout(S.me.bubbleTimer);
    S.me.bubbleTimer = setTimeout(() => bubble(S.scene, S.me, ''), 3500);
    const typing = addMsg('npc typing', '……');
    let r;
    try { r = await API('/api/talk', { pid: S.pid, npc: S.chatNpc, text: t }); } catch { /* 保留原问题以供重试 */ }
    if (S.chatSession !== session) return;
    typing.remove(); send.disabled = false;
    if (r?.reply) addMsg('npc', r.reply);
    else {
      if (!$('#chatText').value) $('#chatText').value = t;
      addMsg('npc', '消息未送达，请再试一次');
    }
  };

  // ------------------------------------------------------------ 实验入口
  $('#chatTopics').onclick = e => {
    const text = e.target.closest('[data-question]')?.dataset.question;
    if (!text || !S.chatNpc || $('#chatForm button').disabled) return;
    $('#chatText').value = text;
    $('#chatForm').requestSubmit();
  };

  // 已上线的实验：建筑 id → 玩法列表（剧情 / 完整工作台）
  const EXP_LIVE = {
    bank: {
      summary: r => {
        if (!r?.started) return '';
        if (r.signed < r.total) return `已签 ${r.signed}/${r.total} 笔 · ${r.next_step || '继续接待客户'}`;
        return `三个月后 · 放款 ${r.funded} 笔，情景净收益 ${r.profit} 万元`;
      },
      modes: [{ id: 'credit', tag: '柜台实训', title: '小镇银行信贷决策', url: `${XZ}/shiyan/yinhang`, rec: true,
        desc: '阿依古丽想借 30 万元扩充商队。先和经理定好门槛，再当面问她淡季靠什么还款。今天你签的四张审批单，三个月后逐笔回访。' }],
    },
    cafe: {
      summary: r => {
        if (!r?.started) return '';
        if (r.finale) return `上次结账 · ${r.finale.title}（${r.finale.grade}）`;
        const step = { prologue:'查看七天收银小票', detective:'查明客流异常的日期', bet:'判断周末备货怎么调',
          acf:'检查销量是否每周重复', alpha:'试算最近一天的销量该占多大权重', audition:'比较预测误差',
          vault:'用留出的旧账检验预测', orders:'签配送单和班表', memo:'给早班留交代', finale:'核对两周的收支' };
        return `上次交班 · ${step[r.chapter] || '继续处理门店订单'}`;
      },
      modes: [
        { id: 'story', tag: '推荐 · 约 30 分钟', title: '剧情模式：林晓的两周', url: `${XZ}/shiyan/kafei/juqing`, rec: true,
          desc: '元旦前，林晓等你签鲜奶单和班表。翻小票找客流规律，试试哪种预测能赢过“照上周同一天订”，两周后一起算剩奶和少卖的账。' },
        { id: 'bench', tag: '完整实验 · 4 学时', title: '工作台模式：日销量预测', url: `${XZ}/shiyan/kafei`,
          desc: '用本店账本比较预测模型，留下独立测试期验收。把每天的预测换成订货量和人手，再导出代码、经营结果和实验报告草稿。' },
      ],
    },
  };
  const ROOF_ICON = { cafe: '☕', academy: '🎓', bank: '🏦', accounting: '🧾', auction: '🔨', grocery: '🧺', warehouse: '📦', fishmarket: '🐟',
    caravan: '🐪', solar_office: '🔆', mining: '⛏', observatory: '🔭', institute: '🔍', farmhouse: '🌾', fishing_hut: '🎣' };

  function buildRoofs() {
    const host = $('#roofs'); host.innerHTML = '';
    const out = [];
    for (const b of S.world.buildings) {
      if (!b.interaction) continue;
      const live = EXP_LIVE[b.id];
      const el = document.createElement('button');
      el.type = 'button';
      el.style.left = '0'; el.style.top = '0';
      el.dataset.building = b.id;
      const hut = b.id === 'fishing_hut';
      el.className = 'xz-roof' + (live || hut ? '' : ' soonc');
      el.innerHTML = `<div class="k"><span>${ROOF_ICON[b.id] || '◆'} ${b.interaction.kind}</span><em class="${live || hut ? '' : 'soon'}">${hut ? '可领具' : live ? '可进入' : '筹备中'}</em></div>
        <b>${b.interaction.title.split('·').pop()}</b><p>${b.interaction.desc}</p><div class="res"></div><div class="go">${live ? '点击卡片或房子进入 ▸' : '点击了解 ▸'}</div>`;
      if (hut) {
        el.querySelector('.k span').textContent = '港湾 · 渔具补给';
        el.querySelector('.go').textContent = '步行去领竿或换饵';
      }
      el.onclick = e => {
        e.stopPropagation();
        if (!e.detail || !S.scene?.dragMoved) visitMapPlace(b);
      };
      host.appendChild(el);
      out.push({ b, el, live: !!live });
    }
    refreshRoofResults();
    return out;
  }
  async function refreshRoofResults() {
    const xh = S.xh;
    if (!xh) return;
    const id = encodeURIComponent(xh);
    await Promise.allSettled(Object.entries({
      cafe: `${XZ}/api/kafei/story/summary?xh=${id}`,
      bank: `${XZ}/api/yinhang/${id}/summary`,
    }).map(async ([building, url]) => {
      const response = await fetch(url);
      if (!response.ok) return;
      const result = await response.json();
      if (xh !== S.xh) return;
      const summary = EXP_LIVE[building].summary(result);
      S.receipts[building] = summary;
      const roof = S.scene?.roofs?.find(x => x.b.id === building);
      if (roof) roof.el.querySelector('.res').textContent = summary;
      if (!$('#exp').hidden && $('#exp').dataset.building === building && $('#expXh').value === xh) {
        showModeReceipt();
      }
    }));
  }
  function placeRoofs(scene) {
    const cam = scene.cameras.main, z = cam.zoom;
    const left = cam.scrollX + cam.width * (1 - 1 / z) / 2;
    const top = cam.scrollY + cam.height * (1 - 1 / z) / 2;
    const i = S.mode === 'roam' ? S.me?.gi : null, j = S.mode === 'roam' ? S.me?.gj : null;
    const last = scene.roofView;
    if (last && last.left === left && last.top === top && last.z === z &&
        last.width === cam.width && last.height === cam.height && last.i === i && last.j === j) return;
    scene.roofView = { left, top, z, width: cam.width, height: cam.height, i, j };
    const near = i != null ? nearestDoor(i, j, 3) : null;
    for (const r of scene.roofs || []) {
      const [sx, sy, sw, sh] = r.b.sprite;
      const mini = !r.live && !r.el.dataset.project && near?.id !== r.b.id;
      r.el.classList.toggle('mini', mini);
      // 小按钮落在自己的屋面上，避免遮住后排房屋的门牌。
      const wx = sx + sw / 2, wy = sy + (mini ? sh * .4 : 6);
      const x = (wx - left) * z, y = (wy - top) * z;
      const vis = x > -120 && x < cam.width + 120 && y > 40 && y < cam.height + 160;
      if (r.visible !== vis) { r.visible = vis; r.el.style.display = vis ? '' : 'none'; }
      if (!vis) continue;
      r.el.style.translate = Math.round(x) + 'px ' + Math.round(y) + 'px';
      r.el.classList.toggle('near', !!near && near.id === r.b.id);
    }
  }
  function hitBuilding(x, y) {
    let best = null;
    for (const b of S.world.buildings) {
      if (!b.interaction || !b.sprite) continue;
      const [sx, sy, sw, sh] = b.sprite;
      // 只取精灵下部 85% 区域（避开烟囱、天线等细小部位），并优先取更靠前（y 更大）的建筑
      if (x >= sx + sw * .08 && x <= sx + sw * .92 && y >= sy + sh * .1 && y <= sy + sh) {
        if (!best || sy + sh > best.sprite[1] + best.sprite[3]) best = b;
      }
    }
    return best;
  }
  function nearestDoor(i, j, maxd) {
    let best = null, bd = maxd + .1;
    for (const b of S.world.buildings) {
      if (!b.interaction) continue;
      const d = Math.abs(b.door[0] - i) + Math.abs(b.door[1] - j);
      if (d < bd) { best = b; bd = d; }
    }
    return best;
  }
  function checkDoor(i, j) {
    const b = nearestDoor(i, j, 1);
    if (b && S.lastDoor !== b.id) {
      S.lastDoor = b.id;
      if (S.market?.place(b) && b.id !== 'fishmarket') toast(`${b.name} · 按 E 进入实验`);
      else if ((EXP_LIVE[b.id] || b.id === 'fishing_hut' || S.market?.place(b)) && !S.chatNpc) openExp(b);
      else toast(`${b.name}：${b.interaction.title.split('·').pop()}（筹备中）`);
    }
    if (!b) S.lastDoor = null;
  }

  function openExp(b) {
    if (S.fishing) return;
    if (b.id === 'fishing_hut') return fishing.openHut();
    cancelRoute();
    closeAll();
    if (S.market?.enter(b)) return;
    const it = b.interaction, live = EXP_LIVE[b.id];
    $('#exp').dataset.building = b.id;
    $('#expKind').textContent = `${b.region_name} · ${it.kind}`;
    $('#expTitle').textContent = `${ROOF_ICON[b.id] || ''} ${it.title}`;
    $('#expDesc').textContent = it.desc;
    $('#expId').textContent = it.id;
    const modes = $('#expModes');
    $('#expSlot').hidden = !!live;
    modes.innerHTML = '';
    $('#expFields').hidden = $('#expEnter').hidden = !live;
    const field = $('#expXh');
    field.disabled = !live;
    field.setCustomValidity('');
    if (live) {
      const selected = live.modes.find(m => m.rec) || live.modes[0];
      modes.innerHTML = live.modes.map(m => `<button type="button" class="xz-exp-mode" data-u="${m.url}" aria-pressed="${m === selected}"><span class="tag">${m.tag}</span><b>${m.title}</b><small>${m.desc}</small></button>`).join('');
      field.value = S.xh || '';
      field.readOnly = Boolean(S.platformLocked && S.xh);
      const xhLabel = document.querySelector('label[for="expXh"]');
      if (xhLabel) xhLabel.textContent = S.platformLocked ? '学号（已同步平台账号）' : '学号';
      showModeReceipt();
    }
    show('exp');
  }
  function showModeReceipt() {
    const selected = $('#expModes [aria-pressed="true"]');
    const sameStudent = $('#expXh').value.trim() === S.xh;
    const building = $('#exp').dataset.building;
    const receipt = sameStudent && selected?.dataset.u !== `${XZ}/shiyan/kafei` ? S.receipts[building] : '';
    $('#expResult').textContent = receipt || '';
    $('#expResult').hidden = !receipt;
  }
  $('#expModes').onclick = e => {
    const choice = e.target.closest('.xz-exp-mode');
    if (!choice) return;
    $('#expModes').querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', String(b === choice)));
    showModeReceipt();
  };
  $('#expXh').oninput = e => {
    e.target.setCustomValidity('');
    showModeReceipt();
  };
  $('#expForm').onsubmit = e => {
    e.preventDefault();
    const mode = $('#expModes [aria-pressed="true"]');
    if (!mode) return;
    const field = $('#expXh'), xh = field.value.trim();
    if (!/^[0-9A-Za-z_-]{1,32}$/.test(xh)) {
      field.setCustomValidity('学号可使用 1–32 位字母、数字、下划线或连字符');
      field.reportValidity();
      return;
    }
    if (S.xh !== xh) {
      S.receipts = {};
      S.cafeLine = '';
      document.querySelectorAll('.xz-roof .res').forEach(el => el.textContent = '');
    }
    S.xh = xh;
    runExp(`${mode.dataset.u}?xh=${encodeURIComponent(xh)}&name=${encodeURIComponent(S.player?.name || '')}`);
  };
  const embedded = window.parent !== window;
  const returnToStudent = () => window.parent.postMessage({ source: 'xiaozhen', type: 'return' }, location.origin);
  const btnBack = $('#btnBack');
  if (btnBack) {
    const embedQs = new URLSearchParams(location.search);
    if (embedded) {
      const label = embedQs.get('back') === 'home' ? '返回学习首页' : '返回上一页';
      const backText = $('#btnBackText');
      if (backText) backText.textContent = label;
      btnBack.title = label;
      btnBack.setAttribute('aria-label', label);
      btnBack.hidden = false;
      btnBack.onclick = returnToStudent;
    }
  }
  S.openPractice = view => {
    if (S.fishing) return toast('请先收竿');
    if (!S.me || S.experimentOpen) return;
    cancelRoute();
    runExp(`/student/shijian?view=${encodeURIComponent(view)}`, true);
  };
  $('#marketHall').onclick = () => S.openPractice('hall');
  $('#runClose').onclick = () => closeRun();
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && S.experimentOpen && $('#run').classList.contains('is-practice')) closeRun();
  });
  let priorFocus, pendingPage, loadTimer;
  function pageFailed() {
    $('#runStatus').textContent = '实验页面暂未打开，请检查连接后重试。';
    $('#runRetry').hidden = false;
  }
  $('#runFrame').addEventListener('load', () => {
    if (!S.experimentOpen || !pendingPage) return;
    const doc = $('#runFrame').contentDocument;
    if (doc?.URL === 'about:blank') return;
    clearTimeout(loadTimer);
    if (!doc || !doc.querySelector('script')) return pageFailed();
    pendingPage = null;
    $('#runWait').hidden = true;
    $('#runFrame').inert = false;
  });
  $('#runRetry').onclick = () => { if (pendingPage) runExp(pendingPage.url, pendingPage.practice); };
  $('#waitClose').onclick = () => closeRun();
  function runExp(url, practice = false) {
    if (!S.experimentOpen) priorFocus = document.activeElement;
    $('#run').classList.toggle('is-practice', practice);
    $('.town-run-tools').hidden = !practice;
    closeAll();
    S.experimentOpen = true;
    S.game.loop.sleep();
    $('#run').hidden = false;
    pendingPage = { url, practice };
    $('#runFrame').inert = true;
    $('#runStatus').textContent = '正在打开实验…';
    $('#runRetry').hidden = true;
    $('#waitClose').hidden = practice;
    $('#runWait').hidden = false;
    clearTimeout(loadTimer);
    loadTimer = setTimeout(pageFailed, 15000);
    $('#runFrame').contentWindow.location.replace(url);
    for (const node of document.body.children) if (node !== $('#run') && !node.inert) {
      node.inert = true;
      node.dataset.townPaused = 'yes';
    }
    if (practice) $('#runClose').focus();
  }
  function closeRun() {
    if (!S.experimentOpen) return;
    clearTimeout(loadTimer);
    pendingPage = null;
    $('#runWait').hidden = true;
    $('#run').hidden = true;
    $('#runFrame').contentWindow.location.replace('about:blank');
    document.querySelectorAll('[data-town-paused]').forEach(node => {
      node.inert = false;
      delete node.dataset.townPaused;
    });
    priorFocus?.focus({preventScroll:true});
    S.market?.refresh();
    S.experimentOpen = false;
    S.game.loop.wake();
    if (S.state) onState(S.state);
    refreshRoofResults();
  }
  window.addEventListener('message', (e) => {
    if (e.origin !== location.origin) return;
    if (embedded && e.source === window.parent && e.data?.type === 'town-show-map') {
      closeRun();
      closeAll();
      return;
    }
    if (embedded && e.source === window.parent && e.data?.type === 'town-init') {
      const label = e.data.previous ? '返回上一页' : '返回学习首页';
      const backText = $('#btnBackText');
      if (backText) backText.textContent = label;
      if (btnBack) {
        btnBack.title = label;
        btnBack.setAttribute('aria-label', label);
      }
      if (S.market && e.data.view && typeof e.data.view === 'string') S.openPractice(e.data.view);
      return;
    }
    if (!S.experimentOpen || e.source !== $('#runFrame').contentWindow) return;
    const m = e.data || {};
    if (m.type === 'town-close') return closeRun();
    if (m.type === 'town-legacy') {
      const mode = [...EXP_LIVE.cafe.modes, ...EXP_LIVE.bank.modes].find(x => x.id === m.mode);
      if (mode && S.xh) {
        const tool = mode.id === 'bench' && m.tool === 'lab' ? '&tool=lab' : '';
        const store = mode.id !== 'credit' && ['A','B','C'].includes(m.store) ? `&store=${m.store}` : '';
        runExp(`${mode.url}?xh=${encodeURIComponent(S.xh)}&name=${encodeURIComponent(S.player.name)}${store}${tool}`);
      }
      return;
    }
    if (m.type === 'kafei-close' || m.type === 'bank-close') closeRun();
    if (m.type === 'kafei-story-end') {
      refreshRoofResults();
      const line = { star: '门口都排起长队啦！', steady: '这两周顺多了，谢谢你～', draw: '跟老办法差不多，不过我懂了为什么。', waste: '牛奶倒了好多……下次少备点吧。',
        queue: '好几天客人等不及就走了……', humble: '下回签单前，咱们再和上周同一天的销量比一比。' }[m.ending?.id] || '谢谢你！';
      S.cafeLine = line;
    }
  });

  // 漫游：点击寻路
  function cancelRoute() {
    S.routeVersion++;
    S.waitingPath = false;
    S.roamPath = [];
    S.arrive = null;
    S.scene?.routePin?.setVisible(false);
  }
  async function roamTo(i, j, then) {
    if (!S.me || S.fishing) return;
    if (!inTown(i, j)) {
      cancelRoute();
      return toast('已到小镇边界，可以沿边行走或返回镇内');
    }
    setMode('roam');
    const version = ++S.routeVersion;
    S.roamPath = []; S.arrive = null;
    S.me.keyboardMotion = null;
    S.waitingPath = true;
    const si = S.me.gi, sj = S.me.gj;
    let path;
    try {
      path = await API('/api/path?si=' + si + '&sj=' + sj + '&ti=' + i + '&tj=' + j);
    } catch {
      if (version !== S.routeVersion) return;
      cancelRoute(); return toast('路线暂时未加载，请再点一次目的地');
    }
    if (version !== S.routeVersion) return;
    S.waitingPath = false;
    if (!Array.isArray(path) || (!path.length && (si !== i || sj !== j))) {
      cancelRoute(); return toast('这里走不到，请选择附近的道路');
    }
    S.roamPath = path.filter(([a, b]) => a !== si || b !== sj);
    if (path.length) {
      const [ti, tj] = path[path.length - 1];
      const p = iso(ti + .5, tj + .5);
      S.scene.routePin.setPosition(p.x, p.y).setVisible(true);
    }
    if (Math.hypot(S.me.gridX - si - .5, S.me.gridY - sj - .5) > .00001) S.roamPath.unshift([si, sj]);
    S.arrive = then;
  }

  function nearestNpc(maxd = 2) {
    let best = null, bd = maxd + .1;
    for (const s of Object.values(S.npcSprites)) {
      const n = s.data_; if (!n || n.indoors) continue;
      const d = Math.abs(n.i - S.me.gi) + Math.abs(n.j - S.me.gj);
      if (d < bd) { best = n; bd = d; }
    }
    return best;
  }
  function nearForage() {
    for (const s of Object.values(S.forageSprites)) if (Math.abs(s.f.i - S.me.gi) + Math.abs(s.f.j - S.me.gj) <= 1) return s.f;
    return null;
  }
  function updateRoamActions() {
    const actions = $('#roamActions');
    if (S.mode !== 'roam' || !S.me || S.fishing || busy()) {
      actions.hidden = true;
      return;
    }
    const item = nearForage(), door = !item && nearestDoor(S.me.gi, S.me.gj, 1);
    const npc = !item && !door && nearestNpc();
    const label = item ? '采集' + item.name : door ? '进入' + door.name : npc ? '和' + npc.name + '聊天' : '';
    const btn = actions.querySelector('[data-action="E"]');
    const cast = actions.querySelector('[data-action="F"]');
    btn.hidden = !label;
    if (label) setText(btn, label + ' · E');
    cast.hidden = !fishing.nearWater();
    actions.hidden = btn.hidden && cast.hidden;
  }
  async function roamAction(k) {
    if (S.mode !== 'roam' || !S.me || busy() || S.fishing) return;
    await S.moveSync;
    if (k === 'E') {
      const f = nearForage();
      if (f) { const r = await API('/api/pick', { pid: S.pid, fid: f.id }); if (r.ok) { toast(`获得 ${f.name}`); fishing.renderBag(r.inventory); } return; }
      const dB = nearestDoor(S.me.gi, S.me.gj, 1); if (dB) return openExp(dB);
      const n = nearestNpc(); if (n) openChat(n.id);
    }
    if (k === 'F') fishing.startFishing();
  }

  const fishing = createTownFishing({S, $, API, iso, drawGait, cancelRoute, closeAll, roamTo, setMode, toast, updateRoamActions});
  $('#roamActions').onclick = e => {
    const action = e.target.closest('[data-action]')?.dataset.action;
    if (action) roamAction(action);
  };

  // ------------------------------------------------------------ 面板与模式
  function show(id) { $('#' + id).hidden = false; }
  function closeAll() {
    ['chat', 'npcPanel', 'feedPanel', 'fishShop', 'bagPanel', 'hutPanel', 'debugPanel', 'exp', 'townWallet', 'catchNote'].forEach(id => $('#' + id).hidden = true);
    for (const control of document.querySelectorAll('.xz-top [aria-expanded]')) control.setAttribute('aria-expanded', 'false');
    setPlaceMenu(false);
    S.chatNpc = null; S.chatSession = null; S.panelNpc = null; S.panelSession = null;
  }
  document.addEventListener('click', e => {
    const id = e.target.closest('[data-close]')?.dataset.close;
    if (!id) return;
    $('#' + id).hidden = true;
    document.querySelector(`.xz-top [aria-controls="${id}"]`)?.setAttribute('aria-expanded', 'false');
    if (id === 'chat') { S.chatNpc = null; S.chatSession = null; }
    if (id === 'npcPanel') { S.panelNpc = null; S.panelSession = null; }
  });
  document.querySelectorAll('.xz-tabs button').forEach(b => b.onclick = () => {
    document.querySelectorAll('.xz-tabs button').forEach(x => x.classList.toggle('on', x === b));
    document.querySelectorAll('#npcPanel .xz-tab').forEach(t => t.hidden = t.dataset.tab !== b.dataset.tab);
  });
  function setMode(m) {
    const follow = m === 'roam' && S.me ? 'me' : null;
    if (S.fishing || (m === S.mode && S.follow === follow)) return;
    if (m !== S.mode) {
      S.mode = m;
      $('.xz-mode').textContent = m === 'roam' ? '角色漫游' : '地图导览';
      if (S.pid) S.moveSync = S.moveSync.then(() => API('/api/mode', { pid: S.pid, mode: m })).catch(() => toast('模式同步失败，请重新进入小镇'));
    }
    S.follow = follow;
    if (S.scene) {
      const scene = S.scene, cam = scene.cameras.main;
      scene.panVelocity.x = scene.panVelocity.y = 0;
      scene.modePan = null;
      scene.cursor.setAlpha(0);
      if (S.follow === 'me') {
        const x = cam.scrollX + cam.width / 2, y = cam.scrollY + cam.height / 2;
        const distance = Math.hypot(S.me.x - x, S.me.y - 40 - y);
        if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) centerOnTown(cam, S.me.x, S.me.y - 40);
        else scene.modePan = { x, y, elapsed: 0, duration: Math.min(650, 190 + distance * .18) };
      }
    }
    updateRoamActions();
  }
  $('#btnFeed').onclick = async () => {
    if (S.fishing) return;
    if (!$('#feedPanel').hidden) return closeAll();
    closeAll();
    $('#btnFeed').setAttribute('aria-expanded','true');
    show('feedPanel');
    $('#feedList').textContent = '正在读取动态…';
    const f = await API('/api/feed').catch(() => null);
    if (!f) { $('#feedList').textContent = '暂时无法读取小镇动态。'; return; }
    $('#feedList').innerHTML = f.length ? f.map(x => `<div class="feed-item"><header><b>${x.who.join(' × ')}</b><span>${x.t} · ${x.place} <span class="feed-src ${x.source === '大模型' ? 'llm' : ''}">${x.source}</span></span></header>
      ${x.lines.map(l => `<p><em>${l.name}</em>${escapeText(l.text)}</p>`).join('')}</div>`).join('') : '<p class="xz-muted">还没有人聊天，等居民在路上相遇吧。</p>';
  };
  $('#btnBag').onclick = () => {
    if (S.fishing) return;
    if (!$('#bagPanel').hidden) return closeAll();
    fishing.openBag();
    $('#btnBag').setAttribute('aria-expanded','true');
  };
  $('#btnDebug').onclick = () => {
    const open = $('#debugPanel').hidden;
    closeAll();
    if (open) { show('debugPanel'); $('#btnDebug').setAttribute('aria-expanded','true'); }
  };
  const seg = (sel, fn) => document.querySelectorAll(sel + ' button').forEach(b => b.onclick = () => {
    document.querySelectorAll(sel + ' button').forEach(x => x.classList.toggle('on', x === b)); fn(b.dataset.v);
  });
  seg('#segSeason', v => API('/api/debug', { season: v }));
  seg('#segTime', v => API('/api/debug', { hour: +v }));
  seg('#segWeather', v => API('/api/debug', { weather: v }));

  // 提示只由事件触发，移动和心跳只更新附近可用的按钮。
  let hintTimer;
  function toast(text, duration = 2600) {
    const hint = $('#hint');
    clearTimeout(hintTimer);
    hint.textContent = text;
    hintTimer = setTimeout(() => { hint.textContent = ''; }, duration);
  }

  // ------------------------------------------------------------ 小地图
  function visitMapPlace(b) {
    setPlaceMenu(false);
    if (!S.me || S.fishing || busy()) return;
    if (b.id !== 'fishing_hut' && !(S.market && b.id === 'fishmarket')) return openExp(b);
    setMode('roam');
    if (nearestDoor(S.me.gi, S.me.gj, 1)?.id === b.id) return openExp(b);
    closeAll();
    toast('前往' + b.name + '，按方向键可接管行走');
    roamTo(...b.door, () => openExp(b));
  }

  function setPlaceMenu(open) {
    $('#mapPlaces').hidden = !open;
    $('#findLab').setAttribute('aria-expanded', String(open));
    if (!open) return;
    const list = $('#mapLabs');
    list.replaceChildren();
    for (const b of S.destinations) {
      const button = document.createElement('button');
      button.type = 'button';
      button.dataset.place = b.id;
      const name = document.createElement('strong');
      const detail = document.createElement('small');
      name.textContent = b.name;
      detail.textContent = EXP_LIVE[b.id] ? EXP_LIVE[b.id].modes.map(m => m.title.split('：').pop()).join(' / ') : '领取渔具 · 港口';
      const action = document.createElement('span');
      action.textContent = EXP_LIVE[b.id] ? '打开实验' : '走过去';
      S.market?.label(b, name, detail, action);
      button.append(name, detail, action);
      button.onclick = () => visitMapPlace(b);
      list.append(button);
    }
  }
  $('#visitFishHut').onclick = () => {
    const hut = S.world.buildings.find(b => b.id === 'fishing_hut');
    if (hut) { closeAll(); visitMapPlace(hut); }
  };
  $('#findLab').onclick = () => {
    if (S.me && !S.fishing && !busy()) setPlaceMenu($('#mapPlaces').hidden);
  };
  $('#closePlaces').onclick = () => { setPlaceMenu(false); $('#findLab').focus(); };
  document.addEventListener('pointerdown', e => {
    if (!$('#mapPlaces').hidden && !e.target.closest('.xz-mini')) setPlaceMenu(false);
  });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && !$('#mapPlaces').hidden) $('#closePlaces').click();
  });
  // 六个目的地的门口集中在图心。将操作区固定到外圈，中心只保留引线、门口和玩家。
  const miniSlots = {
    warehouse: ['采购', 14, 24], cafe: ['咖啡', 47, 15], academy: ['数据', 86, 24],
    fishmarket: ['渔市', 14, 76], grocery: ['竞争', 47, 85], bank: ['银行', 86, 76],
  };
  function setupMiniPins() {
    const group = $('#miniPins');
    group.replaceChildren();
    S.miniPins = [];
    for (const b of S.destinations) {
      if (!Object.hasOwn(miniSlots, b.id)) continue;
      const [label, x, y] = miniSlots[b.id];
      const button = document.createElement('button');
      button.type = 'button';
      button.dataset.place = b.id;
      button.textContent = label;
      button.title = S.market?.title(b) || b.name;
      button.setAttribute('aria-label', button.title + ' · ' + b.name);
      button.style.left = x + '%';
      button.style.top = y + '%';
      button.onclick = () => visitMapPlace(b);
      group.appendChild(button);
      S.miniPins.push({ door: iso(b.door[0] + .5, b.door[1] + .5), x: x / 100, y: y / 100,
        color: b.id === 'fishmarket' ? '#a7f1e5' : '#ffe7a1' });
    }
    drawMinimapDots();
  }
  $('#mini').onclick = () => {
    if (S.me && !S.fishing && !busy()) setPlaceMenu(true);
  };
  function buildMinimap() {
    const img = new Image(), season = S.season;
    img.onload = () => {
      if (season !== S.season) return;
      S.miniImg = img;
      drawMinimapDots();
    };
    img.src = `${XZ}/static/assets/ui/minimap_${season}.png?v=${S.world.version}`;
  }
  function drawMinimapDots() {
    const c = $('#mini'), g = c.getContext('2d');
    if (!S.miniImg) return;
    const width = c.clientWidth, height = c.clientHeight;
    if (!width || !height) return;
    const density = Math.min(2, window.devicePixelRatio || 1);
    const w = Math.round(width * density), h = Math.round(height * density);
    if (c.width !== w || c.height !== h) { c.width = w; c.height = h; }
    g.setTransform(w / width, 0, 0, h / height, 0, 0);
    g.imageSmoothingEnabled = false;
    g.clearRect(0, 0, width, height);
    g.drawImage(S.miniImg, 0, 0, width, height);
    const sx = width / S.world.image[0], sy = height / S.world.image[1];
    if (S.me && S.roamPath.length) {
      g.beginPath(); g.moveTo(S.me.x * sx, S.me.y * sy);
      for (const [i, j] of S.roamPath) {
        const p = iso(i + .5, j + .5); g.lineTo(p.x * sx, p.y * sy);
      }
      g.strokeStyle = '#ffecad'; g.lineWidth = 2; g.stroke();
    }
    for (const s of Object.values(S.npcSprites)) { if (!s.visible) continue; g.fillStyle = '#fbf8f0'; g.fillRect(s.x * sx - 1.5, s.y * sy - 1.5, 3, 3); }
    const cam = S.scene?.cameras.main;
    if (cam) { g.strokeStyle = '#fff'; g.lineWidth = 1; g.strokeRect(cam.worldView.x * sx, cam.worldView.y * sy, cam.worldView.width * sx, cam.worldView.height * sy); }
    for (const pin of S.miniPins || []) {
      const tx = pin.door.x * sx, ty = pin.door.y * sy;
      g.beginPath(); g.moveTo(tx, ty); g.lineTo(pin.x * width, pin.y * height);
      g.strokeStyle = '#244333b8'; g.lineWidth = 3; g.stroke();
      g.strokeStyle = pin.color; g.lineWidth = 1.5; g.stroke();
      g.fillStyle = pin.color; g.strokeStyle = '#244333'; g.lineWidth = 1;
      g.beginPath(); g.arc(tx, ty, 2, 0, Math.PI * 2); g.fill(); g.stroke();
    }
    if (S.me) {
      g.fillStyle = '#174d77'; g.strokeStyle = 'white'; g.lineWidth = 1.5;
      g.beginPath(); g.arc(S.me.x * sx, S.me.y * sy, 3, 0, Math.PI * 2); g.fill(); g.stroke();
    }
  }
  function updateRegion(i, j) {
    const r = S.world.region[j * S.world.grid + i];
    $('#miniRegion').textContent = S.world.region_names[r];
  }

  // ------------------------------------------------------------ 启动
  async function boot() {
    $('#loadingText').textContent = '读取世界数据…';
    const qs = new URLSearchParams(location.search);
    const [world, info, meInfo] = await Promise.all([
      fetch(`${XZ}/static/assets/world.json?v=3-harbor1`).then(r => r.json()),
      API('/api/info'),
      fetch(`${XZ}/api/me`, { credentials: 'same-origin' }).then(r => r.ok ? r.json() : {}).catch(() => ({})),
    ]);
    const platformXh = String(meInfo?.xh || qs.get('xh') || '').trim();
    const platformName = String(meInfo?.name || qs.get('name') || '').trim();
    if (platformName) $('#wName').value = platformName.slice(0, 12);
    if (platformXh) {
      $('#wXh').value = platformXh.slice(0, 32);
      $('#wXh').readOnly = true;
      S.platformLocked = true;
      $('#welcome').hidden = true;
    }
    S.world = world; S.season = info.clock.season; S.hour = info.clock.hour; S.npcList = info.npcs;
    S.destinations = world.buildings.filter(b => EXP_LIVE[b.id] || b.id === 'fishing_hut');
    S.npcName = (id) => info.npcs.find(n => n.id === id)?.name || id;
    // 开场形象选择
    $('#wLooks').innerHTML = info.looks.map((l, k) => `<button data-k="${k}" class="${k ? '' : 'on'}"><img src="${XZ}/static/assets/chars/player_${k}_portrait.png"></button>`).join('');
    $('#wLooks').querySelectorAll('button').forEach(b => b.onclick = () => { S.lookIdx = +b.dataset.k; $('#wLooks').querySelectorAll('button').forEach(x => x.classList.toggle('on', x === b)); });
    const game = new Phaser.Game({
      type: Phaser.AUTO, parent: 'game', width: window.innerWidth, height: window.innerHeight, pixelArt: true, roundPixels: true,
      backgroundColor: '#2f6b55', scene: Town, scale: { mode: Phaser.Scale.RESIZE },
    });
    S.game = game;
    async function enterTown() {
      if ($('#wGo').disabled) return;
      $('#wGo').disabled = true;
      const name = $('#wName').value.trim() || '学苑新生', student = $('#wXh').value.trim();
      const saveKey = 'town:bag:' + (student ? 'student:' + student : 'guest:' + name);
      let resume = '', storage;
      try { storage = student ? localStorage : sessionStorage; resume = storage.getItem(saveKey) || ''; } catch {}
      let r;
      try {
        r = await API('/api/join', { name, look: S.lookIdx, student, resume });
        if (!r.player) throw new Error();
      } catch {
        $('#wGo').disabled = false;
        $('#wGo').textContent = '连接失败，重新进入';
        $('#welcome').hidden = false;
        return;
      }
      try { storage?.setItem(saveKey, r.resume); } catch {}
      S.pid = r.player.id; S.player = r.player;
      S.bait = r.bait; fishing.renderBag(r.inventory, r.discovered);
      S.xh = ($('#wXh').value || '').trim() || null;
      refreshRoofResults();
      $('#welcome').hidden = true;
      const sc = S.scene || game.scene.getScene('town');
      S.me = makeChar(sc, 'c_player_' + r.look_idx, r.player.name + '（我）', r.player.i, r.player.j, false);
      setMode('guide');
      $('#btnDebug').hidden = meInfo.role === 'student';
      if (meInfo.jingji && window.createTownMarket) {
        const retry = $('#marketRetry');
        async function connectMarket() {
          if (retry.disabled || S.market) return;
          retry.disabled = true;
          try { await window.createTownMarket({S, $, fishing, toast, visitMapPlace, closeAll}); }
          finally { retry.hidden = !!S.market; retry.disabled = false; }
        }
        retry.onclick = async () => { await connectMarket(); setupMiniPins(); };
        await connectMarket();
      }
      setupMiniPins();
      if (S.market && !$('#hint').textContent) {
        const guideKey = 'town:guide:' + student;
        try {
          if (!storage?.getItem(guideKey)) {
            toast('点击地面移动，在小地图选实验。', 3000);
            storage?.setItem(guideKey, '1');
          }
        } catch { /* 浏览器禁用存储时仍可进入地图。 */ }
      }
      if (embedded) window.parent.postMessage({type:'town-ready'}, location.origin);
    }
    const wait = setInterval(() => {
      const sc = game.scene.getScene('town');
      if (sc && sc.objs) {
        clearInterval(wait);
        S.scene = sc;
        connect();
        if (S.platformLocked) enterTown();
      }
    }, 100);
    $('#wGo').onclick = enterTown;
  }
  function connect() {
    const ws = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + XZ + '/ws');
    ws.onmessage = (e) => { const m = JSON.parse(e.data); if (m.type === 'state') onState(m); };
    ws.onclose = () => setTimeout(connect, 1500);
    S.ws = ws;
  }
  boot();
})();
