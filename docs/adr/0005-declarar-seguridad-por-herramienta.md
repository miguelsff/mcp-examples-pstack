# Declarar los requisitos de seguridad de cada herramienta

El transporte reconocía a `create_claim` por su nombre para exigir consentimiento. Esto obligaba a modificar código compartido al adaptar la plantilla a otro caso de uso.

Cada [definición de herramienta](../../mcp-server/src/mcp_server/shared/tool.py) declara el permiso que exige y los controles que necesita, como la [validación de titularidad](0004-validar-titularidad-con-api-de-contexto.md) o la comprobación del consentimiento. El [transporte del Server](../../mcp-server/src/mcp_server/shared/security/transport.py) aplica esos controles antes de ejecutar la lógica de negocio. Si falta un requisito o falla una comprobación obligatoria, el servidor rechaza la operación.

Las reglas que identifican los productos o los movimientos de una solicitud pertenecen al caso de uso. El componente común puede aplicar los controles sin conocer nombres de herramientas ni campos específicos de fraude.

## Consecuencias

El equipo puede incorporar otra herramienta con los mismos controles sin modificar el transporte. Si necesita un control nuevo, debe incorporarlo al componente común y probarlo. El Gateway sigue filtrando el catálogo y autorizando cada invocación.
