from dataclasses import dataclass

import httpx
from fastapi import HTTPException

from mcp_gateway.settings import SecuritySettings
from mcp_gateway.shared.security import Identity
from mcp_gateway.shared.tracing import Trace


@dataclass(repr=False)
class Policy:
    client: httpx.AsyncClient
    settings: SecuritySettings
    headers: dict[str, str]
    attention: str
    trace: Trace
    application: str

    async def _post(self, url: str, **fields) -> dict:
        request = httpx.Request(
            "POST", url, headers=self.headers, json={"attention_id": self.attention, **fields}
        )
        try:
            response = await self.client.send(request)
            if response.status_code == 401:
                raise HTTPException(401, "invalid_credentials")
            if response.status_code == 403:
                if "x-consent-ref" in self.headers:
                    error = response.json()
                    if isinstance(error, dict) and error.get("code") == "consent_required":
                        raise HTTPException(403, "consent_required")
                raise HTTPException(403, "forbidden")
            if response.status_code == 200:
                data = response.json()
                if isinstance(data, dict):
                    return data
        except (httpx.HTTPError, ValueError, RecursionError):
            pass
        raise HTTPException(503, "dependency_unavailable")

    async def introspect(self, identity: Identity, **context):
        with self.trace.check("CAS", "introspect"):
            result = await self._post(f"{self.settings.cas_url}/introspect", **context)
            if result.get("active") is False:
                raise HTTPException(401, "invalid_credentials")
            if result.get("active") is not True or not {"sub", "sid", "attention_id"} <= result.keys():
                raise HTTPException(503, "dependency_unavailable")
            if (result["sub"], result["sid"], result["attention_id"]) != (
                identity.sub, identity.sid, self.attention
            ):
                raise HTTPException(403, "forbidden")

    async def allows(self, action: str, tool: str, **context) -> bool:
        with self.trace.check("OPA", action) as decision:
            result = await self._post(
                f"{self.settings.opa_url}/decision", action=action, tool=tool, application=self.application, **context
            )
            if type(result.get("allow")) is not bool:
                raise HTTPException(503, "dependency_unavailable")
            if not result["allow"]:
                decision.result = "hidden" if action == "list" else "denied"
            return result["allow"]
