"""Narrated video jobs: ownership, mandatory audio, recovery and media delivery."""
import json
from pathlib import Path
import pytest
from app import teaching_video
from test_narration import course, _generate  # noqa: F401
from test_m1 import ok, teacher, setup  # noqa: F401


def ready(course):
    app, _, _, client, source=course
    section=ok(client.get(f"/source-documents/{source}/narration-sections"))["items"][0]["section_block_id"]
    narration=_generate(client,source,section)["narration"]["narration_id"]
    # 新 preflight 会拒绝重复句：给假讲稿的每句加唯一前缀（真实模型讲稿本来就唯一）
    counter = 0
    for scene in app.state.narration_store._items[narration].get("scenes") or []:
        for sentence in scene.get("sentences") or []:
            counter += 1
            base = str(sentence.get("speak") or "")
            sentence["speak"] = f"第{counter}句：{base}"[:190]
            sentence["caption"] = sentence["speak"]
    ok(client.write(f"/narrations/{narration}/confirm"))
    return source,narration


def fake_renderer(monkeypatch, captured, *, audio=True):
    monkeypatch.setattr(teaching_video,"capability",lambda:{"ready":True})
    def compose(server,tool,arguments,timeout):
        captured.append((tool,arguments))
        folder=Path(arguments["manifest_path"]).parent
        assert json.loads((folder/"manifest.json").read_text(encoding="utf-8"))["narration"]["scenes"]
        target=folder/"teaching-video.mp4";target.write_bytes(b"test-narrated-mp4")
        (folder/"subtitles.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\n测试字幕\n", encoding="utf-8")
        return {"output_path":str(target),"has_audio":audio,"duration_seconds":74,"sentences":1}
    monkeypatch.setattr(teaching_video,"call_tool",compose)
    monkeypatch.setattr(teaching_video,"probe",lambda path:{"streams":[{"codec_type":"audio"},{"codec_type":"video","width":1280,"height":720}],"format":{"duration":"74.0"}})


def test_export_is_reused_and_scoped_to_the_teacher(course,monkeypatch):
    app,admin,factory,client,_=course
    source,narration=ready(course);calls=[];fake_renderer(monkeypatch,calls)
    first=ok(client.write(f"/source-documents/{source}/teaching-video-jobs",{"narration_id":narration}),(202,))
    state=ok(client.get(f"/teaching-video-jobs/{first['job_id']}"))
    assert state["status"]=="succeeded" and state["result"]["has_audio"]
    assert client.http.get(state["result"]["url"]).status_code==200
    again=ok(client.write(f"/source-documents/{source}/teaching-video-jobs",{"narration_id":narration}),(202,))
    assert again["job_id"]==first["job_id"] and len(calls)==1
    other,_=teacher(admin,factory,name="video_other_teacher")
    assert other.get(f"/teaching-video-jobs/{first['job_id']}").status_code==404
    assert other.http.get(state["result"]["url"]).status_code==404


def test_no_silent_video_can_be_delivered(course,monkeypatch):
    _,_,_,client,_=course
    source,narration=ready(course);calls=[];fake_renderer(monkeypatch,calls,audio=False)
    first=ok(client.write(f"/source-documents/{source}/teaching-video-jobs",{"narration_id":narration}),(202,))
    state=ok(client.get(f"/teaching-video-jobs/{first['job_id']}"))
    assert state["status"]=="failed" and not state["result"]
    assert "声音" in state["error"]


def test_unconfirmed_or_missing_voice_is_rejected_before_rendering(course,monkeypatch):
    app,_,_,client,source=course
    section=ok(client.get(f"/source-documents/{source}/narration-sections"))["items"][0]["section_block_id"]
    narration=_generate(client,source,section)["narration"]["narration_id"]
    calls=[];fake_renderer(monkeypatch,calls)
    response=client.write(f"/source-documents/{source}/teaching-video-jobs",{"narration_id":narration})
    assert response.status_code==409 and response.json()["code"]=="VIDEO_NARRATION_NOT_READY"
    ok(client.write(f"/narrations/{narration}/confirm"))
    app.state.narration_store._items[narration]["scenes"][0]["sentences"][0]["audio_hash"]=None
    assert client.write(f"/source-documents/{source}/teaching-video-jobs",{"narration_id":narration}).status_code==409
    assert not calls


def test_restart_reports_interruption_and_keeps_composition_files(tmp_path):
    jobs=teaching_video.VideoJobs(tmp_path)
    jobs.save({"job_id":"vjob_test","status":"running"})
    frame=tmp_path/"vjob_test/segment-0000.mp4";frame.write_bytes(b"completed-segment")
    restored=teaching_video.VideoJobs(tmp_path)
    assert restored.items["vjob_test"]["status"]=="failed"
    assert "重启" in restored.items["vjob_test"]["error"] and frame.read_bytes()==b"completed-segment"
