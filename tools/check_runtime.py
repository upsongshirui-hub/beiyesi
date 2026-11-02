"""Offline local dependency audit; no service, provider or generation is started."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", choices=("all", "word", "video", "narration"), default="all")
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT / "backend"))
    from app.runtime_readiness import inspect_readiness
    report = inspect_readiness(root=ROOT)
    names = ["word_authoring", "video", "narration"] if args.scope == "all" else [{"word": "word_authoring"}.get(args.scope, args.scope)]
    report["selected_scopes"] = names
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if all(report[name]["ready"] for name in names) else 1


if __name__ == "__main__":
    raise SystemExit(main())
