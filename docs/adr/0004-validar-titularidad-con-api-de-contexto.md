# Validar la titularidad mediante una API de contexto de seguridad

El permiso para invocar una herramienta y el acceso a un producto son dos decisiones distintas. Ambos clientes de la demo pueden consultar movimientos, pero cada uno solo puede consultar los de sus propias tarjetas.

El MCP Server consulta la API de contexto de seguridad con la [identidad autenticada del cliente](0003-identidad-del-cliente-y-doble-canje.md) para validar el acceso al producto en cada operación que lo requiera. El servidor rechaza la operación si no puede comprobar la titularidad. Los identificadores que envíe el agente o MCP Inspector por sí solos no acreditan el acceso.

## Consecuencias

La plantilla incorpora una llamada a la API para que los cambios de titularidad puedan reflejarse sin volver a emitir el JWT del cliente. La disponibilidad de esa API condiciona las operaciones que requieren validar un producto.

El [entorno local de pruebas](0001-desplegar-solo-el-mcp-server.md) simula la API en memoria, con datos ficticios y sin Redis ni Docker. El simulador queda fuera del paquete desplegable del MCP Server.
