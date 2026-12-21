"""Isolated MCP server with only the deterministic fraud comparison."""
import shutil
from pathlib import Path

import pytest
import pytest_asyncio

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


@pytest.fixture(scope="module")
def registry():
    def install(package):
        source = ROOT / "mcp-server/src/mcp_server"
        for folder in ("features/detect_duplicates", "shared/models"):
            shutil.copytree(source / folder, package / folder, ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copyfile(source / "features/schema.py", package / "features/schema.py")
        shutil.copyfile(HERE / "detection_registry.py", package / "registry.py")
        return "detection"

    return install


@pytest_asyncio.fixture
async def detector(gateway):
    shutil.copyfile(ROOT / "mcp-gateway/config/publication.yaml", gateway.publication)
    shutil.copyfile(ROOT / "mocks/opa/access.yaml", gateway.policies)
    session = await gateway.connect("tools:list transactions:read", role="customer_read")
    assert [tool["name"] for tool in await session.tools()] == ["detect_duplicates"]
    return session


CHARGE = {
    "transaction_id": "MOV-1002", "card_id": "CARD-0001",
    "merchant_id": "MER-01", "merchant_name": "Electro Perú",
    "amount": "-899.00", "currency": "PEN",
    "posted_at": "2025-10-11T18:25:00-05:00", "status": "posted",
}
SECOND = CHARGE | {"transaction_id": "MOV-1007", "posted_at": "2025-10-11T18:25:08-05:00"}
THIRD = CHARGE | {"transaction_id": "MOV-1012", "posted_at": "2025-10-11T18:26:08-05:00"}
CANDIDATE_8S = {
    "pair": {"original_id": "MOV-1002", "disputed_id": "MOV-1007"},
    "seconds_apart": 8,
    "reasons": ["Misma tarjeta, comercio, importe y moneda", "Diferencia de 8 segundos"],
}


@pytest.mark.asyncio
@pytest.mark.parametrize("transactions,expected", [
    pytest.param([CHARGE, SECOND], [CANDIDATE_8S], id="8s"),
    pytest.param([CHARGE, SECOND | {"posted_at": "2025-10-11T18:26:00-05:00"}], [{
        "pair": {"original_id": "MOV-1002", "disputed_id": "MOV-1007"},
        "seconds_apart": 60,
        "reasons": ["Misma tarjeta, comercio, importe y moneda", "Diferencia de 60 segundos"],
    }], id="60s"),
    pytest.param([CHARGE, SECOND | {"posted_at": "2025-10-11T18:26:01-05:00"}], [], id="61s"),
    pytest.param([], [], id="empty"),
    pytest.param([THIRD, CHARGE, SECOND], [CANDIDATE_8S, {
        "pair": {"original_id": "MOV-1007", "disputed_id": "MOV-1012"},
        "seconds_apart": 60,
        "reasons": ["Misma tarjeta, comercio, importe y moneda", "Diferencia de 60 segundos"],
    }], id="all-candidates"),
])
async def test_detection_repeats_all_candidates_without_a_verdict(detector, transactions, expected):
    for _ in range(2):
        answer = await detector.call("detect_duplicates", {"transactions": transactions})
        assert not answer["result"]["isError"]
        assert answer["result"]["structuredContent"] == {"candidates": expected}
