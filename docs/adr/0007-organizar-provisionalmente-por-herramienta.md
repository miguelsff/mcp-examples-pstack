# Combinar Vertical Slice y arquitectura hexagonal en la plantilla MCP Server

Cada herramienta agrupa su definición, esquemas y lógica en una carpeta de `features/` (Vertical Slice). Las interfaces pequeñas permiten sustituir los servicios externos sin cambiar las reglas de negocio (arquitectura hexagonal).

El [adaptador de FastMCP](../../mcp-server/src/mcp_server/adapters/fastmcp_adapter.py) traduce las definiciones a MCP. Los [controles de seguridad](0005-declarar-seguridad-por-herramienta.md) y el manejo común de errores viven en `shared/`. Las reglas se pueden probar sin cargar FastMCP ni conectarse a un proveedor.

## Comparación previa a la integración

El servidor de fraude agrupaba la regla de detección y su definición MCP, pero su contexto común dependía de herramientas concretas. El antiguo ejemplo bancario aislaba el cálculo de cuotas del adaptador MCP, pero inicializaba juntos los clientes de cuentas, tarjetas y modelos. La plantilla combina la organización por herramienta del primero con las interfaces del segundo e inicializa solo los recursos necesarios.

| Tarea del desarrollador | Decisión para la plantilla |
| --- | --- |
| Añadir un cálculo local | Agrupar la regla, el esquema y la definición MCP en la carpeta de la herramienta, como en [detección](../../mcp-server/src/mcp_server/features/detect_duplicates/). La regla puede ser una función pura. |
| Sustituir un proveedor | Usar [interfaces pequeñas](../../mcp-server/src/mcp_server/features/ports.py) para las integraciones sustituibles. Cada herramienta recibe solo las dependencias que utiliza. |
| Cambiar la biblioteca MCP | Mantener la [definición de la herramienta](../../mcp-server/src/mcp_server/shared/tool.py) independiente del SDK. El [adaptador](../../mcp-server/src/mcp_server/adapters/fastmcp_adapter.py) la traduce al framework elegido. |
| Retirar la demo | [Inicializar solo lo requerido por las herramientas registradas](0013-inicializar-dependencias-por-herramienta.md). Mantener los controles comunes al cambiar el catálogo. |

### Comprobación anterior a la migración

El 20 de diciembre de 2026 pasaron 12 pruebas de detección en el servidor de fraude y 13 de cuotas y cuentas en el antiguo ejemplo bancario. Sin las demás herramientas, la regla de detección funcionó, pero no se pudo cargar la definición MCP de `detect_duplicates`: el contexto compartido importaba un cliente bancario que dependía de los esquemas de `create_claim`.

La [prueba de reutilización del servidor completo](0008-probar-la-arquitectura-con-pytest.md#prueba-de-reutilización-de-la-plantilla) se automatizó después en la [suite de arquitectura](../../tests/architecture/test_adaptation.py).

## Estructura de la plantilla

Estas rutas parten de [mcp-server/src/mcp_server/](../../mcp-server/src/mcp_server/). [Solo se despliega el Server](0001-desplegar-solo-el-mcp-server.md).

| Ruta | Responsabilidad |
| --- | --- |
| `features/<herramienta>/` | `tool.py` declara la operación, permisos y recursos. `schemas.py` define los datos. `handler.py` ejecuta la operación. Cada carpeta incluye solo lo que necesita, como las [reglas de detección](../../mcp-server/src/mcp_server/features/detect_duplicates/rules.py) o el [prompt de resumen](../../mcp-server/src/mcp_server/features/summarize_case/prompt.md). |
| `features/context.py`, `features/ports.py` y `features/schema.py` | Preparan las dependencias, las interfaces y los esquemas del caso de fraude. |
| [registry.py](../../mcp-server/src/mcp_server/registry.py) y [settings.py](../../mcp-server/src/mcp_server/settings.py) | El registro enumera las herramientas y sus requisitos. `Settings` valida la configuración necesaria para ese catálogo. |
| `shared/clients/`, `shared/models/` y `shared/llm/` | Integran el banco, el procesador y los proveedores de modelos de la demo. Se pueden retirar al sustituir fraude por un cálculo local. |
| `server.py`, `adapters/` y el resto de `shared/` | Arranque, transporte MCP, seguridad, trazabilidad y errores comunes. |

## Cambiar de dominio o de proveedor

Para sustituir fraude, sigue la [guía de adaptación](../Adaptar-servidor.md). Reemplaza las herramientas y el registro, retira los recursos del ejemplo y ajusta [publicación y permisos](0006-descubrir-herramientas-y-autorizar-por-yaml.md#publicación-en-el-gateway-local). La [prueba del paquete instalado](../../tests/architecture/check_adapted.py) comprueba que la suma funciona sin importar módulos de fraude.

Para cambiar entre [proveedores compatibles](../fraud/Foundry.md), selecciona el proveedor y su destino en el YAML del consumidor. Entrega la credencial a ese proceso cuando corresponda. La lógica y el contrato de `summarize_case` se conservan. Una API distinta requiere implementar y probar su adaptador antes de añadirla al [selector](../../mcp-server/src/mcp_server/shared/llm/factory.py).
