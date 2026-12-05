"""世界：读取 world.json，提供网格查询与寻路（A*，4 邻接，路面代价更低，NPC 会沿路走）。"""
from __future__ import annotations

import heapq
import json
import math
import random
from pathlib import Path

ROAD = {"土路", "踏石路", "石板广场", "桥", "栈道"}


class World:
    def __init__(self, path: Path):
        w = json.loads(path.read_text(encoding="utf-8"))
        self.raw = w
        self.G = w["grid"]
        self.edge = w["edge"]
        names = w["terrain_names"]
        self.terrain = [names[t] for t in w["terrain"]]
        self.blocked = w["collision"]
        self.region = w["region"]
        self.region_names = w["region_names"]
        self.places = w["places"]
        self.buildings = {b["id"]: b for b in w["buildings"]}
        self.fish = w["fish"]
        self.forage = w["forage"]
        self.start = tuple(w["start"])
        # 代价：路 1.0，草地 1.5，其他 1.8
        self.cost = [1.0 if t in ROAD else 1.5 if t in ("草地", "林地", "农田") else 1.8 for t in self.terrain]
        self._building_tiles = set()
        for b in w["buildings"]:
            i0, j0, ni, nj = b["rect"]
            for j in range(j0, j0 + nj):
                for i in range(i0, i0 + ni):
                    self._building_tiles.add((i, j))

    # ---------------------------------------------------------- 查询
    def idx(self, i, j):
        return j * self.G + i

    def inside(self, i, j):
        return 0 <= i < self.G and 0 <= j < self.G

    def walkable(self, i, j):
        return self.inside(i, j) and not self.blocked[self.idx(i, j)]

    def terrain_at(self, i, j):
        return self.terrain[self.idx(i, j)] if self.inside(i, j) else None

    def region_at(self, i, j):
        return self.region_names[self.region[self.idx(i, j)]] if self.inside(i, j) else ""

    def water_kind(self, i, j):
        t = self.terrain_at(i, j)
        return {"河流": "river", "海洋": "sea", "湖泊": "lake"}.get(t)

    def nearest_walkable(self, i, j, maxr=6):
        i, j = int(round(i)), int(round(j))
        if self.walkable(i, j):
            return i, j
        for r in range(1, maxr + 1):
            for di in range(-r, r + 1):
                for dj in (-r, r):
                    for a, b in ((i + di, j + dj), (i + dj, j + di)):
                        if self.walkable(a, b):
                            return a, b
        return None

    def random_near(self, i, j, radius, rng: random.Random, avoid_road=False):
        for _ in range(40):
            a = i + rng.randint(-radius, radius)
            b = j + rng.randint(-radius, radius)
            if self.walkable(a, b) and (not avoid_road or self.terrain_at(a, b) not in ROAD):
                return a, b
        return self.nearest_walkable(i, j)

    def place_name(self, i, j):
        best, bd = None, 1e9
        for pid, p in self.places.items():
            d = math.hypot(p["tile"][0] - i, p["tile"][1] - j)
            if d < bd:
                best, bd = p["name"], d
        return best if bd < 6 else self.region_at(int(i), int(j))

    # ---------------------------------------------------------- 寻路
    def path(self, start, goal, limit=40000):
        start = self.nearest_walkable(*start)
        goal = self.nearest_walkable(*goal)
        if not start or not goal:
            return []
        if start == goal:
            return [goal]
        G = self.G
        openh = [(0.0, 0.0, start)]
        came = {start: None}
        gs = {start: 0.0}
        n = 0
        while openh and n < limit:
            _, g, cur = heapq.heappop(openh)
            n += 1
            if cur == goal:
                break
            if g > gs.get(cur, 1e18):
                continue
            ci, cj = cur
            for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                ni, nj = ci + di, cj + dj
                if not (0 <= ni < G and 0 <= nj < G) or self.blocked[nj * G + ni]:
                    continue
                ng = g + self.cost[nj * G + ni]
                if ng < gs.get((ni, nj), 1e18):
                    gs[(ni, nj)] = ng
                    came[(ni, nj)] = cur
                    h = abs(ni - goal[0]) + abs(nj - goal[1])
                    heapq.heappush(openh, (ng + h, ng, (ni, nj)))
        if goal not in came:
            return []
        out, cur = [], goal
        while cur is not None:
            out.append(cur)
            cur = came[cur]
        out.reverse()
        return out[1:]
