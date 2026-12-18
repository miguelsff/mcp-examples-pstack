# mcp-gateway-example

Gateway de ejemplo para servidores MCP. Enrutará o federará varios servidores MCP (como [mcp-server-example](../mcp-server-example/README.md)) detrás de un único punto de entrada.

## Estado: pendiente de implementación

Este proyecto todavía no tiene código. Por ahora solo documenta su propósito y su alcance esperado.

## Qué hará

- Exponer un único endpoint MCP que enrute solicitudes hacia uno o varios servidores MCP backend.
- Centralizar autenticación, límites de uso y observabilidad para esos servidores.
- Permitir agregar o quitar servidores MCP backend sin cambiar a los clientes.

## Próximos pasos

1. Definir el stack del gateway (por ejemplo, FastAPI u otro framework HTTP en Python).
2. Crear `pyproject.toml` y un módulo de configuración (`.env`/`.env.example`) con la lista de servidores MCP backend.
3. Implementar el enrutamiento mínimo hacia un servidor backend (por ejemplo, `mcp-server-example`).
4. Documentar en este README la instalación y el comando de ejecución, igual que en `mcp-server-example`.
