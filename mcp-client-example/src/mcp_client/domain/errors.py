"""Errores de dominio al consumir las tools MCP."""

from __future__ import annotations


class ToolCallError(RuntimeError):
    """Se lanza cuando una tool MCP devuelve un resultado de error."""

    def __init__(self, tool_name: str, message: str) -> None:
        super().__init__(f"La tool '{tool_name}' falló: {message}")
        self.tool_name = tool_name


class ToolContractError(ToolCallError):
    """Respuesta vacía, malformada o incompatible con el contrato de la tool."""


class ToolTransportError(ToolCallError):
    """No se pudo conectar con MCP o completar el transporte."""
