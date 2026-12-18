"""Contrato público de errores. Nunca serializa excepciones ni datos bancarios."""

from __future__ import annotations

import json

from mcp.server.mcpserver.exceptions import ToolError, UnexpectedToolError
from mcp.types import CallToolResult, TextContent
from mcp_server.domain.errors import (
    ExternalServiceError,
    ExternalTimeoutError,
    InvalidExternalResponseError,
    InvalidOperationError,
    NotFoundError,
)
from pydantic import ValidationError

ERROR_MESSAGES = {
    "INVALID_ARGUMENT": "Argumentos inválidos para la herramienta.",
    "NOT_FOUND": "Recurso no encontrado.",
    "UPSTREAM_TIMEOUT": "El servicio externo no respondió a tiempo.",
    "UPSTREAM_UNAVAILABLE": "El servicio externo no está disponible.",
    "INVALID_UPSTREAM_RESPONSE": "El servicio externo devolvió una respuesta inválida.",
    "INTERNAL_ERROR": "No se pudo completar la operación.",
}


def error_result(code: str) -> CallToolResult:
    payload = {"error": {"code": code, "message": ERROR_MESSAGES[code]}}
    return CallToolResult(
        is_error=True,
        content=[
            TextContent(type="text", text=json.dumps(payload, ensure_ascii=False))
        ],
    )


def classify_error(error: Exception) -> str:
    # El SDK valida argumentos ANTES del cuerpo; un fallo de salida, en cambio,
    # llega como UnexpectedToolError y no se debe atribuir al consumidor.
    if (
        isinstance(error, ToolError)
        and not isinstance(error, UnexpectedToolError)
        and isinstance(error.__cause__, ValidationError)
    ):
        return "INVALID_ARGUMENT"
    seen: set[int] = set()
    current: BaseException | None = error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, ExternalTimeoutError):
            return "UPSTREAM_TIMEOUT"
        if isinstance(current, InvalidExternalResponseError):
            return "INVALID_UPSTREAM_RESPONSE"
        if isinstance(current, ExternalServiceError):
            return "UPSTREAM_UNAVAILABLE"
        if isinstance(current, NotFoundError):
            return "NOT_FOUND"
        if isinstance(current, InvalidOperationError):
            return "INVALID_ARGUMENT"
        current = current.__cause__
    return "INTERNAL_ERROR"
