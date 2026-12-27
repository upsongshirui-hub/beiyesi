"""小镇引擎：心跳循环、NPC 相遇与闲聊编排、玩家、钓鱼与采集。"""
from __future__ import annotations

import asyncio
import hashlib
import json
import math
import random
import secrets
import sqlite3
import time
import uuid
from contextlib import closing
from pathlib import Path

from .duihua import llm_convo, offline_convo, player_reply
from .moxing import LLM
from .npc import NPC
from .shijie import World
from .shizhong import Clock

TICK = 0.25
LURES = {"grain": "谷物饵", "shrimp": "虾形饵"}


class Player:
    def __init__(self, pid, name, look, world):
        self.id = pid; self.name = name; self.look = look
        self.i, self.j = world.start
        self.dir = "down"
        self.mode = "guide"                 # guide 导览 / roam 漫游
        self.inventory: dict[str, int] = {}
        self.log: list[str] = []
        self.discovered: set[str] = set()
        self.friendships: dict[str, int] = {}
        self.chats: dict[str, list] = {}    # npc_id -> 对话历史
        self.fishing: dict | None = None
        self.last_cast = None
        self.bait = None
        self.public_id = uuid.uuid4().hex
        self.seen = time.time()

    def view(self):
        return dict(id=self.public_id, name=self.name, look=self.look, i=self.i, j=self.j, dir=self.dir, mode=self.mode)

    def bag(self):
        return dict(inventory=dict(self.inventory), bait=self.bait, discovered=sorted(self.discovered))


class Town:
    def __init__(self, root: Path, save_dir: Path | None = None):
        self.save_dir = Path(save_dir) if save_dir else (root / "data")
        self.save_dir.mkdir(parents=True, exist_ok=True)
        self.root = root
        self.world = World(root / "frontend" / "static" / "assets" / "world.json")
        self.clock = Clock()
        self.llm = LLM()
        self.rng = random.Random(42)
        data = json.loads((root / "data" / "npcs.json").read_text(encoding="utf-8"))
        self.npcs = {d["id"]: NPC(d, self.world, random.Random(hash(d["id"]) & 0xffff)) for d in data["npcs"]}
        self.player_looks = data["player_looks"]
        self.players: dict[str, Player] = {}
        self.bag_db = self.save_dir / "town_bags.sqlite3"
        self.chats: list[dict] = []          # 进行中的闲聊（逐句播放）
        self.feed: list[dict] = []           # 小镇动态（最近的对话摘要等）
        self.forage: dict[str, dict] = {}
        self.picked: dict[str, set[str]] = {}
        self._forage_key = None
        self.listeners: set = set()
        self.running = False

    # ---------------------------------------------------------- 循环
    async def run(self):
        self.running = True
        last = time.time()
        while self.running:
            now = time.time(); dt_ = min(1.0, now - last); last = now
            for n in self.npcs.values():
                n.tick(dt_, self.clock, self)
            self._encounters()
            self._advance_chats(now)
            self._spawn_forage()
            await self.broadcast()
            await asyncio.sleep(TICK)

    def _encounters(self):
        """斯坦福的 decide_to_talk：在视野内（≤2 格）、都不在聊、冷却已过 → 按关系与随机性决定是否搭话。"""
        if len(self.chats) >= 3:
            return
        now = time.time()
        ns = [n for n in self.npcs.values() if not n.indoors and now >= n.visiting_until
              and not (n.target_place == n.d["home"] and n.plan == n.schedule(self.clock)[-1])]
        for a in ns:
            if a.chatting_with:
                continue
            for b in ns:
                if b is a or b.chatting_with or a.id > b.id:
                    continue
                if abs(a.i - b.i) + abs(a.j - b.j) > 2:
                    continue
                key = b.id
                if now < a.chat_cooldown.get(key, 0):
                    continue
                know = b.id in a.d.get("relations", {}) or a.id in b.d.get("relations", {})
                p = .45 if know else .15
                a.chat_cooldown[key] = b.chat_cooldown[a.id] = now + self.rng.uniform(240, 480)
                if self.rng.random() < p:
                    self._start_chat(a, b)
                    return

    def _ctx(self, a):
        s = self.clock.snapshot()
        return dict(season=s["season_cn"], phase=s["phase"], hhmm=s["hhmm"], weather=s["weather"],
                    place=self.world.place_name(a.i, a.j))

    def _start_chat(self, a, b):
        a.chatting_with, b.chatting_with = b.id, a.id
        a.dir = "right" if b.i > a.i else "left" if b.i < a.i else "down" if b.j > a.j else "up"
        b.dir = {"right": "left", "left": "right", "down": "up", "up": "down"}[a.dir]
        ctx = self._ctx(a)
        chat = dict(id=uuid.uuid4().hex[:8], a=a.id, b=b.id, lines=None, idx=0, next_at=time.time() + 1.2,
                    place=ctx["place"], hhmm=ctx["hhmm"], source="思考中")
        a.say("…", 3); b.say("…", 3)
        self.chats.append(chat)
        asyncio.get_event_loop().create_task(self._fill_chat(chat, a, b, ctx))

    async def _fill_chat(self, chat, a, b, ctx):
        lines, summary = (None, None)
        if self.llm.enabled:
            lines, summary = await llm_convo(self.llm, a, b, ctx)
        chat["source"] = "大模型" if lines else "离线"
        if not lines:
            lines = offline_convo(a, b, ctx, self.rng)
            summary = f"{a.name}和{b.name}在{ctx['place']}聊了几句"
        chat["lines"] = lines
        chat["summary"] = summary
        chat["next_at"] = time.time() + .3

    def _advance_chats(self, now):
        done = []
        for c in self.chats:
            if any(n.target_place == n.d["home"] and n.plan == n.schedule(self.clock)[-1]
                   for n in (self.npcs[c["a"]], self.npcs[c["b"]])):
                done.append(c)
                continue
            if c["lines"] is None:
                if now - c["next_at"] > 30:
                    done.append(c)
                continue
            if now < c["next_at"]:
                continue
            if c["idx"] < len(c["lines"]):
                ln = c["lines"][c["idx"]]
                n = self.npcs[ln["speaker"]]
                secs = min(4.5, max(2.4, len(ln["text"]) * .14))
                n.say(ln["text"], secs + .4)
                c["idx"] += 1; c["next_at"] = now + secs
            else:
                done.append(c)
        for c in done:
            self.chats.remove(c)
            a, b = self.npcs[c["a"]], self.npcs[c["b"]]
            a.chatting_with = b.chatting_with = None
            text = "；".join(f"{l['name']}：{l['text']}" for l in (c["lines"] or []))
            for x, y in ((a, b), (b, a)):
                x.remember("chat", f"{c['hhmm']} 和{y.name}在{c['place']}聊天：{c.get('summary') or ''}", 4)
                x.friendship[y.id] = min(100, x.friendship.get(y.id, 20) + 2)
            if c["lines"]:
                self.feed.append(dict(t=c["hhmm"], kind="chat", who=[a.name, b.name], place=c["place"],
                                      summary=c.get("summary"), lines=c["lines"], source=c["source"]))
                self.feed = self.feed[-40:]
            for x in (a, b):
                if x.reflect_acc > 60:
                    x.reflect_acc = 0
                    asyncio.get_event_loop().create_task(self._reflect(x))

    async def _reflect(self, n):
        if not self.llm.enabled:
            return
        mems = "\n".join(m.text for m in n.memories[-15:])
        r = await self.llm.chat(f"你是{n.name}的内心。根据最近记忆，用第一人称写 1 句感想或打算（不超过 40 字）。", mems, 120)
        if r:
            n.remember("reflect", r, 7)

    # ---------------------------------------------------------- 采集物
    def _spawn_forage(self):
        s = self.clock.snapshot()
        key = (s["date"], s["season"])
        if key == self._forage_key:
            return
        self._forage_key = key
        self.forage.clear()
        self.picked.clear()
        rng = random.Random(hash(key))
        season_cn = s["season_cn"]
        terr_map = {"beach": "海滩", "meadow": "林地", "grass": "草地", "sand": "沙漠", "rock": "山岩"}
        pool = [f for f in self.world.forage if season_cn in f["seasons"]]
        G = self.world.G
        tries = 0
        while len(self.forage) < 40 and tries < 4000 and pool:
            tries += 1
            i, j = rng.randrange(8, G - 8), rng.randrange(8, G - 8)
            if not self.world.walkable(i, j):
                continue
            t = self.world.terrain_at(i, j)
            cand = [f for f in pool if any(terr_map.get(x) == t for x in f["terrain"])]
            if not cand:
                continue
            f = rng.choices(cand, [c["weight"] for c in cand])[0]
            fid = f"{i}_{j}"
            self.forage[fid] = dict(id=fid, item=f["id"], name=f["name"], i=i, j=j)

    # ---------------------------------------------------------- 玩家
    def _saves(self):
        db = sqlite3.connect(self.bag_db)
        db.execute("CREATE TABLE IF NOT EXISTS bags (key TEXT PRIMARY KEY, owner TEXT, inventory TEXT, bait TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS fish_book (key TEXT, species TEXT, PRIMARY KEY(key,species))")
        return db

    def save_bag(self, p, inventory, bait):
        with closing(self._saves()) as db, db:
            db.execute("INSERT OR REPLACE INTO bags VALUES (?, ?, ?, ?)",
                       (p.save_key, p.owner, json.dumps(inventory), bait))
            found = {f['id'] for f in self.world.fish if inventory.get(f['id'])} - p.discovered
            db.executemany('INSERT OR IGNORE INTO fish_book(key,species) VALUES(?,?)', [(p.save_key, key) for key in found])
        p.discovered.update(found)
        p.inventory, p.bait = inventory, bait

    def join(self, name, look_idx, student="", resume=""):
        pid = secrets.token_urlsafe(32)
        look = self.player_looks[look_idx % len(self.player_looks)]
        p = Player(pid, name or "学苑新生", look, self.world)
        p.look_idx = look_idx % len(self.player_looks)
        p.owner = "student:" + student if student else "guest:" + p.name
        key = hashlib.sha256(resume.encode()).hexdigest()
        with closing(self._saves()) as db:
            saved = db.execute("SELECT inventory, bait FROM bags WHERE key = ? AND owner = ?",
                               (key, p.owner)).fetchone() if resume else None
            if saved:
                p.discovered = {r[0] for r in db.execute('SELECT species FROM fish_book WHERE key=?', (key,))}
        if saved:
            p.inventory, p.bait = json.loads(saved[0]), saved[1]
            for old in list(self.players.values()):
                if old.save_key == key:
                    del self.players[old.id]
        else:
            resume = secrets.token_urlsafe(32)
            key = hashlib.sha256(resume.encode()).hexdigest()
        p.save_key = key
        p.resume = resume
        if not saved or any(f['id'] in p.inventory and f['id'] not in p.discovered for f in self.world.fish):
            self.save_bag(p, p.inventory, p.bait)
        self.players[pid] = p
        return p

    def move_player(self, p, i, j, dir_):
        i, j = int(i), int(j)
        if abs(i - p.i) + abs(j - p.j) <= 2 and self.world.walkable(i, j):
            p.i, p.j = i, j
        p.dir = dir_ or p.dir
        p.seen = time.time()

    def nearest_npc(self, p, maxd=2):
        best, bd = None, maxd + .1
        for n in self.npcs.values():
            d = abs(n.i - p.i) + abs(n.j - p.j)
            if d < bd:
                best, bd = n, d
        return best

    def personal_npc(self, p, npc_id):
        from copy import copy
        n = copy(self.npcs[npc_id])
        n.friendship = dict(n.friendship, player=p.friendships.get(npc_id, 0))
        return n

    async def talk(self, p, npc_id, text, econ=None):
        n = self.personal_npc(p, npc_id)
        if econ:
            n.d = {**n.d, 'econ': econ}
        history = p.chats.get(npc_id, [])
        reply = await player_reply(self.llm, n, p.name, text, history, self._ctx(n))
        p.chats[npc_id] = (history + [dict(role='user', text=text), dict(role='npc', text=reply)])[-20:]
        p.friendships[npc_id] = min(100, n.friendship['player'] + 3)
        return reply

    def greet(self, p, npc_id):
        n = self.personal_npc(p, npc_id)
        f = n.friendship['player']
        line = f"你好呀，我是{n.name}，{n.d['job']}。" if f < 10 else f"又见面啦，{p.name}！"
        return dict(npc=n.detail(self.clock), greeting=line, history=p.chats.get(npc_id, []))

    # ---------------------------------------------------------- 钓鱼
    def equip(self, p, bait):
        hut = self.world.buildings.get("fishing_hut")
        if not hut or (p.mode == "roam" and abs(p.i-hut["door"][0]) + abs(p.j-hut["door"][1]) > 1):
            return dict(ok=False, msg="请到小渔房门口领取或更换渔具。")
        if p.fishing and time.monotonic() > p.fishing["expires"]:
            p.fishing = None
        if bait not in LURES or p.fishing:
            return dict(ok=False, msg="请收起鱼竿后再选饵。")
        self.save_bag(p, p.inventory, bait)
        return dict(ok=True, **p.bag())

    def fish_start(self, p, cast, i, j):
        now = time.monotonic()
        if p.fishing and now > p.fishing["expires"]:
            p.fishing = None
        if p.fishing:
            if p.fishing["id"] == cast:
                return p.fishing["start"]
            return dict(ok=False, msg="上一竿还在水中，请先收竿。")
        if p.last_cast and p.last_cast[0] == cast:
            return dict(ok=False, msg="这一竿已经结束。")
        if not p.bait:
            return dict(ok=False, msg="先去小渔房领取鱼竿，并装上鱼饵。")
        water = self.world.water_kind(i, j)
        if p.mode != "roam" or not water or abs(i - p.i) + abs(j - p.j) > 2:
            return dict(ok=False, msg="请在漫游模式走近水边，将浮标投向两格内的水面。")
        s = self.clock.snapshot()
        h = s["hour"]
        tod = "夜" if (h >= 19.5 or h < 5) else "早晚" if (5 <= h < 9 or 16 <= h < 19.5) else "正午" if 11 <= h < 14 else "白天"

        def ok(f):
            if water not in f["water"] or s["season_cn"] not in f["seasons"]:
                return False
            if f["time"] not in ("全天", tod) and not (f["time"] == "早晚" and tod == "早晚"):
                return False
            if f["weather"] == "雨" and not self.clock.rainy():
                return False
            if f["weather"] == "晴" and s["weather"] not in ("晴",):
                return False
            return True
        pool = [f for f in self.world.fish if ok(f)]
        if not pool:
            return dict(ok=False, msg="这个时段此处没有鱼群。可以去港湾钓点找四季全天出没的鲈鱼。")
        weights = [f["weight"] * (2 if p.bait == "shrimp" and f["difficulty"] >= 3 else 1) for f in pool]
        fish = self.rng.choices(pool, weights)[0]
        bite = self.rng.uniform(1.8, 3.3) + (0.8 if p.bait == "shrimp" else 0)
        start = dict(ok=True, cast=cast, target=[i, j], water={"river": "河流", "sea": "海洋", "lake": "湖泊"}[water],
                     bite_after=bite, hook_window=5, difficulty=fish["difficulty"])
        p.fishing = dict(id=cast, fish=fish, start=start, bite=now+bite, expires=now+bite+5, hooked=None)
        return start

    def fish_hook(self, p, cast):
        f = p.fishing
        now = time.monotonic()
        if not f or f["id"] != cast or now > f["expires"]:
            return dict(ok=False, msg="鱼已经松口了。")
        if now < f["bite"]:
            return dict(ok=False, msg="浮标还没有动，再等一等。")
        if f["hooked"] is None:
            f.update(hooked=now, expires=now+70)
        return dict(ok=True)

    def fish_finish(self, p, cast, success: bool):
        if p.last_cast and p.last_cast[0] == cast:
            return p.last_cast[1]
        f = p.fishing
        if not f or f["id"] != cast:
            return dict(ok=False, msg="这一次抛竿已结束。")
        now = time.monotonic()
        if success and (f["hooked"] is None or now < f["hooked"] + 1.5):
            return dict(ok=False, msg="请先提竿，再将鱼收入网中。")
        success = success and now <= f["expires"]
        if not success:
            result = dict(ok=True, caught=False, msg="已收竿")
        else:
            fish = f["fish"]
            first = fish["id"] not in p.discovered
            count = p.inventory.get(fish["id"], 0)
            self.save_bag(p, {**p.inventory, fish["id"]: count + 1}, p.bait)
            p.log.append(f"钓到{fish['name']}")
            result = dict(ok=True, caught=True, fish=fish, first=first, **p.bag())
        p.fishing = None
        p.last_cast = (cast, result)
        return result

    def pick(self, p, fid):
        f = self.forage.get(fid)
        owner = getattr(p, 'economy_owner', None) or p.owner
        if not f or fid in self.picked.get(owner, ()) or abs(f["i"] - p.i) + abs(f["j"] - p.j) > 1:
            return dict(ok=False)
        item = f["item"]
        self.save_bag(p, {**p.inventory, item: p.inventory.get(item, 0) + 1}, p.bait)
        self.picked.setdefault(owner, set()).add(fid)
        return dict(ok=True, item=f, inventory=p.inventory)

    # ---------------------------------------------------------- 广播
    def state(self):
        return dict(type="state", clock=self.clock.snapshot(), llm=self.llm.status(),
                    npcs=[n.view() for n in self.npcs.values()],
                    players=[],  # 个人地图：玩家仅由本人的 join 回应创建。
                    forage=list(self.forage.values()),
                    chats=[dict(a=c["a"], b=c["b"], source=c["source"]) for c in self.chats])

    async def broadcast(self):
        if not self.listeners:
            return
        common = self.state()
        msg = json.dumps(common, ensure_ascii=False)
        dead = []
        for ws in list(self.listeners):
            try:
                hidden = self.picked.get(getattr(ws.state, 'map_owner', None))
                if hidden:
                    visible = [item for item in common['forage'] if item['id'] not in hidden]
                    await ws.send_text(json.dumps(dict(common, forage=visible), ensure_ascii=False))
                else:
                    await ws.send_text(msg)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.listeners.discard(ws)
