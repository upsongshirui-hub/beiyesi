"""Connect reviewed concepts to assessable practice, never to ungraded activities."""

from collections import Counter, defaultdict
from hashlib import sha256
import re

from .cuoti import _problem, site_questions, fingerprint
from .kecheng import concept_key, base_term, mention_pattern
from .zhishi import compact


def _extra(lesson):
    resources = (lesson.get("interactive") or {}).get("resources", [])
    for i, r in enumerate(resources):
        if not isinstance(r, dict) or r.get("type") not in ("quiz", "assessment"):
            continue
        config = r.get("config")
        questions = r.get("questions") or (config.get("questions") if isinstance(config, dict) else None)
        if not isinstance(questions, list):
            continue
        for j, item in enumerate(questions):
            if isinstance(item, dict):
                yield "class:%d:%d" % (i, j), item, compact(r.get("source_block_id"))


def _additional(lesson, rows):
    bank = {}
    for key, q, ref in _extra(lesson):
        choices = q.get("options") or q.get("choices")
        if not isinstance(choices, list) or not 2 <= len(choices) <= 10:
            continue
        choices = [(v.get("text") or v.get("label")) if isinstance(v, dict) else v for v in choices]
        if any(not isinstance(v, str) for v in choices) or len({concept_key(x) for x in choices}) != len(
            choices
        ):
            continue
        answer = next(
            (q[k] for k in ("correct_index", "answer_index", "answer") if q.get(k) is not None), None
        )
        if isinstance(answer, str) and answer in choices:
            answer = choices.index(answer)
        elif isinstance(answer, str) and re.fullmatch("[A-J]", answer):
            answer = ord(answer) - 65
        elif isinstance(answer, str) and re.fullmatch("[0-9]{1,2}", answer):
            answer = int(answer)
        if type(answer) != int:
            continue
        pos = rows.get(ref)
        item = _problem(
            key,
            q.get("question") or q.get("prompt") or q.get("stem"),
            choices,
            [answer],
            q.get("explanation") or q.get("analysis"),
            ref if pos else "",
            pos["title"] if pos else "",
        )
        if item:
            if isinstance(q.get("concepts"), list):
                item["hints"] = [compact(x) for x in q["concepts"][:3]]
            bank[key] = item
        if len(bank) >= 400:
            break
    return bank


def _link_questions(bank, nodes, lesson):
    # An explicit tag or an actual mention is required. A shared section alone is not evidence.
    labels = defaultdict(set)
    by_id = {n["id"]: n for n in nodes}
    for n in nodes:
        for name in (n["name"], n.get("english"), base_term(n["name"])):
            if name and 2 <= len(name) <= 90:
                labels[concept_key(name)].add(n["id"])
    names = {k: next(iter(v)) for k, v in labels.items() if len(v) == 1}
    pattern = mention_pattern(names)
    section = {b["id"]: s["id"] for s in lesson["sections"] for b in s["blocks"]}
    for q in bank.values():
        scores = Counter()
        for label in q.pop("hints", []):
            key = label if label in by_id else names.get(concept_key(label))
            if not key:
                mapped = "atlas_" + sha256(label.encode()).hexdigest()[:24]
                if mapped in by_id:
                    key = mapped
            if key:
                scores[key] += 100
        if pattern:
            for text, weight in (
                (q["question"], 12),
                (q["explanation"], 5),
                (" ".join(q["choices"][i] for i in q["answers"]), 4),
            ):
                for phrase in sorted(set(pattern.findall(concept_key(text)))):
                    code = names[phrase]
                    scores[code] += weight
                    if section.get(q.get("anchor")) == section.get(by_id[code]["anchor"]):
                        scores[code] += 2
        top = scores.most_common(1)[0][1] if scores else 0
        q["concepts"] = [k for k, value in scores.most_common(2) if value >= max(5, top * 0.6)]
        if q["concepts"] and not q.get("anchor"):
            n = by_id[q["concepts"][0]]
            q["anchor"] = n["anchor"]
            q["section"] = n["evidence"][0]["title"]
        q["kind"] = "课件练习"


def _cloze(n, nodes):
    # Deliberately ask for an exact quotation, not a generated true/false claim.
    text = n["explanation"]
    name = n["name"]
    if not 10 <= len(text) <= 300 or name not in text or len(text) - len(name) < 8:
        return
    masked = text.replace(name, "____")
    if len(masked) > 320 or masked.count("____") != 1 or "?" in text or "？" in text:
        return

    def order(item):
        return sha256((n["id"] + ":" + item["id"]).encode()).digest()

    pool = sorted(
        (
            m
            for m in nodes
            if m["id"] != n["id"] and m["name"] not in text and name not in m["name"] and len(m["name"]) <= 45
        ),
        key=lambda m: (m["section"] != n["section"], order(m)),
    )
    if not pool:
        return
    opts = [m["name"] for m in sorted(pool[:3] + [n], key=order)]
    q = _problem(
        "recall:" + n["id"],
        "原文中的空缺是哪一个术语？\n" + masked,
        opts,
        [opts.index(name)],
        text,
        n["anchor"],
        n["evidence"][0]["title"],
    )
    if q:
        q.update(concepts=[n["id"]], kind="原文回想")
    return q


def bank_for(lesson, storage, nodes, rows):
    bank = site_questions(lesson, storage)
    bank.update(_additional(lesson, rows))
    # Keep locally derived items stable even when more terms pass a later review.
    nodes = [n for n in nodes if n.get("review") != "verified"]
    _link_questions(bank, nodes, lesson)
    linked = {k for q in bank.values() for k in q["concepts"]}
    for n in nodes:
        if n["id"] not in linked:
            q = _cloze(n, nodes)
            if q:
                bank[q["qid"]] = q
    return bank


def student_practice(index, scope, scene, marks):
    linked = defaultdict(list)
    wrong = Counter()
    for q in index["bank"].values():
        key = fingerprint(scope, scene, q)
        state = marks.get(key) or ""
        summary = {k: q[k] for k in ("qid", "question", "choices", "multiple", "groups", "kind") if k in q}
        summary["pending"] = state.startswith("miss:")
        for code in q["concepts"]:
            linked[code].append(summary)
            if summary["pending"]:
                wrong[code] += 1
    for group in linked.values():
        group.sort(key=lambda q: not q["pending"])
    return linked, wrong
