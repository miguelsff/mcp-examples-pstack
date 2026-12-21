"""Use the same isolated MCP transport as the reusable architecture suite."""
import sys
from pathlib import Path

TESTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TESTS / "architecture"))

from gateway import gateway as gateway
from isolated import server as server
from customer_stack import customers as customers, entries as entries
