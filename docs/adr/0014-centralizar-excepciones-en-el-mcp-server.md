# Centralizar las excepciones del MCP Server sin respuestas de negocio de respaldo

El MCP Server aplicará un tratamiento común a las excepciones que surjan durante la ejecución de las herramientas. El objetivo es que el consumidor pueda distinguir un resultado de negocio válido de una operación que el servidor no pudo completar.

## Comportamiento acordado

Los clientes de las dependencias identificarán los fallos técnicos. El mecanismo común los clasificará, registrará la herramienta y el identificador de trazabilidad, y devolverá un error controlado. Para errores de ejecución de una herramienta se usará `isError: true`. Los errores de transporte y de protocolo conservarán el tratamiento que les corresponda. El servidor evitará exponer credenciales, datos sensibles y detalles internos de las excepciones.

Las herramientas conservarán la validación de sus resultados de negocio. Ante un fallo técnico, el servidor no fabricará un resultado alternativo ni cambiará automáticamente de proveedor. El [proveedor configurado](0002-seleccionar-foundry-por-yaml.md) puede ser simulado o real. La [validación de configuración al arrancar](0013-inicializar-dependencias-por-herramienta.md) se mantiene independiente.

## Un intento por llamada a una dependencia

Por defecto, el MCP Server realiza un solo intento por cada llamada a una dependencia. Configura el tiempo de espera por dependencia y clasifica los fallos como transitorios o permanentes. La sección 2.5.7 del borrador permite reintentos limitados ante fallos transitorios en operaciones idempotentes. La plantilla los deja desactivados.

Si vence el tiempo de espera al registrar un reclamo, el servidor informa que no pudo confirmar el resultado. El servicio podría haber registrado el reclamo antes de perderse la respuesta.

## Comprobaciones para UC-FRAUD-001

| Situación | Resultado esperado del servidor |
| --- | --- |
| La API de movimientos responde con HTTP 503 | `get_transactions` hace una sola solicitud, registra el fallo transitorio y devuelve un error controlado. |
| La API de reclamos no responde a tiempo | `create_claim` envía una sola solicitud y devuelve un error sin afirmar si se registró el reclamo. |
| El proveedor devuelve un resumen válido | `summarize_case` entrega el resumen y su origen. |
| El proveedor no responde o devuelve un resumen inválido | `summarize_case` devuelve un error de ejecución sin generar un texto de sustitución. |
| El procesador responde que no hay evidencia suficiente | `verify_payment` devuelve el veredicto de negocio `inconclusive`. |
| El procesador agota el tiempo de espera | `verify_payment` devuelve un error de ejecución que permite al Host distinguir la indisponibilidad de un veredicto. |

## Estado de la implementación

El [cliente HTTP común](../../mcp-server/src/mcp_server/shared/clients/api.py) y el [registro de herramientas](../../mcp-server/src/mcp_server/shared/tool.py) ya traducen parte de los errores. Queda pendiente retirar las respuestas de respaldo del [resumen](../../mcp-server/src/mcp_server/features/summarize_case/handler.py) y del [cliente de pagos](../../mcp-server/src/mcp_server/shared/clients/payment_client.py), y ajustar las [pruebas de integración](../../mcp-server/tests/integration/test_tools.py). El Host es responsable de decidir cómo continúa la conversación.
