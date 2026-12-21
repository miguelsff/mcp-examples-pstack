# Matriz de cumplimiento de la plantilla MCP

**Revisión del 20 de diciembre de 2026.** Primera evaluación de cinco controles del borrador *ARQ_REF_A1 — AI Gateway para el consumo seguro de MCP Servers*. La referencia principal es la sección 2.4.2, sobre agentes de servicio al cliente BCP. Las secciones 2.5.1 a 2.5.5 y 2.5.8 detallan los flujos.

**Resultado.** Los cinco controles tienen evidencia parcial. El código actual autentica a un asesor y utiliza siete herramientas. El [alcance acordado para UC-FRAUD-001](fraud/Arquitectura-MCP-Fraude.md) contempla dos clientes ficticios y cinco herramientas. Las pruebas actuales cubren el diseño inicial. Queda pendiente validar el recorrido del cliente y las integraciones corporativas.

## Controles y evidencias

| Control y referencia | Componente responsable | Evidencia local actual | Qué falta comprobar en la plantilla |
| --- | --- | --- | --- |
| Autenticación JWT · §2.4.2 y §2.5.2 | Servicio de autorización, Gateway y MCP Server | El [CAS simulado](../mocks/cas/__init__.py) emite tokens de asesor. El [Gateway](../mcp-gateway/src/mcp_gateway/shared/security.py) y el [servidor](../mcp-server/src/mcp_server/shared/security/identity.py) verifican firma, emisor, audiencia y vigencia. | Iniciar sesión como A o B. Verificar que ambos componentes rechazan tokens vencidos, alterados o destinados a otro servicio antes de ejecutar una herramienta. |
| Autorización por herramienta · §2.4.2 y §§2.5.1, 2.5.3 y 2.5.4 | Gateway, OPA y MCP Server | El Gateway [filtra el catálogo](../mcp-gateway/src/mcp_gateway/features/list_tools.py) y [autoriza cada llamada](../mcp-gateway/src/mcp_gateway/features/call_tool.py). El [servidor](../mcp-server/src/mcp_server/shared/tool.py) también comprueba permisos. El [simulador de OPA](../mocks/opa/__init__.py) usa reglas en Python. | Validar el [catálogo dinámico y las políticas YAML](adr/0006-descubrir-herramientas-y-autorizar-por-yaml.md). A debe ver cinco herramientas y B cuatro. Una llamada directa de B a `create_claim` debe bloquearse en el Gateway. Para A, comprobar además el consentimiento. |
| Canje de tokens · §2.4.2 y §2.5.8 | Host, servicio de autorización y MCP Server | El [Host](../mcp-host/src/mcp_host/shared/mcp_client/client.py) presenta el token de sesión. El [servidor](../mcp-server/src/mcp_server/shared/security/cas.py) ya solicita un token delegado al CAS simulado para acceder a la API de destino. | Incorporar el primer canje del canal al MCP Server. Probar los [dos canjes](adr/0003-identidad-del-cliente-y-doble-canje.md) con el mismo cliente y con audiencia y permisos específicos en cada salto. |
| Contexto de seguridad · §2.4.2 | MCP Server y API de contexto | El [banco simulado](../mocks/bank/__init__.py) restringe movimientos según la tarjeta asignada a la atención del asesor. | Integrar la [API de contexto simulada en memoria](adr/0004-validar-titularidad-con-api-de-contexto.md). Comprobar que el servidor usa la identidad autenticada y rechaza un movimiento de B en una solicitud de A, incluso cuando ambos pueden invocar la herramienta. |
| Trazabilidad · §§2.5.1, 2.5.4 y 2.5.5 | Host, Gateway, OPA, MCP Server y servicios de negocio | El [transporte del servidor](../mcp-server/src/mcp_server/shared/security/transport.py) genera un identificador local y registra operación, resultado y duración. Hay pruebas que comprueban que determinados secretos quedan fuera de los registros. | Correlacionar los pasos de una misma solicitud. Verificar en el panel del chat una consulta permitida y una denegada. Al denegar en el Gateway, comprobar que la petición no llegó al servidor. Revisar que la traza omita tokens y datos sensibles. |

## Pruebas ejecutadas

El 20 de diciembre de 2026 pasaron **133 pruebas** de los ocho archivos indicados. Para reproducir cada fila, abrir la carpeta del componente y usar su entorno de Python con las dependencias instaladas.

| Carpeta | Comando | Pruebas aprobadas |
| --- | --- | ---: |
| [mcp-host](../mcp-host/) | `python -m pytest -q tests/shared/test_cas.py tests/shared/test_mcp_client.py` | 23 |
| [mcp-gateway](../mcp-gateway/) | `python -m pytest -q tests/integration/test_gateway.py tests/features/test_permissions.py` | 60 |
| [mcp-server](../mcp-server/) | `python -m pytest -q tests/integration/test_authorization.py tests/integration/test_tools.py` | 35 |
| [mocks](../mocks/) | `python -m pytest -q tests/test_authorization.py tests/test_ledger.py` | 15 |

La [suite reutilizable de arquitectura](adr/0008-probar-la-arquitectura-con-pytest.md) sigue pendiente. Al incorporar cada prueba, vincularla con el control correspondiente y distinguir el resultado automático de la revisión visual o manual.

## Reutilización de la plantilla

**Pendiente de implementación.** La [prueba de reutilización](adr/0008-probar-la-arquitectura-con-pytest.md#prueba-de-reutilización-de-la-plantilla) verificará que el servidor arranca con una sola herramienta de cálculo y conserva la autenticación y la autorización al retirar el ejemplo de fraude. Es un criterio del proyecto y se contabilizará por separado de los controles del borrador.

## Alcance de la validación local

El entorno local simula al proveedor de identidad, las políticas del Gateway y los servicios bancarios. Las pruebas con datos ficticios permiten comprobar el comportamiento esperado de la plantilla. Para acreditar la configuración de los servicios corporativos harán falta evidencias del ambiente correspondiente.

**MCP Inspector.** Falta implementar y verificar el [acceso temporal independiente del Host](adr/0009-usar-mcp-inspector-externo.md#autenticación-del-inspector-en-local). Comparar los catálogos de A y B con los del chat y comprobar el rechazo por credencial vencida, falta de permiso o ausencia de consentimiento.

**Disponibilidad y escalabilidad (§2.6).** La [demo con una instancia](adr/0001-desplegar-solo-el-mcp-server.md#disponibilidad-y-estado) permite revisar que las herramientas no dependan de estado de negocio almacenado en el proceso. Queda pendiente comprobar en el ambiente corporativo que el servicio sigue atendiendo solicitudes al retirar una réplica y que puede aumentar su capacidad al añadir réplicas.

**Clasificación (§2.5.1).** Se acordó [declarar las características de cada herramienta en Python y las políticas de acceso en YAML](adr/0010-declarar-metadatos-en-python.md). Falta verificar que un cambio de política por rol, aplicación o ambiente surte efecto sin redesplegar el MCP Server, que el consentimiento sigue siendo obligatorio para registrar un reclamo y que `tools/list` omite la clasificación interna. Los valores corporativos y su correspondencia con el catálogo interno siguen pendientes de validación.

**Publicación (§2.5.6).** Queda pendiente probar la [publicación por YAML](adr/0006-descubrir-herramientas-y-autorizar-por-yaml.md#publicación-en-el-gateway-local). Mantener el permiso de A y deshabilitar `create_claim`. Verificar que desaparece del catálogo y que una llamada directa se bloquea en el Gateway. Las aprobaciones y la configuración real de APIM requieren evidencia corporativa.

**Modificación (§2.5.6).** La [convención de versiones paralelas](adr/0012-registrar-herramientas-explicitamente.md#versiones-de-una-herramienta) está documentada. Cuando exista un cambio incompatible, comprobar que los clientes actuales siguen usando el contrato original y que la versión nueva aplica su esquema y sus permisos.

**Retiro (§2.5.6).** Queda pendiente decidir entre un procedimiento manual y la automatización por fechas en YAML. La propuesta manual consiste en marcar la versión como obsoleta, avisar a los consumidores de la fecha de retiro, cerrar el acceso a nuevos consumidores y supervisar la migración. En la fecha acordada, retirar la herramienta del catálogo, bloquear las llamadas en el Gateway y OPA, deshabilitarla en el MCP Server, archivar las evidencias y actualizar el catálogo corporativo.

La sección 2.5.7 sobre resiliencia queda pendiente de verificación. Comprobar los tiempos de espera por dependencia, la clasificación y el registro de errores. Verificar también la decisión de la plantilla de realizar [un solo intento por llamada](adr/0014-centralizar-excepciones-en-el-mcp-server.md#un-intento-por-llamada-a-una-dependencia).

Al ampliar la matriz, revisar también la gestión del ciclo de vida de las herramientas y los controles de datos sensibles. Mantener visible cualquier requisito pendiente al actualizar el borrador.
