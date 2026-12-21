import json
from contextlib import AsyncExitStack, asynccontextmanager, suppress
from time import perf_counter

import httpx
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from mcp.shared.exceptions import McpError
from referencing import Registry
from referencing.exceptions import Unresolvable

from mcp_host.settings import McpSettings
from mcp_host.shared.errors import Failure
from mcp_host.shared.identity import Identity
from mcp_host.shared.tracing import collect, denied, propagate


_DEMO_TOOLS = {
    "get_transactions", "detect_duplicates", "verify_payment", "summarize_case",
    "create_claim",
}
_WRITES = {"create_claim"}
_TOOL_ERRORS = {"consent_required", "upstream_unavailable", "outcome_unknown"}


def _validate(schema: dict | None, value: dict) -> None:
    if schema is None:
        raise Failure("upstream_unavailable")
    try:
        Draft202012Validator.check_schema(schema)
        # Los esquemas publicados por el Gateway solo pueden usar referencias locales.
        validator = Draft202012Validator(
            schema, registry=Registry(), format_checker=Draft202012Validator.FORMAT_CHECKER,
        )
        if not validator.is_valid(value):
            raise Failure("upstream_unavailable")
    except (SchemaError, Unresolvable, TypeError, ValueError, RecursionError):
        raise Failure("upstream_unavailable") from None


class _Tools:
    def __init__(self, consent: str | None, reads: tuple[str, ...]):
        self._stack = AsyncExitStack()
        self._reads = set(reads) - _WRITES
        self._names = _DEMO_TOOLS | self._reads
        self._consent = consent
        self._catalog = {}
        self._peer: Client | None = None
        self._denial: str | None = None

    async def _before(self, request: httpx.Request):
        await propagate(request)
        if request.method == "POST" and (self._consent or "X-Request-Id" in request.headers):
            rpc = json.loads(await request.aread())
            if rpc.get("method") == "tools/call":
                name = rpc["params"]["name"]
                request.extensions["trace_tool"] = name
                if self._consent and name == "create_claim":
                    request.headers["X-Consent-Ref"] = self._consent

    async def _after(self, response: httpx.Response):
        # The MCP transport may surface an HTTP denial as a closed stream.
        if response.request.method != "POST":
            return
        collect(response, _DEMO_TOOLS | self._reads)
        if response.status_code == 401:
            self._denial = "invalid_credentials"
        elif response.status_code == 403:
            self._denial = "forbidden"
        elif response.status_code == 503:
            await response.aread()
            if response.json() == {"code": "dependency_unavailable"}:
                self._denial = "dependency_unavailable"

    def http_client(
        self,
        headers: dict[str, str] | None = None,
        timeout: httpx.Timeout | float | None = 5.0,
        auth: httpx.Auth | None = None,
        *,
        follow_redirects: bool = False,
    ) -> httpx.AsyncClient:
        # FastMCP solicita redirecciones; las credenciales solo van al Gateway.
        return httpx.AsyncClient(
            headers=headers, timeout=timeout, auth=auth, follow_redirects=False, trust_env=False,
            event_hooks={"request": [self._before], "response": [self._after]},
        )

    async def discover(self, client: Client) -> None:
        try:
            peer: Client = await self._stack.enter_async_context(client)
            catalog = await peer.list_tools()
            names = {t.name for t in catalog}
            # Un catálogo ampliado no cambia las operaciones de esta sesión.
            if len(catalog) == len(names):
                self._peer = peer
                self._names.intersection_update(names)
                self._catalog = {tool.name: tool for tool in catalog if tool.name in self._names}
                return
        except Exception:
            raise Failure(self._denial or "upstream_unavailable") from None
        raise Failure("forbidden")

    async def close(self) -> None:
        self._names.clear()
        self._catalog.clear()
        self._consent = None
        self._peer = None
        # A failing session task may raise again on exit. Preserve the call outcome.
        with suppress(Exception):
            await self._stack.aclose()

    def allows(self, name: str) -> bool:
        return name in self._names

    def allows_read(self, name: str) -> bool:
        start = perf_counter()
        if name in self._reads and self.allows(name):
            annotations = self._catalog[name].annotations
            if annotations is not None and annotations.readOnlyHint is True:
                return True
        denied("catalog", start)
        return False

    async def read(self, name: str, arguments: dict) -> dict:
        if not self.allows_read(name):
            raise Failure("forbidden")
        tool = self._catalog[name]
        _validate(tool.inputSchema, arguments)
        result = await self.call(name, arguments)
        _validate(tool.outputSchema, result)
        return result

    async def call(self, name: str, arguments: dict, *, use_previous: bool = False) -> dict:
        start = perf_counter()
        if self._peer is None or not self.allows(name):
            denied("catalog", start)
            raise Failure("forbidden")
        if name == "create_claim" and not self._consent:
            raise Failure("consent_required")
        if name in _WRITES:
            self._names.remove(name)
        self._denial = None
        return await self._invoke(self._peer, name, arguments, use_previous)

    async def _invoke(self, peer: Client, name: str, arguments: dict, use_previous: bool) -> dict:
        fallback = "outcome_unknown" if name in _WRITES else "upstream_unavailable"
        meta = {"mcp-examples-pstack/usePreviousResult": True} if use_previous else None
        try:
            result = await peer.call_tool(name, arguments, meta=meta, raise_on_error=False)
        except McpError as exc:
            code = {-32003: "forbidden", -32602: "invalid_input"}.get(exc.error.code)
            raise Failure(self._denial or code or fallback) from None
        except Exception:
            raise Failure(self._denial or fallback) from None
        if result.is_error:
            code = getattr(result.content[0], "text", None) if result.content else None
            raise Failure(code if code in _TOOL_ERRORS else fallback)
        if not isinstance(result.structured_content, dict):
            raise Failure(fallback)
        return result.structured_content


class Gateway:
    def __init__(self, settings: McpSettings, service: str):
        self._settings = settings
        self._service = service

    @asynccontextmanager
    async def connect(self, identity: Identity, *, consent: str | None = None):
        tools = _Tools(consent, self._settings.scenario_reads)
        headers = {
            "X-Service-Authorization": self._service,
            "Authorization": f"Bearer {identity.bearer}",
            "X-Attention-Id": identity.attention_id,
        }
        transport = StreamableHttpTransport(
            url=str(self._settings.gateway_url), headers=headers, httpx_client_factory=tools.http_client
        )
        timeout = self._settings.timeout_seconds
        try:
            await tools.discover(Client(transport, timeout=timeout, init_timeout=timeout))
            yield tools
        finally:
            await tools.close()
