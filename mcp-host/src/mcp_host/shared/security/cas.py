from re import fullmatch
from time import monotonic

import httpx

from mcp_host.shared.errors import STATUS, Failure
from mcp_host.shared.identity import Identity
from mcp_host.shared.tracing import service_call


def _value(data: dict, key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not fullmatch(r"[!-~]+", value):
        raise Failure("dependency_unavailable")
    return value


def _token(data: dict, limit: int) -> str:
    ttl = data.get("expires_in")
    if data.get("token_type") != "Bearer" or type(ttl) is not int or not 0 < ttl <= limit:
        raise Failure("dependency_unavailable")
    return _value(data, "access_token")


class CAS:
    def __init__(self, http: httpx.AsyncClient, url: str, service: str):
        self._http = http
        self._url = str(url).rstrip("/")
        self._service = service

    async def _post(self, action: str, body: dict, bearer: str | None = None) -> dict:
        headers = {"X-Service-Authorization": self._service}
        if bearer is not None:
            headers["Authorization"] = f"Bearer {bearer}"
        try:
            request = httpx.Request("POST", f"{self._url}/{action}", headers=headers, json=body)
            operation = ("CAS", action) if action in {"introspect", "consents"} else None
            response = await service_call(self._http, request, operation)
            data = response.json()
            if isinstance(data, dict):
                if response.status_code == 200:
                    return data
                code = data.get("code")
                if isinstance(code, str) and STATUS.get(code) == response.status_code:
                    raise Failure(code)
        except (httpx.HTTPError, ValueError, RecursionError):
            pass
        raise Failure("dependency_unavailable")

    async def login(self, username: str, password: str) -> Identity:
        started = monotonic()
        data = await self._post("login", {"username": username, "password": password})
        channel = _token(data, 900)
        attention = _value(data, "attention_id")
        if username == "asesor" and "advisor_id" in data:
            return Identity(_value(data, "advisor_id"), attention, channel,
                            started + data["expires_in"], advisor=True)
        customer, sid = _value(data, "customer_id"), _value(data, "sid")
        delegated = await self._post("exchange/mcp", {}, channel)
        token = _token(delegated, data["expires_in"])
        if (token == channel or _value(delegated, "customer_id") != customer
                or _value(delegated, "sid") != sid or _value(delegated, "attention_id") != attention):
            raise Failure("forbidden")
        return Identity(customer, attention, token, started + delegated["expires_in"], sid)

    async def check(self, identity: Identity) -> None:
        if monotonic() >= identity.expires_at:
            raise Failure("invalid_credentials")
        data = await self._post("introspect", {"attention_id": identity.attention_id}, identity.bearer)
        if data.get("active") is False:
            raise Failure("invalid_credentials")
        if data.get("active") is not True:
            raise Failure("dependency_unavailable")
        sid = _value(data, "sid")
        if identity.sid and sid != identity.sid:
            raise Failure("forbidden")
        if (_value(data, "sub"), _value(data, "attention_id")) != (
            identity.subject, identity.attention_id
        ):
            raise Failure("forbidden")

    async def consent(self, identity: Identity, pair: dict) -> str:
        body = {"attention_id": identity.attention_id, "pair": pair}
        return _value(await self._post("consents", body, identity.bearer), "consent_ref")

    async def confirmation(self, identity: Identity, claim_id: str) -> str:
        body = {"attention_id": identity.attention_id, "claim_id": claim_id}
        data = await self._post("confirmations", body, identity.bearer)
        return _token(data, 60)

    async def logout(self, identity: Identity) -> None:
        data = await self._post("logout", {}, identity.bearer)
        if data.get("active") is not False:
            raise Failure("dependency_unavailable")
