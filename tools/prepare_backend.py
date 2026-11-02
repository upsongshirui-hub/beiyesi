"""File-based entry avoids Windows PowerShell native argument quoting issues."""
import os
from pathlib import Path
import sys
from start_platform import prepare_dependencies

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
sys.path.insert(0, str(ROOT / "backend"))
os.environ["PYTHONPATH"] = str(ROOT / "backend")
prepare_dependencies()
