"""全流程真实测试（教师端）：注册 → 上传真实教材 → 确认小节 → 真模型生成 → 检视产物。

为什么要有它：单元/集成测试有 749 项，但它们**不调真模型**、也**不产生真实课件**，
所以回答不了"课件做出来到底行不行、交互多样不多样"。这个脚本走的是**平台自己的 HTTP 接口**
（和教师在浏览器里点的是同一条路），用真模型跑一遍 6.0 小节，最后把产物结构打出来。

用法：
    .venv\\Scripts\\python.exe tools\\e2e_flow_test.py <教材.docx> [报告文件]
"""
from __future__ import annotations

import json
import sys
import time
import uuid
from collections import Counter
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:8000/api/v1"
ORIGIN = "http://127.0.0.1:8000"
SECTION = "6.0"
LOGIN_NAME = "e2e_teacher"
PASSWORD = "E2e!Passw0rd-2026"


class Flow:
    def __init__(self, report: list[str]):
        self.client = httpx.Client(base_url=BASE, timeout=httpx.Timeout(300.0, connect=20.0))
        self.csrf = ""
        self.report = report

    def say(self, text: str) -> None:
        self.report.append(text)
        # 即时打印：万一中途失败，也能一眼看出停在哪一步（先前只在结尾落盘，
        # 于是失败时什么都没留下——我自己的脚本缺陷）。
        print(text, flush=True)

    def headers(self) -> dict:
        return {"Origin": ORIGIN, "Idempotency-Key": str(uuid.uuid4()),
                **({"X-CSRF-Token": self.csrf} if self.csrf else {})}

    def get(self, path: str):
        return self.client.get(path)

    def post(self, path: str, body=None, files=None):
        if files is not None:
            return self.client.post(path, headers=self.headers(), files=files)
        return self.client.post(path, headers=self.headers(), json=body or {})

    def must(self, response, what: str):
        if response.status_code >= 400:
            self.say(f"❌ {what} 失败 HTTP {response.status_code}：{response.text[:300]}")
            raise SystemExit(1)
        self.say(f"✅ {what} HTTP {response.status_code}")
        return response.json() if response.content else {}


def main() -> int:
    docx_path = Path(sys.argv[1])
    report_path = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("artifacts/e2e-flow.txt")
    report: list[str] = []
    flow = Flow(report)
    started = time.time()

    config = flow.get("/auth/registration-config")
    flow.say(f"注册配置：HTTP {config.status_code} {config.text[:200]}")

    # 注册（幂等：已存在就登录）
    registered = flow.post("/auth/register", {"login_name": LOGIN_NAME, "password": PASSWORD,
                                              "display_name": "E2E 教师", "requested_portal": "teacher"})
    flow.say(f"注册：HTTP {registered.status_code} {registered.text[:200]}")

    login = flow.post("/auth/login", {"login_name": LOGIN_NAME, "password": PASSWORD,
                                      "requested_portal": "teacher"})
    flow.must(login, "登录")
    me = flow.must(flow.get("/auth/me"), "取会话")
    flow.csrf = me.get("csrf_token") or ""

    data = docx_path.read_bytes()
    upload = flow.must(flow.post("/source-documents/uploads", files={"file": (
        docx_path.name, data,
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}), "上传教材")
    source_id = upload["source_document_id"]
    summary = (upload.get("parse_result") or {}).get("summary") or {}
    flow.say(f"   解析摘要：{json.dumps(summary, ensure_ascii=False)[:300]}")

    chapters = (upload.get("parse_result") or {}).get("chapters") or []
    picked: list[str] = []

    def walk(nodes, depth=0):
        for node in nodes:
            title = str(node.get("title") or "")
            if title.strip().startswith(SECTION):
                picked.append(node["id"])
            walk(node.get("children") or [], depth + 1)

    walk(chapters)
    flow.say(f"   选中 {SECTION} 相关节点 {len(picked)} 个（共 {len(chapters)} 个根节点）")
    if not picked:
        flow.say("❌ 没找到 6.0 小节节点，改用全部节点")
        picked = [node["id"] for node in chapters]

    confirm = flow.must(flow.post(f"/source-document-versions/{source_id}/confirm-outline", {
        "chapter_ids": picked, "include_full_text": True,
        "course_title": docx_path.stem[:80], "chapter_title": f"第6章 {SECTION}",
        "audience": "本科生", "learning_objectives": ["理解时间序列预测的基本方法"],
    }), "确认目录")

    for operation in ("word_to_qmd", "qmd_to_resources"):
        step = time.time()
        job = flow.must(flow.post("/generation-jobs", {"source_version_id": source_id,
                                                       "operation": operation}), f"启动 {operation}")
        job_id = job["job_id"]
        status = ""
        for _ in range(240):
            current = flow.get(f"/generation-jobs/{job_id}").json()
            status = current.get("status", "")
            if status in {"succeeded", "failed", "cancelled"}:
                break
            time.sleep(2)
        flow.say(f"   {operation}：{status}  用时 {time.time() - step:.1f}s")
        if status != "succeeded":
            flow.say(f"❌ {operation} 未成功：{json.dumps(current, ensure_ascii=False)[:600]}")
            Path(report_path).parent.mkdir(parents=True, exist_ok=True)
            Path(report_path).write_text("\n".join(report), encoding="utf-8")
            return 1

    # 产物检视：交互模板多样性、块类型、公式
    detail = flow.get(f"/source-documents/{source_id}").json()
    flow.say(f"   源文档状态：{json.dumps({k: detail.get(k) for k in ('status', 'current_version') if k in detail}, ensure_ascii=False)}")
    revisions = flow.get(f"/source-document-versions/{source_id}/parse-result")
    if revisions.status_code < 400:
        payload = revisions.json()
        resources = payload.get("resources") or []
        templates = Counter(str(item.get("template_id") or item.get("type") or "?") for item in resources)
        flow.say(f"   交互资源：{len(resources)} 个 → 模板分布 {json.dumps(dict(templates), ensure_ascii=False)}")
        blocks = payload.get("blocks") or []
        kinds = Counter(str(item.get("block_type") or "?") for item in blocks)
        flow.say(f"   内容块：{len(blocks)} 个 → 类型 {json.dumps(dict(kinds), ensure_ascii=False)}")
        warnings = payload.get("warnings") or []
        flow.say(f"   警告：{len(warnings)} 条 {json.dumps(warnings[:3], ensure_ascii=False)[:300]}")

    flow.say(f"全流程用时 {time.time() - started:.1f}s")
    Path(report_path).parent.mkdir(parents=True, exist_ok=True)
    Path(report_path).write_text("\n".join(report), encoding="utf-8")
    print(f"E2E_DONE report={report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
