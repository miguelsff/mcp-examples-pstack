# Separar la clasificación de la herramienta en Python de las políticas de acceso en YAML

**Decisión aceptada.** El apartado 2.5.1 de ARQ_REF_A1 especifica la información de clasificación. La plantilla distribuye esa información según quién la mantiene y qué cambia entre ambientes.

| Ubicación | Responsable | Qué define |
| --- | --- | --- |
| `tool.py` de cada herramienta | Equipo del MCP Server | Tipo de operación, permiso requerido (`scope`), sensibilidad, criticidad y exigencia de consentimiento. |
| YAML del Gateway local | Arquitectura o Seguridad | Publicación de la herramienta en el ambiente de prueba. |
| YAML del simulador de OPA | Arquitectura o Seguridad | Roles, aplicaciones consumidoras y ambientes autorizados para usarla. |

La herramienta declara qué permiso exige. Las políticas determinan quién puede usarla y en qué contexto. El [Gateway](0006-descubrir-herramientas-y-autorizar-por-yaml.md) comprueba publicación y autorización al listar y ejecutar. El [MCP Server](0005-declarar-seguridad-por-herramienta.md) comprueba el permiso del solicitante y aplica los controles de titularidad y consentimiento que correspondan.

## Ejemplo de la demo

El código actual ya declara el permiso requerido y la anotación `readOnlyHint`. La clasificación interna describe la operación y sus riesgos. Las anotaciones MCP describen el comportamiento observable de la herramienta.

| Dato | [get_transactions](../../mcp-server/src/mcp_server/features/get_transactions/tool.py) | [create_claim](../../mcp-server/src/mcp_server/features/create_claim/tool.py) |
| --- | --- | --- |
| Qué hace | Consulta movimientos | Registra el reclamo o devuelve su identificador si ya existe para el mismo par |
| Permiso declarado hoy | `transactions:read` | `claims:create` |
| Tipo de operación | Lectura | Escritura |
| Sensibilidad de los datos | Restringida (`restricted`) | Restringida (`restricted`) |
| Criticidad de la operación | Media | Alta |
| Consentimiento explícito para registrar el reclamo | No aplica | Obligatorio para los dos cargos seleccionados |

Los niveles son ejemplos de la demo. La sensibilidad indica qué datos se exponen. La criticidad refleja el impacto de una operación incorrecta. Queda por validar con el catálogo corporativo el equipo responsable, el dominio de servicio BIAN y los valores oficiales de clasificación.

## Cómo comprobar la separación

1. Con las cinco herramientas publicadas, A descubre `create_claim` y B solo ve las cuatro consultas. Comprobar que `tools/list` conserva las anotaciones públicas y omite la clasificación interna.
2. Mantener la publicación y retirar el acceso de A a `create_claim` solo en el YAML de OPA. Una vez aplicada la política, verificar que desaparece de su catálogo y el Gateway bloquea la invocación directa sin redesplegar el servidor.
3. Restaurar la política. A vuelve a ver la herramienta. Si falta el consentimiento para los dos cargos, comprobar que no se registra el reclamo.
