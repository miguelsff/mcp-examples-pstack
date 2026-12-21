# Inicializar las dependencias que requieren las herramientas registradas

El [arranque actual](../../mcp-server/src/mcp_server/server.py) lee el prompt de `summarize_case` y prepara el proveedor del modelo antes de construir el catálogo. La [configuración del servidor](../../mcp-server/src/mcp_server/settings.py) también exige valores de fraude y direcciones de servicios de la demo. Con este diseño, quitar las herramientas de fraude del registro deja dependencias del ejemplo en la plantilla.

Cada herramienta declarará qué servicios, parámetros y archivos necesita. El MCP Server usará el [registro explícito](0012-registrar-herramientas-explicitamente.md) para determinar qué dependencias específicas debe validar e inicializar. El transporte, la autenticación y los controles comunes de seguridad seguirán activos con cualquier catálogo. Los [controles por herramienta](0005-declarar-seguridad-por-herramienta.md) se aplicarán según sus requisitos.

## Validación al arrancar (Fail Fast)

Antes de aceptar solicitudes, el servidor validará la configuración común obligatoria y los requisitos de todas las herramientas registradas. Si falta un valor obligatorio o es inválido, detendrá el arranque completo para evitar publicar un catálogo incompleto. El mensaje identificará la herramienta afectada o el componente común, la clave o el archivo que debe corregirse y el motivo, sin mostrar secretos.

El servidor omitirá los requisitos exclusivos de herramientas ausentes del registro. Si una dependencia correctamente configurada deja de responder durante una llamada, el tratamiento de ese fallo corresponde a la ejecución de la herramienta.

## Consecuencias

Un equipo podrá sustituir la demo por una herramienta de cálculo local sin configurar el banco, el procesador de pagos, los parámetros de fraude ni un proveedor de modelos en el MCP Server. El código compartido deberá poder cargarse aunque se retiren del proyecto las carpetas y los prompts del ejemplo.

La decisión se aplica al MCP Server. El Host puede seguir usando [Foundry simulado o real](0002-seleccionar-foundry-por-yaml.md) para interpretar la conversación aunque ninguna herramienta del servidor requiera un modelo.
