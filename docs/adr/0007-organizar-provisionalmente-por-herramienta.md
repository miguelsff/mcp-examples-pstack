# Combinar Vertical Slice y arquitectura hexagonal en la plantilla MCP Server

**Decisión aceptada para la plantilla.** La comparación recoge el punto de partida. Para el código vigente, consulta la [guía de adaptación](../Adaptar-servidor.md). Cada herramienta agrupa su definición, esquemas y lógica en una carpeta de `features/` (Vertical Slice). Los servicios externos se consumen mediante interfaces pequeñas y adaptadores sustituibles (arquitectura hexagonal).

FastMCP será el primer adaptador de transporte y registro. Los [controles de seguridad](0005-declarar-seguridad-por-herramienta.md) y el manejo común de errores permanecerán en `shared/`. Las reglas de negocio podrán probarse sin cargar FastMCP ni conectarse a un proveedor.

## Comparación previa a la integración

Vertical Slice agrupa lo que cambia al modificar una herramienta. La arquitectura hexagonal separa la lógica de negocio de los mecanismos para invocarla y de los servicios que consume. Ambos criterios pueden aplicarse juntos.

| Tarea del desarrollador | Vertical Slice inicial en `mcp-server` | Hexagonal en `mcp-server-example` | Híbrida elegida |
| --- | --- | --- | --- |
| Añadir un cálculo local | La carpeta de [detección](../../mcp-server/src/mcp_server/features/detect_duplicates/) reúne la regla, el esquema y la definición MCP. | El [cálculo de cuotas](../../mcp-server-example/src/mcp_server/application/installment.py) vive en la aplicación y se registra en el [adaptador MCP de tarjetas](../../mcp-server-example/src/mcp_server/infrastructure/mcp/tools/cards.py). | Mantener la regla y sus esquemas juntos. Una operación local puede ser una función pura. |
| Sustituir un proveedor | Existe una [interfaz para el modelo](../../mcp-server/src/mcp_server/shared/llm/client.py). El [contexto común](../../mcp-server/src/mcp_server/shared/context.py) construye clientes bancarios concretos. | Los [puertos](../../mcp-server-example/src/mcp_server/domain/ports.py) describen las operaciones que necesita la aplicación. Se pueden probar con implementaciones ficticias. | Usar interfaces pequeñas para las integraciones sustituibles. Cada herramienta recibe solo las dependencias que utiliza. |
| Cambiar la biblioteca MCP | El [registro común](../../mcp-server/src/mcp_server/shared/tool.py) usa FastMCP y contiene referencias a tipos de fraude. | El [adaptador MCP](../../mcp-server-example/src/mcp_server/infrastructure/mcp/server.py) concentra el registro del SDK y la traducción de errores. | Conservar los nombres, esquemas, anotaciones y permisos de cada herramienta en una definición independiente del SDK. El adaptador los traduce al framework elegido. |
| Retirar la demo | El [arranque](../../mcp-server/src/mcp_server/server.py) carga el prompt de fraude y el proveedor del modelo para todo el catálogo. | El [arranque predeterminado](../../mcp-server-example/src/mcp_server/infrastructure/bootstrap.py) construye los clientes de cuentas, tarjetas y modelos juntos. | [Inicializar solo lo requerido por las herramientas registradas](0013-inicializar-dependencias-por-herramienta.md). Mantener los controles comunes al cambiar el catálogo. |

### Comprobación anterior a la migración

El 20 de diciembre de 2026 pasaron 12 pruebas de detección en `mcp-server` y 13 de cuotas y cuentas en `mcp-server-example`. Con las demás herramientas excluidas de la importación, la regla de detección funcionó, pero la definición MCP de `detect_duplicates` no se pudo cargar. El contexto compartido importa el [cliente bancario](../../mcp-server/src/mcp_server/shared/clients/bank_client.py), que depende de los esquemas de `create_claim`. Eliminar una herramienta puede impedir cargar otra.

La [prueba de reutilización del servidor completo](0008-probar-la-arquitectura-con-pytest.md#prueba-de-reutilización-de-la-plantilla) se automatizó después en la [suite de arquitectura](../../tests/architecture/test_adaptation.py).

## Estructura de referencia para la plantilla

El desarrollador copia el proyecto completo. [Solo se despliega el MCP Server](0001-desplegar-solo-el-mcp-server.md). La demo utiliza las APIs del banco y del procesador de pagos, junto con Foundry. Quedan fuera del alcance RAG, las bases vectoriales y los servicios de búsqueda.

Esta vista muestra la distribución propuesta al tomar la decisión. Consulta el [registro del Server](../../mcp-server/src/mcp_server/registry.py) para ver qué herramientas se cargan hoy.

```text
mcp-examples-pstack/
    mcp-server/                  # Plantilla desplegable
    mcp-host/                    # Chat y trazabilidad locales
    mcp-gateway/                 # Publicación y control de acceso locales
    mocks/                       # Identidad, OPA, contexto, APIs y Foundry simulados
    contracts/fraud/             # Contratos y ejemplos para la demo
    tests/architecture/          # Pruebas reutilizables con pytest
    docs/
```

### Dentro del MCP Server

```text
mcp-server/
    pyproject.toml
    config/
        application.yaml
        application-local.yaml
        application-test.yaml
        application-prod.yaml
    src/mcp_server/
        server.py                # Arranque y cierre de recursos
        settings.py              # Configuración común y perfiles YAML
        registry.py              # Herramientas activas y sus dependencias
        shared/
            tool.py              # Definición, esquemas, permisos y anotaciones
            security/            # Identidad, canje de tokens, titularidad y consentimiento
            errors.py            # Clasificación y manejo común de errores
            telemetry.py         # Trazabilidad sin datos sensibles
        adapters/
            fastmcp_adapter.py   # Registro y transporte MCP
            foundry.py           # Acceso al proveedor configurado
        features/
            fraud/
                models.py        # Movimiento y par de cargos
                ports.py         # Operaciones requeridas del banco, pagos y modelo
                clients/
                    bank.py
                    payments.py
                get_transactions/
                    tool.py
                    schemas.py
                    handler.py
                detect_duplicates/
                    tool.py
                    schemas.py
                    handler.py
                    rules.py
                verify_payment/
                    tool.py
                    schemas.py
                    handler.py
                summarize_case/
                    tool.py
                    schemas.py
                    handler.py
                    prompt.md
                create_claim/
                    tool.py
                    schemas.py
                    handler.py
    tests/
        features/
        integration/
```

### Cómo adaptar el ejemplo

1. Crear una carpeta por herramienta dentro del caso de uso. En `tool.py` declarar su nombre, descripción, anotaciones, permisos, controles y dependencias. En `schemas.py` definir entradas y salidas. En `handler.py` implementar la operación.
2. Incluir archivos adicionales solo cuando hagan falta. Por ejemplo, `detect_duplicates` ejecuta sus reglas en Python. Solo `summarize_case` requiere un prompt y un modelo en el servidor. Su [lista de dependencias](../fraud/Arquitectura-MCP-Fraude.md#dependencias-de-las-herramientas) incluye también el banco y, cuando corresponde, el procesador.
3. Conectar las herramientas en el [registro explícito](0012-registrar-herramientas-explicitamente.md). El arranque valida e inicializa los recursos de las herramientas activas. Las integraciones se prueban por separado de las reglas. Un cálculo local puede prescindir de clientes y puertos externos.
4. Para probar la herramienta desde el chat o el inspector, configurar su [publicación en el Gateway y los permisos en OPA](0006-descubrir-herramientas-y-autorizar-por-yaml.md#publicación-en-el-gateway-local).

Al cambiar de caso de uso se reemplaza `features/fraud/`, se ajustan el registro, la configuración específica y las pruebas. Los módulos compartidos y los adaptadores reutilizables deben poder cargarse sin importar fraude. Los clientes del banco y pagos comparten los modelos del caso de uso sin importar esquemas privados de otras herramientas.

## Portabilidad entre ambientes

Azure es la referencia para los ejemplos. AWS es otro destino posible. Se eligen por separado el entorno de despliegue, la biblioteca MCP y los servicios que consume cada herramienta.

| Ejemplo | Local | Azure | Qué cambia |
| --- | --- | --- | --- |
| Resumir un reclamo con `summarize_case` | Foundry simulado | Microsoft Foundry | El [YAML selecciona el proveedor disponible](0002-seleccionar-foundry-por-yaml.md). La herramienta conserva el contrato de resumen. |
| Consultar movimientos con `get_transactions` | API bancaria simulada | API bancaria del ambiente | Configurar el destino y las credenciales del servicio. El contrato de movimientos se mantiene. |
| Exponer herramientas por MCP | FastMCP | Se puede mantener el mismo adaptador | Si el equipo cambia de framework, debe adaptar el registro y el transporte y volver a probar los contratos y controles de acceso. |

El cambio por configuración requiere que el adaptador esté implementado, instalado y probado. Un nuevo proveedor puede requerir código, credenciales y recursos propios. La demo local debe funcionar sin credenciales de nube ni Docker.

## Ejemplo de sustitución del modelo

Si un equipo despliega un modelo DeepSeek compatible en el mismo recurso de Foundry, puede seleccionar el despliegue desde el YAML una vez disponible el adaptador. Si decide consumir la API directa de otro proveedor, deberá incorporar y probar el adaptador correspondiente, registrarlo y validar su configuración. DeepSeek ilustra esta distinción y queda fuera de la implementación inicial.

El criterio de aceptación es que `summarize_case` conserve su lógica de negocio y su contrato al cambiar entre Foundry simulado y real. Hoy el [selector](../../mcp-server/src/mcp_server/shared/llm/factory.py) aún no conecta con Foundry real y el [esquema de salida](../../mcp-server/src/mcp_server/features/summarize_case/schemas.py) enumera orígenes concretos. Habrá que revisar ese campo antes de admitir un nuevo proveedor directo.
