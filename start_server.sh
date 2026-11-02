#!/bin/sh
set -eu
cd "$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
if ! command -v python3 >/dev/null || ! command -v node >/dev/null; then
  echo 'Install Python 3.12 and Node.js 24.12+, or use Docker Compose.' >&2
  exit 1
fi
if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv
fi
.venv/bin/python -m pip install --no-cache-dir -r backend/requirements-lock.txt
.venv/bin/python -m pip install --no-cache-dir --no-deps -e backend
.venv/bin/python -B tools/provision_tools_runtime.py
.venv/bin/python -m playwright install chromium
exec .venv/bin/python -B tools/serve_platform.py "$@"
