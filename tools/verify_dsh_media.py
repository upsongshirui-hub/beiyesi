"""Recover an already submitted Wan task through DSH and verify platform media storage.

No video generation is performed. Usage: python tools/verify_dsh_media.py TASK_ID
"""
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
os.environ['JINKE_TOOL_TRANSPORT'] = 'dsh'
os.environ['JINKE_MEDIA_TRANSPORT'] = 'bl'

from app.video import _call_bridge, _download, _normalize_video
from app.media_store import MediaStore


def main():
    task_id = sys.argv[1]
    result = _call_bridge('video_status', {'task_id': task_id}, timeout=180)
    if result.get('task_status') != 'SUCCEEDED':
        print(json.dumps({'task_id': task_id, 'status': result.get('task_status')}))
        return 1
    print('DSH 查询成功，正在验证媒体保存', flush=True)
    data = _download(result['video_url'])
    data = _normalize_video(data, '1280*720')
    store = MediaStore(ROOT / 'artifacts/dsh-media-store')
    saved = store.save(data, suffix='.mp4', meta={'source_document_id': 'dsh-smoke', 'task_id': task_id})
    path, kind = store.resolve(saved['digest'])
    evidence = {'task_id': task_id, 'status': 'SUCCEEDED', 'bytes': len(data),
                'path': str(path), 'media_type': kind, 'digest': saved['digest']}
    (ROOT / f'artifacts/dsh-video-{task_id}.json').write_text(json.dumps(evidence, indent=2), encoding='utf-8')
    (ROOT / 'artifacts/dsh-video-evidence.json').write_text(json.dumps(evidence, indent=2), encoding='utf-8')
    print(json.dumps(evidence, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
