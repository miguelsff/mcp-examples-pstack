from dataclasses import dataclass

import httpx
from pydantic import BaseModel

from mcp_server.shared.errors import Failure, dependency_failure
from mcp_server.shared.security.cas import CAS


@dataclass(frozen=True)
class API:
    cas: CAS
    tool: str
    url: str
    timeout: float | None = None

    async def request[T: BaseModel](
        self, method: str, path: str, scope: str, result: type[T],
        *, resource: dict, body: dict | None = None, params: dict | None = None,
    ) -> T:
        token = await self.cas.exchange(self.tool, self.url, scope, **resource)
        with self.cas.trace.step("API", scope):
            return await self._send(method, path, result, token, body, params)

    async def _send[T: BaseModel](
        self, method: str, path: str, result: type[T], token: str, body: dict | None, params: dict | None,
    ) -> T:
        try:
            response = await self.cas.http.request(
                method, self.url + path, params=params, json=body,
                timeout=self.timeout or self.cas.http.timeout,
                headers={
                    "Authorization": f"Bearer {token}",
                    "X-Service-Authorization": self.cas.service,
                    "X-Request-Id": self.cas.trace.request_id,
                },
            )
            if response.status_code in (401, 403, 404, 409, 422):
                code = response.json().get("code")
                if code in ("invalid_credentials", "forbidden", "not_found", "invalid_input",
                            "claim_not_reversible", "consent_required"):
                    raise Failure(code)
                raise Failure("forbidden")
            response.raise_for_status()
            return result.model_validate_json(response.content)
        except (httpx.HTTPError, ValueError, AttributeError, TimeoutError, ConnectionError) as error:
            raise dependency_failure(error) from None
