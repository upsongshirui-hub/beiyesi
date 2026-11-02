"""Run generated Python with workspace-only output and no inherited credentials.

The audit guard prevents accidental access outside the job. It is not an OS
sandbox for hostile native extensions; the authoring model is instructed to use
trusted installed libraries and generated teaching code only.
"""
from __future__ import annotations
import os
from pathlib import Path
import runpy
import sys
import sysconfig

workspace = Path(sys.argv[1]).resolve()
script = Path(sys.argv[2]).resolve()
output = workspace / "output"
for path in (script,):
    if not path.is_relative_to(output):
        raise PermissionError("script must be inside output")
read_roots = [workspace / "input", output]
for name in ("stdlib", "platstdlib", "purelib", "platlib"):
    read_roots.append(Path(sysconfig.get_path(name)).resolve())
read_roots.extend([Path(sys.base_prefix).resolve(), Path(sys.prefix).resolve()])
write_events = {"os.remove", "os.rmdir", "os.mkdir", "os.chmod", "os.utime", "os.truncate"}

def check_path(value, writing=False):
    if isinstance(value, int) or value is None:
        return
    path = Path(os.fsdecode(value)).resolve()
    roots = [output] if writing else read_roots
    if not any(path.is_relative_to(root) for root in roots):
        raise PermissionError("authoring file access outside permitted paths")

def audit(event, args):
    if event == "open":
        mode, flags = args[1], args[2]
        writing = bool(isinstance(mode, str) and any(x in mode for x in "wax+")) or bool(isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND))
        check_path(args[0], writing)
    elif event in write_events:
        check_path(args[0], True)
    elif event in {"os.rename", "os.replace", "os.link", "os.symlink"}:
        raise PermissionError("link/rename operations unavailable; write the output file directly")
    elif event in {"os.listdir", "os.scandir", "os.chdir"}:
        check_path(args[0])
    elif event in {"subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "socket.connect", "socket.bind", "winreg.OpenKey", "winreg.OpenKey/result"}:
        raise PermissionError("use provided authoring tools for subprocesses/network/rendering")

os.chdir(workspace)
sys.path.insert(0, str(output / ".python-packages"))
sys.path.insert(0, str(script.parent))
sys.dont_write_bytecode = True
sys.argv = [str(script), *sys.argv[3:]]
sys.addaudithook(audit)
runpy.run_path(str(script), run_name="__main__")
