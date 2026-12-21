# Usar MCP Inspector como cliente externo opcional

El [ADR 0001](0001-desplegar-solo-el-mcp-server.md) proponía desarrollar un inspector dentro del Host. Para las pruebas manuales usamos el [MCP Inspector oficial](https://modelcontextprotocol.io/docs/tools/inspector) como cliente opcional. Así el Host se limita al chat y su panel de trazabilidad.

Node.js está permitido para ejecutar el Inspector. El [arranque de la demo](0015-openai-en-demo-conectada.md) y las [pruebas de arquitectura](0008-probar-la-arquitectura-con-pytest.md) funcionan sin abrir el Inspector.

## Autenticación del inspector en local

**Decisión aceptada.** El Inspector tiene identidad propia como aplicación de pruebas. A y B representan a los clientes bancarios ficticios cuyos permisos y productos se consultan. La sesión del Inspector es independiente de la del Host.

La [guía manual](../fraud/Inspector.md) ejecuta `dev.token` con el Python del Server y transfiere la credencial temporal al Inspector en memoria. La utilidad solicita la contraseña ficticia de la cuenta elegida. Es independiente de la credencial de servicio del Host y queda fuera del paquete desplegable.

En local y test, el Gateway identifica al Inspector por la aplicación firmada en la credencial. No basta una cabecera que diga ser el Inspector. El Host sigue necesitando su credencial de servicio. OPA comprueba la aplicación tanto para descubrir como para ejecutar. Al vencer la credencial, hay que solicitar otra y reconectar.

## Comprobaciones de la demo

Con las cinco herramientas publicadas, comparar el catálogo de cada sesión con el del chat y aplicar las mismas [políticas de acceso](0006-descubrir-herramientas-y-autorizar-por-yaml.md).

- A descubre cinco herramientas. Si intenta ejecutar `create_claim` sin consentimiento vigente para los cargos elegidos, el registro se rechaza.
- B descubre cuatro herramientas. El Gateway bloquea una llamada directa a `create_claim`.
- Cada cliente consulta solo sus movimientos. Una credencial vencida se rechaza incluso si el inspector ya había consultado el catálogo.
