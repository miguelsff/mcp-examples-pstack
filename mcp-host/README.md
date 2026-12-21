# MCP Host de la demo de fraude

El agente y el cliente FastMCP se ejecutan en la misma aplicación FastAPI. La identidad del cliente BCP proviene de su sesión en el canal, nunca del texto del chat.

## Abrir el chat del Host

Con [los simuladores](../mocks/README.md), el Server, el Gateway y el Host en ejecución, abre [el chat](http://127.0.0.1:8000/). Ingresa como `cliente-a` o `cliente-b` con la contraseña configurada en CAS. Usa perfiles de navegador separados para probar ambos simultáneamente.

1. A puede pulsar **Me cobraron dos veces** para preparar un borrador. Puede editar el texto y pulsar **Enviar** para iniciar el escenario. Las otras dos sugerencias siguen enviando su frase directamente. Ante una propuesta de reclamo puede aceptar o cancelar.
2. B puede pulsar «Tengo un cobro duplicado». Responde «Comercio Demo» o «11/10/2025». Como los dos pares coinciden con esos datos, el chat vuelve a preguntar. Responde «S/ 35» o «S/ 45,50» para recibir el resumen de esa compra sin propuesta de registro.
3. Pulsa **Salir** para eliminar la cookie y revocar la sesión en CAS. Si falla la conexión, pulsa **Reintentar cierre de sesión**.

En Windows, [demo.cmd](tests/ui/demo.cmd) prepara una sesión de prueba de A con credenciales efímeras. Para comprobar los dos perfiles con los cuatro entornos de Python ya instalados, ejecuta desde la raíz `uv run --offline --no-sync --project mcp-host python -m pytest -c mcp-host/pyproject.toml tests/integration`.

### Personalizar los ejemplos

Edita [los escenarios de Foundry simulado](../mocks/scenarios.yaml) y reinicia los simuladores. Cada frase de `messages` se muestra como botón. Solo «Me cobraron dos veces» rellena un borrador. Al enviar, el simulador compara el texto final con las frases configuradas, sin espacios en los extremos. La respuesta a una aclaración continúa la conversación. Una frase inicial desconocida muestra los ejemplos sin abrir una conexión MCP.

Para describir una compra en una frase de inicio puedes usar «Me cobraron dos veces en Electro Perú por S/ 899 el 11/10/2025». En una aclaración basta con escribir el comercio, una fecha (`DD/MM/AAAA` o `AAAA-MM-DD`) o el importe. El Host verifica un único par si coincide con todos los datos de la respuesta. Si la descripción no coincide, pide una aclaración incluso cuando solo hay un par candidato.

Para probar otra lectura registrada, publícala en el Gateway, configura los permisos en OPA e inclúyela en `mcp.scenario_reads` del [Host](config/application.yaml). El Host comprueba el catálogo de la sesión, la anotación de lectura y los esquemas de entrada y salida. Una lectura genérica muestra que la consulta terminó, no su contenido privado. El módulo del caso decide qué resultados presentar, cuándo verificar un pago y si corresponde ofrecer el registro. El escenario no puede autorizar escrituras.

Para comprobar los borradores, el envío directo y el texto en sesiones aisladas de Chromium con un YAML distinto al de la demo, ejecuta desde la raíz `uv run --offline --no-sync --project mcp-host python mcp-host/tests/ui/verify_ui.py --scenarios`. El verificador requiere los cuatro entornos Python y el navegador indicados a continuación.

### Verificar la interfaz histórica del asesor

Las verificaciones de extorno que siguen usan un entorno `test` independiente, sin clientes habilitados. No habilitan las acciones del asesor en el chat de clientes.

Solo el asistente de demo y las pruebas de navegador usan Node.js, `playwright-core` y Chromium. Se probaron con Node 24, Playwright 1.59.1 y Chromium 147 ya instalados. El verificador busca el módulo en la ruta normal de Node o en `node_modules` del usuario, y Chromium en `PLAYWRIGHT_BROWSERS_PATH` o `%LOCALAPPDATA%\ms-playwright`. No descarga componentes.

Desde la raíz del repositorio, ejecuta en PowerShell.

```powershell
node --test mcp-host/tests/ui/api.test.mjs mcp-host/tests/ui/advisor.test.mjs
.\mcp-host\.venv\Scripts\python.exe mcp-host\tests\ui\verify_ui.py --bench --screenshots "$env:TEMP\nexo-ui"
.\mcp-host\.venv\Scripts\python.exe mcp-host\tests\ui\verify_ui.py --edge-cases
```

El recorrido usa los cuatro procesos y un navegador aislado. Prueba cortes de red al responder, confirmar y salir. Para comprobar las vistas de par incompleto y resultado incierto, Playwright modifica únicamente dos lecturas del panel. El flujo de extorno usa el banco simulado completo.

Con `--edge-cases`, el procesador de pagos simulado responde `inconclusive` por falta de evidencia. CAS comunica al Host una sesión de 12 segundos. La prueba comprueba que el banco registra el reclamo pendiente. Tras el vencimiento, el Host devuelve HTTP 401 aunque el navegador conserve la cookie.

Si el procesador no responde, el Host detiene la revisión antes de ofrecer el registro. La [prueba del tiempo de espera](../tests/fraud/test_verification.py) cubre ese fallo por separado.

Con `--bench` se miden 30 ingresos tras cinco calentamientos. El p95 desde el clic hasta ver la atención debe ser como máximo 1 200 ms. Sin `--screenshots` se omiten las capturas. Usa `--preview` por separado para la demo interactiva.

## Probar la regresión histórica del asesor

Desde la raíz del repositorio, con los cuatro [entornos preparados](../docs/fraud/README.md) en Windows y Python 3.13, ejecuta en PowerShell.

```powershell
.\mcp-host\.venv\Scripts\python.exe mcp-host\tests\integration\verify_host.py --bench --opa-outage
```

El verificador arranca los cuatro procesos en puertos libres, genera credenciales efímeras y usa HTTPX con cookies para simular al navegador. El perfil `test` usa modelos simulados. No se necesitan Docker, Ollama ni credenciales externas. Al terminar se cierran los procesos y se eliminan las claves de prueba.

- Sin opciones, imprime el diálogo, comprueba el aplazamiento y reproduce dos clics concurrentes. Una sesión independiente consulta el libro bancario antes y después del extorno. La prueba también intenta abrir el panel desde otra sesión y reutilizar la cookie tras salir.
- `--bench` mide el tiempo entre el envío del primer mensaje y la recepción de la propuesta. Usa 35 conversaciones nuevas y descarta las primeras cinco. El límite p95 es 1 500 ms.
- `--lost-reply` descarta la primera respuesta MCP de extorno después de comprobar que contenía la constancia. El verificador exige que el Host use la misma aprobación en la recuperación y que el libro tenga un solo abono.
- `--opa-outage` repite el arranque con OPA inaccesible. El asesor puede ingresar y la consulta de herramientas debe fallar con HTTP 503.

Para ejecutar solo las pruebas del Host, sin abrir puertos, usa este comando desde la misma raíz.

```powershell
.\mcp-host\.venv\Scripts\python.exe -m pytest -q mcp-host/tests
```

## API para el chat y el panel

Las rutas `/api/advisor/*` solo se registran en `test` y se rechazan para clientes. El [contrato HTTP](../contracts/fraud/http.v1.json) define los campos permitidos. Envía JSON y conserva la cookie `channel_session`. La sesión dura hasta 15 minutos. El navegador envía el origen exacto del Host en las solicitudes de escritura. Después del ingreso incluye el valor de `csrf_token` en la cabecera `X-CSRF-Token` de cada POST y DELETE. El Host guarda el JWT de CAS en memoria.

| Paso | Método y ruta | Datos y resultado |
| --- | --- | --- |
| Ingresar | `POST /api/session` | `username`, `password`. Devuelve `customer_id` y `csrf_token`. |
| Ver ejemplos | `GET /api/chat/examples` | Devuelve las frases en `messages`, sin herramientas ni argumentos. |
| Conversar | `POST /api/chat/messages` | Envía `text`, por ejemplo «Me cobraron dos veces». Omite `conversation_id` para abrir una conversación y reutilízalo para continuar. |
| Aceptar o cancelar | `POST /api/chat/consent` | Envía `conversation_id`, `proposal_id` y el booleano `accepted`. La propuesta vence a los 120 segundos. Aceptarla registra el reclamo. |
| Consultar el panel | `GET /api/advisor/cases/{conversation_id}` | Devuelve el par, la evidencia, el resumen con procedencia, el estado, la acción disponible y el mensaje público. |
| Dejar pendiente | `POST /api/advisor/claims/{claim_id}/defer` | Sin cuerpo. Conserva el reclamo pendiente y permite revisarlo más tarde en la misma sesión. |
| Confirmar | `POST /api/advisor/claims/{claim_id}/confirm` | Sin cuerpo. El Host solicita a CAS una autorización para ese reclamo y abre una conexión MCP exclusiva. El banco determina el monto. |
| Salir | `DELETE /api/session` | Sin cuerpo. Invalida la cookie, elimina la sesión y solicita la revocación a CAS. |

El chat devuelve solo una referencia de conversación, el mensaje y, cuando corresponda, los ejemplos (`examples`), la propuesta o el resultado público. Solo el botón de registro autoriza el envío del reclamo. El agente solo propone lecturas permitidas por la etapa del caso. El Host resuelve los argumentos. El proveedor de lenguaje no recibe la conversación completa, las credenciales ni la decisión del cliente.

### Regresión del asesor, solo en pruebas

Si el banco deja de responder durante el extorno, el Server consulta la constancia. Si se pierde la respuesta MCP en tránsito, el Host abre otra conexión y presenta una sola vez la misma aprobación. Cuando la aprobación ya se consumió, CAS deniega la escritura y el Server recupera la constancia por lectura. Si la herramienta devuelve un resultado incierto, el Host bloquea otra confirmación. Un fallo del aviso conserva el estado financiero y la constancia. No se reenvía el aviso automáticamente.

Las conversaciones y credenciales se mantienen separadas. Cuando dos sesiones del mismo asesor registran el mismo reclamo y el banco verifica el mismo par, ambas ven la constancia y se solicita un solo aviso en ese proceso. El resultado compartido se conserva mientras haya casos activos que lo usen. Al volver a registrar un par ya extornado tras perder ese estado local, el banco devuelve `reversed` sin el número de constancia. El Host no lo infiere del importe.

Si CAS no responde al cerrar sesión, el Host elimina la cookie e invalida el acceso local. Tras tres intentos fallidos devuelve 503 y reintenta la revocación en memoria cada cinco segundos hasta que se confirme o venza la credencial. Reiniciar el Host descarta los reintentos pendientes. La máscara de la tarjeta se obtiene de un mapa local de identificadores ficticios del caso. El contrato MCP solo devuelve el identificador de la tarjeta.

## Arranque manual del Host

Primero inicia los [simuladores](../mocks/README.md), el [Server](../mcp-server/README.md) y el [Gateway](../mcp-gateway/README.md). Configura dos credenciales de servicio distintas en el proceso del Host. `FRAUD_HOST_MOCKS_TOKEN` debe coincidir con la del simulador y `FRAUD_HOST_GATEWAY_TOKEN` con la del Gateway. Mantén los valores fuera del repositorio.

Desde `mcp-host`, en PowerShell, ejecuta lo siguiente.

```powershell
$env:APP_PROFILE = "local"
$env:PYTHONPATH = "src"
$env:HOST_LLM__PROVIDER = "mock"
.\.venv\Scripts\python.exe -m mcp_host.main
```

La dirección local es `http://127.0.0.1:8000`. Para la demo manual usa también `SERVER_LLM__PROVIDER=mock` en el proceso del Server. Cada aplicación lee su YAML y las variables de su propio proceso. Por ejemplo, `HOST_HTTP__PORT` cambia el puerto. El perfil local permite elegir Ollama si ya está instalado o [probar el protocolo de Foundry en otro destino local](../docs/fraud/Foundry.md). La demo no conecta con Azure.

## Dónde cambiar el comportamiento

| Archivo o carpeta dentro de `src/mcp_host` | Responsabilidad |
| --- | --- |
| `main.py` | Rutas, validación de entradas y conexión de los componentes. |
| `features/duplicate_charge/` | Propuestas del agente, evidencia de pago, estados del caso y vistas pública y privada. |
| `features/duplicate_charge/ui/` | Página, estilos, ilustraciones y módulos del chat y del panel privado. |
| `shared/security/` | Cliente CAS, identidad del cliente, control de la sesión y revocación. |
| `shared/mcp_client/` | Conexiones Streamable HTTP al Gateway, catálogo autorizado y llamadas. |
| `shared/llm/` | Selección del proveedor y adaptadores del modelo. |
