"""用**真实运行留下的缓存**复现契约校验失败（零成本）。

为什么这么做：真教材全流程跑一次 25 分钟且计费，而失败原因是"模型产出的 blueprint 不符合
严格 schema"。平台自己把每个阶段的产物缓存在 `backend/data/materials/pipeline_cache_*.json`，
所以可以直接拿**真实产物**离线跑校验器，把**具体违例**打出来 —— 不用再花一次钱。
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from pydantic import ValidationError  # noqa: E402

from app.lesson_pipeline import DesignBlueprint, validate_review  # noqa: E402


def main() -> int:
    directory = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "backend" / "data" / "materials"
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "artifacts" / "blueprint-repro.txt"
    lines: list[str] = []
    add = lines.append
    shapes = Counter()
    blueprints = 0
    invalid: list[tuple[Path, list[str]]] = []
    reasons = Counter()

    for path in sorted(directory.glob("pipeline_cache_*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, UnicodeError):
            continue
        if not isinstance(data, dict):
            continue
        shapes[",".join(sorted(data)[:6])] += 1
        if "items" not in data:
            continue
        blueprints += 1
        try:
            DesignBlueprint.model_validate(data)
        except ValidationError as exc:
            details = []
            for error in exc.errors()[:12]:
                location = ".".join(str(part) for part in error.get("loc") or ()) or "<root>"
                details.append(f"{location}: {error.get('msg')}")
                reasons[f"{location.split('.')[0]}|{error.get('type')}"] += 1
            invalid.append((path, details))

    add(f"缓存文件总数：{len(list(directory.glob('pipeline_cache_*.json')))}")
    add(f"看起来是 blueprint 的：{blueprints}    其中不合规：{len(invalid)}")
    add("")
    add("== 常见形态（前 6 个顶层键）==")
    for shape, count in shapes.most_common(10):
        add(f"  {count:3d}  {shape}")
    add("")
    add("== 违例分类（字段前缀 | pydantic 类型）==")
    for reason, count in reasons.most_common(20):
        add(f"  {count:3d}  {reason}")
    add("")
    add("== 逐份明细（最多 4 份）==")
    for path, details in invalid[:4]:
        add(f"  {path.name}")
        for detail in details:
            add(f"      {detail}")

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"REPRO blueprints={blueprints} invalid={len(invalid)} report={out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
