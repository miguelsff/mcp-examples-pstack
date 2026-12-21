# Plantilla de MCP Server en Python

Este repositorio muestra cómo construir y probar un servidor [Model Context Protocol (MCP)](mcp-server/README.md) con herramientas que dependen de los permisos de cada cliente. El ejemplo investiga un cobro duplicado: consulta movimientos, compara cargos, contrasta el resultado con el procesador de pagos y, si el cliente lo autoriza, registra un reclamo.

**Si vas a crear otro servidor, parte de [`mcp-server/`](mcp-server/).** Es el único componente que se empaqueta para desplegar. El chat, el Gateway y los servicios simulados permiten probar el recorrido completo en tu equipo. Los datos son ficticios y registrar un reclamo no devuelve dinero.

## Ejecutar la demo local

En Windows, prepara los cuatro entornos con CPython 3.13 y [uv](https://docs.astral.sh/uv/). La instalación inicial puede descargar dependencias. El [par PEM de prueba](docs/fraud/Demo-local.md#claves-de-prueba-del-cas) ya está incluido.

```powershell
$env:UV_PYTHON = py -3.13 -c "import sys; print(sys.executable)"
uv sync --locked --project mocks
uv sync --locked --project mcp-server
uv sync --locked --project mcp-gateway
uv sync --locked --project mcp-host
```

Desde Git Bash, en la raíz del repositorio, ejecuta la demo.

```bash
bash demo.sh
```

Cuando aparezca **Demo lista**, abre la URL de **Chat** e ingresa con una cuenta de demo. El script comprueba los puertos configurados y, si alguno está ocupado, indica el servicio y detiene el arranque. La demo con los simuladores funciona sin internet, Docker ni credenciales de nube. [Cuentas de demo](docs/fraud/Demo-local.md#cuentas-de-demo)

1. **Cliente con permiso de registro.** Entra como `cliente-a` y pulsa **Me cobraron dos veces**. La frase queda en un borrador editable. Antes de pulsar **Enviar**, comprueba que no hay un mensaje nuevo ni una petición en **Trazabilidad**. Envía la frase original y revisa el resumen. Solo **Registrar reclamo** confirma la escritura. El primer registro devuelve `REC-0001`.
2. **Cliente de solo lectura.** Pulsa **Salir**, entra como `cliente-b`, elige **Tengo un cobro duplicado** y responde **S/ 35**. Esta sugerencia se envía directamente. Verás un resumen de dos compras distintas, sin opción de registro.
3. Pulsa **Intro** o **Ctrl+C** en la terminal del lanzador para detener los cuatro procesos.

## Elegir OpenAI o Foundry para la demo

El [Host](mcp-host/config/application-local.yaml) elige el modelo del chat y el [Server](mcp-server/config/application-local.yaml) el del resumen. En cada `application-local.yaml`, selecciona `llm.provider` y autoriza el destino externo en `security.allowed_hosts`. Puedes [combinar proveedores o conectar solo un componente](docs/fraud/Foundry.md). La orden de arranque es la misma en todos los casos.

| Proveedor | Variable para el Host | Variable para el Server |
| --- | --- | --- |
| `mock`, `ollama` o Foundry local | Ninguna | Ninguna |
| `openai` | `HOST_OPENAI_API_KEY` | `SERVER_OPENAI_API_KEY` |
| `foundry` en Azure | `HOST_FOUNDRY_ACCESS_TOKEN` | `SERVER_FOUNDRY_ACCESS_TOKEN` |

Por ejemplo, para probar ambos con OpenAI, configura `llm.provider: openai` y `security.allowed_hosts: [api.openai.com]` en los dos YAML. Introduce las claves en Git Bash. **La demo puede generar cargos al usar un proveedor externo.**

```bash
read -rsp "Clave del chat: " HOST_OPENAI_API_KEY
printf '\n'
read -rsp "Clave del resumen: " SERVER_OPENAI_API_KEY
printf '\n'
export HOST_OPENAI_API_KEY SERVER_OPENAI_API_KEY
bash demo.sh
```

Entra como `cliente-a`, escribe **Me cobraron dos veces** y pulsa **Enviar**. No habrá botones de ejemplo. En **Trazabilidad** verás las propuestas de lectura y el resumen de OpenAI. El importe se completa localmente y solo tú puedes confirmar el reclamo.

Si falta la credencial de un proveedor elegido, el script identifica la variable y detiene el arranque. Al terminar, cierra esa sesión de Git Bash. Para [volver al simulador](docs/fraud/Foundry.md#volver-al-simulador), restaura `mock` en ambos YAML y ejecuta la misma orden.

## Seguir una petición en el código

| Componente y puerto local | Responsabilidad | Dónde empezar |
| --- | --- | --- |
| [Host](mcp-host/README.md) · 8000 | Sirve el chat, mantiene la sesión y decide si hace falta aclarar qué compra revisar. | [Flujo de la conversación](mcp-host/src/mcp_host/features/duplicate_charge/review.py) |
| [Gateway](mcp-gateway/README.md) · 8100/tools | Filtra el catálogo y vuelve a autorizar cada llamada. | [Publicación de herramientas](mcp-gateway/config/publication.yaml) |
| [Server](mcp-server/README.md) · 8200/mcp | Registra las herramientas, valida permisos y ejecuta las reglas del dominio. | [Registro explícito](mcp-server/src/mcp_server/registry.py) y [herramientas](mcp-server/src/mcp_server/features/) |
| [Simuladores](mocks/README.md) · 8300 | Simulan identidad (CAS), políticas (OPA), banco, pagos y el modelo de lenguaje (Foundry). | [Permisos](mocks/opa/access.yaml) y [frases del chat](mocks/scenarios.yaml) |

En el [caso de cobro duplicado](docs/fraud/Arquitectura-MCP-Fraude.md), `get_transactions` lee los movimientos y `detect_duplicates` propone pares. Si hay varios, el Host pide una aclaración. Para el par elegido, `verify_payment` consulta al procesador y `summarize_case` presenta la evidencia. La quinta herramienta, `create_claim`, exige permiso y consentimiento para ese par. El [contrato](contracts/fraud/README.md) especifica entradas, resultados y errores.

## Cómo se aplican los lineamientos del borrador

La tabla relaciona el borrador de arquitectura **ARQ_REF_A1**, las [decisiones de diseño](docs/adr/) y los [criterios de aceptación](docs/Matriz-de-cumplimiento-MCP.md#correspondencia-con-el-prd). Los enlaces llevan a pruebas que puedes ejecutar localmente.

| Lineamiento | Qué comprueba la demo | Evidencia |
| --- | --- | --- |
| Identidad delegada y autorización (§2.4.2, §§2.5.2–2.5.4 y §2.5.8) | Dos canjes conservan la identidad del cliente. El Server verifica la titularidad. Un consentimiento no permite registrar otro par de cargos. | [Canjes](tests/fraud/test_transactions.py), [titularidad](tests/fraud/test_verification.py) y [consentimiento](tests/fraud/test_claim.py) · CA-09, 10 y 13 |
| Clasificación, descubrimiento y ciclo de vida (§§2.5.1 y 2.5.6) | Python declara los metadatos. Las políticas de publicación y acceso se configuran por separado. A descubre cinco herramientas y B cuatro. Suspender una herramienta bloquea también su invocación directa. | [Catálogos y suspensión](tests/fraud/test_customer_catalog.py) · CA-04, 07 y 08 |
| Separar consulta y análisis (§2.6.3) | La detección compara movimientos con una ventana de 60 segundos sin consultar al banco ni al modelo. Una coincidencia por sí sola no demuestra un doble cobro. | [Detección](tests/fraud/test_detection.py) y [veredictos](tests/fraud/test_summary.py) · CA-11 y 12 |
| Auditoría y protección de datos (§2.5.5 y §2.6) | La traza correlaciona componente, operación, duración y resultado. Permite localizar un rechazo sin exponer credenciales ni movimientos. | [Trazabilidad](tests/fraud/test_tracing.py) · CA-15 |
| Resiliencia (§2.5.7 y §2.6) | El Server valida al iniciar solo las dependencias necesarias. Si falla un proveedor, no inventa una respuesta. El Host no reenvía un registro de resultado incierto. | [Arranque](tests/architecture/test_common_startup.py), [fallos](tests/fraud/test_summary.py) y [registro](tests/fraud/test_claim.py) · CA-05 y 14 |

**Límite de la evidencia.** Estas pruebas no certifican un despliegue corporativo. Queda por validar la integración con los servicios reales, la clasificación oficial, la custodia de registros, la disponibilidad y [Foundry conectado](docs/fraud/Foundry.md). La [matriz de cumplimiento](docs/Matriz-de-cumplimiento-MCP.md) detalla los 18 criterios, las comprobaciones manuales y los controles externos pendientes. No se integran servidores MCP de terceros (§2.5.9); [Inspector](docs/fraud/Inspector.md) actúa como cliente.

## Probar y adaptar el servidor

Con los entornos instalados y la demo detenida, ejecuta desde la raíz:

```powershell
# Verifica que el servidor admite un catálogo sin dependencias de fraude.
./mcp-server/.venv/Scripts/python.exe -m pytest -q -c mcp-server/pyproject.toml tests/architecture

# Comprueba el caso de cobro duplicado con los servicios simulados.
./mcp-server/.venv/Scripts/python.exe -m pytest -q -c mcp-server/pyproject.toml tests/fraud
```

- Para [depurar desde el IDE](docs/fraud/Depurar-servidor.md), reinicia solo el Server y deja el resto del entorno activo.
- Para [adaptar la plantilla](docs/Adaptar-servidor.md), sustituye el catálogo en una copia limpia, ajusta publicación y permisos, y prueba el paquete instalado de forma aislada.
- Para validar cambios en el chat, consulta las [pruebas de navegador](mcp-host/README.md#personalizar-los-ejemplos). Para la suite completa, ejecuta por separado los [comandos de cada entorno](docs/Matriz-de-cumplimiento-MCP.md#repetir-las-pruebas).
