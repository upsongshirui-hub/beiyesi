# -*- coding: utf-8 -*-
"""教师偏好记忆：从最近使用记录推断默认生成预设（越用越顺手，但可覆盖）。

只读 `_learning/events.jsonl` 中 `preset_used` 事件，不调模型、不读教材内容。
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

DEFAULT_KEEP = 20


def _events(storage_dir: Path) -> list[dict[str, Any]]:
    path = storage_dir / "_learning" / "events.jsonl"
    if not path.is_file():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    return rows


def suggested_preset(storage_dir: Path, owner_id: Any, *, window: int = DEFAULT_KEEP) -> dict[str, Any] | None:
    """返回该教师最近最常用的预设；没有记录返回 None（前端沿用默认预设）。"""
    if owner_id is None:
        return None
    used = [row for row in _events(storage_dir)
            if row.get("kind") == "preset_used" and str(row.get("owner_id")) == str(owner_id)
            and row.get("preset_id")]
    if not used:
        return None
    counts = Counter(row["preset_id"] for row in used[-window:])
    preset_id, count = counts.most_common(1)[0]
    return {"preset_id": preset_id, "uses": count, "sampled": min(len(used), window),
            "hint": f"你最近 {min(len(used), window)} 次生成里有 {count} 次使用这个预设"}
