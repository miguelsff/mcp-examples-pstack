from dataclasses import dataclass

import httpx

from mcp_server.shared.errors import Failure, dependency_failure
from mcp_server.shared.tracing import Trace

from .identity import Identity


@dataclass(frozen=True, repr=False)
class CAS:
    http: httpx.AsyncClient
    issuer: str
    service: str
    identity: Identity
    trace: Trace
    context_timeout: float | None = None

    async def _post(self, path: str, body: dict) -> dict:
        with self.trace.step("CAS", path):
            return await self._request(path, body)

    async def _request(self, path: str, body: dict) -> dict:
        headers = {
            "Authorization": f"Bearer {self.identity.bearer}",
            "X-Service-Authorization": self.service,
            "X-Request-Id": self.trace.request_id,
        }
        if self.identity.consent and path in ("introspect", "exchange"):
            headers["X-Consent-Ref"] = self.identity.consent
        try:
            response = await self.http.post(
                f"{self.issuer}/{path}", headers=headers,
                json={**body, "attention_id": self.identity.attention_id},
                timeout=self.context_timeout if path == "context" and self.context_timeout else self.http.timeout,
            )
            if response.status_code == 401:
                raise Failure("invalid_credentials")
            if response.status_code == 403:
                if self.identity.consent and response.json().get("code") == "consent_required":
                    raise Failure("consent_required")
                raise Failure("forbidden")
            if response.status_code == 409 and path == "exchange":
                if response.json().get("code") == "claim_not_reversible":
                    raise Failure("claim_not_reversible")
            response.raise_for_status()
            data = response.json()
            if not isinstance(data, dict):
                raise Failure("dependency_unavailable")
            return data
        except (httpx.HTTPError, ValueError, AttributeError, TimeoutError, ConnectionError) as error:
            raise dependency_failure(error, "dependency_unavailable") from None

    def _require_binding(self, data: dict) -> None:
        if (data.get("sub"), data.get("sid"), data.get("attention_id")) != self.identity.binding:
            raise Failure("forbidden")

    async def introspect(self, resource: dict | None = None):
        data = await self._post("introspect", resource or {})
        if data.get("active") is not True:
            raise Failure("invalid_credentials")
        self._require_binding(data)

    async def products(self, resource: dict) -> frozenset[str]:
        data = await self._post("context", resource)
        if set(data) != {"sub", "sid", "attention_id", "products"}:
            raise Failure("forbidden")
        self._require_binding(data)
        products = data.get("products")
        if not isinstance(products, list) or not products or not all(
            isinstance(item, str) and item.strip() for item in products
        ):
            raise Failure("forbidden")
        return frozenset(products)

    async def exchange(self, tool: str, audience: str, scope: str, **resource) -> str:
        data = await self._post("exchange", {
            "tool": tool, "audience": audience, "scope": scope, **resource,
        })
        token = data.get("access_token")
        ttl = data.get("expires_in")
        if (
            not isinstance(token, str) or not token or token == self.identity.bearer
            or data.get("token_type") != "Bearer" or type(ttl) is not int or not 0 < ttl <= 30
        ):
            raise Failure("dependency_unavailable")
        return token
