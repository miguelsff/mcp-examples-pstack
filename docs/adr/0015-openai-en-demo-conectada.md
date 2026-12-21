# Activar OpenAI explícitamente en la demo conectada

El [ADR 0002](0002-seleccionar-foundry-por-yaml.md) permite que el Host y el MCP Server elijan su proveedor por separado. Añadimos `openai` solo en el perfil `connected`. La mera presencia de una clave no debe generar tráfico externo ni gastos. Los perfiles `local`, `test` y `prod` conservan sus restricciones.

El Host y el Server reutilizan el protocolo Chat Completions de Foundry, pero usan destinos y credenciales distintos. Para OpenAI el modelo se configura en YAML y el destino es siempre `https://api.openai.com/v1/chat/completions`. Además se exige que `api.openai.com` esté autorizado. No se admite sobrescribir el destino con una URL arbitraria que reciba la clave.

El [lanzador de la demo](../../dev/stack.py) requiere `--openai` para habilitar el perfil y entregar `OPENAI_API_KEY` a uno o ambos consumidores. No la entrega al Gateway ni a los simuladores y no la escribe en el archivo temporal del IDE. Una clave nueva solo requiere reiniciar los consumidores. La validación de acceso real se realiza por separado de las pruebas sin red externa.

El modelo solo propone lecturas o selecciona una redacción verificada. Las autorizaciones y el consentimiento siguen bajo control de la aplicación. Ante un fallo no se reintenta ni se cambia de proveedor, conforme al [ADR 0014](0014-centralizar-excepciones-en-el-mcp-server.md).
