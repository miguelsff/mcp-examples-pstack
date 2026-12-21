"""Simula el bloqueo transitorio de Windows al finalizar el proceso del simulador."""
import os
import sys
from pathlib import Path
from secrets import token_urlsafe

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "mcp-gateway/tests/integration"))

from isolated_stack import isolated_stack


def test_shutdown_waits_for_the_child_log_to_be_released(monkeypatch):
    remove = os.unlink
    blocked = []

    def unlink(path, *args, **kwargs):
        if Path(path).name == "mocks.log" and len(blocked) < 3:
            blocked.append(path)
            raise PermissionError("log still in use")
        return remove(path, *args, **kwargs)

    with isolated_stack(customers=(token_urlsafe(), token_urlsafe())):
        monkeypatch.setattr(os, "unlink", unlink)
    assert len(blocked) == 3
    assert not Path(blocked[0]).parent.exists()
