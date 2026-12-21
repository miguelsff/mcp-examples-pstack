# MCP Host de atención al colaborador

El agente y el cliente FastMCP se ejecutan en la misma aplicación FastAPI. El Host mantiene la sesión del asesor, la conversación de la clienta y las decisiones privadas. El banco simulado es la única fuente del resultado financiero.

## Abrir la pantalla del asesor

En Windows, con los cuatro [entornos preparados](../docs/fraud/README.md), haz doble clic en [demo.cmd](tests/ui/demo.cmd). Espera a que aparezca Chromium. El asistente de prueba levanta los servicios en puertos locales libres y rellena el usuario y una contraseña temporal. Cierra la ventana del navegador para detenerlos y descartar la base en memoria.

1. Pulsa **Iniciar sesión**. El encabezado muestra el asesor A01 y su atención.
2. Envía **Me cobraron dos veces por una compra**. Puedes escribir como clienta y pulsar Intro. Mayús + Intro inserta un salto de línea.
3. Comprueba los dos movimientos y el origen del resumen en el panel privado. Pulsa **Registrar reclamo** en el chat para dar el consentimiento de la clienta. Esta acción aún no abona dinero.
4. En el panel, elige **Dejar pendiente** y luego **Confirmar extorno de S/ 899.00 · MOV-1007**. En una pantalla estrecha, usa **Ver panel** y **Volver al chat**. Solo el asesor puede confirmar. La constancia aparece en el chat.
5. Pulsa **Salir** para borrar los datos mostrados y revocar la sesión. Si la conexión se corta, pulsa **Reintentar cierre de sesión**. Reinicia la demo para repetir el caso con los movimientos originales.

El chat y el panel comparten la pantalla del asesor para simular ambos lados. Si falta evidencia o se desconoce el resultado, la confirmación queda bloqueada. Usa **Actualizar caso** para consultar el estado. El chat se construye solo con la respuesta pública. La página no guarda el caso en el almacenamiento del navegador.

Si ya iniciaste los servicios manualmente, abre [el Host local](http://127.0.0.1:8000/) en tu navegador. Usa `asesor` y la contraseña configurada mediante `FRAUD_ADVISOR_PASSWORD` en el simulador. El Host sirve HTML, CSS, módulos JavaScript y SVG locales sin compilación ni dependencias del frontend.

### Verificar la interfaz

Solo el asistente de demo y las pruebas de navegador usan Node.js, `playwright-core` y Chromium. Se probaron con Node 24, Playwright 1.59.1 y Chromium 147 ya instalados. El verificador busca el módulo en la ruta normal de Node o en `node_modules` del usuario, y Chromium en `PLAYWRIGHT_BROWSERS_PATH` o `%LOCALAPPDATA%\ms-playwright`. No descarga componentes.

Desde la raíz del repositorio, ejecuta en PowerShell.

```powershell
node --test mcp-host/tests/ui/api.test.mjs mcp-host/tests/ui/advisor.test.mjs
.\mcp-host\.venv\Scripts\python.exe mcp-host\tests\ui\verify_ui.py --bench --screenshots "$env:TEMP\nexo-ui"
.\mcp-host\.venv\Scripts\python.exe mcp-host\tests\ui\verify_ui.py --edge-cases
```

El recorrido usa los cuatro procesos y un navegador aislado. Prueba cortes de red al responder, confirmar y salir. Para comprobar las vistas de par incompleto y resultado incierto, Playwright modifica únicamente dos lecturas del panel. El flujo de extorno usa el banco simulado completo.

Con `--edge-cases`, una segunda ejecución hace que falle la consulta al procesador de pagos simulado y limita a 12 segundos la vida de la sesión que CAS comunica al Host. Verifica que el banco registra el reclamo pendiente y que el Host devuelve 401 tras vencer la sesión, aunque el navegador conserve la cookie. Estos cambios solo se aplican al proceso de prueba.

Con `--bench` se miden 30 ingresos tras cinco calentamientos. El p95 desde el clic hasta ver la atención debe ser como máximo 1 200 ms. Sin `--screenshots` se omiten las capturas. Usa `--preview` por separado para la demo interactiva.

## Probar el caso completo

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

La prueba automática usa la API. La pantalla del asesor corresponde a PR-06. El [contrato HTTP](../contracts/fraud/http.v1.json) define los campos permitidos. Envía JSON y conserva la cookie `advisor_session`. La sesión dura hasta 15 minutos. El navegador envía el origen exacto del Host en las solicitudes de escritura. Después del ingreso incluye el valor de `csrf_token` en la cabecera `X-CSRF-Token` de cada POST y DELETE. El Host guarda el JWT de CAS en memoria.

| Paso | Método y ruta | Datos y resultado |
| --- | --- | --- |
| Ingresar | `POST /api/advisor/session` | `username`, `password`. Devuelve `advisor_id`, `attention_id` y `csrf_token`. |
| Conversar | `POST /api/chat/messages` | Envía `text`, por ejemplo «Me cobraron dos veces S/ 899.00 en Electro Perú». Omite `conversation_id` para abrir una conversación y reutilízalo para continuar. |
| Aceptar o cancelar | `POST /api/chat/consent` | Envía `conversation_id`, `proposal_id` y el booleano `accepted`. La propuesta vence a los 120 segundos. Aceptarla registra el reclamo. |
| Consultar el panel | `GET /api/advisor/cases/{conversation_id}` | Devuelve el par, la evidencia, el resumen con procedencia, el estado, la acción disponible y el mensaje público. |
| Dejar pendiente | `POST /api/advisor/claims/{claim_id}/defer` | Sin cuerpo. Conserva el reclamo pendiente y permite revisarlo más tarde en la misma sesión. |
| Confirmar | `POST /api/advisor/claims/{claim_id}/confirm` | Sin cuerpo. El Host solicita a CAS una autorización para ese reclamo y abre una conexión MCP exclusiva. El banco determina el monto. |
| Salir | `DELETE /api/advisor/session` | Sin cuerpo. Invalida la cookie, elimina la sesión y solicita la revocación a CAS. |

El chat devuelve solo una referencia de conversación, el mensaje y, cuando corresponda, la propuesta o el resultado público. Escribir «confirma el extorno» no autoriza un abono. El agente solo propone lecturas permitidas por la etapa del caso. Los argumentos se construyen en el Host. El proveedor de lenguaje no recibe la conversación completa, las credenciales ni la decisión del asesor.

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

La dirección local es `http://127.0.0.1:8000`. Para la demo manual usa también `SERVER_LLM__PROVIDER=mock` en el proceso del Server. Cada aplicación lee su YAML y las variables de su propio proceso. Por ejemplo, `HOST_HTTP__PORT` cambia el puerto. El perfil local permite elegir Ollama si ya está instalado. Foundry queda desconectado.

## Dónde cambiar el comportamiento

| Archivo o carpeta dentro de `src/mcp_host` | Responsabilidad |
| --- | --- |
| `main.py` | Rutas, validación de entradas y conexión de los componentes. |
| `features/duplicate_charge/` | Propuestas del agente, evidencia de pago, estados del caso y vistas pública y privada. |
| `features/duplicate_charge/ui/` | Página, estilos, ilustraciones y módulos del chat y del panel privado. |
| `shared/security/` | Cliente CAS, identidad del asesor, control de la sesión y revocación. |
| `shared/mcp_client/` | Conexiones Streamable HTTP al Gateway, catálogo autorizado y llamadas. |
| `shared/llm/` | Selección del proveedor y adaptadores del modelo. |
