import json
import runpy
import sys
from pathlib import Path
from unittest.mock import patch

import httpx

from mcp_host.shared.mcp_client.client import _Tools


if __name__ == "__main__":
    marker = Path(sys.argv[1])
    after = _Tools._after
    approval = None

    async def drop_first_receipt(self, response):
        global approval
        await after(self, response)
        request = response.request
        if request.method != "POST" or response.status_code != 200:
            return
        rpc = json.loads(request.content)
        if rpc.get("params", {}).get("name") != "reverse_transaction":
            return
        data = json.loads(await response.aread())
        receipt = data["result"]["structuredContent"]
        assert receipt["reversal_id"] == "EXT-0001"
        if approval is None:
            approval = request.headers["authorization"]
            raise httpx.ReadTimeout("Simulated lost receipt")
        assert not marker.exists() and request.headers["authorization"] == approval
        marker.touch()

    with patch.object(_Tools, "_after", drop_first_receipt):
        runpy.run_module("mcp_host.main", run_name="__main__")
