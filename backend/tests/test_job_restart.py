"""服务重启后，未完成的任务必须落为「可继续的中断」，而不是「失败」（T8.3）。

原来的行为是把 running/queued 直接标成 failed / WORKER_RESTARTED，教师看到的是
"生成失败"；但冻结输入、阶段进度与已校验的检查点其实都还在。这里同时钉住两件事：
语义正确（interrupted + resumable）与数据完整（进度/用量/输入版本原样保留）。
"""
import json
from pathlib import Path

from app.qmd import QmdStore


def _write_job(directory: Path, name: str, payload: dict) -> Path:
    path = directory / f"{name}.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def test_restart_marks_unfinished_jobs_interrupted_and_keeps_their_progress(tmp_path):
    running = {"job_id": "job_running", "status": "running", "progress": 62,
               "stage": "drafting", "stage_label": "DeepSeek 实现任务书",
               "completed_items": 3, "total_items": 6, "input_revision_id": "rev_frozen",
               "usage": [{"chunk": 1, "reused_checkpoint": True}],
               "pipeline_usage": [{"stage": "planning", "prompt_tokens": 10, "completion_tokens": 5}]}
    queued = {"job_id": "job_queued", "status": "queued", "progress": 0}
    done = {"job_id": "job_done", "status": "succeeded", "progress": 100, "result": {"ok": True}}
    for name, payload in (("job_running", running), ("job_queued", queued), ("job_done", done)):
        _write_job(tmp_path, name, payload)

    store = QmdStore(tmp_path)

    interrupted = store.job("job_running")
    assert interrupted["status"] == "interrupted"
    assert interrupted["resumable"] is True
    assert interrupted["error_code"] == "WORKER_RESTARTED"
    assert interrupted["interrupted_at"]
    # 进度、阶段、冻结输入与已产生的用量都必须原样保留，续跑才能复用检查点、不重复计费。
    assert interrupted["progress"] == 62
    assert interrupted["stage"] == "drafting"
    assert interrupted["stage_label"] == "DeepSeek 实现任务书"
    assert interrupted["completed_items"] == 3
    assert interrupted["input_revision_id"] == "rev_frozen"
    assert interrupted["usage"] == [{"chunk": 1, "reused_checkpoint": True}]
    assert interrupted["pipeline_usage"][0]["prompt_tokens"] == 10

    assert store.job("job_queued")["status"] == "interrupted"
    # 已完成的任务不受影响。
    assert store.job("job_done")["status"] == "succeeded"
    assert store.job("job_done")["result"] == {"ok": True}

    # 迁移结果必须落盘：下一个进程读到的就是中断状态。
    reopened = json.loads((tmp_path / "job_running.json").read_text(encoding="utf-8"))
    assert reopened["status"] == "interrupted"
    assert reopened["resumable"] is True


def test_restart_migration_writes_through_the_shared_json_writer(tmp_path):
    """离线审计工具靠覆写 _write_json 抑制这次迁移，这个契约必须保持。"""
    _write_job(tmp_path, "job_running", {"job_id": "job_running", "status": "running", "progress": 30})
    path = tmp_path / "job_running.json"
    before = path.stat().st_mtime_ns

    class ReadOnlyStore(QmdStore):
        def _write_json(self, path: Path, data) -> None:
            return

    store = ReadOnlyStore(tmp_path)
    assert store.job("job_running")["status"] == "interrupted"
    # 但磁盘上的文件保持原样，且没有产生任何新文件。
    assert json.loads(path.read_text(encoding="utf-8"))["status"] == "running"
    assert path.stat().st_mtime_ns == before
    assert list(tmp_path.iterdir()) == [path]
