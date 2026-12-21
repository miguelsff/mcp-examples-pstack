"""Use the same isolated MCP transport as the reusable architecture suite."""
import sys
from pathlib import Path

TESTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TESTS))
sys.path.insert(0, str(TESTS / "architecture"))

from architecture.conftest import gateway as gateway, server as server
