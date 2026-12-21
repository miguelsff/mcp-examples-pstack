"""Fallos seguros para devolver por MCP, sin mensajes ni cuerpos de las dependencias."""
import httpx


class Failure(Exception):
    def __init__(self, code: str, *, transient: bool = False):
        self.code = code
        self.transient = transient
        super().__init__(code)


def dependency_failure(error: Exception, code: str = "upstream_unavailable") -> Failure:
    transient = isinstance(error, (httpx.TransportError, TimeoutError, ConnectionError))
    if isinstance(error, httpx.HTTPStatusError):
        status = error.response.status_code
        transient = status in (408, 429) or 500 <= status < 600
    return Failure(code, transient=transient)
