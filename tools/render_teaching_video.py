"""Render a platform-owned narration manifest; invoked only by its MCP tool."""
import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"backend"))
from app.teaching_video_render import render
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument("--manifest",type=Path,required=True)
args=parser.parse_args()
print(json.dumps(render(args.manifest),ensure_ascii=False))
