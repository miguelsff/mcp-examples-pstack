# Arquitectura MCP para reclamos por cobro duplicado

**UC-FRAUD-001 · Alcance acordado para la plantilla**

El [cliente BCP inicia sesión en el canal simulado](../adr/0003-identidad-del-cliente-y-doble-canje.md) y consulta sus propios movimientos. El agente detecta posibles duplicados, verifica la evidencia del procesador y presenta un resumen.

### Escenario de conversación para el cobro duplicado

El [simulador de Foundry](../adr/0002-seleccionar-foundry-por-yaml.md) propone al Host las consultas de la demo según un [escenario YAML](../../mocks/scenarios.yaml). Este fragmento muestra cómo conectar las dos primeras herramientas.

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

En modo simulado, el chat ofrece las tres frases como botones. **Me cobraron dos veces** prepara un borrador editable y no crea una petición hasta pulsar **Enviar**. Las otras dos sugerencias se envían directamente. Enviar cualquiera de las tres frases sin modificar inicia el mismo escenario. La referencia pasa la lista de movimientos del cliente autenticado a `detect_duplicates`. El MCP Server devuelve los posibles duplicados.

Con el escenario anterior, si el cliente comienza con «¿Cuánto saldo tengo?», el chat muestra las frases configuradas. El Host no consulta los movimientos.

### Decisiones del Host después de la detección

El [módulo Python de fraude del Host](../../mcp-host/src/mcp_host/features/duplicate_charge/review.py) decide cómo continuar. La misma regla se aplica con Foundry simulado y real.

| Resultado de `detect_duplicates` | Acción del Host |
| --- | --- |
| Ninguna coincidencia | Informar al cliente y finalizar la revisión sin llamar a `verify_payment`. |
| Un solo par compatible con la descripción | Enviar ese par de cargos a `verify_payment`. |
| Varios pares compatibles o una descripción que no coincide | Preguntar por comercio, fecha o importe y esperar. Cada respuesta se contrasta con los candidatos de la misma conversación, sin repetir la consulta ni la detección. |

Por ejemplo, si hay dos posibles compras duplicadas de S/ 35 y S/ 45,50, el Host puede preguntar por el importe. Si el cliente responde «S/ 35», el Host verifica solo los dos cargos de ese importe. Esta respuesta continúa la revisión en curso.

Tras la verificación, el Host solicita el resumen mediante `summarize_case` en la misma sesión MCP. El Server [contrasta la referencia con la respuesta del procesador](../../contracts/fraud/README.md#resumen-de-la-evidencia) sin repetir la verificación del par elegido. El resumen también funciona por separado: si no hay una verificación previa utilizable, comprueba la referencia consultando al procesador. Registrar el reclamo requiere permiso y consentimiento para esos cargos.

### Objetivos didácticos de la plantilla

La demo conserva cinco herramientas. La [consulta y la detección se mantienen separadas](../adr/0011-separar-consulta-y-deteccion.md) para poder probar el análisis determinístico con datos ficticios. El [ejemplo de S/ 899](Ejemplo-deteccion-deterministica.md) detalla ambas llamadas y las anotaciones de comportamiento de MCP.

### Dependencias de las herramientas

La plantilla [inicializa las dependencias que requiere el catálogo registrado](../adr/0013-inicializar-dependencias-por-herramienta.md). La tabla identifica los recursos que usa la lógica de negocio de cada herramienta, además del transporte y los controles de seguridad aplicables.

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

### Permisos de los dos clientes ficticios

El MCP Server de la demo [registra explícitamente en Python](../../mcp-server/src/mcp_server/registry.py) las cinco herramientas de la tabla.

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

### Controles del MCP Server

Cada herramienta [declara sus requisitos de seguridad](../adr/0005-declarar-seguridad-por-herramienta.md). Por ejemplo, `get_transactions` exige el permiso `transactions:read` y limita la consulta a las tarjetas del cliente. Para `create_claim`, el componente común comprueba el permiso `claims:create`, la titularidad de los productos involucrados y el consentimiento vigente para los dos cargos seleccionados antes de registrar el reclamo.

El MCP Server consulta la [API de contexto de seguridad](../adr/0004-validar-titularidad-con-api-de-contexto.md) para comprobar que el producto pertenece al cliente de la sesión. El entorno local simula esta API en memoria.

Para comprobarlo, el cliente A puede usar `verify_payment` con dos movimientos propios. Si sustituye uno de ellos por un movimiento de la tarjeta del cliente B, el servidor debe rechazar la operación sin revelar datos del otro cliente. Ambos tienen permiso para ejecutar esa herramienta.

### Panel de trazabilidad del chat

El desarrollador [selecciona una petición del chat](Demo-local.md#seguir-una-petición-y-localizar-un-rechazo). El panel muestra el componente, la operación, la duración y el resultado de cada paso. Omite credenciales y datos sensibles. La traza de un rechazo termina en el componente que lo aplica.

### Arranque del entorno local

Ejecuta la [demo](Demo-local.md) con `bash demo.sh` en Git Bash. Usa `bash demo.sh dev` para [depurar el Server](Depurar-servidor.md). En ambos modos, el script coordina los procesos, usa el par PEM de prueba incluido y prepara la configuración de arranque. Con Foundry simulado, funciona sin Docker ni internet después de instalar las dependencias.

| Comando | Componentes que inicia | Cómo se controla el MCP Server |
| --- | --- | --- |
| `bash demo.sh` | Mocks, MCP Server, Gateway y Host | El script inicia y detiene el servidor junto con el resto del entorno. |
| `bash demo.sh dev` | Mocks, Gateway y Host | El desarrollador inicia, depura y reinicia el servidor desde su IDE. |

En `dev`, el Gateway inicia antes que el MCP Server y conecta cuando está disponible. El desarrollador puede reiniciar el servidor y volver a consultar el catálogo sin reiniciar los demás componentes. El lanzador solo detiene los procesos que inició.

### Pruebas manuales opcionales

El [MCP Inspector oficial](../adr/0009-usar-mcp-inspector-externo.md) funciona por separado. La [guía del Inspector](Inspector.md) explica cómo obtener una credencial temporal con `python -m dev.token --client A` o `python -m dev.token --client B`. Describe la conexión al Gateway por Streamable HTTP. También explica cómo repetir la prueba tras el vencimiento sin abrir el chat. Puedes comprobar el contrato con pytest sin Node ni Inspector.

### Pruebas de arquitectura

La [matriz de cumplimiento de la plantilla MCP](../Matriz-de-cumplimiento-MCP.md) vincula los controles del borrador con los componentes responsables, las pruebas ejecutadas y las validaciones pendientes.

La [suite común](../Adaptar-servidor.md) usa cálculos sin módulos de fraude. Las [pruebas de la demo](../../tests/fraud/test_customer_catalog.py) comprueban que solo A descubre `create_claim` y que el Gateway rechaza una llamada directa de B. La detección del cobro duplicado de S/ 899 también es específica de fraude.
