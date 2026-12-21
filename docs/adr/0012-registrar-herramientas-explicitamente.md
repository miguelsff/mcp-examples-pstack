# Registrar explícitamente en Python las herramientas del MCP Server

Cada equipo mantendrá una única lista en Python con las herramientas que su servidor publica. El desarrollador deberá añadir la herramienta a esa lista para exponerla por MCP. Así podrá preparar y probar una herramienta en su carpeta antes de publicarla, y el equipo podrá revisar los cambios del catálogo en un solo lugar.

El registro determina qué herramientas ofrece el servidor al Gateway. La [publicación en el Gateway local](0006-descubrir-herramientas-y-autorizar-por-yaml.md#publicación-en-el-gateway-local) habilita cada herramienta para el entorno. OPA determina qué perfiles pueden usarla.

## Versiones de una herramienta

La sección 2.5.6 del borrador pide una versión paralela cuando un cambio rompe el contrato. La plantilla adopta la convención de añadir `_v2` al nombre de la herramienta en el primer cambio incompatible y `_v3` en el siguiente. Los cambios compatibles conservan el nombre público.

Por ejemplo, hoy `get_transactions` admite consultas sin fechas. Si `date_from` pasara a ser obligatorio, se registraría `get_transactions_v2` en el mismo servidor. La original seguiría aceptando consultas sin fechas durante la migración. Cada versión tendría su propio esquema, entrada de publicación y política de acceso. Las pruebas de regresión comprobarían ambas formas de consulta.

Esta convención queda documentada para futuros cambios. La demo conserva sus cinco herramientas y sus nombres actuales.

## Cómo comprobarlo

1. Una herramienta presente en el código pero ausente del registro debe quedar fuera de `tools/list` y de `tools/call`.
2. Al registrarla, el Gateway debe descubrirla sin modificar su código. Si falta la entrada de publicación o figura `published: false`, debe ocultarla y denegar su ejecución incluso a un perfil con permiso.
3. Con `published: true` y sin política que permita el acceso, comprobar que el Gateway sigue rechazando la llamada.
4. Al autorizar un perfil de prueba, verificar que solo ese perfil puede descubrirla y que se siguen aplicando los [controles de la herramienta](0005-declarar-seguridad-por-herramienta.md).
