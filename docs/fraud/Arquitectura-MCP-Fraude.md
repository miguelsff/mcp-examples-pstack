# Arquitectura MCP para reclamos por cobro duplicado

**UC-FRAUD-001 · Alcance acordado para la plantilla**

El [cliente BCP inicia sesión en el canal simulado](../adr/0003-identidad-del-cliente-y-doble-canje.md) y consulta sus propios movimientos. El agente detecta posibles duplicados, verifica la evidencia del procesador y presenta un resumen.

### Escenario de conversación para el cobro duplicado

El [simulador de Foundry](../adr/0002-seleccionar-foundry-por-yaml.md) propondrá al Host las consultas de la demo según un escenario YAML. Este fragmento muestra cómo conectar las dos primeras herramientas.

```yaml
scenarios:
  - name: duplicate_charge
    messages:
      - "Me cobraron dos veces"
      - "Tengo un cobro duplicado"
      - "Veo dos cargos iguales"
    tools:
      - name: get_transactions
      - name: detect_duplicates
        arguments:
          transactions: "${get_transactions.transactions}"
```

En modo simulado, el chat ofrecerá las tres frases como botones. Cualquiera de ellas iniciará el mismo escenario. La referencia pasa la lista de movimientos del cliente autenticado a `detect_duplicates`. El MCP Server devuelve los posibles duplicados.

Si el cliente comienza con «¿Cuánto saldo tengo?» y solo está configurado el escenario anterior, el chat mostrará «Estoy en modo simulado. Elige uno de los ejemplos disponibles para empezar» junto con las frases configuradas. En ese caso el Host no consultará los movimientos.

### Decisiones del Host después de la detección

El [módulo Python de fraude del Host](../../mcp-host/src/mcp_host/features/duplicate_charge/review.py) decide cómo continuar. La misma regla se aplica con Foundry simulado y real.

| Resultado de `detect_duplicates` | Acción del Host |
| --- | --- |
| Ninguna coincidencia | Informar al cliente y finalizar la revisión sin llamar a `verify_payment`. |
| Un solo par compatible con la descripción | Enviar ese par de cargos a `verify_payment`. |
| Varios pares compatibles o una descripción que no coincide | Preguntar por comercio, fecha o importe y esperar. Cada respuesta se contrasta con los candidatos de la misma conversación, sin repetir la consulta ni la detección. |

Por ejemplo, si hay dos posibles compras duplicadas de S/ 35 y S/ 45,50, el Host puede preguntar por el importe. Si el cliente responde «S/ 35», el Host verifica solo los dos cargos de ese importe. Esta respuesta continúa la revisión en curso.

Tras la verificación, el Host solicita el resumen mediante `summarize_case`. Registrar el reclamo requiere permiso y consentimiento para esos cargos.

### Objetivos didácticos de la plantilla

La demo conserva cinco herramientas. La [consulta y la detección se mantienen separadas](../adr/0011-separar-consulta-y-deteccion.md) para poder probar el análisis determinístico con datos ficticios. El [ejemplo de S/ 899](Ejemplo-deteccion-deterministica.md) detalla ambas llamadas y las anotaciones de comportamiento de MCP.

### Dependencias de las herramientas

La plantilla [inicializará las dependencias que requiera el catálogo registrado](../adr/0013-inicializar-dependencias-por-herramienta.md). La tabla identifica los recursos que usa la lógica de negocio de cada herramienta, además del transporte y los controles de seguridad aplicables.

| Herramienta | Recursos de la demo |
| --- | --- |
| `get_transactions` | API del banco para consultar movimientos. |
| `detect_duplicates` | Ventana de tiempo para comparar cargos. El cálculo se realiza en Python. |
| `verify_payment` | API del procesador de pagos. |
| `summarize_case` | API del banco, procesador para comprobar la evidencia cuando corresponda, prompt y proveedor del modelo. |
| `create_claim` | API del banco para registrar el reclamo con el consentimiento validado. |

El servidor aplicará [Fail Fast al arrancar](../adr/0013-inicializar-dependencias-por-herramienta.md#validación-al-arrancar-fail-fast). El Host conservará su propia configuración.

| Configuración efectiva del MCP Server | Resultado esperado |
| --- | --- |
| `summarize_case` registrada y falta `llm.provider` | Detener el arranque e indicar la herramienta y la clave ausente. |
| `summarize_case` registrada con el simulador y todos los requisitos locales completos | Iniciar con las cinco herramientas sin requerir credenciales de Foundry real. |
| `summarize_case` retirada y las cuatro herramientas restantes bien configuradas | Iniciar sin cargar el prompt ni exigir la configuración del modelo. |
| Falta un parámetro de seguridad común obligatorio | Detener el arranque independientemente del catálogo. |

### Errores durante una llamada

El [manejo centralizado de excepciones del MCP Server](../adr/0014-centralizar-excepciones-en-el-mcp-server.md) distingue un error técnico de un resultado de negocio. Si el modelo falla, el servidor debe devolver un error sin generar un resumen alternativo. Si el procesador de pagos no responde, el servidor debe comunicar el fallo al Host. El veredicto `inconclusive` corresponde a una respuesta del procesador con evidencia insuficiente.

Esta decisión sustituye las respuestas de respaldo del diseño inicial que se conserva más adelante como referencia.

### Permisos de los dos clientes ficticios

El MCP Server de la demo [registrará explícitamente en Python](../adr/0012-registrar-herramientas-explicitamente.md) las cinco herramientas de la tabla. El [registro actual](../../mcp-server/src/mcp_server/server.py) todavía incluye dos herramientas del diseño inicial, `reverse_transaction` y `notify_customer`, que quedan fuera del alcance acordado.

| Herramienta | Cliente A | Cliente B |
| --- | --- | --- |
| `get_transactions` | Permitida | Permitida |
| `detect_duplicates` | Permitida | Permitida |
| `verify_payment` | Permitida | Permitida |
| `summarize_case` | Permitida | Permitida |
| `create_claim` | Requiere consentimiento | Denegada |

El Gateway [descubre las herramientas por MCP y consulta las políticas locales de OPA](../adr/0006-descubrir-herramientas-y-autorizar-por-yaml.md). El YAML del simulador asigna las cuatro consultas a ambos perfiles y reserva `create_claim` para el cliente A. El Gateway filtra `tools/list` según los permisos de la sesión y comprueba cada `tools/call`. Estas reglas también se aplican a las pruebas manuales.

Para probar la denegación por defecto, se puede omitir la política de `create_claim` en el YAML local. Con esa configuración, ambos clientes deben ver solo las cuatro consultas y cualquier llamada directa a `create_claim` debe rechazarse.

- **Cliente A.** Ve cinco herramientas. Si acepta registrar el reclamo por el posible cobro duplicado de S/ 899, el Host invoca `create_claim` a través del Gateway. La demo termina al mostrar el número devuelto por el banco simulado, por ejemplo `REC-0001`. Si rechaza la propuesta, el recorrido termina sin registrar el reclamo.
- **Cliente B.** Ve las cuatro herramientas de consulta. El recorrido termina con el resumen. Si se intenta invocar `create_claim` directamente, el Gateway debe rechazar la solicitud antes de que llegue al servidor.

La intervención del asesor, el extorno y el aviso posterior quedan fuera de la demo.

### Controles del MCP Server

Cada herramienta [declara sus requisitos de seguridad](../adr/0005-declarar-seguridad-por-herramienta.md). Por ejemplo, `get_transactions` exige el permiso `transactions:read` y limita la consulta a las tarjetas del cliente. Para `create_claim`, el componente común comprueba el permiso `claims:create`, la titularidad de los productos involucrados y el consentimiento vigente para los dos cargos seleccionados antes de registrar el reclamo.

El MCP Server consulta la [API de contexto de seguridad](../adr/0004-validar-titularidad-con-api-de-contexto.md) para comprobar que el producto pertenece al cliente de la sesión. El entorno local simula esta API en memoria.

Para comprobarlo, el cliente A puede usar `verify_payment` con dos movimientos propios. Si sustituye uno de ellos por un movimiento de la tarjeta del cliente B, el servidor debe rechazar la operación sin revelar datos del otro cliente. Ambos tienen permiso para ejecutar esa herramienta.

### Panel de trazabilidad del chat

En el entorno local, el desarrollador podrá seleccionar una petición del chat y ver los pasos que se ejecutaron en el Host, el Gateway, el MCP Server y los servicios simulados. El panel mostrará el componente, la operación, la duración y el resultado de cada paso. Omitirá tokens, credenciales y datos sensibles.

Por ejemplo, al consultar movimientos, el desarrollador podrá distinguir la autorización de la herramienta en el Gateway de la comprobación de titularidad en el MCP Server. Si una validación rechaza la solicitud, la traza terminará en el paso que la rechazó.

### Arranque del entorno local

La plantilla usará Python como punto de entrada para el arranque local y las pruebas. Los comandos deberán funcionar desde Bash y PowerShell con el entorno de Python correspondiente, sin depender de scripts específicos de una terminal.

El lanzador en Python tendrá dos modos. Una vez instaladas las dependencias, ambos funcionarán sin Docker ni internet con la [configuración predeterminada de Foundry simulado](../adr/0002-seleccionar-foundry-por-yaml.md).

| Modo | Componentes que inicia el lanzador | Cómo se controla el MCP Server |
| --- | --- | --- |
| `demo` | Mocks, MCP Server, Gateway y Host | El lanzador inicia y detiene el servidor junto con el resto del entorno. |
| `dev` | Mocks, Gateway y Host | El desarrollador inicia, depura y reinicia el servidor desde su IDE. |

En `dev`, el Gateway debe poder iniciarse antes que el MCP Server y conectarse cuando esté disponible. El desarrollador debe poder reiniciar el servidor y volver a consultar el catálogo sin reiniciar los demás componentes. Al cerrar el entorno, el lanzador solo detendrá los procesos que inició.

### Pruebas manuales opcionales

El [MCP Inspector oficial](../adr/0009-usar-mcp-inspector-externo.md) se ejecutará por separado. El procedimiento acordado está pendiente de implementación y prueba.

1. Con Node.js disponible y acceso a los paquetes, iniciar la interfaz con `npx @modelcontextprotocol/inspector` y abrir la URL local que imprime el comando.
2. Con el entorno local activo, solicitar una credencial temporal al CAS simulado desde la raíz del proyecto con `python -m dev.token --client A` o `python -m dev.token --client B`.
3. Elegir Streamable HTTP y la URL del Gateway, por defecto `http://127.0.0.1:8100/tools`. Conectarse con las credenciales de prueba del inspector. La credencial privada del Host debe permanecer en el Host.
4. En la pestaña Tools, consultar el catálogo, seleccionar `get_transactions` y ejecutar la consulta. Verificar que solo se devuelven movimientos del cliente de prueba.
5. Repetir con el otro cliente. Con las cinco herramientas publicadas, A verá cinco y B verá cuatro. Solo A verá `create_claim` y necesitará consentimiento para registrar el reclamo.
6. Al vencer la credencial, comprobar que se rechaza la siguiente solicitud. Repetir los pasos 2 y 3 para continuar.

### Pruebas de arquitectura

La [matriz de cumplimiento de la plantilla MCP](../Matriz-de-cumplimiento-MCP.md) vincula los controles del borrador con los componentes responsables, las pruebas ejecutadas y las validaciones pendientes.

La demo aportará dos perfiles y datos ficticios para las [pruebas reutilizables con pytest](../adr/0008-probar-la-arquitectura-con-pytest.md). Por ejemplo, la prueba de autorización comprobará que el cliente A descubre `create_claim` y el cliente B no la ve en `tools/list`. También comprobará que el Gateway rechaza una llamada directa del cliente B a `create_claim`. La prueba de detección del cobro duplicado de S/ 899 seguirá siendo específica de fraude.

## Diseño inicial del 18 de diciembre de 2026

Las secciones siguientes describen el flujo original de siete herramientas. Se conservan como referencia de la implementación actual mientras se adapta al alcance acordado.

El objetivo es demostrar cómo un agente atiende un reclamo de S/ 899.00 por una compra cobrada dos veces. La demo funciona sin internet y permite observar cada llamada desde el chat hasta el banco simulado. El único rol interno es el asesor.

**Decisión de ejecución.** El desarrollo y todas las pruebas locales usan procesos Python nativos. La demo se ejecuta sin internet, sin Docker y sin Compose. Docker queda reservado a la construcción remota de imágenes para un futuro despliegue en la nube.

**Guía de lectura.** Las vistas 1 a 5 cubren los actores, servicios, decisiones, herramientas y pantalla. Las vistas 6 a 10 detallan configuración, modelos, código, frontend y dependencias. Las vistas 11 a 13 muestran el login, la autorización y el extorno. Las vistas 14 y 15 separan la ejecución local y la futura nube. El plan define ocho cambios verificables.

## 1. Alcance y decisiones

| Estado | Decisión | Consecuencia |
| --- | --- | --- |
| Acordado | Tres proyectos Python independientes. El agente y el cliente MCP comparten el Host. | El cliente MCP solo necesita la dirección del Gateway. |
| Acordado | Una pantalla local con chat simulado y panel privado del asesor. | El cliente acepta registrar el reclamo. Solo el asesor confirma el extorno en el panel. |
| Acordado | Siete herramientas, tres formas de ejecución y cuatro anotaciones. | El caso combina reglas Python, llamadas a APIs y generación de texto. |
| Acordado | Carpetas en inglés y organización por funcionalidad, conocida como vertical slicing. | Cada herramienta reúne su contrato, su lógica y su adaptación a MCP. |
| Propuesta de frontend | Una página local con HTML, CSS y JavaScript nativo dentro del Host. | La misma aplicación FastAPI entrega los recursos y responde las solicitudes web. |
| Diseño actualizado | Pydantic Settings carga YAML por perfil en los tres proyectos. | Una variable de entorno puede modificar una clave. La demo prescinde del archivo `.env`. |
| Diseño actualizado | El Host y el Server seleccionan su proveedor de lenguaje de forma independiente. | El Gateway aplica políticas y transporta mensajes sin depender de un modelo. |
| Acordado | Se prueba localmente sin Docker, Compose, imágenes ni dependencias de nube. | Cuatro procesos Python y un navegador en la misma máquina. |
| Propuesta para la demo | El lanzador selecciona `mock` para Host y Server. | Funciona sin Ollama. Se puede probar el adaptador de Ollama por separado con el modelo ya instalado. |
| Despliegue futuro | Solo el sistema remoto de integración continua (CI) construye las imágenes Docker. | La aceptación local es independiente del registro, del proveedor de nube y de sus credenciales. |
| Pendiente para un entorno conectado | Acordar identidades, redes, destinos privados, proveedor y despliegue autorizados. | El perfil `prod` describe la configuración futura. No habilita un despliegue real. |

La referencia funcional es el apartado 2.4.1 del documento de arquitectura compartido, páginas 13 a 15. Los puertos, los identificadores y las reglas de esta prueba de concepto son propuestas para datos ficticios.

## 2. Diseño de alto nivel

### Procesos y límites

| Proceso local | Dirección | Responsabilidad y dependencias |
| --- | --- | --- |
| `mcp-host` | `http://127.0.0.1:8000` | Sirve la pantalla. El agente propone acciones y el cliente FastMCP envía las solicitudes. El Host obtiene del CAS la identidad y la confirmación. |
| `mcp-gateway` | `http://127.0.0.1:8100/tools` | Simula API Management (APIM) con FastAPI. Verifica identidad, esquema, límites y decisión de Open Policy Agent (OPA). |
| `mcp-server` | `http://127.0.0.1:8200/mcp` | FastMCP publica el catálogo. Cada herramienta valida su entrada y usa las reglas, APIs o el modelo que le corresponden. |
| `mocks` | `http://127.0.0.1:8300` | Un proceso reúne `/cas`, `/opa`, `/bank`, `/payments` y `/messages`. Los archivos de ejemplo solo aportan datos iniciales. |
| Ollama, opcional | `http://127.0.0.1:11434` | Servicio local con un modelo instalado previamente. Los dos clientes pueden usar el mismo proceso. |

El servicio de autorización simulado se identifica como CAS. Emite credenciales y realiza el canje de tokens. OPA decide qué operación permite la política. La API bancaria conserva los movimientos, reclamos y extornos en memoria.

### Frontend del Host

**Decisión propuesta.** El Host sirve una página HTML, estilos CSS y módulos JavaScript del navegador en `http://127.0.0.1:8000/`. FastAPI entrega la página y publica los recursos locales en `/assets`. La página intercambia JSON con el Host mediante `fetch`. No necesita otro proceso web, compilación de JavaScript, CDN ni fuentes remotas.

La interfaz es una consola interna de demostración. La columna izquierda simula lo que ve la clienta. La derecha pertenece al asesor autenticado. El usuario que controla el equipo de demostración ve ambas columnas. Un canal real para clientes requeriría separar las sesiones y las vistas.

| Zona | Datos y acciones | Quién decide |
| --- | --- | --- |
| Chat simulado | Conversación, importe, comercio, tarjeta enmascarada y resultado público. El cliente puede aceptar o cancelar el registro. | El Host comprueba que exista una propuesta vigente para esa conversación. |
| Panel privado | Par de cargos, diferencia de tiempo, evidencia, resumen y origen. Muestra el reclamo y la operación propuesta. | El Host comprueba la sesión y la asignación. El banco determina el importe. |
| Acciones del asesor | «Confirmar extorno de S/ 899» o «Dejar pendiente». El botón queda bloqueado durante el envío. | El banco comprueba la evidencia y la autorización privada antes de abonar. |
| Resultado | Constancia del abono y estado independiente del aviso. | El Host actualiza la pantalla con los resultados de las herramientas. |

#### Contrato entre el navegador y el Host

Todas las rutas parten del mismo origen. El navegador no se comunica directamente con el Gateway, el Server, el banco, CAS, OPA ni los modelos. Las siguientes rutas HTTP pertenecen al Host. El catálogo MCP conserva sus siete herramientas.

| Método y ruta | Entrada del navegador | Respuesta y control |
| --- | --- | --- |
| `GET /` y `GET /assets/{file}` | Solicitud de la pantalla. | Estructura y archivos públicos. Sin evidencia, saldos ni credenciales incrustados. |
| `POST /api/advisor/session` | Credenciales de la simulación local. | El Host valida al asesor con CAS y crea una sesión opaca. Los tokens de servicio permanecen en el backend. |
| `POST /api/chat/messages` | `conversation_id` si existe y `text`. | Devuelve la conversación, el mensaje público y una referencia de propuesta cuando corresponda. |
| `POST /api/chat/consent` | `conversation_id`, `proposal_id` y `accepted`. | El Host vincula el consentimiento al par en revisión. Solo una aceptación vigente permite invocar `create_claim`. |
| `GET /api/advisor/cases/{conversation_id}` | Referencia de conversación. | Presenta la evidencia y las acciones disponibles para el asesor asignado, incluso antes de crear el reclamo. |
| `POST /api/advisor/claims/{claim_id}/confirm` | Identificador en la ruta y protección contra solicitudes falsificadas. | El Host solicita la autorización privada e invoca `reverse_transaction` con el identificador. Rechaza argumentos como importe o aprobación. |
| `POST /api/advisor/claims/{claim_id}/defer` | Identificador en la ruta. | Conserva el estado pendiente y evita la llamada de extorno. |
| `DELETE /api/advisor/session` | Sesión actual. | Invalida la sesión y elimina de la pantalla la información privada. |

El Host conserva en memoria la conversación y la última respuesta validada para presentar el panel. La vista privada se actualiza al terminar cada acción. No requiere sondeo continuo. La API bancaria conserva la autoridad sobre el estado financiero. Si el Host pierde la sesión, exige una nueva identificación y revisión antes de autorizar cualquier escritura.

**Controles de la pantalla.** El Host valida sesión y asignación en cada petición. Usa una cookie opaca `HttpOnly` y `SameSite=Strict`, con `Secure` bajo HTTPS. Comprueba el origen y un token contra falsificación de solicitudes en los cambios de estado autenticados. El chat usa un esquema público independiente. La interfaz inserta mensajes como texto y evita almacenar contenido privado en `localStorage`. Las respuestas privadas usan `Cache-Control: no-store`.

| Estado | Acción visible | Comportamiento ante error |
| --- | --- | --- |
| Sesión ausente o vencida | Iniciar sesión. | Limpiar el panel. Una petición privada sin sesión recibe 401 y una solicitud sin permiso recibe 403. |
| Coincidencia en investigación | Revisar cargos y evidencia. | Si faltan datos, indicar «En revisión» y deshabilitar el extorno. |
| Cliente pendiente de responder | Aceptar o cancelar el reclamo en el chat. | Una propuesta vencida requiere revisar los cargos de nuevo. |
| `awaiting_confirmation` con evidencia vigente | Mostrar el segundo cargo y permitir confirmar o aplazar. | Una confirmación obsoleta devuelve 409 y obliga a actualizar el panel. |
| Solicitud en curso o resultado incierto | Mostrar «Verificando resultado» y bloquear el segundo clic. | El Server reconcilia la operación con el banco. La pantalla nunca supone que el abono ocurrió. |
| `reversed` o `resolved_no_duplicate` | Mostrar el resultado. Retirar el botón de extorno. | Un fallo del aviso no cambia el resultado financiero. |

### Inicio de sesión, permisos y delegación

La única persona que inicia sesión es el asesor. El chat representa a la clienta de la demo. El Host protege el panel y nunca entrega un token de servicio al navegador o al modelo.

| Momento | Quién actúa | Credencial o decisión |
| --- | --- | --- |
| Ingreso | El Host envía las credenciales ficticias a `POST /cas/login`. CAS valida al usuario y firma con su clave privada local. | JWT MCP de A01 válido por 15 minutos. El Host lo conserva en memoria y entrega al navegador una cookie opaca distinta. |
| Atención | El Host vincula la sesión con ATT-01. El Gateway contrasta la firma, el emisor, la audiencia y la vigencia. OPA evalúa la asignación y la herramienta. | El token ordinario habilita seis herramientas para A01 en la atención de ejemplo. El servidor registra siete y comprueba también las llamadas directas. |
| Consentimiento | La clienta acepta registrar el reclamo por el par MOV-1002 y MOV-1007. | El Host acredita esta aceptación para `create_claim`. No habilita el abono. |
| Confirmación | El asesor revisa REC-0001 y confirma S/ 899.00 desde el panel privado. El Host solicita a CAS el permiso específico. | JWT MCP de hasta 60 segundos. Liga sesión, asesor, atención, reclamo, segundo cargo, importe y moneda. La credencial viaja en la cabecera de esa llamada. |
| Canje | El Server se identifica con CAS. Para cada API recibe un token delegado diferente. | Vigencia máxima de 30 segundos, limitada por el permiso original. La API exige su propia audiencia. |
| Extorno | El banco recupera el reclamo, contrasta evidencia y autorización y consume la aprobación bajo el mismo bloqueo que registra el abono. | Solo MOV-1007 cambia. Dos solicitudes autorizadas para el mismo cargo devuelven EXT-0001 y el banco registra un solo abono. |
| Salida | El Host elimina la cookie y el estado local. CAS revoca `sid` y las autorizaciones pendientes. | Gateway, Server y APIs verifican que la sesión continúe activa. Si CAS no confirma la revocación, se bloquea el acceso y se reintenta la notificación. |

Las duraciones son parámetros propuestos para la prueba. El JWT inicial usa la audiencia lógica `http://127.0.0.1:8100/tools`. Gateway y Server protegen ese recurso. El banco exige `http://127.0.0.1:8300/bank`. Ni la sesión de transporte MCP ni las anotaciones constituyen autorización.

El contrato privado propuesto para el simulador incluye `POST /cas/login`, `/cas/consents`, `/cas/confirmations`, `/cas/exchange`, `/cas/introspect`, `/cas/logout` y `/opa/decision`. El Host solicita la confirmación y el Server tramita el canje. Cada enlace interno tiene identidad de servicio propia. El proxy descarta cabeceras ajenas de identidad y el Server comprueba al Gateway.

El Host genera y conserva el contexto privado. El simulador bancario obtiene el estado y los importes de su propio registro. Para recuperar una respuesta perdida, el Server consulta la constancia mediante una API interna autorizada. La recuperación no agrega una octava herramienta.

### Recorrido de una llamada

1. El asesor inicia la atención. El Host vincula la conversación con la sesión del asesor y con la tarjeta asignada. El chat solo recibe mensajes públicos.
2. El cliente inicializa la sesión de Model Context Protocol (MCP) con el Gateway mediante Streamable HTTP. El Gateway mantiene la sesión, los identificadores de solicitud y las respuestas del Server.
3. El cliente solicita `tools/list`. El Gateway consulta a OPA y el Server limita el catálogo según los permisos. La lista visible puede contener menos de siete herramientas.
4. El agente propone una acción. El Host verifica el estado de la conversación y envía `tools/call` al Gateway. La confirmación del panel sigue un canal privado del Host.
5. El Gateway vuelve a autorizar la solicitud. El Server comprueba la identidad del Gateway, el token destinado al recurso MCP y la asignación del caso.
6. Para cada API protegida, el Server pide al CAS un token limitado al destino y a la operación. Mantiene las credenciales fuera de los argumentos del modelo.
7. La herramienta devuelve un resultado estructurado. El Host presenta el resultado público en el chat y la evidencia en el panel privado.

**Límite de confianza.** El Gateway y el Server protegen un mismo recurso MCP lógico. El Server rechaza llamadas directas sin la identidad de servicio del Gateway. Los permisos de lectura y escritura se vuelven a evaluar aunque el cliente conozca el nombre de una herramienta. La identidad del asesor es distinta de la identidad del cliente atendido.

### Qué ocurre con los dos cargos

| Etapa | Herramienta | Resultado observable |
| --- | --- | --- |
| 1. Consulta | `get_transactions` | El banco devuelve dos cargos de Electro Perú en la tarjeta terminada en 4521. |
| 2. Detección | `detect_duplicates` | Python identifica `MOV-1002` y `MOV-1007`, separados por ocho segundos. Es una coincidencia candidata. |
| 3. Evidencia | `verify_payment` | El procesador simulado confirma una compra con dos cargos, dos compras distintas o evidencia insuficiente. |
| 4. Resumen | `summarize_case` | El panel presenta los hechos y el origen del texto. El modelo carece de autoridad para ordenar un abono. |
| 5. Reclamo | `create_claim` | Tras la aceptación del cliente, el banco registra `REC-0001`. Repetir el mismo par conserva el identificador. |
| 6. Extorno | `reverse_transaction` | El asesor confirma el segundo cargo. El banco devuelve S/ 899.00 y registra `EXT-0001`. El primer cargo permanece intacto. |
| 7. Aviso | `notify_customer` | Mensajería registra el resultado del banco. Si el envío queda incierto, se verifica antes de repetirlo. |

El extorno solo acepta `claim_id`. La autorización privada vincula asesor, reclamo, operación, importe y moneda. La API comprueba la autorización y la evidencia antes de registrar un abono nuevo. La actualización atómica por cargo permite recuperar la misma constancia ante solicitudes simultáneas.

Si la verificación es inconclusa, el reclamo queda en revisión. Si hubo dos compras válidas, el banco cierra el reclamo sin abono. Sin consentimiento, el flujo se detiene antes del alta.

## 3. Organización de los proyectos

Los nombres objetivo son `mcp-host/`, `mcp-gateway/`, `mcp-server/` y `mocks/`. El repositorio de partida contiene las carpetas `mcp-client-example/`, `mcp-gateway-example/` y `mcp-server-example/`. La implementación preparará las nuevas raíces sin borrar los ejemplos ni importar su catálogo. El único catálogo de la PoC se deriva de las siete herramientas de fraude. La muestra de contrato de `contracts/fraud/` sirve para pruebas de conformidad.

Cada proyecto incluye `config/`, `src/`, `tests/`, `pyproject.toml`, `uv.lock` y `README.md`. Cada equipo puede ejecutar su proyecto sin importar código de los otros dos.

| Proyecto | Ruta desde su raíz | Contenido |
| --- | --- | --- |
| Host | `src/mcp_host/features/duplicate_charge/` | `agent.py` propone la acción. `handler.py` coordina el caso. `schemas.py` define los mensajes. `ui/` contiene el chat y el panel. |
| Host | `src/mcp_host/shared/mcp_client/` | Conexión con el Gateway, descubrimiento de herramientas, llamadas y gestión de sesión. |
| Host | `src/mcp_host/shared/security/` | Identidad, consentimiento y confirmación del panel. El estado privado nunca se serializa en el chat. |
| Gateway | `src/mcp_gateway/features/list_tools/` | Aplica el filtro de descubrimiento. Conserva los esquemas y las anotaciones visibles. |
| Gateway | `src/mcp_gateway/features/call_tool/` | Comprueba la política por herramienta y por caso. Rechaza parámetros no permitidos. |
| Gateway | `src/mcp_gateway/shared/` | `proxy/` gestiona el transporte. `clients/` comunica con CAS y OPA. `security/` valida credenciales y límites. |
| Server | `src/mcp_server/features/<tool_name>/` | Una carpeta para cada una de las siete herramientas. Incluye `tool.py`, `schemas.py` y `handler.py`. |
| Server | `src/mcp_server/shared/` | `clients/` contiene banco, pagos y mensajería. `security/` gestiona permisos y canje. `models/` contiene tipos comunes. |
| Host y Server | `shared/llm/` dentro de cada paquete | `client.py` define la interfaz. `factory.py` selecciona el adaptador. `providers/` agrupa los tres proveedores. |
| Simulador | `mocks/{bank,payments,messages,cas,opa}/` | Un módulo por servicio simulado. `bank/` es el único propietario del saldo y las constancias. |

Los puntos de entrada son `main.py` en el Host y el Gateway, y `server.py` en el Server. Cada paquete tiene su propio `settings.py`. Los directorios de pruebas reproducen las carpetas funcionales y añaden `tests/integration/`.

### Tecnologías y bibliotecas por proyecto

El diseño usa **Python 3.13** y proyectos separados con `uv`. La lista distingue dependencias directas, adaptadores opcionales y herramientas de prueba. Las versiones siguientes forman una base propuesta para la PoC. Cada proyecto deberá resolver y fijar sus dependencias en su propio `uv.lock` al implementarse.

| Dependencia directa propuesta | Host | Gateway | Server | Mocks | Uso |
| --- | :---: | :---: | :---: | :---: | --- |
| `fastmcp==3.4.5` | Sí |  | Sí |  | Cliente y servidor MCP sobre Streamable HTTP. |
| `fastapi==0.162.0` | Sí | Sí |  | Sí | Página y API del Host, proxy del Gateway y simuladores. |
| `uvicorn==0.54.0` | Sí | Sí |  | Sí | Ejecutar las aplicaciones FastAPI. El Server arranca mediante FastMCP. |
| `pydantic==2.13.4` | Sí | Sí | Sí | Sí | Validar esquemas y separar las respuestas públicas de las privadas. |
| `pydantic-settings[yaml]==2.16.3` | Sí | Sí | Sí |  | Cargar el perfil, los archivos YAML y las variables del proceso. |
| `httpx==0.28.1` | Sí | Sí | Sí |  | Clientes HTTP asíncronos para CAS, OPA, APIs, Ollama y transporte del proxy. |
| `PyJWT[crypto]==2.15.1` |  | Sí | Sí | Sí | El CAS simulado firma los tokens. Gateway, Server y APIs validan firma, emisor, audiencia y vigencia. |
| `openai` y `azure-identity` | Opcional |  | Opcional |  | Adaptador para un despliegue compatible con OpenAI en Foundry. Autenticación mediante Microsoft Entra ID. |

Una celda vacía indica que el proyecto no declara la dependencia directamente. Por ejemplo, el Host conserva el token de CAS como una credencial opaca. La aplicación local arranca sin paquetes de Azure. La selección `foundry` exige instalar el grupo opcional y configurar el destino y la identidad.

**Decisión de compatibilidad.** La distribución independiente `fastmcp` proporciona `Client` y `FastMCP`. Para la línea elegida, el paquete `fastmcp-slim` exige `mcp>=1.24.0,<2` en sus componentes cliente y servidor. No se debe forzar `mcp>=2.2.0` en este conjunto. La comprobación aislada usó `mcp==1.30.0` como dependencia transitiva. La integración entre proyectos ocurre por HTTP.

| Función | Elección de diseño |
| --- | --- |
| Agente | Un flujo en Python conserva el estado del caso. El proveedor propone acciones y Pydantic valida la propuesta. La primera demo prescinde de un framework adicional de agentes. |
| Frontend | HTML, CSS y módulos JavaScript nativos. FastAPI usa `StaticFiles` para los recursos. El navegador usa `fetch` para la API. |
| Modelo local | El adaptador `OllamaClient` usa HTTPX y `POST /api/chat`. Ollama es un proceso opcional. El perfil simulado no carga un modelo. |
| Proxy MCP | FastAPI y HTTPX conservan el identificador de sesión, el tipo de respuesta y las respuestas en flujo. El proxy libera la conexión al cerrar o cancelar. |
| Banco en memoria | Un proceso con un solo trabajador, diccionarios, `decimal.Decimal` y `asyncio.Lock` para la sección de escritura. La exclusión solo cubre ese proceso. |
| Observabilidad | `logging` y `contextvars` de Python propagan un identificador de correlación. Se registran herramienta, decisión, tiempo y resultado sin secretos. |
| Pruebas de aplicaciones | Grupo de desarrollo con `pytest` y `pytest-asyncio`. Usar `httpx.MockTransport` para simular fallos de dependencias HTTP. |
| Pruebas de interfaz | Grupo de pruebas del Host con `pytest-playwright` y Chromium instalado previamente. El navegador de pruebas no es un requisito de ejecución de la demo. |

**Alcance de la verificación.** En un entorno aislado con Python 3.13 se comprobó que el cliente FastMCP responde a `ping` y descubre un catálogo vacío en memoria. Esta comprobación no cubre el transporte a través del Gateway, la interfaz ni las herramientas del caso. La instalación conjunta de los proyectos y las pruebas de navegador quedan para la implementación.

### Archivos del frontend dentro de la funcionalidad

Todas las rutas de la tabla parten de `mcp-host/src/mcp_host/features/duplicate_charge/`.

| Ruta | Responsabilidad |
| --- | --- |
| `ui/index.html` | Estructura de la pantalla. Permite identificar la sesión, el chat y el panel del asesor. |
| `ui/assets/styles.css` | Dos columnas en escritorio y secciones apiladas en pantallas estrechas. Estados y foco visibles. |
| `ui/assets/app.js` | Inicialización, cambios de sesión y actualización tras cada respuesta. |
| `ui/assets/chat.js` | Mensajes, propuesta y consentimiento del cliente simulado. |
| `ui/assets/advisor.js` | Evidencia, estado de la solicitud, confirmación y aplazamiento. |
| `ui/assets/api.js` | Peticiones al Host, protección de solicitudes y gestión de 401, 403 y 409. |
| `routes.py` y `schemas.py` | Rutas web de FastAPI y modelos separados para datos públicos y privados. |
| `handler.py` y `agent.py` | Orquestación y selección de herramientas. El cliente MCP reside en `shared/mcp_client/`. |

## 4. Selección del proveedor

Cada aplicación inyecta su propio cliente de modelo de lenguaje (LLM). El Host necesita propuestas de acción estructuradas. El Server necesita texto para resumir hechos. Cada interfaz local expone solo las operaciones de su consumidor.

| Proveedor | Host | Server | Conectividad |
| --- | --- | --- | --- |
| `mock` | Guion determinista con acciones conocidas. | Respuesta simulada marcada con `source=mock`. | Ninguna para el modelo. |
| `ollama` | Propone una acción que el Host valida. | Redacta el resumen con datos mínimos. | Servicio en la máquina local. |
| `foundry` | Puede proponer acciones en el entorno conectado. | Puede resumir con un despliegue autorizado. | Requiere endpoint, despliegue y autenticación. |

El Server usa `source=template` si debe redactar con la plantilla de respaldo. La plantilla es una función del caso y no requiere otro proveedor. Un fallo de Ollama nunca provoca el envío automático de datos a Foundry.

**Ejemplo de cambio.** Con el perfil local, `SERVER_LLM__PROVIDER=mock` sustituye solo el generador del resumen tras reiniciar el Server. El Host conserva su modo. Para utilizar Foundry se configura el adaptador conectado, se autoriza el destino y se reinicia solo el proceso afectado. La operación conserva sus argumentos públicos.

El Gateway no necesita un cliente LLM. El modelo nunca recibe tokens, datos completos de la tarjeta ni la autorización privada. Con un proveedor externo, el Host filtra datos sensibles antes de generar la solicitud. El Server envía solo los hechos imprescindibles.


## 5. Configuración YAML con Pydantic Settings

Los tres proyectos siguen la misma convención. Cada uno aporta sus propios cuatro archivos. El perfil se elige al arrancar mediante `APP_PROFILE`. Si la variable falta, la demo propone `local`. Valores distintos de `local`, `test` o `prod` detienen el inicio.

| Prioridad | Fuente | Comportamiento propuesto |
| --- | --- | --- |
| 1 | Variables del proceso | Usar `HOST_`, `GATEWAY_` o `SERVER_` y dos guiones bajos para separar niveles. |
| 2 | `config/application-{profile}.yaml` | Cargar solo el perfil elegido. |
| 3 | `config/application.yaml` | Aportar la base del proyecto, sin direcciones específicas de un ambiente. |
| 4 | Valores del modelo Pydantic | Completar solo valores opcionales. |

`settings.py` resuelve `config/` desde la raíz del proyecto. Registra una fuente de entorno y dos fuentes `YamlConfigSettingsSource` en ese orden mediante `settings_customise_sources`. El diseño usa `pydantic-settings[yaml]` y `env_nested_delimiter="__"`. Cada fuente YAML tiene su propia ruta. Los objetos anidados se combinan por clave. Las listas se sustituyen completas.

Los siguientes bloques definen el diseño de los doce archivos. Los perfiles de prueba usan los servicios simulados de una ejecución aislada. El perfil conectado omite a propósito las direcciones privadas que debe aportar el entorno.

### MCP Host

**mcp-host/config/application.yaml**

```yaml
http:
  port: 8000
mcp:
  timeout_seconds: 15
llm:
  temperature: 0.2
logging:
  level: INFO
```

**mcp-host/config/application-local.yaml**

```yaml
http:
  host: 127.0.0.1
mcp:
  gateway_url: http://127.0.0.1:8100/tools
security:
  cas_url: http://127.0.0.1:8300/cas
llm:
  provider: mock
  ollama:
    base_url: http://127.0.0.1:11434
    model: llama3.2
```

**mcp-host/config/application-test.yaml**

```yaml
http:
  host: 127.0.0.1
mcp:
  gateway_url: http://127.0.0.1:8100/tools
security:
  cas_url: http://127.0.0.1:8300/cas
llm:
  provider: mock
  temperature: 0
```

**mcp-host/config/application-prod.yaml**

```yaml
llm:
  provider: foundry
logging:
  level: INFO
```

### MCP Gateway

**mcp-gateway/config/application.yaml**

```yaml
http:
  port: 8100
  path: /tools
proxy:
  timeout_seconds: 12
limits:
  max_body_bytes: 262144
logging:
  level: INFO
```

**mcp-gateway/config/application-local.yaml**

```yaml
http:
  host: 127.0.0.1
proxy:
  server_url: http://127.0.0.1:8200/mcp
security:
  cas_url: http://127.0.0.1:8300/cas
  opa_url: http://127.0.0.1:8300/opa
```

**mcp-gateway/config/application-test.yaml**

```yaml
http:
  host: 127.0.0.1
proxy:
  server_url: http://127.0.0.1:8200/mcp
security:
  cas_url: http://127.0.0.1:8300/cas
  opa_url: http://127.0.0.1:8300/opa
```

**mcp-gateway/config/application-prod.yaml**

```yaml
logging:
  level: INFO
```

### MCP Server

**mcp-server/config/application.yaml**

```yaml
http:
  port: 8200
  path: /mcp
fraud:
  duplicate_window_seconds: 60
clients:
  timeout_seconds: 5
llm:
  temperature: 0.2
  timeout_seconds: 5
logging:
  level: INFO
```

**mcp-server/config/application-local.yaml**

```yaml
http:
  host: 127.0.0.1
security:
  cas_url: http://127.0.0.1:8300/cas
clients:
  bank_url: http://127.0.0.1:8300/bank
  payment_url: http://127.0.0.1:8300/payments
  notification_url: http://127.0.0.1:8300/messages
llm:
  provider: ollama
  ollama:
    base_url: http://127.0.0.1:11434
    model: llama3.2
```

**mcp-server/config/application-test.yaml**

```yaml
http:
  host: 127.0.0.1
security:
  cas_url: http://127.0.0.1:8300/cas
clients:
  bank_url: http://127.0.0.1:8300/bank
  payment_url: http://127.0.0.1:8300/payments
  notification_url: http://127.0.0.1:8300/messages
llm:
  provider: mock
  temperature: 0
```

**mcp-server/config/application-prod.yaml**

```yaml
llm:
  provider: foundry
logging:
  level: INFO
```

### Reglas de arranque y secretos

- El entorno proporciona las claves y las credenciales mediante identidad de servicio o un gestor de secretos. Los YAML versionados solo contienen parámetros públicos.
- Los perfiles `local` y `test` rechazan destinos remotos. El perfil `test` utiliza exclusivamente el modelo simulado. Los perfiles no heredan valores entre sí.
- En `prod`, cada aplicación exige `HTTP__HOST` y `SECURITY__CAS_URL` con su propio prefijo. Las direcciones de servicios deben usar HTTPS y pertenecer al conjunto autorizado.
- El Host exige `HOST_MCP__GATEWAY_URL`. El Gateway exige `GATEWAY_PROXY__SERVER_URL` y `GATEWAY_SECURITY__OPA_URL`. El Server exige las tres URLs de `clients`.
- Foundry requiere `LLM__FOUNDRY__ENDPOINT` y `LLM__FOUNDRY__DEPLOYMENT` con el prefijo del consumidor. Por ejemplo, el resumen usa `SERVER_LLM__FOUNDRY__ENDPOINT`. La identidad de servicio se configura fuera del YAML.
- Un perfil incompleto, una clave desconocida en YAML o un proveedor incompatible detienen el inicio. Ningún error activa un cambio automático de entorno.
- Los tiempos, el tamaño máximo, la ventana de 60 segundos y el modelo local son valores de ejemplo. El procesamiento debe respetar el tiempo restante de cada solicitud.

## 6. Pruebas nativas y despliegue futuro

### Entorno local y de pruebas

Los perfiles `local` y `test` no requieren Docker, un motor de contenedores, acceso a Azure ni una cuenta externa. La instalación debe preparar Python 3.13, uv, los entornos de cada proyecto, sus paquetes y los recursos web antes de desconectar la máquina. Para pruebas de navegador se prepara también Chromium.

El lanzador propuesto `scripts/start-local.ps1` usa `APP_PROFILE=local`, `HOST_LLM__PROVIDER=mock` y `SERVER_LLM__PROVIDER=mock`. Los dos ajustes de entorno prevalecen sobre YAML sin cambiar otras opciones. El perfil `test` mantiene ambos proveedores simulados. El YAML local del Server permite probar Ollama cuando se omite esa sustitución.

1. Comprobar paquetes locales y puertos. Si falta un recurso, informar cuál es. Evitar descargas automáticas.
2. Arrancar `mocks` en 8300, Server en 8200, Gateway en 8100 y Host en 8000. Esperar disponibilidad antes de continuar.
3. Abrir `http://127.0.0.1:8000/`. El cliente MCP solo usa `/tools`. La interfaz no conoce las credenciales internas.
4. Verificar ingreso, catálogo, evidencia, consentimiento, confirmación, constancia y revocación. Comprobar el resultado bancario y la ausencia de tráfico externo.
5. Detener únicamente los procesos creados por el lanzador. Reiniciar el simulador repone los datos ficticios. No se garantiza persistencia entre ejecuciones.

### Despliegue en nube, fase independiente

La propuesta mantiene el proveedor de nube abierto. No se autoriza ningún despliegue con este documento. Los archivos de construcción futuros se almacenan bajo `deploy/cloud/` y se ejecutan en un agente remoto de CI. El flujo local no construye, descarga ni ejecuta imágenes.

| Etapa | Decisión de diseño | Comprobación futura |
| --- | --- | --- |
| Construcción remota | Producir una imagen por aplicación para Host, Gateway y Server. Asociar el commit y la huella de cada imagen. | Escaneo, comprobación de dependencias y publicación en registro privado. |
| Entorno de ensayo | Usar un destino aislado con HTTPS, información ficticia e identidad administrada o equivalente. | El navegador accede solo al Host. Gateway, Server, servicios de permisos y APIs permanecen privados. |
| Integraciones | Sustituir simuladores por servicios autorizados cuando existan. Un simulador de ensayo exigiría aprobación y aislamiento propios. | Sin datos reales ni credenciales locales. El banco en memoria no se promueve como sistema financiero duradero. |
| Configuración | Establecer `prod` mediante el entorno, las identidades y los destinos aprobados. Inyectar secretos desde el servicio de secretos. | Fallo de arranque ante valores incompletos. Foundry solo si el destino y el modelo están autorizados. |
| Promoción | Aplicar primero a ensayo con autorización específica. Fijar la revisión previa de cada servicio antes de la promoción. | Verificar el flujo sintético, el acceso denegado y la reversión por huella de imagen. |

Si hay varias réplicas, la sesión del Host y el consumo único de autorizaciones necesitan estado compartido y duradero. La persistencia, la auditoría y las políticas corporativas deben resolverse antes de cualquier operación real.

## 7. Operación y aceptación

El orden de inicio sugerido es simuladores, Ollama opcional, Server, Gateway y Host. Se comprueban la conectividad local y el descubrimiento autorizado antes de iniciar el caso. Cada llamada conserva un identificador de correlación. El registro incluye herramienta, decisión, duración y resultado. Se excluyen tokens, mensajes completos y datos privados.

| Escenario por comprobar al implementar | Resultado esperado |
| --- | --- |
| Abrir la consola sin internet | La página, sus estilos y sus módulos cargan desde el puerto 8000. El navegador no solicita datos a otros orígenes. |
| Revisar la respuesta del chat | No incluye evidencia interna, credenciales, permisos del asesor ni acciones privadas. |
| Consultar una atención ajena o con sesión vencida | El Host rechaza la consulta. El panel queda vacío y el botón de confirmación desaparece. |
| Doble clic en la pantalla | El botón se deshabilita al enviar. Aunque dos llamadas lleguen al banco, solo una modifica el saldo. |
| Demo sin internet ni Ollama | El lanzador selecciona dos proveedores `mock`. El reclamo se completa con `source=mock`. |
| Server configurado con Ollama local apagado | El resumen usa `source=template` y no se envían datos a la nube. |
| Cambio del modelo del Server | El Host y el Gateway conservan sus ajustes. Se mantienen las siete firmas públicas. |
| Cambio a Foundry solo en el Server conectado | La herramienta de resumen informa la interacción externa. Las herramientas financieras conservan sus controles. |
| CAS u OPA indisponible al requerir autorización | El Gateway o el Server deniega la llamada y registra la causa. |
| Dos compras distintas o evidencia insuficiente | El banco no abona. El estado distingue rechazo de revisión pendiente. |
| Confirmación escrita en el chat sin aprobación privada | El banco rechaza el extorno. |
| Doble clic, ejecución simultánea o respuesta perdida | Existe un abono y una constancia para el segundo cargo mientras el banco conserve su memoria. |
| Error de mensajería | La constancia financiera se conserva. El sistema evita repetir a ciegas el aviso. |
| Reinicio de los simuladores | Se recuperan los datos iniciales. Se pierden los reclamos y extornos de esa ejecución. |

**Límite de la PoC.** La persistencia en memoria permite repetir la demo. Para operar con dinero real se necesitarían almacenamiento transaccional duradero, auditoría y controles aprobados. Los adaptadores, identidades y endpoints conectados quedan fuera de esta prueba local.

## Referencias técnicas

- [uv · Ejecución sin acceso a la red](https://docs.astral.sh/uv/reference/cli/#uv-sync--offline)
- [RFC 8725 · Validación de JWT](https://www.rfc-editor.org/rfc/rfc8725.html)
- [RFC 8693 · Canje de credenciales](https://www.rfc-editor.org/rfc/rfc8693.html)
- [OWASP · Autorización de transacciones](https://cheatsheetseries.owasp.org/cheatsheets/Transaction_Authorization_Cheat_Sheet.html)

- [FastAPI · Entrega de archivos estáticos](https://fastapi.tiangolo.com/tutorial/static-files/)
- [MDN · Solicitudes desde el navegador con Fetch](https://developer.mozilla.org/en-US/docs/Web/API/Fetch_API/Using_Fetch)
- [OWASP · Protección de las solicitudes contra falsificación](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html)
- [FastMCP · Cliente Python](https://gofastmcp.com/docs/clients/client)
- [FastMCP 3.4.5 · Distribución](https://pypi.org/project/fastmcp/3.4.5/)
- [HTTPX · Transporte asíncrono](https://www.python-httpx.org/async/)
- [PyJWT · Validación de tokens](https://pyjwt.readthedocs.io/en/stable/usage.html)
- [Ollama · API de chat](https://docs.ollama.com/api/chat)
- [Microsoft Foundry · Uso del cliente OpenAI](https://learn.microsoft.com/en-us/azure/foundry/how-to/model-inference-to-openai-migration)
- [Playwright para Python · Pruebas de navegador](https://playwright.dev/python/docs/intro)
- [Pydantic Settings · Fuentes y prioridades](https://docs.pydantic.dev/latest/concepts/pydantic_settings/#customise-settings-sources)
- [MCP · Transporte HTTP](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)
- [MCP · Autorización](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization)
- [MCP · Anotaciones](https://modelcontextprotocol.io/specification/2025-11-25/schema#toolannotations)
- [FastMCP · Autorización](https://gofastmcp.com/docs/servers/authorization)
