# Inicializar las dependencias que requieren las herramientas registradas

El arranque anterior preparaba el modelo y leía el prompt de `summarize_case` aunque se retirase esa herramienta. Esto obligaba a configurar servicios de fraude incluso para ejecutar un cálculo local.

## Validación al arrancar (Fail Fast)

1. Cada herramienta declara sus recursos en `requires`. El [registro](../../mcp-server/src/mcp_server/registry.py) reúne los requisitos del catálogo activo e identifica la primera herramienta que necesita cada recurso.
2. [Settings](../../mcp-server/src/mcp_server/settings.py) valida la configuración común y las secciones requeridas. Al construir el catálogo, el registro carga el modelo y el prompt solo si hacen falta.
3. Si falta un recurso obligatorio o su configuración es inválida, el [Server](../../mcp-server/src/mcp_server/server.py) detiene el arranque completo. El diagnóstico identifica el componente o herramienta y la causa sin mostrar secretos.

El transporte y la autenticación se mantienen con cualquier catálogo. Los [controles por herramienta](0005-declarar-seguridad-por-herramienta.md) se aplican en cada invocación. Si un servicio deja de responder durante una llamada, se aplica el [tratamiento de errores de ejecución](0014-centralizar-excepciones-en-el-mcp-server.md).

## Consecuencias

Al retirar `summarize_case`, las cuatro herramientas restantes funcionan sin modelo ni prompt. Las [pruebas de arranque](../../tests/fraud/test_startup.py) cubren esta selección. La [copia con un único cálculo](../Adaptar-servidor.md) también prescinde del banco, el procesador y los parámetros de fraude.

La decisión se aplica al MCP Server. El Host selecciona su [propio proveedor](0015-openai-en-demo-conectada.md) para interpretar la conversación.
