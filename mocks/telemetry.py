"""Registro por ruta de simulador, sin URL, identificadores de negocio ni contenido."""
import logging
import re
from time import perf_counter

from fastapi import Request

logger = logging.getLogger("simulators")


async def trace_request(request: Request, call_next):
    started = perf_counter()
    response = await call_next(request)
    rid = request.headers.get("X-Request-Id", "")
    route = request.scope.get("route")
    if route and re.fullmatch("[a-f0-9]{32}", rid):
        # route.path es la plantilla registrada, no el path recibido del cliente.
        component = route.path.split("/")[1]
        result = getattr(request.state, "decision", "ok")
        if response.status_code >= 400:
            result = "denied" if response.status_code in (401, 403, 404, 409, 422) else "error"
        logger.info("request=%s component=%s operation=%s result=%s duration_ms=%.2f",
                    rid, component, route.name, result, (perf_counter() - started) * 1000)
    return response
