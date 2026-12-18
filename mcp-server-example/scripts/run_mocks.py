"""Compatibilidad: ejecuta los mocks compartidos con su propio entorno uv."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def main() -> int:
    project = Path(__file__).resolve().parents[2] / "mocks"
    environment = os.environ.copy()
    environment.pop("VIRTUAL_ENV", None)
    return subprocess.call(
        [
            "uv",
            "run",
            "--locked",
            "--project",
            str(project),
            "python",
            str(project / "run_mocks.py"),
            *sys.argv[1:],
        ],
        cwd=project,
        env=environment,
    )


if __name__ == "__main__":
    raise SystemExit(main())
