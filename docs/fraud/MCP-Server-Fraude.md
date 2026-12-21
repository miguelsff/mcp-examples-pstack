# MCP Server de fraude por cobro duplicado

> **Diseño histórico del asesor.** La demo vigente usa [cinco herramientas y dos clientes](../../contracts/fraud/README.md#catálogo-de-clientes). El flujo siguiente solo se conserva para [pruebas de regresión](../../tests/advisor/README.md).

**UC-FRAUD-001 · Propuesta de diseño · 18 de diciembre de 2026**

Una clienta reconoce una compra de S/ 899.00 en Electro Perú y ve dos cargos en la tarjeta terminada en 4521. El asesor necesita saber si hubo dos compras o si una compra se cobró dos veces. Solo en el segundo caso puede confirmar el extorno del cargo duplicado.

## 1. Recorrido de la demo

| Momento | Qué se ve en la pantalla local | Qué ocurre en el servidor |
| --- | --- | --- |
| Consulta | La clienta dice «Compré una sola vez en Electro Perú y veo dos cobros». | `get_transactions` consulta al banco. Encuentra `MOV-1002` a las 18:25:00 y `MOV-1007` a las 18:25:08 del 11/10/2025. |
| Detección | El agente responde «Veo dos cargos de S/ 899.00 con ocho segundos de diferencia. Voy a verificar si corresponden a la misma compra». | `detect_duplicates` marca un par candidato. Todavía podrían ser dos compras legítimas. |
| Verificación | El panel del asesor muestra una compra y dos cargos. | `verify_payment` consulta al procesador simulado. Este confirma que `MOV-1002` es el original y `MOV-1007` el duplicado. |
| Resumen | El asesor lee el resultado y la operación observada. | `summarize_case` redacta el resumen con datos verificados. El texto es informativo. |
| Reclamo | El agente pregunta «¿Quieres que registre el reclamo por el segundo cargo?». La clienta acepta. | El Host registra la aceptación para ese par. `create_claim` crea `REC-0001` en estado `awaiting_confirmation`. |
| Extorno | Solo el asesor ve el botón «Confirmar extorno de S/ 899.00 · MOV-1007». | Tras el clic, el MCP Client invoca `reverse_transaction`. La API bancaria devuelve `EXT-0001` y conserva intacto el cargo original. |
| Aviso | La clienta recibe «Registramos el extorno de S/ 899.00 por el segundo cargo. Tu constancia es EXT-0001». | `notify_customer` obtiene el resultado registrado y envía un aviso por mensajería simulada. |

La PoC utiliza datos ficticios. El consentimiento para registrar el reclamo y la confirmación del extorno son dos acciones distintas. El asesor es el único rol interno.

### Límite entre el frontend y el Server

La pantalla forma parte de `mcp-host`. El navegador usa HTML, CSS y JavaScript nativo y solo llama a las rutas HTTP del Host. El chat y el panel del asesor se alimentan de respuestas distintas. El Host mantiene la sesión, valida los permisos y presenta los resultados de las herramientas.

Al confirmar, la pantalla llama a `POST /api/advisor/claims/{claim_id}/confirm`. El Host pide la autorización privada y su cliente MCP envía `reverse_transaction` al Gateway. La consulta del panel lee el estado de la atención en el Host. Ninguna ruta web añade una herramienta MCP.

## 2. Un catálogo de siete herramientas

El servidor Python con FastMCP expone `http://127.0.0.1:8200/mcp`. Las herramientas se agrupan por caso de uso dentro del mismo proceso. El Host decide el orden de las llamadas y presenta las opciones al usuario.

| Herramienta | Entrada pública | Salida principal | Ejecución |
| --- | --- | --- | --- |
| `get_transactions` | `date_from?`, `date_to?` | `transactions[]` | API bancaria |
| `detect_duplicates` | `transactions[]` | `candidates[]` con par y motivos | Función pura en Python |
| `verify_payment` | `pair` | `verdict`, `verification_id?` | API del procesador |
| `summarize_case` | `pair`, `verification_id?` | `summary`, `source` | Cliente LLM o plantilla |
| `create_claim` | `pair`, `verification_id?`, `summary?` | `claim_id`, `status` | API bancaria |
| `reverse_transaction` | `claim_id` | `reversal_id`, `amount`, `currency` | API bancaria |
| `notify_customer` | `claim_id` | `notification_id`, `status` | API de mensajería |

El signo `?` indica un campo opcional. Se rechazan campos adicionales. Los contratos de cada herramienta generan el catálogo de `tools/list`.

### Datos que cruzan el límite MCP

- **Movimiento.** Se usan `transaction_id`, `card_id` opaco, `merchant_id`, `merchant_name`, `amount`, `currency`, `posted_at` y `status`. Ejemplos de valores son `CARD-0001`, `"-899.00"`, `PEN`, `2025-10-11T18:25:08-05:00` y `posted`. El abono se expresa como `"899.00"`. Los importes se procesan como decimales.
- **Par.** `{"original_id":"MOV-1002","disputed_id":"MOV-1007"}`. Los identificadores deben ser distintos. El banco contrasta ambos con la atención y la evidencia del procesador antes de aceptar cuál es el duplicado.
- **Candidato.** Dos cargos contabilizados de la misma tarjeta, comercio, importe y moneda separados por hasta 60 segundos. La ventana es una propuesta configurable para esta demo. El cálculo opera en memoria sobre la lista recibida y explica la coincidencia. Ninguna escritura depende de que el modelo entregue una lista auténtica.
- **Verificación.** El procesador simulado identifica la compra de origen. Devuelve `confirmed` si hay dos cargos de esa compra, `distinct` si son compras diferentes e `inconclusive` si faltan datos. El banco valida el identificador de evidencia con el procesador para el par exacto. La caída del servicio deja la verificación pendiente.
- **Resumen.** El servidor contrasta los hechos con la API y solo facilita al proveedor los datos mínimos. El campo `source` identifica el origen real del texto. Sus valores son `mock`, `ollama`, `foundry` o `template`. Si la generación falla o entrega datos inconsistentes, el handler usa una plantilla local. El resumen nunca decide el estado del reclamo.
- **Aviso.** El servidor toma el destinatario y el resultado de la API bancaria. El agente no puede indicar otro teléfono ni redactar una constancia de extorno. Si el reclamo sigue pendiente, el aviso comunica solo ese estado.

### Anotaciones MCP en los perfiles local y test

| Herramienta | readOnlyHint | destructiveHint | idempotentHint | openWorldHint |
| --- | :---: | :---: | :---: | :---: |
| `get_transactions` | true | — | — | false |
| `detect_duplicates` | true | — | — | false |
| `verify_payment` | true | — | — | true |
| `summarize_case` | true | — | — | false |
| `create_claim` | false | false | true | false |
| `reverse_transaction` | false | true | true | false |
| `notify_customer` | false | false | false | true |

El guion indica que se omite la anotación porque solo aplica a escrituras. El extorno modifica el estado financiero simulado. Crear un reclamo agrega un registro. Enviar dos veces un aviso puede producir dos mensajes.

Para la demo, `openWorldHint` representa la interacción con terceros simulados de pagos y mensajería. En local y test, las llamadas permanecen en la misma máquina. Las anotaciones describen efectos y el servidor comprueba los permisos en cada llamada.

**Proveedor externo.** Si el Server usa Foundry fuera del entorno local, proponemos anunciar `openWorldHint=true` para `summarize_case`. La decisión refleja el límite de confianza elegido para la PoC. El Server calcula la anotación al registrar la herramienta. Si solo cambia el proveedor del Host, el catálogo del Server permanece igual. El cliente vuelve a consultar el catálogo tras el reinicio.

## 3. Cómo se protege el extorno

1. El Gateway consulta a OPA y se identifica ante el servidor. El servidor valida el token destinado al MCP Server, el asesor, los permisos y la atención asignada. El contexto de atención identifica al cliente y la tarjeta incluso antes de que exista un reclamo.
2. `tools/list` muestra las herramientas autorizadas. En `tools/call` se vuelven a comprobar los permisos sobre la operación concreta. El servidor obtiene del CAS simulado un token delegado para cada API de destino. El modelo nunca suministra la identidad, los permisos ni las credenciales.
3. El Host guarda la aceptación de la clienta, vinculada al par de operaciones, fuera de los argumentos de la herramienta. La API bancaria comprueba esa aceptación en el contexto delegado y evita reclamos duplicados por cliente y par de identificadores, incluso si llegan en orden inverso.
4. Al confirmar en el panel privado, el Host obtiene del CAS una autorización de corta duración vinculada al asesor, reclamo, movimiento, importe y moneda. La llamada pública contiene únicamente `{"claim_id":"REC-0001"}`. No se admite un parámetro `approved` ni un importe elegido por el agente.
5. La API bancaria valida la asignación y busca una constancia previa. Para un extorno nuevo exige evidencia vigente, estado habilitado y autorización coincidente. En una sola operación protegida por movimiento, registra el abono, consume la autorización, guarda la constancia y cambia el estado a `reversed`.
6. Si se pierde la respuesta, el servidor consulta al banco por el reclamo. Una sesión autorizada recupera la misma constancia sin repetir el abono. El aviso tiene estado independiente. Si el envío queda incierto, se verifica antes de solicitar otro.

### Resultados del reclamo

| Evidencia o acción | Estado | Respuesta del sistema |
| --- | --- | --- |
| Falta evidencia o el procesador no responde | `pending_review` | Registrar el reclamo con consentimiento y dejarlo en revisión. |
| Se confirman compras distintas | `resolved_no_duplicate` | Explicar el resultado. Si existe reclamo, cerrarlo sin extorno. |
| Se confirma duplicidad y ya existe reclamo | `awaiting_confirmation` | Mostrar al asesor el cargo y el importe que puede confirmar. |
| El asesor no confirma o el permiso vence | `awaiting_confirmation` | Conservar el reclamo sin abonar. |
| El banco registra el abono | `reversed` | Devolver la constancia y habilitar el aviso de extorno. |

Para reanudar una revisión, se repite `verify_payment` y se presenta la evidencia mediante `create_claim` para el mismo par. La API agrega la evidencia al reclamo pendiente, conserva su identificador y deriva el nuevo estado. Una repetición idéntica no cambia el resultado. Un reclamo ya extornado conserva su estado final.

## 4. Organización por funcionalidad

| Ruta propuesta dentro de `mcp-server/src/mcp_server/` | Responsabilidad |
| --- | --- |
| `server.py` | Configurar FastMCP y registrar las siete herramientas. |
| `features/<tool_name>/tool.py` | Publicar la herramienta, su descripción y las anotaciones. |
| `features/<tool_name>/schemas.py` | Definir las entradas, salidas y validaciones de esa herramienta. |
| `features/<tool_name>/handler.py` | Ejecutar la operación o invocar los clientes que necesita. |
| `shared/security/` | Validar el contexto de la solicitud y gestionar la delegación con CAS. |
| `features/detect_duplicates/rules.py` | Comparar cargos con la regla determinista y la ventana configurada. |
| `features/summarize_case/prompt.md` | Indicar al modelo cómo redactar hechos verificados. |
| `shared/clients/` | Contener `bank_client.py`, `payment_client.py` y `notification_client.py`. |
| `shared/models/transaction.py` | Definir los tipos compartidos `Transaction` y `TransactionPair`. |
| `shared/llm/client.py` | Definir la interfaz `LLMClient` mediante un protocolo de Python. |
| `shared/llm/factory.py` | Seleccionar el proveedor una vez al iniciar el proceso. |
| `shared/llm/providers/` | Aislar `mock_client.py`, `ollama_client.py` y `foundry_client.py`. |
| `settings.py` | Cargar el perfil mediante Pydantic Settings y comprobar los destinos. |

Cada nombre del catálogo corresponde a una carpeta en inglés. Por ejemplo, `features/reverse_transaction/` contiene juntos el contrato y el flujo del extorno. El MCP Server no guarda saldos ni reclamos. Los servicios simulados comparten el proceso local del puerto 8300 y la API bancaria conserva los datos en memoria. La garantía de un solo abono dura mientras ese proceso sigue activo. Reiniciarlo restablece los datos iniciales.

### Bibliotecas del MCP Server

La base propuesta usa Python 3.13 y un entorno propio administrado con `uv`. Las versiones elegidas son referencias para preparar el archivo `pyproject.toml` al implementar.

| Dependencia | Dónde se utiliza |
| --- | --- |
| `fastmcp==3.4.5` | `server.py` y `tool.py` registran las siete herramientas y exponen Streamable HTTP. |
| `pydantic==2.13.4` | `schemas.py` y `shared/models/` definen los modelos y rechazan entradas inválidas. |
| `pydantic-settings[yaml]==2.16.3` | `settings.py` aplica las fuentes por perfil. |
| `httpx==0.28.1` | Los clientes asíncronos llaman a CAS, banco, procesador, mensajería y Ollama. |
| `PyJWT[crypto]==2.15.1` | `shared/security/` valida las credenciales del recurso MCP. |
| `openai` y `azure-identity` | Grupo opcional para `foundry_client.py` con un despliegue compatible y autenticación de Microsoft Entra ID. |
| `pytest` y `pytest-asyncio` | Pruebas de desarrollo. Se simulan respuestas HTTP con `httpx.MockTransport`. |

El par probado en memoria fue `fastmcp==3.4.5` y `mcp==1.30.0`. El segundo se resuelve como dependencia transitiva. La familia seleccionada requiere `mcp>=1.24.0,<2`. La prueba cubrió la conexión interna y el descubrimiento vacío. El tráfico HTTP y el catálogo de la PoC quedan por probar al implementar.

Los módulos `decimal`, `datetime` y `logging` pertenecen a Python. El banco simulado mantiene el bloqueo para evitar extornos duplicados. El Server no almacena saldos ni sirve páginas web.

## 5. Proveedores y configuración del Server

En `mcp-server/config/` se encuentran `application.yaml` y los archivos `application-local.yaml`, `application-test.yaml` y `application-prod.yaml`. El Server selecciona uno de los tres perfiles mediante `APP_PROFILE`. Si falta, propone `local`. Se rechaza cualquier perfil desconocido.

La prioridad es entorno del proceso, YAML del perfil elegido, YAML base y valores predeterminados. `settings.py` usa el prefijo `SERVER_` y el separador `__` para las claves anidadas. Las credenciales se mantienen fuera de los archivos. La guía general contiene los cuatro ejemplos completos del Server.

| Perfil o cambio | Selección | Resultado esperado |
| --- | --- | --- |
| `local` | `llm.provider=ollama` | Usa el modelo local. Si falla o está apagado, responde con `source=template`. |
| `local` con `SERVER_LLM__PROVIDER=mock` | Simulador explícito | Devuelve `source=mock` sin cambiar el Host ni llamar al modelo local. |
| `test` | `llm.provider=mock` | Permite fijar la salida y comprobar el contrato sin internet. |
| `prod` propuesto | `llm.provider=foundry` | Requiere un destino autorizado, despliegue, identidad y APIs configuradas. La demo local bloquea este destino. |

El punto de entrada inyecta el cliente seleccionado en el handler de `summarize_case`. El handler prepara el texto con `prompt.md`, valida la respuesta y conserva el origen del resultado. Los datos contables proceden del banco. Cambiar el proveedor conserva las entradas y salidas de la herramienta.

**Ejemplo de respuesta local sin modelo disponible**

```json
{
  "summary": "El procesador confirmó dos cargos de S/ 899.00 para una sola compra. El segundo cargo requiere revisión del asesor.",
  "source": "template"
}
```

El Server puede añadir identificadores a la vista privada después de redactar el resumen. El proveedor no recibe la credencial, la autorización del extorno ni el número completo de tarjeta.

### Ejecución nativa y permisos

El Server se inicia con Python y uv sobre 127.0.0.1:8200 en los perfiles local y test. Se excluyen Docker y Compose en todas las pruebas locales. Las imágenes Docker se construirán únicamente en CI remota para un futuro despliegue en la nube.

El lanzador de la demo selecciona `SERVER_LLM__PROVIDER=mock`. El YAML local conserva la selección opcional de Ollama. El Server registra siete herramientas. Para A01 se proponen seis visibles en la sesión ordinaria y el extorno se reserva a la autorización específica del panel.

El JWT del recurso MCP se valida también en el Server. Para las APIs, CAS emite tokens de audiencia distinta y duración máxima de 30 segundos. El Server no reenvía el JWT de ingreso al banco. Si no se puede verificar identidad o política, se detiene la operación.

## 6. Criterios de aceptación propuestos

- La demo con el simulador devuelve `source=mock`. Si se selecciona Ollama y este no responde, devuelve `source=template`.
- Cambiar el proveedor del Server deja intacto el agente. Un perfil local configurado con Foundry debe fallar antes de iniciar.
- Dos cargos iguales de compras distintas nunca generan un extorno. Una verificación inconclusa deja el reclamo en revisión.
- Si la clienta no acepta abrir el reclamo, no se crea un registro.
- Un mensaje de chat que diga «aprobado», una autorización de otro reclamo o una operación de otra atención no permiten abonar.
- Dos solicitudes simultáneas para `MOV-1007` producen un solo abono de S/ 899.00 y una única constancia. `MOV-1002` permanece intacto.
- Si se pierde la respuesta del banco, la consulta recupera `EXT-0001`. Si falla la mensajería, el extorno sigue registrado.

## Referencias

El marco de integración parte del apartado 2.4.1 del documento de arquitectura compartido, páginas 13 a 15. Las reglas de detección, identificadores y controles de la demo son propuestas con datos ficticios.

- [FastMCP 3.4.5 · Distribución](https://pypi.org/project/fastmcp/3.4.5/)
- [HTTPX · Cliente asíncrono](https://www.python-httpx.org/async/)
- [PyJWT · Verificación de credenciales](https://pyjwt.readthedocs.io/en/stable/usage.html)
- [Pydantic Settings · Fuentes de configuración](https://docs.pydantic.dev/latest/concepts/pydantic_settings/)
- [MCP · Anotaciones de herramientas](https://modelcontextprotocol.io/specification/2025-11-25/schema#toolannotations)
- [MCP · Autorización](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization)
- [FastMCP · Autorización de herramientas](https://gofastmcp.com/docs/servers/authorization)
