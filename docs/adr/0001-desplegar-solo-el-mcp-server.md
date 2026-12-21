# Desplegar únicamente el MCP Server

Cada equipo copia el proyecto completo y puede modificar cualquiera de sus componentes para probar su caso de uso sin Docker, conexión a internet ni una suscripción a Foundry durante la ejecución local. El Host, el Gateway y los simuladores del repositorio pertenecen al entorno local de pruebas. Solo el MCP Server adaptado se despliega en desarrollo, calidad y producción.

## Disponibilidad y estado

La demo ejecuta una sola instancia del MCP Server, sin balanceador local. Las herramientas deben poder atender una solicitud válida sin depender de información que una instancia haya guardado en memoria durante una llamada anterior. En UC-FRAUD-001, la API bancaria conserva los reclamos y la [API de contexto](0004-validar-titularidad-con-api-de-contexto.md) permite comprobar la titularidad. Los simuladores locales pueden conservar esos datos en memoria.

La redundancia y el escalado se verifican en el ambiente corporativo. La [matriz de cumplimiento](../Matriz-de-cumplimiento-MCP.md#alcance-de-la-validación-local) distingue esa evidencia de las pruebas locales.

## Consecuencias

- El equipo puede descargar las bibliotecas durante la instalación. Una vez instaladas, la demo debe arrancar y funcionar sin internet.
- El proyecto debe incluir un simulador de Foundry en `mocks`. Así, el desarrollador puede probar la integración local sin esperar la aprobación de su solicitud de acceso. El simulador queda fuera del paquete desplegable.
- El servidor debe poder empaquetarse sin incluir el Host, el Gateway ni los simuladores locales. Los servicios que necesite en cada ambiente se configuran por separado.
- `demo.sh` solo coordina la demo y la depuración en el perfil `local`. El MCP Server desplegado se inicia directamente con sus YAML del ambiente y las credenciales que recibe del entorno. El script y los PEM de prueba quedan fuera de la entrega. [Arranque del Server desplegado](../../mcp-server/README.md#arrancar-el-server-desplegado)
- El entorno de pruebas debe poder descubrir e invocar las herramientas autorizadas de otros casos de uso sin exigir cambios en el código del Host o del Gateway por cada herramienta nueva. El equipo puede adaptar esos componentes cuando sus pruebas lo requieran.
- El Host local ofrece un chat con un panel de trazabilidad. El [ADR 0009](0009-usar-mcp-inspector-externo.md) sustituye la propuesta de integrar un inspector en el Host por el uso opcional de MCP Inspector como cliente externo.
- Todas las invocaciones pasan por el Gateway y respetan los permisos de la sesión. En la demo de fraude, registrar el reclamo exige consentimiento. El recorrido termina al registrar el reclamo y no incluye la devolución del cargo.
- UC-FRAUD-001 es la demo inicial. Sus reglas pertenecen al ejemplo y deben poder sustituirse sin reescribir la base de la plantilla.

Así, cada equipo puede probar el recorrido completo sin asumir la operación del entorno de demostración en los ambientes corporativos.
