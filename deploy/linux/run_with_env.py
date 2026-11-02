"""Run an operator command with the same literal env file as the two services.

The file is configuration, never executable shell code. Its values override the
calling shell, avoiding an old DATABASE_URL during migration/backup operations.
No value or command environment is printed. This tool does not load backend/.env.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import subprocess


def read_environment(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for number, raw in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        key, separator, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if not separator or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            raise ValueError(f"Invalid environment key at line {number}")
        if value[:1] in {"'", '"'}:
            if len(value) < 2 or value[-1] != value[0] or value[0] in value[1:-1]:
                raise ValueError(f"Invalid literal quoting at line {number}")
            value = value[1:-1]
        elif "'" in value or '"' in value:
            raise ValueError(f"Quote the whole value at line {number}")
        if any(token in value for token in ("\0", "\n", "\r", "\\")):
            raise ValueError(f"Unsupported literal value at line {number}")
        values[key] = value
    return values


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, default=Path("/etc/bayes/server.env"))
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("Supply the operator command after --")
    try:
        environment = dict(os.environ)
        environment.update(read_environment(args.env_file))
        root = Path(__file__).resolve().parents[2]
        environment["PYTHONPATH"] = str(root / "backend")
        return subprocess.call(command, cwd=root, env=environment)
    except (OSError, ValueError):
        parser.exit(1, "Could not read the environment or start the command; no values were printed.\n")


if __name__ == "__main__":
    raise SystemExit(main())
