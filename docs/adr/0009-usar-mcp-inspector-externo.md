# Usar MCP Inspector como cliente externo opcional

El [ADR 0001](0001-desplegar-solo-el-mcp-server.md) proponía desarrollar un inspector dentro del Host. Para la primera versión usaremos el [MCP Inspector oficial](https://modelcontextprotocol.io/docs/tools/inspector) como herramienta opcional para las pruebas manuales. El Host conservará el chat y su panel de trazabilidad. Se podrá reconsiderar un inspector propio si las pruebas revelan una necesidad que el oficial no cubra.

Node.js está permitido para ejecutar el inspector. El arranque de la demo y las [pruebas de arquitectura](0008-probar-la-arquitectura-con-pytest.md) mantienen sus puntos de entrada en Python y deben funcionar sin abrir el inspector.

## Autenticación del inspector en local

**Decisión aceptada. Implementación pendiente.** El inspector tendrá una identidad propia como aplicación de pruebas. A y B representan a los clientes bancarios ficticios cuyos permisos y productos se consultan. La sesión del inspector será independiente de la del Host.

Desde la raíz del proyecto, el desarrollador solicitará al CAS simulado una credencial temporal con `python -m dev.token --client A` o `python -m dev.token --client B`. La usará en MCP Inspector para conectarse al Gateway local sin abrir el chat. Al vencer, deberá solicitar otra y volver a conectarse. El comando pertenece al entorno local y queda fuera del paquete desplegable.

El Gateway actual exige la credencial privada del Host además del token de sesión. Queda pendiente que reconozca al inspector como cliente independiente, mantenga los controles de acceso y rechace credenciales vencidas. La credencial privada del Host permanecerá en el Host.

## Comprobaciones de la demo

Con las cinco herramientas publicadas, comparar el catálogo de cada sesión con el del chat y aplicar las mismas [políticas de acceso](0006-descubrir-herramientas-y-autorizar-por-yaml.md).

- A descubre cinco herramientas. Si intenta ejecutar `create_claim` sin consentimiento vigente para los cargos elegidos, el registro se rechaza.
- B descubre cuatro herramientas. El Gateway bloquea una llamada directa a `create_claim`.
- Cada cliente consulta solo sus movimientos. Una credencial vencida se rechaza incluso si el inspector ya había consultado el catálogo.
