"""真模型全流程测试：上传真实教材 → 确认小节 → 生成 QMD → 生成资源 → 检视产物。

**默认跳过**：只有设 `JINKE_E2E=1` 才跑（会真实调用模型并计费），所以日常回归依然是
快且确定的。它回答的是自动化测试回答不了的那个问题：**课件真做出来是什么样**。

    $env:JINKE_E2E='1'; $env:JINKE_E2E_DOCX='<教材路径>'
    .venv\\Scripts\\python.exe -m pytest backend/tests/test_e2e_real_flow.py -q -s

报告写到 `artifacts/e2e-real-flow.txt`（gitignore 内）。
"""
from __future__ import annotations

import json
import os
import time
from collections import Counter
from pathlib import Path

import pytest

from test_qmd_api import job_done, ok, uploaded, workflow  # noqa: F401  (pytest fixtures)


def _load_platform_env() -> None:
    """加载 backend/.env —— **只能在测试函数里调用**。

    平台启动器会加载它，裸 pytest 不会；少了它模型密钥取不到，word_to_qmd 会以
    "未配置服务商 API 密钥"失败（第一次跑就撞上了）。
    ⚠️ 但**绝不能在导入时**加载：那会把密钥塞进整个测试会话的环境，污染其它用例
    （我先前放在模块级，直接把 3 个 capabilities 用例搞挂了）。
    """
    env_file = Path(__file__).resolve().parents[1] / ".env"
    if not env_file.is_file():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, _, value = line.partition("=")
        os.environ.setdefault(name.strip(), value.strip().strip('"').strip("'"))

ENABLED = os.getenv("JINKE_E2E") == "1"
DOCX = os.getenv("JINKE_E2E_DOCX", "")
SECTION = os.getenv("JINKE_E2E_SECTION", "6.0")
REPORT = Path(__file__).resolve().parents[2] / "artifacts" / "e2e-real-flow.txt"

pytestmark = pytest.mark.skipif(
    not (ENABLED and DOCX and Path(DOCX).is_file()),
    reason="真模型全流程测试：设 JINKE_E2E=1 与 JINKE_E2E_DOCX=<教材> 才跑（真实计费）")


def _pick_section(chapters, prefix):
    picked: list[str] = []

    def walk(nodes):
        for node in nodes:
            if str(node.get("title") or "").strip().startswith(prefix):
                picked.append(node["id"])
            walk(node.get("children") or [])

    walk(chapters)
    return picked


def test_real_flow_produces_usable_courseware(workflow, tmp_path):  # noqa: F811
    lines: list[str] = []

    def say(text: str) -> None:
        lines.append(text)
        print(text, flush=True)

    client = workflow[2]()
    _load_platform_env()
    # ⚠️ 夹具是在**加载 .env 之前**建 Settings 的，所以 `credentials_path` 是空的
    # → 凭据链读不到运营方覆盖表 → word_to_qmd 会报"未配置密钥"。
    # 这里用加载后的环境重建一份并挂回 app（生成任务的 provider 就是读 app.state.settings）。
    from app.config import Settings as PlatformSettings
    from app.qmd import QmdStore
    base = workflow[1]
    # **持久化**流水线缓存：一次真跑要 12-45 分钟，失败后再跑必须能复用检查点，
    # 否则每次都要从零开始（既费时又费钱），而且失败现场的产物也随之丢失。
    persistent = Path(__file__).resolve().parents[2] / "artifacts" / "e2e-store"
    persistent.mkdir(parents=True, exist_ok=True)
    workflow[0].state.settings = PlatformSettings(
        database_url=base.database_url, qmd_storage_dir=str(persistent),
        allowed_origins=base.allowed_origins, cookie_secure=base.cookie_secure)
    workflow[0].state.qmd_store = QmdStore(str(persistent))
    docx = Path(DOCX)
    started = time.time()

    upload = ok(client.post("/source-documents/uploads", files={"file": (
        docx.name, docx.read_bytes(),
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}))
    source_id = upload["source_document_id"]
    summary = (upload.get("parse_result") or {}).get("summary") or {}
    say(f"上传：HTTP 200 解析摘要 {json.dumps(summary, ensure_ascii=False)[:260]}")

    chapters = (upload.get("parse_result") or {}).get("chapters") or []
    picked = _pick_section(chapters, SECTION)
    if not picked:
        # 素材不一定有小节号正好等于 SECTION 的节点（例如小型样张只有「6.2 移动平均法」）。
        # 退回全部节点，并如实说明 —— 所以**不要**再用 assert 把整条流程挡在这里。
        picked = _pick_section(chapters, "")
        say(f"目录：根节点 {len(chapters)} 个；没有以「{SECTION}」开头的节点，改为全部节点 {len(picked)} 个")
    else:
        say(f"目录：根节点 {len(chapters)} 个；选中「{SECTION}」相关 {len(picked)} 个")
    assert picked, "目录里没有任何可选节点（上传或解析有问题）"

    ok(client.post(f"/source-document-versions/{source_id}/confirm-outline", {
        "chapter_ids": picked, "include_full_text": True,
        "course_title": docx.stem[:80], "chapter_title": f"第6章 {SECTION}",
        "audience": "本科生", "learning_objectives": ["理解时间序列预测的基本方法"],
    }))
    say("确认目录：HTTP 200")

    for operation in ("word_to_qmd", "qmd_to_resources"):
        # 失败可重试时**再提交一次**：这既验证平台"从检查点继续"真的管用（教师会点重试），
        # 也提高长任务跑完的概率（真实整章会遇到连接被拖断）。
        for attempt in (1, 2):
            step = time.time()
            job = job_done(client, client.post("/generation-jobs", {"source_version_id": source_id,
                                                                   "operation": operation}))
            say(f"{operation}（第 {attempt} 次）：{job.get('status')}  用时 {time.time() - step:.1f}s")
            if job.get("status") == "succeeded":
                break
            # **把明细打全**：契约校验失败时平台本来就会记录 error_details（qmd.py），
            # 但只打印前几百字会把关键违例截掉（先前就是这么丢的）。
            say("错误码：" + str(job.get("error_code")))
            say("错误信息：" + str(job.get("error_message")))
            say("错误明细：" + json.dumps(job.get("error_details"), ensure_ascii=False)[:4000])
            details = job.get("error_details") if isinstance(job.get("error_details"), dict) else {}
            if attempt == 1 and details.get("retryable"):
                say("→ 可重试：再提交一次（平台应从未完成的批次继续）")
                continue
            REPORT.parent.mkdir(parents=True, exist_ok=True)
            REPORT.write_text("\n".join(lines), encoding="utf-8")
            assert False, json.dumps(job, ensure_ascii=False)[:2000]
        assert job.get("status") == "succeeded", json.dumps(job, ensure_ascii=False)[:2000]

    # 课程内容在 `GET /source-documents/{id}/qmd`（成功生成的产出会写进课程版本）。
    # 之前这里读的是 version 的 parse-result 且传了文档 id → 404 → 计数全是 0，
    # 于是"流水线明明成功"却被断言成失败。
    payload: dict = {}
    for route in (f"/source-documents/{source_id}/qmd",
                  f"/source-document-versions/{source_id}/parse-result"):
        response = client.get(route)
        if response.status_code < 400:
            candidate = ok(response)
            if isinstance(candidate, dict):
                payload = candidate
                break
    resources = (payload.get("resources") or job.get("resources") or [])
    if isinstance(resources, dict):
        resources = resources.get("resources") or []
    if not resources:
        # 生成的交互资源落在**课程文档记录**里（`resources.resources`），不在 /qmd 的载荷里。
        detail = client.get(f"/source-documents/{source_id}")
        if detail.status_code < 400:
            data = ok(detail)
            raw = data.get("resources") if isinstance(data, dict) else None
            if isinstance(raw, dict):
                raw = raw.get("resources")
            resources = raw or []
    blocks = (payload.get("blocks") or (payload.get("qmd") or {}).get("blocks")
              or job.get("blocks") or [])
    templates = Counter(str(item.get("template_id") or item.get("kind") or "?") for item in resources)
    kinds = Counter(str(item.get("block_type") or "?") for item in blocks)
    formulas = sum(1 for item in blocks if item.get("block_type") == "formula")
    say(f"内容块 {len(blocks)}：{json.dumps(dict(kinds), ensure_ascii=False)}；公式 {formulas}")
    say(f"交互资源 {len(resources)}：{json.dumps(dict(templates), ensure_ascii=False)}")
    warnings = payload.get("warnings") or []
    say(f"警告 {len(warnings)} 条：{json.dumps(warnings[:3], ensure_ascii=False)[:300]}")
    say(f"全流程用时 {time.time() - started:.1f}s")

    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines), encoding="utf-8")

    # 落地可用的底线：确实产出了内容，而不是"成功但空"
    assert blocks, "生成成功却没有内容块"
    assert resources, "生成成功却没有交互资源"
