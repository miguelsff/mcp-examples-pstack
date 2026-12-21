# MCP Host de la demo de fraude

El agente y el cliente FastMCP se ejecutan en la misma aplicación FastAPI. La identidad del cliente BCP proviene de su sesión en el canal, nunca del texto del chat.

## Abrir el chat del Host

Con [los simuladores](../mocks/README.md), el Server, el Gateway y el Host en ejecución, abre [el chat](http://127.0.0.1:8000/). Ingresa como `cliente-a` o `cliente-b` con la contraseña configurada en CAS. Usa perfiles de navegador separados para probar ambos simultáneamente. Con `bash demo.sh`, usa las [cuentas de demo](../docs/fraud/Demo-local.md#cuentas-de-demo).

1. A puede pulsar **Me cobraron dos veces** para preparar un borrador. Puede editar el texto y pulsar **Enviar** para iniciar el escenario. Las otras dos sugerencias siguen enviando su frase directamente. Ante una propuesta de reclamo puede aceptar o cancelar.
2. B puede pulsar «Tengo un cobro duplicado». Responde «Comercio Demo» o «11/10/2025». Como los dos pares coinciden con esos datos, el chat vuelve a preguntar. Responde «S/ 35» o «S/ 45,50» para recibir el resumen de esa compra sin propuesta de registro.
3. Pulsa **Salir** para eliminar la cookie y revocar la sesión en CAS. Si falla la conexión, pulsa **Reintentar cierre de sesión**.

En Windows, [demo.cmd](tests/ui/demo.cmd) prepara una sesión de prueba de A con credenciales efímeras. Para comprobar los dos perfiles con los cuatro entornos de Python ya instalados, ejecuta desde la raíz `uv run --offline --no-sync --project mcp-host python -m pytest -c mcp-host/pyproject.toml tests/integration`.

### Personalizar los ejemplos

Edita [los escenarios de Foundry simulado](../mocks/scenarios.yaml) y reinicia los simuladores. Cada frase de `messages` se muestra como botón. Solo «Me cobraron dos veces» rellena un borrador. Al enviar, el simulador compara el texto final con las frases configuradas, sin espacios en los extremos. La respuesta a una aclaración continúa la conversación. Una frase inicial desconocida muestra los ejemplos sin abrir una conexión MCP.

Para describir una compra en una frase de inicio puedes usar «Me cobraron dos veces en Electro Perú por S/ 899 el 11/10/2025». En una aclaración basta con escribir el comercio, una fecha (`DD/MM/AAAA` o `AAAA-MM-DD`) o el importe. El Host verifica un único par si coincide con todos los datos de la respuesta. Si la descripción no coincide, pide una aclaración incluso cuando solo hay un par candidato.

Para probar otra lectura registrada, publícala en el Gateway, configura los permisos en OPA e inclúyela en `mcp.scenario_reads` del [Host](config/application.yaml). El Host comprueba el catálogo de la sesión, la anotación de lectura y los esquemas de entrada y salida. Una lectura genérica muestra que la consulta terminó, no su contenido privado. El módulo del caso decide qué resultados presentar, cuándo verificar un pago y si corresponde ofrecer el registro. El escenario no puede autorizar escrituras.

Para comprobar los borradores, el envío directo y el texto en sesiones aisladas de Chromium con un YAML distinto al de la demo, ejecuta desde la raíz `uv run --offline --no-sync --project mcp-host python mcp-host/tests/ui/verify_ui.py --scenarios`. El verificador requiere los cuatro entornos Python y el navegador indicados a continuación.

### Verificar el chat de clientes

Solo el asistente de demo y las pruebas de navegador usan Node.js, `playwright-core` y Chromium. Se probaron con Node 24, Playwright 1.59.1 y Chromium 147 ya instalados. El verificador busca el módulo en la ruta normal de Node o en `node_modules` del usuario, y Chromium en `PLAYWRIGHT_BROWSERS_PATH` o `%LOCALAPPDATA%\ms-playwright`. No descarga componentes.

Desde la raíz del repositorio, ejecuta en PowerShell.

```powershell
node --test mcp-host/tests/ui/*.test.mjs
.\mcp-host\.venv\Scripts\python.exe mcp-host\tests\ui\verify_ui.py
.\mcp-host\.venv\Scripts\python.exe mcp-host\tests\ui\verify_ui.py --scenarios
```

Sin opciones, el verificador comprueba el registro con A en escritorio y la aclaración de una compra con B en móvil. También comprueba el cierre de sesión tras un fallo de red. Para guardar capturas añade `--screenshots "$env:TEMP\nexo-ui"`.

Con `--scenarios`, usa [frases de prueba](tests/ui/scenarios.yaml) y comprueba el borrador editable, el envío directo, la cancelación y el registro. Simula una denegación de consentimiento y la pérdida de la respuesta del Host para verificar que el chat conserva la traza del rechazo y no reenvía la solicitud.

Para ejecutar solo las pruebas del Host, sin abrir puertos, usa este comando desde la misma raíz.

```powershell
.\mcp-host\.venv\Scripts\python.exe -m pytest -q mcp-host/tests
```

## API del chat

El [contrato HTTP](../contracts/fraud/http.v1.json) define los campos permitidos. Envía JSON y conserva la cookie `channel_session`. La sesión dura hasta 15 minutos. El navegador envía el origen exacto del Host en las solicitudes de escritura. Después del ingreso incluye el valor de `csrf_token` en la cabecera `X-CSRF-Token` de cada POST y DELETE. El Host guarda el JWT de CAS en memoria.

| Paso | Método y ruta | Datos y resultado |
| --- | --- | --- |
| Ingresar | `POST /api/session` | `username`, `password`. Devuelve `customer_id` y `csrf_token`. |
| Ver ejemplos | `GET /api/chat/examples` | Devuelve las frases en `messages`, sin herramientas ni argumentos. |
| Conversar | `POST /api/chat/messages` | Envía `text`, por ejemplo «Me cobraron dos veces». Omite `conversation_id` para abrir una conversación y reutilízalo para continuar. |
| Aceptar o cancelar | `POST /api/chat/consent` | Envía `conversation_id`, `proposal_id` y el booleano `accepted`. La propuesta vence a los 120 segundos. Aceptarla registra el reclamo. |
| Salir | `DELETE /api/session` | Sin cuerpo. Invalida la cookie, elimina la sesión y solicita la revocación a CAS. |

El chat devuelve solo una referencia de conversación, el mensaje y, cuando corresponda, los ejemplos (`examples`), la propuesta o el resultado público. Solo el botón de registro autoriza el envío del reclamo. El agente solo propone lecturas permitidas por la etapa del caso. El Host resuelve los argumentos. El proveedor de lenguaje no recibe la conversación completa, las credenciales ni la decisión del cliente.

Si CAS no responde al cerrar sesión, el Host elimina la cookie e invalida el acceso local. Tras tres intentos fallidos devuelve 503 y reintenta la revocación en memoria cada cinco segundos hasta que se confirme o venza la credencial. Reiniciar el Host descarta los reintentos pendientes. La máscara de la tarjeta se obtiene de un mapa local de identificadores ficticios del caso. El contrato MCP solo devuelve el identificador de la tarjeta.

## Arranque manual del Host

Primero inicia los [simuladores](../mocks/README.md), el [Server](../mcp-server/README.md) y el [Gateway](../mcp-gateway/README.md). Configura dos credenciales de servicio distintas en el proceso del Host. `FRAUD_HOST_MOCKS_TOKEN` debe coincidir con la del simulador y `FRAUD_HOST_GATEWAY_TOKEN` con la del Gateway. Mantén los valores fuera del repositorio.

Desde `mcp-host`, en PowerShell, ejecuta lo siguiente.

```powershell
$env:APP_PROFILE = "local"
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe -m mcp_host.main
```

La dirección local es `http://127.0.0.1:8000`. Para la demo simulada comprueba que `llm.provider` sea `mock` en los YAML locales del [Host](config/application-local.yaml) y del [Server](../mcp-server/config/application-local.yaml). Para cambiar solo el chat, elige `ollama`, `foundry` u `openai` en el `application-local.yaml` del Host. La [guía del modelo](../docs/fraud/Foundry.md) explica cómo autorizar un destino externo y entregar la credencial al proceso.

## Dónde cambiar el comportamiento

| Archivo o carpeta dentro de `src/mcp_host` | Responsabilidad |
| --- | --- |
| `main.py` | Rutas, validación de entradas y conexión de los componentes. |
| `features/duplicate_charge/` | Propuestas del agente, evidencia de pago, estados del caso y respuesta pública. |
| `features/duplicate_charge/ui/` | Página, estilos, ilustraciones y módulos del chat y del panel de trazabilidad. |
| `shared/security/` | Cliente CAS, identidad del cliente, control de la sesión y revocación. |
| `shared/mcp_client/` | Conexiones Streamable HTTP al Gateway, catálogo autorizado y llamadas. |
| `shared/llm/` | Selección del proveedor y adaptadores del modelo. |
