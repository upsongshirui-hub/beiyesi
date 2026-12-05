"""实践场叙事引擎：场景图 + 状态变量 + 服务端检查 + 多结局。

一个实践包（package）由若干章节、场景与结局组成。场景之间的走向全部是**声明式**的：
  - 字符串 next：固定下一幕；
  - 列表 next：[{"when": 条件, "to": 场景}, ..., {"to": 默认}]，按变量与旗标分支；
  - 选项自带 next：故事选择直接改变走向。
因为走向是声明式的，前端可以画出完整的“故事地图”，并标出学生走过的路径与没有走的分支。

所有答案、模型参数与随机数据都留在服务端；前端只拿到渲染后的场景（view）。
"""
from __future__ import annotations

import math
import random
import re
from copy import deepcopy
from typing import Any, Callable

QUALITY = {"good": 100, "ok": 72, "risky": 45, "poor": 20}
DIMENSIONS = {"result": "经营与结果", "decision": "决策质量", "risk": "风险控制", "theory": "理论运用"}
DEFAULT_RUBRIC = {"result": .3, "decision": .3, "risk": .2, "theory": .2}


class ActError(Exception):
    def __init__(self, message: str, code: str = "PRACTICE_INVALID"):
        super().__init__(message)
        self.message = message
        self.code = code


# ---------------------------------------------------------------- conditions
def holds(cond: dict | None, state: dict) -> bool:
    if not cond:
        return True
    if "all" in cond:
        return all(holds(c, state) for c in cond["all"])
    if "any" in cond:
        return any(holds(c, state) for c in cond["any"])
    if "not" in cond:
        return not holds(cond["not"], state)
    if "flag" in cond:
        return cond["flag"] in state["flags"]
    if "var" in cond:
        value = state["vars"].get(cond["var"], 0)
        for op, test in (("lt", lambda a, b: a < b), ("lte", lambda a, b: a <= b), ("gt", lambda a, b: a > b),
                         ("gte", lambda a, b: a >= b), ("eq", lambda a, b: a == b)):
            if op in cond and not test(value, cond[op]):
                return False
        return True
    raise ValueError(f"未知条件：{cond}")


def describe(cond: dict | None, labels: dict[str, str]) -> str:
    """把条件写成中文，用于故事地图上的分支说明。"""
    if not cond:
        return ""
    if "all" in cond:
        return "且".join(describe(c, labels) for c in cond["all"])
    if "any" in cond:
        return "或".join(describe(c, labels) for c in cond["any"])
    if "not" in cond:
        return "未" + describe(cond["not"], labels)
    if "flag" in cond:
        return labels.get(cond["flag"], cond["flag"])
    name = labels.get(cond["var"], cond["var"])
    for op, sign in (("lt", "<"), ("lte", "≤"), ("gt", ">"), ("gte", "≥"), ("eq", "=")):
        if op in cond:
            return f"{name}{sign}{cond[op]}"
    return name


def fmt(template: str, state: dict) -> str:
    def repl(match):
        key, _, spec = match.group(1).partition(":")
        value = state["vars"].get(key, state.get("data", {}).get(key, ""))
        try:
            return format(value, spec) if spec else (f"{value:g}" if isinstance(value, float) else str(value))
        except (ValueError, TypeError):
            return str(value)
    return re.sub(r"\{([a-z_0-9]+(?::[^}]+)?)\}", repl, template)


# ---------------------------------------------------------------- package
class Package:
    def __init__(self, spec: dict, handlers: dict[str, Callable] | None = None,
                 setup: Callable | None = None, dims: Callable | None = None):
        self.spec = spec
        self.id = spec["id"]
        self.scenes: dict[str, dict] = spec["scenes"]
        self.handlers = handlers or {}
        self._setup = setup
        self._dims = dims
        self._check()

    # -- static checks keep content authors honest
    def _check(self):
        for sid, scene in self.scenes.items():
            for target in self.targets(scene):
                if target not in self.scenes:
                    raise ValueError(f"{self.id}:{sid} 指向不存在的场景 {target}")
            if scene["type"] in self.handlers or scene["type"] in GENERIC:
                continue
            raise ValueError(f"{self.id}:{sid} 场景类型 {scene['type']} 没有处理器")
        if self.spec["start"] not in self.scenes:
            raise ValueError(f"{self.id} 起始场景不存在")

    @staticmethod
    def targets(scene: dict) -> list[str]:
        out = []
        nxt = scene.get("next")
        if isinstance(nxt, str):
            out.append(nxt)
        elif isinstance(nxt, list):
            out.extend(route["to"] for route in nxt)
        for choice in scene.get("choices") or []:
            if choice.get("next"):
                out.append(choice["next"])
        return out

    def params(self, override: dict | None = None) -> dict:
        merged = deepcopy(self.spec.get("params", {}))
        for key, value in (override or {}).items():
            if key in merged and isinstance(value, type(merged[key]["value"])):
                spec = merged[key]
                if "options" in spec and value not in [o[0] for o in spec["options"]]:
                    continue
                if "min" in spec and not spec["min"] <= value <= spec["max"]:
                    continue
                spec["value"] = value
        return {key: spec["value"] for key, spec in merged.items()}

    def new_state(self, seed: int, params: dict) -> dict:
        state = dict(vars={k: v["initial"] for k, v in self.spec.get("vars", {}).items()}, flags=[], log=[],
                     visited=[self.spec["start"]], quiz={}, hints={}, hint_count=0, data={}, rounds=[],
                     reflections={}, mistakes={}, params=params, seed=seed, ending=None, attempts={})
        if self._setup:
            self._setup(state, random.Random(seed), params)
        return state

    # -- navigation
    def resolve(self, nxt, state) -> str:
        if isinstance(nxt, str):
            return nxt
        for route in nxt:
            if holds(route.get("when"), state):
                return route["to"]
        raise ActError("剧情没有可用的下一幕。", "PRACTICE_ROUTE")

    def chapter_of(self, sid: str) -> str:
        return self.scenes[sid].get("chapter", "")

    def story_map(self) -> dict:
        labels = self.spec.get("labels", {}) | {k: v["label"] for k, v in self.spec.get("vars", {}).items()}
        nodes, edges = [], []
        for sid, scene in self.scenes.items():
            nodes.append(dict(id=sid, title=scene.get("title", ""), type=scene["type"], chapter=scene.get("chapter", ""),
                              ending=scene["type"] == "end"))
            nxt = scene.get("next")
            if isinstance(nxt, str):
                edges.append(dict(start=sid, end=nxt, label=""))
            elif isinstance(nxt, list):
                for route in nxt:
                    edges.append(dict(start=sid, end=route["to"], label=describe(route.get("when"), labels) or "其他情况"))
            for choice in scene.get("choices") or []:
                if choice.get("next"):
                    edges.append(dict(start=sid, end=choice["next"], label=choice["label"][:14], choice=choice["id"]))
        return dict(chapters=self.spec.get("chapters", []), nodes=nodes, edges=edges,
                    endings=[dict(id=e["id"], title=e["title"], tone=e.get("tone", "")) for e in self.spec["endings"]])

    # -- client rendering
    def view(self, sid: str, state: dict) -> dict:
        scene = self.scenes[sid]
        base = dict(id=sid, type=scene["type"], chapter=scene.get("chapter", ""), title=fmt(scene.get("title", ""), state),
                    concept=scene.get("concept"), lines=[dict(role=l[0], text=fmt(l[1], state)) for l in scene.get("lines", [])],
                    hints=len(scene.get("hints", [])), hints_used=state["hints"].get(sid, 0),
                    hint_texts=[fmt(h, state) for h in scene.get("hints", [])[:state["hints"].get(sid, 0)]])
        handler = self.handlers.get(scene["type"]) or GENERIC[scene["type"]]
        base.update(handler("view", self, sid, scene, state, None))
        return base

    def act(self, sid: str, payload: dict, state: dict) -> dict:
        scene = self.scenes[sid]
        handler = self.handlers.get(scene["type"]) or GENERIC[scene["type"]]
        state["attempts"][sid] = state["attempts"].get(sid, 0) + 1
        before = dict(state["vars"])
        result = handler("act", self, sid, scene, state, payload or {})
        for key, delta in (result.pop("effects", None) or {}).items():
            state["vars"][key] = round(state["vars"].get(key, 0) + delta, 2)
        for flag in result.pop("flags", None) or []:
            if flag not in state["flags"]:
                state["flags"].append(flag)
        changes = {k: round(state["vars"][k] - before.get(k, 0), 2) for k in state["vars"] if state["vars"][k] != before.get(k, 0)}
        if result.get("retry"):
            return dict(feedback=result.get("feedback"), changes=changes, retry=True, detail=result.get("detail"))
        nxt = result.get("next") or self.resolve(scene.get("next"), state)
        state["visited"].append(nxt)
        return dict(feedback=result.get("feedback"), changes=changes, next=nxt, detail=result.get("detail"))

    def hint(self, sid: str, state: dict, limit: int) -> str:
        hints = self.scenes[sid].get("hints", [])
        used = state["hints"].get(sid, 0)
        if used >= len(hints):
            raise ActError("这一幕的提示已经全部给出。", "PRACTICE_NO_HINT")
        if limit and state["hint_count"] >= limit:
            raise ActError(f"老师为本次作业设置的提示上限为 {limit} 次。", "PRACTICE_HINT_LIMIT")
        state["hints"][sid] = used + 1
        state["hint_count"] += 1
        return fmt(hints[used], state)

    # -- scoring
    def finish(self, state: dict, rubric: dict | None = None) -> dict:
        ending = next((e for e in self.spec["endings"] if holds(e.get("when"), state)), self.spec["endings"][-1])
        state["ending"] = ending["id"]
        dims = self.dimensions(state)
        weights = {**DEFAULT_RUBRIC, **(self.spec.get("rubric") or {}), **(rubric or {})}
        total = sum(weights.values()) or 1
        score = round(sum(dims[k] * weights[k] for k in DIMENSIONS) / total, 1)
        return dict(ending=ending, dims=dims, score=score, weights=weights)

    def dimensions(self, state: dict) -> dict:
        qualities = [QUALITY[e["quality"]] for e in state["log"] if e.get("quality") in QUALITY]
        decision = sum(qualities) / len(qualities) if qualities else 60
        answers = [ok for results in state["quiz"].values() for ok in results]
        quiz = sum(answers) / len(answers) if answers else .6
        reflect = [min(1, len(t) / 80) for t in state["reflections"].values()]
        theory = 100 * (.7 * quiz + .3 * (sum(reflect) / len(reflect) if reflect else 0))
        dims = dict(result=60, decision=decision, risk=60, theory=theory)
        if self._dims:
            dims.update(self._dims(state))
        hint_penalty = 0 if not state["params"].get("hints_cost") else min(15, state["hint_count"] * 3)
        dims["theory"] = max(0, dims["theory"] - hint_penalty)
        return {k: round(max(0, min(100, v)), 1) for k, v in dims.items()}

    def moments(self, state: dict) -> list[dict]:
        out = [dict(scene=e["scene"], title=e.get("title", ""), text=e["moment"], concept=e.get("concept"),
                    tone=e.get("tone", "neutral")) for e in state["log"] if e.get("moment")]
        return out[-6:]


# ---------------------------------------------------------------- generic scene handlers
def log(state, sid, scene, **entry):
    entry.setdefault("concept", scene.get("concept"))
    state["log"].append(dict(scene=sid, title=scene.get("title", ""), **entry))


def concept_result(state, concept, ok):
    if concept:
        state["quiz"].setdefault(concept, []).append(bool(ok))


def story(mode, pkg, sid, scene, state, payload):
    if mode == "view":
        return dict(choices=[dict(id=c["id"], label=fmt(c["label"], state), desc=fmt(c.get("desc", ""), state),
                                  tag=c.get("tag", ""), preview=c.get("preview", {}))
                             for c in scene.get("choices", []) if holds(c.get("when"), state)])
    choices = [c for c in scene.get("choices", []) if holds(c.get("when"), state)]
    if not choices:
        log(state, sid, scene, action="continue")
        return {}
    choice = next((c for c in choices if c["id"] == payload.get("choice")), None)
    if not choice:
        raise ActError("请选择一个选项。")
    log(state, sid, scene, action="choice", choice=choice["id"], label=choice["label"], quality=choice.get("quality"),
        moment=choice.get("moment"), tone={"good": "good", "poor": "bad", "risky": "warn"}.get(choice.get("quality"), "neutral"))
    feedback = dict(tone={"good": "good", "poor": "bad", "risky": "warn"}.get(choice.get("quality"), "neutral"),
                    title=choice.get("result_title", "你的选择已记录"), text=fmt(choice.get("result", ""), state)) \
        if choice.get("result") else None
    return dict(effects=choice.get("effects"), flags=choice.get("flags"), next=choice.get("next"), feedback=feedback)


def quiz(mode, pkg, sid, scene, state, payload):
    if mode == "view":
        return dict(question=fmt(scene["question"], state), options=[fmt(o, state) for o in scene["options"]],
                    multiple=False)
    try:
        picked = int(payload.get("answer"))
    except (TypeError, ValueError):
        raise ActError("请选择一个答案。") from None
    if not 0 <= picked < len(scene["options"]):
        raise ActError("答案超出选项范围。")
    ok = picked == scene["answer"]
    first = state["attempts"][sid] == 1
    if first:
        concept_result(state, scene.get("concept"), ok)
    if not ok and state["attempts"][sid] < 2:
        return dict(retry=True, feedback=dict(tone="bad", title="还差一点",
                                              text=fmt(scene.get("wrong", {}).get(str(picked), scene.get("retry", "再想想条件是否都满足。")), state)))
    log(state, sid, scene, action="quiz", answer=picked, correct=ok, first_try=first and ok,
        moment=scene.get("moment") if not (first and ok) else None, tone="warn" if not ok else "good")
    return dict(feedback=dict(tone="good" if ok else "warn", title="答对了" if ok else "正确答案是：" + scene["options"][scene["answer"]],
                              text=fmt(scene["explain"], state), concept=scene.get("concept")))


def numeric(mode, pkg, sid, scene, state, payload):
    expected = state["data"][scene["key"]]
    if mode == "view":
        table = state["data"].get(scene.get("table", ""), None)
        return dict(prompt=fmt(scene["prompt"], state), unit=scene.get("unit", ""), table=table,
                    placeholder=scene.get("placeholder", ""))
    try:
        value = float(str(payload.get("value", "")).replace(",", "").replace("%", ""))
    except ValueError:
        raise ActError("请输入一个数字。") from None
    tolerance = scene.get("tolerance", .02)
    ok = abs(value - expected) <= (abs(expected) * tolerance if scene.get("relative", True) else tolerance)
    first = state["attempts"][sid] == 1
    if first:
        concept_result(state, scene.get("concept"), ok)
    if not ok and state["attempts"][sid] < 3:
        direction = "偏大" if value > expected else "偏小"
        return dict(retry=True, feedback=dict(tone="bad", title=f"结果{direction}了",
                                              text=fmt(scene.get("retry", "检查一下计算口径。"), state)))
    log(state, sid, scene, action="numeric", value=value, correct=ok, moment=None if ok and first else scene.get("moment"),
        tone="good" if ok else "warn")
    shown = f"{expected:,.{scene.get('digits', 2)}f}{scene.get('unit', '')}"
    return dict(feedback=dict(tone="good" if ok else "warn", title="结果正确" if ok else "参考结果：" + shown,
                              text=fmt(scene["explain"], state), concept=scene.get("concept")))


def reflect(mode, pkg, sid, scene, state, payload):
    if mode == "view":
        return dict(prompt=fmt(scene["prompt"], state), min=scene.get("min", 30), text=state["reflections"].get(sid, ""))
    text = str(payload.get("text", "")).strip()
    if len(text) < scene.get("min", 30):
        raise ActError(f"请至少写 {scene.get('min', 30)} 个字，说清你的判断和理由。")
    state["reflections"][sid] = text[:2000]
    log(state, sid, scene, action="reflect")
    return {}


def end(mode, pkg, sid, scene, state, payload):
    if mode == "view":
        return dict(final=True)
    return dict(next=sid)


GENERIC = dict(story=story, quiz=quiz, numeric=numeric, reflect=reflect, end=end)


def clamp(value, low, high):
    return max(low, min(high, value))


def percentile(values: list[float], value: float) -> int:
    if not values:
        return 50
    below = sum(1 for v in values if v < value) + .5 * sum(1 for v in values if v == value)
    return int(round(100 * below / len(values)))


def lognormal(rng: random.Random, mean: float, sigma: float) -> float:
    return math.exp(rng.gauss(math.log(mean), sigma))
