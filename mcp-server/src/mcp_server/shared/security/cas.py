from dataclasses import dataclass

import httpx

from .identity import Failure, Identity


@dataclass(frozen=True, repr=False)
class CAS:
    http: httpx.AsyncClient
    issuer: str
    service: str
    identity: Identity

    async def _post(self, path: str, body: dict) -> dict:
        headers = {
            "Authorization": f"Bearer {self.identity.bearer}",
            "X-Service-Authorization": self.service,
        }
        if self.identity.consent:
            headers["X-Consent-Ref"] = self.identity.consent
        try:
            response = await self.http.post(
                f"{self.issuer}/{path}", headers=headers,
                json={"attention_id": self.identity.attention_id, **body},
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
        except (httpx.HTTPError, ValueError, AttributeError):
            raise Failure("dependency_unavailable") from None

    async def introspect(self, pair: dict | None = None):
        data = await self._post("introspect", {"pair": pair} if pair else {})
        if data.get("active") is not True:
            raise Failure("invalid_credentials")
        if (data.get("sub"), data.get("sid"), data.get("attention_id")) != self.identity.binding:
            raise Failure("forbidden")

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
