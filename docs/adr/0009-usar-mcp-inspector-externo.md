# Usar MCP Inspector como cliente externo opcional

El [ADR 0001](0001-desplegar-solo-el-mcp-server.md) proponía desarrollar un inspector dentro del Host. Para la primera versión usaremos el [MCP Inspector oficial](https://modelcontextprotocol.io/docs/tools/inspector) como herramienta opcional para las pruebas manuales. El Host conservará el chat y su panel de trazabilidad. Se podrá reconsiderar un inspector propio si las pruebas revelan una necesidad que el oficial no cubra.

Node.js está permitido para ejecutar el inspector. El arranque de la demo y las [pruebas de arquitectura](0008-probar-la-arquitectura-con-pytest.md) mantienen sus puntos de entrada en Python y deben funcionar sin abrir el inspector.

## Autenticación del inspector en local

**Decisión aceptada.** El Inspector tiene identidad propia como aplicación de pruebas. A y B representan a los clientes bancarios ficticios cuyos permisos y productos se consultan. La sesión del Inspector es independiente de la del Host.

Desde la raíz del proyecto, el desarrollador solicita al CAS simulado una credencial temporal con `python -m dev.token --client A` o `python -m dev.token --client B`. La utilidad pide la contraseña ficticia del cliente. No usa la credencial de servicio del Host y queda fuera del paquete desplegable. La [guía manual](../fraud/Inspector.md) muestra cómo transferir la credencial al Inspector sin publicarla en la línea de comandos.

En local y test, el Gateway identifica al Inspector por la aplicación firmada en la credencial. No basta una cabecera que diga ser el Inspector. El Host sigue necesitando su credencial de servicio. OPA comprueba la aplicación tanto para descubrir como para ejecutar. Al vencer la credencial, hay que solicitar otra y reconectar.

## Comprobaciones de la demo

Con las cinco herramientas publicadas, comparar el catálogo de cada sesión con el del chat y aplicar las mismas [políticas de acceso](0006-descubrir-herramientas-y-autorizar-por-yaml.md).

- A descubre cinco herramientas. Si intenta ejecutar `create_claim` sin consentimiento vigente para los cargos elegidos, el registro se rechaza.
- B descubre cuatro herramientas. El Gateway bloquea una llamada directa a `create_claim`.
- Cada cliente consulta solo sus movimientos. Una credencial vencida se rechaza incluso si el inspector ya había consultado el catálogo.
