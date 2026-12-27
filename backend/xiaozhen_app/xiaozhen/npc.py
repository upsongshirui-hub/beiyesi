"""NPC 智能体 —— 参考斯坦福小镇（Generative Agents）的方法，并做了成本取舍：


  感知 perceive   ：视野半径内的人和事 → 写入记忆流（去重）
  记忆 memory     ：记忆流（观察 / 对话 / 反思），检索分 = 近因 + 重要性 + 相关性（关键词重叠代替向量）
  计划 plan       ：星露谷式日程表（平日 / 周末 / 雨天 / 季节覆盖）决定“几点去哪做什么”，不调用大模型
  移动 execute    ：A* 沿路走，到达后在地点附近小范围闲逛
  反应 react      ：遇见熟人时按冷却与关系判断是否搭话（斯坦福的 decide_to_talk，用规则+概率实现）
  对话 converse   ：大模型生成 4–8 句闲聊（带双方人设、近期记忆、地点天气）；失败时用离线话题库
  反思 reflect    ：重要性累计超过阈值时，让模型总结 1 条“感想”写回记忆（离线时跳过）


每个 tick 只做规则计算；大模型只在“对话”和“反思”时异步调用，避免斯坦福原版每步调用的高成本。
"""
from __future__ import annotations


import math
import random
import re
import time
from dataclasses import dataclass, field


STOP = set("的了是在我你他她们这那就都也和与吗呢吧啊呀有没不很太一个今天现在")


def keywords(text: str) -> set[str]:
    text = re.sub(r"[^一-鿿A-Za-z0-9]", " ", text)
    out = set()
    for seg in text.split():
        if re.match(r"^[A-Za-z0-9]+$", seg):
            out.add(seg.lower()); continue
        for k in range(len(seg) - 1):
            bg = seg[k:k + 2]
            if not (set(bg) & STOP):
                out.add(bg)
    return out


@dataclass
class Memory:
    t: float
    kind: str               # observe / chat / reflect / player
    text: str
    importance: int = 3
    keys: set = field(default_factory=set)


    def __post_init__(self):
        if not self.keys:
            self.keys = keywords(self.text)


def hm(s: str) -> float:
    h, m = s.split(":")
    return int(h) + int(m) / 60


class NPC:
    SPEED = 2.6             # 格/秒（前端按此插值）


    def __init__(self, data: dict, world, rng: random.Random):
        self.d = data
        self.id = data["id"]; self.name = data["name"]
        self.world = world
        self.rng = rng
        home = world.places.get(data["home"]) or world.places.get(data["work"])
        self.i, self.j = world.nearest_walkable(*home["tile"])
        self.path: list[tuple[int, int]] = []
        self.dir = "down"
        self.target_place = None
        self.plan = None
        self.indoors = False
        self.visiting_until = 0.0
        self.commuting = False
        self.activity = "刚醒来"
        self.emoji = ""
        self.bubble = ""                     # 头顶气泡（当前说的话）
        self.bubble_until = 0.0
        self.chatting_with: str | None = None
        self.chat_cooldown: dict[str, float] = {}
        self.memories: list[Memory] = []
        self.reflect_acc = 0
        self.wander_at = 0.0
        self.step_acc = 0.0
        self.friendship: dict[str, int] = {}  # 与玩家/他人好感（0–100）
        self.last_seen: dict[str, float] = {}
        # 经济字段（终稿 §9.2）：P0/P1 经济 NPC 在封轮后由 npc_econ.update_all_npcs 填写
        self.d.setdefault("econ", {})
        self.d.setdefault("econ_version", 0)
        self.d.setdefault("price_history", [])  # 最近 8 轮报价记录
        self.d.setdefault("trade_log", [])       # 最近 8 轮交易记录
        self.remember("observe", f"我是{self.name}，{data['job']}。{data['personality']}", 6)


    # ---------------------------------------------------------- 记忆
    def remember(self, kind, text, importance=3):
        if self.memories and self.memories[-1].text == text:
            return
        self.memories.append(Memory(time.time(), kind, text, importance))
        self.memories = self.memories[-300:]
        self.reflect_acc += importance


    def retrieve(self, query: str, k=6) -> list[Memory]:
        """斯坦福式检索：近因（指数衰减）+ 重要性 + 相关性，各自归一化后加权。"""
        if not self.memories:
            return []
        qk = keywords(query)
        now = time.time()
        scored = []
        for m in self.memories:
            rec = .995 ** ((now - m.t) / 60)
            imp = m.importance / 10
            rel = len(qk & m.keys) / (len(qk) ** .5 * max(1, len(m.keys)) ** .5 + 1e-6) if qk else 0
            scored.append((rec * .5 + imp * 1.0 + rel * 1.5, m))
        scored.sort(key=lambda x: -x[0])
        return [m for _, m in scored[:k]]


    # ---------------------------------------------------------- 计划：日程
    def schedule(self, clock) -> list:
        sch = self.d["schedule"]
        snap = clock.snapshot()
        if clock.rainy() and "rain" in sch:
            return sch["rain"]
        if snap["season"] in sch:
            return sch[snap["season"]]
        if snap["weekend"] and "weekend" in sch:
            return sch["weekend"]
        return sch["default"]


    def current_plan(self, clock):
        h = clock.hour()
        items = self.schedule(clock)
        cur = items[-1]
        for it in items:
            if hm(it[0]) <= h:
                cur = it
        if h < hm(items[0][0]):
            cur = items[-1]
        return cur


    def next_plan(self, clock):
        h = clock.hour()
        items = self.schedule(clock)
        for it in items:
            if hm(it[0]) > h:
                return it
        return items[0]


    # ---------------------------------------------------------- 每 tick
    def tick(self, dt_, clock, town):
        now = time.time()
        if self.bubble and now > self.bubble_until:
            self.bubble = ""
        plan = self.current_plan(clock)
        _, place_id, act = plan
        if plan != self.plan:
            self.plan = plan
            self.indoors = False
            self.target_place = place_id
            self.activity = act
            self.emoji = pick_emoji(act)
            self._go_to_place(place_id)
            self.commuting = bool(self.path)
            self.wander_at = now + self.rng.uniform(3, 9)
            self.remember("observe", f"{clock.snapshot()['hhmm']} 我去{self._pname(place_id)}，{act}", 2)
        if self.chatting_with or now < self.visiting_until:
            return
        if not self.path:
            self.commuting = False
            if place_id == self.d["home"] and plan == self.schedule(clock)[-1]:
                door = self.world.nearest_walkable(*self.world.places[place_id]["tile"])
                if (self.i, self.j) == door:
                    self.indoors = True
                    self.step_acc = 0
                    return
                self._go_to_place(place_id)
                self.commuting = bool(self.path)
            elif now > self.wander_at:
                p = self.world.places[place_id]
                if p["kind"] == "spot":
                    dest = self.world.random_near(*p["tile"], p.get("radius", 2), self.rng)
                    if dest:
                        self.path = self.world.path((self.i, self.j), dest)
                self.wander_at = now + self.rng.uniform(4, 12)
        # 移动
        if self.path:
            self.step_acc += dt_ * self.SPEED
            while self.step_acc >= 1 and self.path:
                ni, nj = self.path.pop(0)
                if not self.world.walkable(ni, nj):
                    self.path = []
                    break
                di, dj = ni - self.i, nj - self.j
                self.dir = "right" if di > 0 else "left" if di < 0 else "down" if dj > 0 else "up"
                self.i, self.j = ni, nj
                self.step_acc -= 1
        if not self.path:
            self.step_acc = 0


    def _pname(self, pid):
        p = self.world.places.get(pid)
        return p["name"] if p else pid


    def _go_to_place(self, pid):
        p = self.world.places.get(pid)
        if not p:
            return
        dest = p["tile"]
        if p["kind"] == "spot":
            dest = self.world.random_near(dest[0], dest[1], p.get("radius", 2), self.rng) or dest
        start = (self.i, self.j)
        prefix = self.path[:1] if self.step_acc and self.path else []
        if prefix:
            start = prefix[0]
        self.path = prefix + (self.world.path(start, tuple(dest)) if start != tuple(dest) else [])


    def say(self, text, secs=5.0):
        self.bubble = text
        self.bubble_until = time.time() + secs


    def view(self):
        moving = bool(self.path) and not self.chatting_with and time.time() >= self.visiting_until
        x, y = self.i, self.j
        direction = self.dir
        if self.path:
            ni, nj = self.path[0]
            if moving:
                direction = "right" if ni > x else "left" if ni < x else "down" if nj > y else "up"
            x += (ni - self.i) * self.step_acc
            y += (nj - self.j) * self.step_acc
        place = self._pname(self.target_place)
        activity = ("回家途中" if self.target_place == self.d["home"] else f"前往{place}") if self.commuting else self.activity
        return dict(id=self.id, name=self.name, i=self.i, j=self.j, x=x, y=y, dir=direction, moving=moving,
                    path=self.path[:6], indoors=self.indoors, activity=activity, emoji="🚶" if self.commuting else self.emoji,
                    bubble=self.bubble, chatting_with=self.chatting_with,
                    place=self.world.place_name(self.i, self.j) if self.commuting else place, job=self.d["job"])


    def detail(self, clock):
        nxt = self.next_plan(clock)
        return dict(**self.view(), age=self.d["age"], personality=self.d["personality"], interests=self.d["interests"],
                    relations=self.d.get("relations", {}), next=f"{nxt[0]} {self._pname(nxt[1])}：{nxt[2]}",
                    schedule=[[t, self._pname(p), a] for t, p, a in self.schedule(clock)],
                    memories=[dict(kind=m.kind, text=m.text, t=time.strftime("%H:%M", time.localtime(m.t)))
                              for m in self.memories[-12:]][::-1],
                    friendship=self.friendship.get("player", 0))


EMOJI_RULES = [("咖啡", "☕"), ("睡", "💤"), ("休息", "💤"), ("钓", "🎣"), ("鱼", "🐟"), ("课", "📚"), ("书", "📖"),
               ("论文", "📖"), ("作业", "✏️"), ("账", "🧮"), ("贷款", "💰"), ("拍卖", "🔨"), ("观测", "🔭"), ("天气", "🌤"),
               ("星", "✨"), ("骆驼", "🐪"), ("光伏", "🔆"), ("发电", "🔆"), ("仓库", "📦"), ("货", "📦"), ("集市", "🧺"),
               ("做饭", "🍲"), ("午饭", "🍱"), ("晚饭", "🍲"), ("早餐", "🥐"), ("散步", "🚶"), ("画", "🎨"), ("贝壳", "🐚"),
               ("棋", "♟"), ("舞", "💃"), ("茶", "🍵")]


def pick_emoji(act: str) -> str:
    for k, e in EMOJI_RULES:
        if k in act:
            return e
    return "💭"
