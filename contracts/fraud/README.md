# Contrato de fraude UC-FRAUD-001

`tools.v1.json` describe las cinco herramientas de la demo. `examples.v1.json` contiene datos ficticios de dos clientes y llamadas válidas para los tres veredictos. `http.v1.json` fija las rutas, permisos, controles y errores. Las pruebas usan estos archivos como referencia de conformidad. El Server construye su catálogo a partir de las herramientas registradas en Python.

## Datos y estados

- El importe de un cargo es un decimal negativo representado como texto, por ejemplo `"-899.00"`. `posted_at` incluye el huso horario.
- Se rechazan fechas invertidas y pares con el mismo identificador en ambas posiciones. El banco deduplica por cliente y los dos identificadores, independientemente del orden recibido. La evidencia del procesador determina cuál es el original.
- La detección usa cargos contabilizados de la misma tarjeta, comercio, importe y moneda. La ventana local y de test es de 60 segundos, inclusive. La detección es informativa.
- El banco verifica la evidencia para el par exacto y deriva el estado. El resumen se puede adjuntar al reclamo y solo cumple una función informativa.

En la demo de clientes, el banco solo registra un par con duplicidad confirmada. Si se adjunta una referencia, debe corresponder a esa evidencia. El identificador `REC-` seguido de dígitos acredita el registro, no una devolución. El chat muestra que el reclamo sigue en revisión y termina ahí. El único estado de éxito es `awaiting_confirmation`: el reclamo quedó registrado y la resolución está pendiente.

## Catálogo de clientes

| Herramienta | A | B | Efecto |
| --- | --- | --- | --- |
| `get_transactions` | Sí | Sí | Consulta al banco los movimientos autorizados. |
| `detect_duplicates` | Sí | Sí | Compara los movimientos en Python, sin salir del proceso. |
| `verify_payment` | Sí | Sí | Verifica el par con el procesador externo. |
| `summarize_case` | Sí | Sí | Usa un modelo y puede volver a consultar al procesador externo. |
| `create_claim` | Con consentimiento | No | Registra la solicitud sin eliminar datos. Repetir el mismo par, aun en orden inverso, conserva el identificador. |

El [registro de Python](../../mcp-server/src/mcp_server/registry.py) declara las cinco herramientas. `tools/list` publica nombre, título, descripción, esquemas y anotaciones. Las cuatro lecturas tienen `readOnlyHint: true`; el pago y el resumen tienen `openWorldHint: true` por su posible interacción con terceros. El banco forma parte del entorno controlado. La escritura declara `destructiveHint: false` e `idempotentHint: true`. Ninguna anotación concede acceso.

Cada `tool.py` conserva en Python la operación, sensibilidad, criticidad, permiso y controles. No se envían en el catálogo. La [matriz HTTP](http.v1.json) sirve a las pruebas de integración, no se publica mediante MCP.

Para suspender la escritura sin reiniciar el Server, cambia solo `create_claim.published` a `false` en [publication.yaml](../../mcp-gateway/config/publication.yaml), bajo `tools`. Ambos clientes verán cuatro lecturas. Al restaurar `true`, A necesita además permiso y una regla aplicable en [access.yaml](../../mocks/opa/access.yaml). Sin ella, el Gateway sigue ocultando y bloqueando el registro aunque A conozca su nombre.

Con el entorno del Server preparado, ejecuta desde la raíz:

```text
./mcp-server/.venv/Scripts/python.exe -m pytest -q -c mcp-server/pyproject.toml tests/architecture tests/fraud/test_customer_catalog.py
```

La [prueba de clientes](../../tests/fraud/test_customer_catalog.py) usa copias temporales de ambos YAML. Comprueba la revocación y restauración en las mismas sesiones y observa los POST recibidos por el Server para detectar un reenvío indebido.

## Identidad y autorizaciones

- Cada enlace interno usa su propia credencial en `X-Service-Authorization`. En la demo y el modo `dev`, el lanzador entrega un valor de prueba fijo a ambos procesos del enlace. En los arranques independientes, el entorno suministra una credencial aleatoria por enlace. El destino deriva la identidad del servicio de esa credencial. El proxy retira las cabeceras internas de la solicitud entrante y construye las salientes para el siguiente salto. Las credenciales y referencias internas se excluyen de las vistas, mensajes del modelo y registros.
- CAS firma con RS256. La clave privada permanece en el simulador. En la demo y en `dev`, el lanzador entrega la [clave pública de prueba](../../docs/fraud/Demo-local.md#claves-de-prueba-del-cas) al Gateway y al Server. En arranques independientes, configura esa clave en ambos procesos. Ambos fijan el algoritmo, el emisor y la audiencia mediante configuración confiable. Ignoran las URL del encabezado JWT al elegir la clave. El emisor local predeterminado es `http://127.0.0.1:8300/cas`.
  - Ambos comprueban el sujeto, el propósito, los permisos, `sid`, `jti`, la vigencia y la sesión activa.
  - También comprueban el rol de sesión: `customer_claims` para A y `customer_read` para B.
- El navegador recibe `customer_id`, `csrf_token` y una cookie opaca en `POST /api/session`. El Host autentica al cliente en `POST /cas/login`. Canjea el Bearer del canal en `POST /cas/exchange/mcp` con credencial de servicio y cuerpo vacío. El JWT de canal solo sirve para el canje. OPA determina los permisos del JWT MCP. El Host conserva el JWT canjeado durante un máximo de 15 minutos.
- Toda llamada MCP usa `Authorization: Bearer <JWT>`. El Gateway y el Server validan la audiencia configurada, por defecto `http://127.0.0.1:8100/tools`. Comprueban que `X-Attention-Id` corresponda a la sesión y a la asignación actual. El Server exige la identidad del Gateway. El identificador del transporte queda ligado al cliente, la sesión y la atención.
- El [Inspector local](../../docs/fraud/Inspector.md) tiene una sesión propia. `POST /cas/inspector` verifica `username` y `password` de prueba (`customer_password`) y emite una credencial MCP de hasta 120 segundos. La aplicación firmada es `inspector`. Solo en local y test el Gateway acepta esa credencial sin cabecera de servicio y obtiene la atención del token. No acepta mezclarla con una identidad de servicio. El Inspector no puede usar el consentimiento de otra sesión ni obtenerlo mediante las rutas reservadas al Host.
- El Gateway consulta `POST /opa/decision` con `action=list` o `action=call`, la herramienta y el contexto. Debe incluir la aplicación autenticada (`application`: `host` o `inspector`). OPA la contrasta con la credencial firmada. Solo una decisión explícita `{"allow":true}` permite continuar. El Server vuelve a comprobar la credencial, la asignación y los permisos antes de operar.
- Para cada `get_transactions`, el Server consulta la API de contexto de seguridad en `POST /cas/context`. Envía su credencial de servicio, el Bearer MCP y la atención de la sesión. El CAS simulado obtiene los productos actuales del cliente, no del JWT ni del mensaje.
  - Si el contexto no está disponible, el Server devuelve HTTP 503.
  - Si el contexto no corresponde a la sesión o no acredita productos, devuelve JSON-RPC -32003.
  - En ambos casos, el Server deniega la consulta antes del canje de la credencial bancaria.
  - Si el banco incluye una tarjeta no autorizada, el Server rechaza la respuesta completa. Consulta `securityContexts` en los ejemplos.
- La consulta admite `date_from` y `date_to` opcionales e inclusivas. Sin movimientos devuelve `{"transactions":[]}`. Un 503 o timeout del banco produce `isError: true` sin reintentos. Los tiempos de espera de `security.context_timeout_seconds` y `clients.bank_timeout_seconds` del Server pueden sobrescribir por separado el de `clients.timeout_seconds`.
- En cada `verify_payment` el Server envía el par y la atención a `POST /cas/context`. Solo si ambos cargos pertenecen al cliente canjea la credencial para `payments:verify` y llama a `POST /payments/verify`. La respuesta conserva el veredicto y la referencia de evidencia cuando existe. Solo el procesador puede indicar `inconclusive`. Si no responde o envía datos inválidos, la herramienta devuelve `isError: true` con `upstream_unavailable` sin veredicto ni reintentos. El Host detiene la revisión antes del resumen.
- El Server solicita a `POST /cas/exchange` un token para una sola audiencia y un permiso autorizado por la matriz. Las audiencias simuladas se forman con el origen de mocks y los prefijos `/bank` y `/payments`. El token delegado vence en 30 segundos como máximo, limitado por el vencimiento de la credencial de origen. Conserva el sujeto, sesión, atención y recurso autorizados. CAS revoca la sesión y los consentimientos pendientes al cerrar sesión.
- `tools:list` permite a ambos clientes descubrir cuatro lecturas. A también descubre `create_claim`, que exige consentimiento al ejecutar.

### Resumen de la evidencia

`summarize_case` valida de nuevo la titularidad de ambos cargos y consulta al banco con el par exacto. Rechaza movimientos ajenos o incoherentes. Por defecto, si recibe una referencia, consulta al procesador incluso si acaba de ejecutarse `verify_payment`. Así, el Inspector y los clientes MCP existentes siguen detectando una rectificación del procesador.

En el chat, `verify_payment` consulta al procesador **una sola vez**. Al solicitar el resumen, el Host envía `"demo.local/usePreviousResult": true` en `params._meta` de `tools/call`. El Server solo aprovecha la respuesta del procesador si procede de la herramienta inmediatamente anterior, para el mismo par y en la misma sesión MCP autenticada. Otra invocación de herramienta la descarta. Cerrar la sesión elimina el dato. Si no hay respuesta utilizable, el Server consulta al procesador como de costumbre.

En ambos recorridos el Server comprueba que la referencia coincida y rechaza un `expected_verdict` contradictorio antes de llamar al modelo. Ni ese campo opcional ni el metadato acreditan el veredicto. Sin referencia, el resumen solo puede indicar evidencia insuficiente.

El Server envía al simulador (`POST /foundry/summary`) únicamente el prompt y dos alternativas compatibles con la evidencia, sin importe ni identificadores. Según el [proveedor seleccionado](../../docs/fraud/Foundry.md), envía las mismas opciones al despliegue de Foundry (`POST /openai/v1/chat/completions`) o a OpenAI (`POST /v1/chat/completions`). Solo admite una de las redacciones propuestas. Completa el importe localmente cuando corresponde. La respuesta MCP incluye `summary` y `source` (`mock`, `ollama`, `foundry` u `openai`); el chat identifica el origen en el mensaje. Un fallo del modelo devuelve `upstream_unavailable` sin resumen. B termina en la consulta. A solo recibe una propuesta si hay duplicidad confirmada y permiso de registro.

## Consentimiento para registrar un reclamo

En la demo, solo el botón **Registrar reclamo** acepta la propuesta. Ni una sugerencia del modelo ni escribir «Acepto» en el chat la autorizan. Cancelar no pide una referencia de consentimiento. Cada propuesta se usa una sola vez.

Si se pierde la respuesta de `POST /bank/claims` o el banco devuelve un resultado inválido, `create_claim` responde con `isError: true` y `outcome_unknown`, sin identificador. El Host devuelve HTTP 503 y el chat informa que no pudo confirmar el registro. No hay reenvío automático. Una nueva solicitud autorizada para el mismo cliente y par recupera el mismo número, incluso tras reiniciar solo el Server.

1. El Host valida una propuesta vigente y la aceptación del cliente en `POST /api/chat/consent`. Recupera la atención y el par de su estado privado. Solo entonces llama a `POST /cas/consents` con su identidad de servicio, el Bearer ordinario y un cuerpo con `attention_id` y `pair`.
2. CAS comprueba la sesión, la asignación, el permiso y ambos cargos. Registra una referencia opaca de hasta 120 segundos, vinculada al cliente, su sesión, la atención y el par aceptado. La respuesta privada contiene `consent_ref`. El Host incluye `X-Consent-Ref` únicamente al llamar a `create_claim`.
3. El Gateway acepta esa cabecera solo de un Host autenticado. El Gateway y el Server comprueban por separado el permiso y el consentimiento. Para validar la referencia, ambos envían `X-Consent-Ref`, `attention_id` y `pair` a `POST /cas/introspect`.
4. El Server consulta la titularidad de ambos cargos en `POST /cas/context`, sin la referencia. Solo entonces presenta la referencia a CAS al canjear el token. CAS comprueba la vinculación. Firma un token delegado para el banco con `consent_ref`. El banco contrasta la referencia firmada con el registro vigente de CAS y con el par de la solicitud. Solo después registra el reclamo o devuelve el identificador existente para el mismo cliente y par.

## Contrato HTTP

El navegador autenticado usa `GET /api/chat/examples` para obtener `{"messages":[...]}`. En modo simulado el Host consulta `GET /foundry/scenarios` en el proceso local de mocks sin enviar credenciales ni texto del cliente. La respuesta tiene la forma de [scenarios.yaml](../../mocks/scenarios.yaml). El Host evalúa las frases y ejecuta las lecturas por MCP. Al recibir una frase inicial desconocida devuelve `conversation_id`, `message` y `examples` sin invocar herramientas. Si el simulador no responde o el plan no se puede interpretar, devuelve `upstream_unavailable` (503) sin cambiar de proveedor.

En la matriz, `required` y `optional` enumeran campos de cuerpo para POST y de consulta para GET. Las variables del path se muestran entre llaves. Se rechazan los campos extra. `session` corresponde a la cookie opaca del Host en rutas web y al Bearer ordinario en rutas privadas de CAS. `mcp_bearer` admite el JWT del recurso MCP según la finalidad del recurso. `delegated_bearer` exige el token de la API de destino y el permiso exacto de la ruta.

El navegador solo usa rutas del Host. La cookie usa `HttpOnly`, `SameSite=Strict` y `Secure` bajo HTTPS. Los cambios autenticados requieren origen y CSRF. Las respuestas privadas usan `Cache-Control: no-store`. El chat proyecta texto, referencia pública de propuesta y resultado público.

En `local` y `test`, las respuestas de mensajes y consentimiento incluyen `X-Request-Id` (generado por el Host) y `X-Trace-Steps`: una lista JSON de pasos `[componente, operación, duración en ms, resultado]`. El panel de trazabilidad del cliente muestra las últimas 30 peticiones de la sesión; al cerrarla se vacía. Para investigar una, buscar `request=<identificador>` en los registros de los procesos.

El primer paso mide el chat completo. Los demás se registran al concluir cada comprobación, llamada o ejecución. Sus tiempos pueden solaparse: no deben sumarse. El panel conserva los últimos 96 pasos, sin el mantenimiento de la conexión MCP. `hidden` indica una herramienta filtrada al descubrir el catálogo; `denied` señala un rechazo y `error` un fallo técnico. Los datos no se extraen de prompts, argumentos, movimientos ni detalles de excepciones. Las cabeceras de diagnóstico no otorgan permisos ni cambian el cuerpo MCP.

Si se intenta aceptar una propuesta que ya no está vigente, la traza termina en `Host · proposal_stale`, aunque CAS haya validado la sesión. En las peticiones del Host autenticado, el Gateway distingue los siguientes casos:

- `Gateway · body_limit`: el cuerpo excede el tamaño permitido.
- `Gateway · validate`: se rechazó el formato HTTP, el sobre JSON-RPC, la sesión MCP o la presencia de la cabecera de consentimiento fuera de `tools/call`.
- `Gateway · authorize`: se comprueban los parámetros y los permisos de `tools/call`. Puede denegarse antes de consultar OPA.
- `Gateway · forward` con error: falló el reenvío, por ejemplo, por un tiempo de espera agotado. El panel solo confirma el intento, no si el Server llegó a ejecutar la operación.

El proxy conserva los métodos, metadatos y flujos de Streamable HTTP. `http` en la matriz de errores corresponde a la respuesta HTTP al consumidor web o de la API interna. Para solicitudes MCP válidas, `jsonRpcCode` identifica un error de protocolo y `toolError` indica un resultado con `isError=true`. La credencial de transporte inválida y la indisponibilidad de CAS u OPA se rechazan con HTTP 401 o 503 antes de ejecutar la herramienta.
