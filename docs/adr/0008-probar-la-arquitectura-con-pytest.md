# Verificar los lineamientos reutilizables con pytest

Cada equipo debe poder comprobar los controles comunes del MCP Server al sustituir la demo de fraude por su propio caso de uso. El proyecto incluirá pruebas de arquitectura en Python con pytest que podrán ejecutarse sin scripts de PowerShell ni de Bash.

El comando previsto desde la raíz del repositorio, con las dependencias instaladas en el entorno de Python activo, es `python -m pytest tests/architecture`. Las pruebas se ejecutarán contra el [entorno local](0001-desplegar-solo-el-mcp-server.md) sin requerir internet, Docker ni credenciales de Foundry.

## Qué adapta cada equipo

Las pruebas comunes comprobarán comportamientos como rechazar un token vencido, filtrar el catálogo por permisos y denegar la invocación directa de una herramienta prohibida. Cada equipo aportará las herramientas, los argumentos de prueba y el resultado esperado para cada perfil. Las expectativas se definirán por separado de la política que se está probando.

Las reglas de negocio, como la detección de un cobro duplicado, tendrán sus propias pruebas. Los resultados de pytest solo acreditan los controles y escenarios ejecutados. Los lineamientos que exijan revisión manual se identificarán por separado.

## Prueba de reutilización de la plantilla

La suite incluirá una prueba de [independencia de las dependencias de fraude](0013-inicializar-dependencias-por-herramienta.md). En un entorno aislado, pytest sustituirá el catálogo de la demo por una única herramienta determinística de cálculo, definida exclusivamente en las pruebas. El servidor utilizará su mecanismo habitual de [registro explícito](0012-registrar-herramientas-explicitamente.md).

| Comprobación | Resultado esperado |
| --- | --- |
| Arranque | El servidor arranca con la configuración común de transporte y seguridad, sin módulos, parámetros ni prompts de fraude, sin API bancaria y sin proveedor de modelos. |
| Autenticación | El servidor rechaza una solicitud sin credenciales válidas. |
| Autorización | Una sesión sin permiso no descubre la herramienta ni puede ejecutarla mediante una llamada directa. |
| Descubrimiento | Una sesión autorizada obtiene únicamente la herramienta de cálculo en `tools/list`. |
| Ejecución | Una llamada autorizada a `tools/call` devuelve el resultado esperado del cálculo. |

La herramienta de prueba quedará fuera del catálogo de la demo y del paquete desplegable. Esta prueba deberá seguir funcionando cuando otro equipo sustituya el ejemplo de fraude.
