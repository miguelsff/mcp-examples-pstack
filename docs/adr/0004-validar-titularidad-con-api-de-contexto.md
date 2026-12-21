# Validar la titularidad mediante una API de contexto de seguridad

El permiso para invocar una herramienta y el acceso a un producto son dos decisiones distintas. Ambos clientes de la demo pueden consultar movimientos, pero cada uno solo puede consultar los de sus propias tarjetas.

El MCP Server consulta la API de contexto de seguridad con la [identidad autenticada del cliente](0003-identidad-del-cliente-y-doble-canje.md) para validar el acceso al producto en cada operación que lo requiera. El servidor rechaza la operación si no puede comprobar la titularidad. Los identificadores que envíe el agente o MCP Inspector por sí solos no acreditan el acceso.

## Consecuencias

La plantilla incorpora una llamada a la API para que los cambios de titularidad puedan reflejarse sin volver a emitir el JWT del cliente. La disponibilidad de esa API condiciona las operaciones que requieren validar un producto.

En el [entorno local de pruebas](0001-desplegar-solo-el-mcp-server.md), el CAS simulado expone la API de Seguridad de Contexto en `POST /cas/context`. El Server comprueba la titularidad antes del canje para el banco o el procesador. La asignación se mantiene en memoria, sin Redis ni Docker. Las [pruebas de consulta](../../tests/fraud/test_transactions.py) comprueban que un cambio de titularidad surta efecto en la misma sesión.
