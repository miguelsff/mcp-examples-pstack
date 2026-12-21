# Contrato de fraude UC-FRAUD-001

`tools.v1.json` describe las siete herramientas de los perfiles local y test. `examples.v1.json` contiene datos ficticios de dos atenciones y llamadas válidas para los tres veredictos. `http.v1.json` fija las rutas, permisos, controles y errores. Las pruebas usan estos archivos como referencia de conformidad. El Server construye su catálogo a partir de las herramientas registradas en Python.

## Datos y estados

- El importe de un cargo es un decimal negativo representado como texto, por ejemplo `"-899.00"`. El importe de un abono es positivo, por ejemplo `"899.00"`. Solo el banco calcula y registra el abono. `posted_at` incluye el huso horario.
- Se rechazan fechas invertidas y pares con el mismo identificador en ambas posiciones. El banco deduplica por cliente y los dos identificadores, independientemente del orden recibido. La evidencia del procesador determina cuál es el original.
- La detección usa cargos contabilizados de la misma tarjeta, comercio, importe y moneda. La ventana local y de test es de 60 segundos, inclusive. La detección es informativa.
- El banco verifica la evidencia para el par exacto y deriva el estado. El resumen se puede adjuntar al reclamo y solo cumple una función informativa.

| Evidencia o acción | Estado |
| --- | --- |
| `inconclusive`, procesador indisponible o falta de evidencia verificable | `pending_review` |
| `distinct` con evidencia verificada | `resolved_no_duplicate` |
| `confirmed` con evidencia verificada, incluso si se aplaza o vence la aprobación | `awaiting_confirmation` |
| Abono registrado y constancia bancaria | `reversed` |

La reevaluación del mismo par conserva el identificador del reclamo. Una evidencia nueva puede resolver una revisión pendiente. Un reclamo extornado conserva su constancia. La mensajería registra el aviso por separado.

## Identidad y autorizaciones

- Cada enlace interno usa una credencial aleatoria propia en `X-Service-Authorization`, cargada mediante configuración local. El destino deriva la identidad del servicio de esa credencial. El proxy retira las cabeceras internas de la solicitud entrante y construye las salientes para el siguiente salto. Las credenciales y referencias internas se excluyen de las vistas, mensajes del modelo y registros.
- CAS firma con RS256. Su clave privada permanece en el simulador. Antes de iniciar, se configura en Gateway y Server la clave pública del par de prueba local. Los receptores fijan algoritmo, emisor y audiencia mediante configuración confiable. Las URL declaradas en el encabezado del JWT no intervienen en la selección de clave. En local el emisor es `http://127.0.0.1:8300/cas`. Se verifican el sujeto, el rol de sesión (`customer_claims` para A, `customer_read` para B), el propósito, los permisos, `sid`, `jti`, la vigencia y la sesión activa.
- El navegador usa `POST /api/session` y recibe `customer_id`, `csrf_token` y una cookie opaca. El Host autentica en `POST /cas/login` y canjea el Bearer del canal en `POST /cas/exchange/mcp` con credencial de servicio y cuerpo vacío. El JWT de canal solo sirve para el canje. Los permisos del JWT MCP vienen de OPA. El Host conserva el JWT canjeado durante un máximo de 15 minutos. Toda llamada MCP usa `Authorization: Bearer <JWT>`. Gateway y Server validan la misma audiencia de `http://127.0.0.1:8100/tools` y comprueban que `X-Attention-Id` corresponda a la sesión y a la asignación actual. El Server exige la identidad del Gateway. El identificador del transporte queda ligado a cliente, sesión y atención.
- El Gateway consulta `POST /opa/decision` con `action=list` o `action=call`, la herramienta y el contexto. Solo una decisión explícita `{"allow":true}` permite continuar. El Server vuelve a comprobar la credencial, la asignación y los permisos antes de operar.
- El Server solicita a `POST /cas/exchange` un token para una sola audiencia y un permiso autorizado por la matriz. Las audiencias simuladas se forman con el origen de mocks y los prefijos `/bank`, `/payments` y `/messages`. El token delegado vence en 30 segundos como máximo, limitado por el vencimiento de la credencial de origen. Conserva el sujeto, sesión, atención y recurso autorizados. CAS revoca la sesión y las aprobaciones pendientes al cerrar sesión.
- `tools:list` permite a ambos clientes descubrir cuatro lecturas. A también descubre `create_claim`, que exige consentimiento al ejecutar. Los flujos privados del asesor y las dos operaciones restantes solo se ejercitan en las pruebas de regresión del perfil `test`. Las cuatro anotaciones se publican según los efectos locales, sin intervenir en las decisiones de acceso.

## Consentimiento y extorno

1. El Host valida una propuesta vigente y la aceptación de la clienta en `POST /api/chat/consent`. Recupera la atención y el par de su estado privado. Solo entonces llama a `POST /cas/consents` con su identidad de servicio, el Bearer ordinario y un cuerpo con `attention_id` y `pair`.
2. CAS comprueba la sesión, la asignación, el permiso y ambos cargos. Registra una referencia opaca de corta vigencia, limitada a la sesión y al asesor, atención y par aceptados. La respuesta privada contiene `consent_ref`. El Host guarda esa referencia e incluye `X-Consent-Ref` únicamente al llamar a `create_claim`.
3. El Gateway acepta esa cabecera solo de un Host autenticado y valida la referencia contra CAS y el contexto de la llamada. `POST /cas/introspect` recibe `X-Consent-Ref` junto con `attention_id` y `pair` en esta validación y comprueba la vinculación. El Gateway transmite la referencia validada al Server, autenticándose para ese enlace. El Server presenta la referencia a CAS al canjear el token. CAS comprueba la vinculación y firma un token delegado para el banco que incluye `consent_ref`. El banco contrasta la referencia firmada con el registro vigente de CAS y con el par de la solicitud antes de crear o actualizar el reclamo.
4. El clic privado confirma un reclamo mediante `POST /api/advisor/claims/{claim_id}/confirm`. El Host pide a `POST /cas/confirmations` una credencial de hasta 60 segundos con `purpose=confirmation` y `scope=transactions:reverse`. CAS genera una referencia única `approval_ref` y la guarda junto con los valores de `mcp.confirmation.signedBinding`. Firma esa referencia, asesor, sesión, atención, reclamo, cargo, importe y moneda en el JWT. El banco aporta los datos financieros. El modelo no puede proporcionarlos. El Host usa ese JWT como Bearer solo para `reverse_transaction`. Sus argumentos contienen exclusivamente `claim_id`.
5. El Server pide el canje para el mismo reclamo. CAS verifica los campos exigidos por `exchangeRequired` para cada herramienta. Rechaza discrepancias y conserva la referencia y los demás campos firmados en el JWT para `bank:reverse`, con audiencia bancaria y vigencia limitada por la credencial original.
6. El banco verifica identidad, sesión y acceso al reclamo antes de recuperar una constancia. Para un nuevo abono contrasta todos los campos firmados con el registro vigente de `approval_ref`, el reclamo y la evidencia de pagos. Bajo el mismo bloqueo consume esa referencia, registra el abono una sola vez por cargo y guarda su constancia. Dos aprobaciones distintas para el mismo cargo producen un único abono. Ante un resultado incierto, el Server usa `GET /bank/claims/{claim_id}/reversal` con un token de lectura vinculado al mismo reclamo. La consulta puede recuperar la misma constancia sin generar otro abono. Al aplazar, el Host conserva el estado del reclamo y omite la llamada de extorno.

## Contrato HTTP

En la matriz, `required` y `optional` enumeran campos de cuerpo para POST y de consulta para GET. Las variables del path se muestran entre llaves. Se rechazan los campos extra. `session` corresponde a la cookie opaca del Host en rutas web y al Bearer ordinario en rutas privadas de CAS. `mcp_bearer` admite el JWT del recurso MCP según la finalidad del recurso. `delegated_bearer` exige el token de la API de destino y el permiso exacto de la ruta.

El navegador solo usa rutas del Host. La cookie usa `HttpOnly`, `SameSite=Strict` y `Secure` bajo HTTPS. Los cambios autenticados requieren origen y CSRF. Las respuestas privadas usan `Cache-Control: no-store`. El chat proyecta texto, referencia pública de propuesta y resultado público. El panel expone evidencia y acciones únicamente al asesor asignado.

El proxy conserva los métodos, metadatos y flujos de Streamable HTTP. `http` en la matriz de errores corresponde a la respuesta HTTP al consumidor web o de la API interna. Para solicitudes MCP válidas, `jsonRpcCode` identifica un error de protocolo y `toolError` indica un resultado con `isError=true`. La credencial de transporte inválida y la indisponibilidad de CAS u OPA se rechazan con HTTP 401 o 503 antes de ejecutar la herramienta.

La ruta de contexto de aviso devuelve un destinatario opaco y el resultado autorizado. El Server elige la plantilla a partir de ese resultado. Ante un envío incierto, usa `GET /messages/notifications` con el reclamo y su `request_id` privado para verificar ese envío. El fallo del aviso conserva la constancia del banco.
