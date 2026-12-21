# Arquitectura MCP para reclamos por cobro duplicado

**UC-FRAUD-001 · Alcance acordado para la plantilla**

El [cliente BCP inicia sesión en el canal simulado](../adr/0003-identidad-del-cliente-y-doble-canje.md) y consulta sus propios movimientos. El Host coordina la investigación. El Server detecta pares candidatos, consulta al procesador de pagos y prepara el resumen. Consulta los [diagramas de la plantilla](../../README.md#arquitectura-local) y la [secuencia del caso de fraude](#cómo-se-investiga-un-cobro).

## Del borrador a la demo local

El borrador **ARQ_REF_A1** presenta el escenario objetivo de atención al cliente en el apartado 2.4.2 (págs. 15–17). El siguiente esquema resume las relaciones de identidad, políticas y acceso a datos de ese escenario. Para ver qué procesos se ejecutan en tu equipo, consulta la [arquitectura local](../../README.md#arquitectura-local).

```mermaid
flowchart TB
    H["App del cliente<br/>Host MCP"] --> G["APIM IA<br/>AI Gateway"]
    H --> A["Auth Server<br/>Auth0"]
    A --> I["IdP de clientes"]
    G --> O["OPA<br/>Decisión de acceso"]
    G --> S["MCP Server"]
    S --> A
    S --> X["API de Seguridad<br/>de Contexto"]
    S --> P["APIM BS"]
    P --> B["APIs de negocio"]
    classDef control fill:#e6f4ff,stroke:#146297,color:#0d3857
    class A,I,O,X control
```

| Control del borrador | Cómo se comprueba en la demo |
| --- | --- |
| Identidad y emisión de tokens (§2.5.2, págs. 22–27) | El escenario de clientes propone un IdP federado con Auth0. El [CAS simulado](../../mocks/cas/) valida cuentas ficticias en `/cas/login` y emite el token del canal. No se ejecuta la federación. |
| Descubrimiento y autorización (§§2.5.1 y 2.5.3) | El Gateway representa a APIM IA. Consulta `/opa/decision` para [listar](../../mcp-gateway/src/mcp_gateway/features/list_tools.py) y vuelve a consultar para [ejecutar](../../mcp-gateway/src/mcp_gateway/features/call_tool.py). Si OPA deniega una llamada, el Gateway no la reenvía. |
| Titularidad (§2.5.3, pág. 35, pasos 20 y 21) | La API de Seguridad de Contexto se aloja en `/cas/context`. El [Server](../../mcp-server/src/mcp_server/shared/security/cas.py) consulta los productos actuales antes de acceder a datos protegidos. La demo guarda la asignación en memoria. |
| Identidad delegada (§2.5.8, págs. 47–48) | El [primer canje](../adr/0003-identidad-del-cliente-y-doble-canje.md) obtiene el token MCP. El segundo obtiene un token limitado al banco o a pagos. El Server llama directamente a las APIs simuladas, sin una instancia de APIM BS. |

Estas comprobaciones locales dejan pendientes la [integración corporativa y la validación de los controles externos](../Matriz-de-cumplimiento-MCP.md#controles-externos-pendientes).

## Cómo se investiga un cobro

Cuando `cliente-a` envía **Me cobraron dos veces**, el Host usa un token para MCP. El Server obtiene de CAS otro token limitado a la API y operación que necesita. La secuencia detalla la consulta y el registro. Agrupa las tres lecturas intermedias, que también requieren autorización.

```mermaid
---
config:
  sequence:
    width: 102
    actorMargin: 22
---
sequenceDiagram
    participant H as Host
    participant G as Gateway<br/>APIM IA
    participant O as OPA
    participant S as MCP Server
    participant A as Auth Server<br/>CAS
    participant X as API de<br/>contexto
    participant B as Banco
    H->>A: Inicio de sesión local (función del IdP)
    A-->>H: Token del canal
    H->>A: Primer canje con el token del canal
    A-->>H: Token MCP del cliente
    H->>G: tools/list
    G->>A: Valida la sesión
    G->>O: ¿Puede listar?
    O-->>G: Decisión por<br/>herramienta
    G->>S: tools/list
    S->>A: Valida sesión
    S-->>G: Catálogo de la sesión
    G-->>H: Lista filtrada
    H->>G: get_transactions
    G->>A: Valida la sesión
    G->>O: ¿Puede ejecutar?
    O-->>G: Permitir
    G->>S: get_transactions
    S->>A: Revalida sesión
    S->>X: Comprueba titularidad
    X-->>S: Tarjetas propias
    S->>A: Segundo canje
    A-->>S: Token de lectura
    S->>B: Consulta movimientos
    B-->>S: Cargos
    S-->>G: Cargos autorizados
    G-->>H: Movimientos
    Note over H,B: detect_duplicates → verify_payment → summarize_case
    opt Duplicado confirmado, permiso y consentimiento
        H->>A: Registra el consentimiento para el par
        A-->>H: Referencia de consentimiento
        H->>G: create_claim
        G->>A: Valida el consentimiento
        G->>O: ¿Puede registrar?
        O-->>G: Permitir
        G->>S: create_claim
        S->>A: Valida el<br/>consentimiento
        S->>X: Comprueba el par
        S->>A: Canje para<br/>registrar
        S->>B: Registra el reclamo
        B-->>S: REC-0001
        S-->>G: Reclamo en revisión
        G-->>H: REC-0001
    end
```

**¿Por qué verificar después de detectar?** La detección busca cargos de la misma tarjeta, comercio, importe y moneda separados por hasta 60 segundos. Si hay varios pares, el Host pide una aclaración. El procesador determina si corresponden a una sola compra y el modelo elige cómo presentar el resultado.

**¿Cuándo se registra?** Solo si se confirma el duplicado, el cliente tiene permiso y acepta la propuesta para ese par. **Cancelar** termina sin llamar a `create_claim`. Si OPA deniega una operación, el Gateway la bloquea antes de llegar al Server. Consulta el [ejemplo con importes](Ejemplo-deteccion-deterministica.md) y el [contrato de cada herramienta](../../contracts/fraud/README.md).

### Escenario de conversación para el cobro duplicado

El [simulador de Foundry](../adr/0002-seleccionar-foundry-por-yaml.md) entrega los [escenarios YAML](../../mocks/scenarios.yaml). El Host selecciona el que coincide con la frase del cliente. Este fragmento muestra cómo conectar las dos primeras herramientas.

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

En el chat, el Host pide a `summarize_case` que reutilice [la respuesta anterior del procesador](../../contracts/fraud/README.md#resumen-de-la-evidencia) para el mismo par y la misma sesión MCP. Cuando recibe una referencia sin esa petición o sin una respuesta reutilizable, el Server la comprueba con el procesador. El Host ofrece el registro solo con veredicto `confirmed` y permiso de escritura. Para ejecutarlo hace falta además el consentimiento del cliente para esos cargos.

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

El servidor [valida los requisitos al arrancar](../adr/0013-inicializar-dependencias-por-herramienta.md#validación-al-arrancar-fail-fast). El Host conserva su propia configuración.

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

El Gateway [descubre las herramientas por MCP y consulta las políticas locales de OPA](../adr/0006-descubrir-herramientas-y-autorizar-por-yaml.md). La [política de OPA](../../mocks/opa/access.yaml) asigna las cuatro consultas a ambos perfiles y reserva `create_claim` para el cliente A. El Gateway filtra `tools/list` según la [publicación](../../mcp-gateway/config/publication.yaml) y los permisos de la sesión. Repite ambas comprobaciones en cada `tools/call`. Estas reglas también se aplican a las pruebas manuales.

Para probar la denegación por defecto, retira temporalmente la regla de `create_claim` en `mocks/opa/access.yaml` y restáurala al terminar. Con esa configuración, ambos clientes deben ver solo las cuatro consultas y cualquier llamada directa a `create_claim` debe rechazarse.

- **Cliente A.** Ve cinco herramientas. Si acepta registrar el reclamo por el cobro duplicado confirmado de S/ 899, el Host invoca `create_claim` a través del Gateway. La demo termina al mostrar el número devuelto por el banco simulado, por ejemplo `REC-0001`. Si rechaza la propuesta, el recorrido termina sin registrar el reclamo.
- **Cliente B.** Ve las cuatro herramientas de consulta. El recorrido termina con el resumen. Si se intenta invocar `create_claim` directamente, el Gateway debe rechazar la solicitud antes de que llegue al servidor.

### Controles del MCP Server

Cada herramienta [declara sus requisitos de seguridad](../adr/0005-declarar-seguridad-por-herramienta.md). Por ejemplo, `get_transactions` exige el permiso `transactions:read` y limita la consulta a las tarjetas del cliente. Para `create_claim`, el componente común comprueba el permiso `claims:create`, la titularidad de los productos involucrados y el consentimiento vigente para los dos cargos seleccionados antes de registrar el reclamo.

El MCP Server consulta la [API de contexto de seguridad](../adr/0004-validar-titularidad-con-api-de-contexto.md) para comprobar que el producto pertenece al cliente de la sesión. El entorno local simula esta API en memoria.

Para comprobarlo, el cliente A puede usar `verify_payment` con dos movimientos propios. Si sustituye uno de ellos por un movimiento de la tarjeta del cliente B, el servidor debe rechazar la operación sin revelar datos del otro cliente. Ambos tienen permiso para ejecutar esa herramienta.

### Panel de trazabilidad del chat

El desarrollador [selecciona una petición del chat](Demo-local.md#seguir-una-petición-y-localizar-un-rechazo). El panel muestra el componente, la operación, la duración y el resultado de cada paso. Omite credenciales y datos sensibles. La traza de un rechazo termina en el componente que lo aplica.

### Arranque del entorno local

Ejecuta la [demo](../../README.md#ejecutar-la-demo-sin-conexión) con `bash demo.sh` en Git Bash. Usa `bash demo.sh dev` para [depurar el Server](Depurar-servidor.md). En ambos modos, el script coordina los procesos, usa por defecto el par PEM de prueba incluido y prepara la configuración de arranque. Con Foundry simulado, funciona sin Docker ni internet después de instalar las dependencias.

| Comando | Componentes que inicia | Cómo se controla el MCP Server |
| --- | --- | --- |
| `bash demo.sh` | Mocks, MCP Server, Gateway y Host | El script inicia y detiene el servidor junto con el resto del entorno. |
| `bash demo.sh dev` | Mocks, Gateway y Host | El desarrollador inicia, depura y reinicia el servidor desde su IDE. |

En `dev`, el Gateway inicia antes que el MCP Server y conecta cuando está disponible. El desarrollador puede reiniciar el servidor y volver a consultar el catálogo sin reiniciar los demás componentes. El lanzador solo detiene los procesos que inició.

### Pruebas manuales opcionales

El [MCP Inspector oficial](../adr/0009-usar-mcp-inspector-externo.md) funciona por separado. La [guía del Inspector](Inspector.md) usa `dev.token` con el entorno del Server para obtener una credencial temporal. Describe la conexión al Gateway por Streamable HTTP y cómo repetir la prueba tras el vencimiento sin abrir el chat. Puedes comprobar el contrato con pytest sin Node ni Inspector.

### Pruebas de arquitectura

La [matriz de cumplimiento de la plantilla MCP](../Matriz-de-cumplimiento-MCP.md) vincula los controles del borrador con los componentes responsables, las pruebas ejecutadas y las validaciones pendientes.

La [suite común](../Adaptar-servidor.md) usa cálculos sin módulos de fraude. Las [pruebas de la demo](../../tests/fraud/test_customer_catalog.py) comprueban que solo A descubre `create_claim` y que el Gateway rechaza una llamada directa de B. La detección del cobro duplicado de S/ 899 también es específica de fraude.
