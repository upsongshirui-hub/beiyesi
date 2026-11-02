"""离线回放与基线比对（§7 P1 / T7.3）。

用法：
    .venv\\Scripts\\python.exe tools\\replay_evaluation.py            # 比对当前行为与基线
    .venv\\Scripts\\python.exe tools\\replay_evaluation.py --update   # 显式更新基线（会打印差异）

退出码：0 = 与基线一致；1 = 有差异（差异会按"语料变了 / 能力版本变了 / 代码漂移"解释）；
2 = 语料或基线缺失。

**刻意不手改基线**：基线只能由这个脚本生成，否则"基线"会变成另一份会被随手改的数字。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def main() -> int:
    from app.evaluation import BASELINE_PATH, compare, load_baseline, replay, replay_status

    status = replay_status()
    missing = [name for name, info in status["corpus"].items() if not info["present"]]
    if missing:
        print(f"语料缺失：{missing}——请先运行 tools/make_evaluation_corpus.py")
        return 2

    current = replay()
    if "--update" in sys.argv or not status["baseline_present"]:
        BASELINE_PATH.parent.mkdir(parents=True, exist_ok=True)
        previous = load_baseline()
        BASELINE_PATH.write_text(json.dumps(current, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                                 encoding="utf-8")
        print(f"基线已写入：{BASELINE_PATH.relative_to(ROOT)}")
        if previous:
            diff = compare(previous, current)
            print(f"  与上一版基线相比：{'一致' if diff['identical'] else str(len(diff['differences'])) + ' 处差异'}")
            for item in diff["differences"][:20]:
                print(f"    {item['path']}: {item['baseline']} → {item['current']}")
            for note in diff["explanations"]:
                print(f"    · {note}")
        return 0

    baseline = load_baseline()
    if baseline is None:
        print("基线读不出来（文件存在但不是 JSON）")
        return 2
    result = compare(baseline, current)
    print(f"语料：{status['corpus']}")
    print(f"回放与基线：{'一致' if result['identical'] else str(len(result['differences'])) + ' 处差异'}")
    for item in result["differences"][:40]:
        print(f"  {item['path']}: {item['baseline']} → {item['current']}")
    for note in result["explanations"]:
        print(f"  · {note}")
    return 0 if result["identical"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
