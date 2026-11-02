"""OpenAPI 契约快照必须与运行态一致（T9.1 / §11.2 B1）。

B1 的缺陷是"快照停在旧基线、没人发现"：文件写 51 路径 / 54 方法，
README 写 53 / 56，而实际早就不是那个数——**两边都过期，且互相矛盾**。

手改数字治不了这个病，所以这里做两件事：
1. 钉住快照与**进程内重建**的 `app.openapi()` 逐字节一致；
2. 钉住 README 里写的计数与快照实际计数一致。

任何新增接口只要忘了重新生成快照，CI 就会失败，并告诉你跑哪个脚本。
"""
import json
from pathlib import Path
import re

from test_m1 import ok, setup, teacher  # noqa: F401  (pytest fixture)

ROOT = Path(__file__).resolve().parents[2]
SNAPSHOT = ROOT / "docs" / "contracts" / "openapi-current.json"
METHODS = {"get", "post", "put", "patch", "delete"}


def _counts(schema: dict) -> tuple[int, int]:
    paths = schema.get("paths", {})
    return len(paths), sum(1 for item in paths.values() for method in item if method in METHODS)


def test_the_committed_snapshot_matches_the_live_application(setup):
    app, _, _, _ = setup
    live = json.dumps(app.openapi(), ensure_ascii=False, indent=2) + "\n"
    committed = SNAPSHOT.read_text(encoding="utf-8")
    assert live == committed, (
        "接口与提交的 OpenAPI 快照不一致——请运行 "
        ".venv\\Scripts\\python.exe tools\\dump_openapi.py 重新生成")


def test_the_documented_counts_match_the_snapshot():
    schema = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    paths, operations = _counts(schema)
    assert paths > 0 and operations > 0

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    expected = f"{paths} 个路径、{operations} 个方法"
    assert expected in readme, f"README 应写「{expected}」，否则计数会再次与快照脱节"
    # 旧的过期数字不许再出现（README 曾自相矛盾：一处 53/56、另一处 51/54）。
    for stale in ("51 paths", "54 operations", "51 路径", "54 方法", "53 个路径", "56 个方法"):
        assert stale not in readme, f"README 里还留着过期计数：{stale}"


def test_the_snapshot_names_its_generation_command_and_date():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "tools/dump_openapi.py" in readme or "tools\\dump_openapi.py" in readme, \
        "README 必须写明快照的生成命令，否则下一个人只会手改数字"
    assert re.search(r"20\d\d-\d\d-\d\d", readme), "README 必须写明生成日期"
