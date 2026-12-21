# Adaptar la plantilla de MCP Server

Si ya creaste la [copia de trabajo](../README.md#1-crea-una-copia-de-trabajo) y comprobaste la plantilla, continúa en [Incorporar una herramienta](#2-incorporar-una-herramienta). Si empiezas aquí, ejecuta estas órdenes desde la raíz del proyecto original en Windows con Git Bash o PowerShell. Elige un destino nuevo.

```text
git clone --no-local . ../mi-servidor-mcp
cd ../mi-servidor-mcp
git status --short
```

La copia contiene la revisión confirmada, sin cambios locales. Espera una salida vacía de `git status`. Ejecuta las instrucciones siguientes desde la nueva raíz.

## 1. Comprobar el entorno

1. [Instala las dependencias y prueba el arranque](../README.md#ejecutar-la-demo-sin-conexión). Para comparar los permisos de lectura y escritura, consulta las [cuentas de demo](fraud/Demo-local.md#cuentas-de-demo).
2. Detén la demo. Si además quieres probar el [depurador](fraud/Depurar-servidor.md) o [MCP Inspector](fraud/Inspector.md), cierra sus procesos antes de continuar.

Antes de modificar la copia, comprueba la configuración de la demo y la sustitución automática con esta orden.

```text
./mcp-server/.venv/Scripts/python.exe -m pytest -q --tb=short -c mcp-server/pyproject.toml tests/architecture
```

Espera `passed` sin errores ni omisiones. Pytest crea copias temporales del servidor y conserva el original. Cada catálogo del ensayo de sustitución contiene un solo cálculo. No necesitas iniciar ningún servicio. Los casos de sesión inician CAS en modo de seguridad. Los demás pueden usar respuestas controladas.

## 2. Incorporar una herramienta

Sigue la suma del ensayo para preparar tu propia operación. El código del cálculo vive en las pruebas, no en el paquete de entrega.

1. Define el contrato antes de implementar la regla. Fija nombre, argumentos válidos e inválidos, respuesta, permiso y comportamiento ante una denegación.
2. En el Server, agrupa esquemas, regla y declaración en `src/mcp_server/features/<nombre>/`. Separa la [regla pura](../tests/architecture/calculation.py) del [adaptador de la operación](../tests/architecture/operations.py). La suma recibe `left` y `right` enteros estrictos. Devuelve un objeto con `value` entero.
3. Declara la herramienta con `tool(...)`. Incluye título, descripción, esquemas, función, permiso, clasificación interna y anotaciones. La suma usa `math:add`, `Classification("read", "public", "low")`, `readOnlyHint=True` y `openWorldHint=False`. No requiere clientes externos. No copies el registro de ejecuciones de las pruebas a una herramienta de negocio.
4. Declara solo los recursos necesarios en `requires`. El [registro](../mcp-server/src/mcp_server/registry.py) identifica qué herramienta requiere cada recurso. Si añades uno, define sus parámetros en el único [settings.py del Server](../mcp-server/src/mcp_server/settings.py) y adapta la construcción del catálogo. Conserva el transporte común. Si manejas productos protegidos o escrituras, define también los controles de titularidad y consentimiento. Las anotaciones nunca conceden permisos.

Para ensayar la suma en tu copia, crea `mcp-server/src/mcp_server/features/add/`. Copia allí [calculation.py](../tests/architecture/calculation.py). En esa misma carpeta crea estos tres archivos:

**`schemas.py`**

```python
from pydantic import BaseModel, ConfigDict


class Operands(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    left: int
    right: int


class Answer(BaseModel):
    value: int
```

**`handler.py`**

```python
from mcp_server.shared.context import Call

from .calculation import add
from .schemas import Answer, Operands


async def addition(args: Operands, call: Call) -> Answer:
    return Answer(value=add(args.left, args.right))
```

**`tool.py`**

```python
from mcp_server.shared.tool import Classification, tool

from .handler import addition
from .schemas import Answer, Operands

sum_tool = tool(
    "add", "Sum two integers.", "math:add", Operands, Answer, addition,
    classification=Classification("read", "public", "low"),
    title="Addition", readOnlyHint=True, openWorldHint=False,
)
```

Si conservas la demo, escribe `from .features.add.tool import sum_tool` en [registry.py](../mcp-server/src/mcp_server/registry.py). Añade `sum_tool,` a `TOOLS`. Reinicia el Server. Crear la carpeta no registra la herramienta. Para un catálogo sin fraude, sigue la sección 4.

## 3. Publicar, autorizar y suspender

La publicación en el Gateway y el permiso de OPA son independientes. El ensayo usa copias temporales de ambos YAML. Para repetirlo con otra operación, añade cada entrada bajo el bloque `tools` existente. No dupliques la clave raíz.

**Gateway:** [publication.yaml de prueba](../tests/architecture/publication.yaml). En la demo corresponde a [mcp-gateway/config/publication.yaml](../mcp-gateway/config/publication.yaml).

```yaml
tools:
  add: {published: true}
```

**OPA:** [access.yaml de prueba](../tests/architecture/access.yaml). Esta regla de ejemplo limita el acceso al canal de A en `local` y `test`. En tu copia usa [mocks/opa/access.yaml](../mocks/opa/access.yaml).

```yaml
tools:
  add: {scope: 'math:add', roles: [customer_claims], applications: [host], environments: [local, test]}
```

Las pruebas usan el ambiente `test` y autorizan la suma solo para el rol `customer_claims`. En la demo, inicia una sesión nueva tras conceder un permiso. CAS limita los permisos al emitir la sesión. El chat no invoca cualquier herramienta registrada. Para ofrecer una lectura por chat, [adapta el escenario del Host](../mcp-host/README.md#personalizar-los-ejemplos).

Comprueba las decisiones por MCP con el catálogo de prueba. Estas pruebas no leen todavía tu nueva suma. Cambian el YAML temporal durante la sesión, sin reiniciar el servidor.

```text
./mcp-server/.venv/Scripts/python.exe -m pytest -q -c mcp-server/pyproject.toml tests/architecture/test_catalog.py tests/architecture/test_gateway.py tests/architecture/test_sessions.py -k addition
```

| Cambio o solicitud | Resultado esperado |
| --- | --- |
| Registrar solo la suma, publicar y autorizar a A | `tools/list` muestra solo `add`. `tools/call` con `{"left":2,"right":5}` devuelve `{"value":7}` en `structuredContent`. |
| Invocar la multiplicación disponible en el código, pero no registrada | No aparece en el catálogo. La llamada directa falla. |
| Consultar como B o retirar la regla de acceso | Catálogo vacío. La llamada directa devuelve `-32003`. El Gateway no reenvía la operación. |
| Omitir credenciales o enviar `"2"` en vez de un entero con sesión autorizada | Sin credenciales: HTTP 401. Con entrada inválida: `-32602`. No se ejecuta la suma. |
| Mantener el permiso y cambiar solo `published` a `false` | La suma desaparece incluso para A. El Gateway deniega la llamada directa. |
| Restaurar publicación y permiso | A vuelve a descubrir y ejecutar la suma. Para probar el mismo procedimiento con la demo, [suspende el registro](fraud/Demo-local.md#seguir-una-petición-y-localizar-un-rechazo). |

## 4. Retirar el ejemplo completo

[El ensayo aislado](../tests/architecture/isolated.py) crea la copia de trabajo de cada prueba. Para repetir la sustitución fuera del ensayo, aplica estos cambios **solo en tu copia**:

1. Conserva `mcp-server/pyproject.toml`, `uv.lock` y el paquete `src/mcp_server/` con `server.py`, `settings.py`, `adapters/` y la infraestructura compartida.
2. En `features/`, conserva solo `add/` y sus cuatro archivos. Retira `shared/clients/`, `shared/models/` y `shared/llm/`. Así eliminas los clientes de banco y pagos, los datos de fraude, el prompt y el modelo.
3. Reemplaza el registro completo, incluidas sus importaciones. Sigue el [registro de prueba](../tests/architecture/registry.py). Para una única suma, importa solo tu definición en vez de seleccionar catálogos por `TEST_CATALOG`. Por ejemplo, si declaraste `sum_tool` en `features/add/tool.py`:

```python
from .features.add.tool import sum_tool
from .settings import Settings
from .shared.security.identity import Credentials
from .shared.tool import Catalog


def load_credentials() -> Credentials:
    return Credentials.load(roles=("customer_claims", "customer_read"))


def build_catalog(settings: Settings, http) -> Catalog:
    return Catalog([sum_tool])
```

   En `load_credentials` declara los roles que el Server acepta. En este ejemplo ambos clientes pueden iniciar sesión, pero solo A tiene permiso para sumar.

4. Sustituye los YAML de fraude. Conserva solo las claves comunes. Para la prueba local usa estos dos archivos separados:

```yaml
# mcp-server/config/application.yaml
http: {host: 127.0.0.1, port: 8200, path: /mcp}
```

```yaml
# mcp-server/config/application-local.yaml
security: {cas_url: "http://127.0.0.1:8300/cas"}
```

5. En `mcp-gateway/config/publication.yaml` y `mocks/opa/access.yaml`, conserva solo los bloques de la suma de la sección 3. Mantén los YAML de `tests/architecture/` sin cambios. Conserva los entornos locales para ejecutar las pruebas. No los distribuyas.
6. Para el ensayo no necesitas configurar secretos. La comprobación siguiente genera una clave pública temporal (`MCP_PUBLIC_KEY_FILE`), dos credenciales distintas (`MCP_GATEWAY_SERVER_TOKEN` y `MCP_SERVER_CAS_TOKEN`) y la audiencia `MCP_AUDIENCE`. En otro ambiente, suministra esos valores fuera del repositorio. El lanzador y las variables `FRAUD_` de la demo no sirven para el registro genérico.

## 5. Instalar y probar tu copia

Ejecuta esta orden **solo después de la sustitución**. Ambas terminales admiten el mismo comando:

```text
./mcp-server/.venv/Scripts/python.exe -m pytest -q --tb=short -c mcp-server/pyproject.toml tests/architecture/check_adapted.py
```

[La comprobación de tu copia](../tests/architecture/check_adapted.py) no sustituye el registro ni las herramientas. Construye la wheel de tu directorio `mcp-server` y comprueba que no incluya los módulos de fraude. [El instalador](../tests/architecture/wheel_install.py) exporta las versiones de ejecución, instala el paquete en un entorno vacío y ejecuta `uv pip check`.

El proceso instalado usa tus dos YAML del Server y escucha en un puerto libre. El Gateway usa copias de tu publicación y de tu política en el ambiente `test`. La prueba simula la validación de CAS y emite credenciales efímeras con permisos fijos. No usa las contraseñas del chat.

Espera **un caso aprobado**. A descubre solo `add`. La suma de 2 y 5 devuelve 7. El Gateway oculta y bloquea la herramienta para B, tanto sin `math:add` como con ese permiso. La segunda credencial comprueba que OPA excluye el rol `customer_read`. La prueba suspende y restaura la publicación de `add` en el Gateway sin reiniciar el Server. Sin credenciales, la llamada devuelve HTTP 401.

Si aparece `Recurso no previsto en la wheel de cálculo`, revisa la ruta indicada. Antes de instalar, se comprueba el contenido de la wheel, no solo las importaciones activas. En `features/` se admiten únicamente los cuatro archivos de `add/` de la sección 2. No debe quedar ningún archivo en `shared/clients/`, `shared/models/` ni `shared/llm/`. Esta comprobación de rutas corresponde a la suma de la guía: no detecta código renombrado o incrustado en otro módulo. Para otro dominio adapta la lista de archivos permitidos y revisa el contenido del paquete.

**Control negativo opcional, solo en la copia.** Conserva fuera de `src/` el `features/context.py` original de fraude. Después de obtener el primer resultado correcto, vuelve a ponerlo en `mcp-server/src/mcp_server/features/context.py` sin importarlo. Repite la orden: debe detenerse antes de instalar e indicar esa ruta. Retíralo y confirma que la misma orden vuelve a pasar. No retires el `shared/context.py` común. Si el catálogo está vacío, comprueba el permiso y el ambiente `test` de la política.

## 6. Repetir la suite común

Desde la raíz de la copia adaptada, ejecuta las pruebas comunes. Excluye solo el [control del lanzador de la demo](../tests/architecture/test_demo_configuration.py). Ese archivo comprueba la configuración de proveedores de fraude y espera la sección `llm` que acabas de retirar.

```text
./mcp-server/.venv/Scripts/python.exe -m pytest -q -c mcp-server/pyproject.toml tests/architecture --ignore=tests/architecture/test_demo_configuration.py
```

Todos los casos deben pasar. Entre ellos hay [cinco pruebas de empaquetado y suspensión](../tests/architecture/test_adaptation.py). Tres comprueban el rechazo de archivos no previstos, como el contexto de fraude, un prompt en la carpeta de la suma y un cliente de API. Las otras dos instalan por separado la suma (2 + 5 = 7) y la multiplicación (3 × 4 = 12). Al suspender cada cálculo, el cliente autorizado pierde el acceso sin reiniciar el proceso. Restaurar la publicación devuelve el acceso. Estas wheels son material de prueba. **No las distribuyas.**

La suite usa sus propios YAML y catálogos de cálculo. No ejecuta `check_adapted.py` automáticamente. Por eso la prueba del paso 5 se ejecuta por separado. Las expectativas de [conftest.py](../tests/architecture/conftest.py) son literales independientes. No las derives de la política, el catálogo ni la función que verificas.

**Para probar otro cálculo**

1. Incorpora tu definición y sus módulos al instalador `registry` de `conftest.py`. Añade un catálogo al registro de prueba. Conserva los casos anteriores.
2. Añade un `Case` con entradas, salidas, anotaciones, permisos, respuesta esperada y otra operación no registrada. Añade su identificador en `ids`. Ajusta los dos YAML de prueba. Las pruebas usan `customer_claims` para el cliente A y `customer_read` para el cliente B.
3. Comprueba la regla por separado. Si usas las aserciones de ejecución, conserva el contador de llamadas en el adaptador de prueba. Repite la orden de este paso y añade pruebas propias del paquete real.

Al cambiar de dominio, sustituye también contratos, escenarios y pruebas de negocio. Para distribuir el Server, sigue [la preparación de la entrega](../mcp-server/README.md#preparar-la-entrega-manual-en-powershell) con tu configuración y las credenciales de la sección 4. La [prueba de la wheel de fraude](../tests/fraud/test_server_package.py) sirve de referencia antes del cambio. No la cuentes como prueba de tu dominio.

## Diagnóstico y evolución

| Síntoma | Qué comprobar |
| --- | --- |
| No inicia el Server | Busca el componente y la clave en el diagnóstico. Comprueba `APP_PROFILE`, el directorio absoluto `SERVER_CONFIG_DIR`, los dos YAML y las variables del proceso. En el arranque directo, el entorno prevalece sobre el YAML. En la demo, configura proveedor y puertos en los YAML locales. |
| Falta `llm.provider` con `summarize_case` activa | Restaura proveedor y prompt o [retira el resumen](../mcp-server/README.md#cambiar-las-herramientas-activas). Con cuatro herramientas el Server no necesita modelo. El Host conserva el suyo. |
| Hay 401 o el catálogo está vacío | Renueva la sesión si la credencial venció. Comprueba registro, publicación explícita, permiso, rol, aplicación y ambiente. No copies tokens en comandos ni informes. |
| Una dependencia falla después del inicio | Busca el último paso en el panel. No confundas un error de ejecución con evidencia insuficiente. No repitas una escritura cuyo resultado no puedas confirmar. |
| Falla la instalación aislada | Comprueba CPython 3.13 y la caché de uv. Repite la preparación antes de desconectarte. No sustituyas el entorno vacío por el de desarrollo. |

Un cambio compatible conserva el nombre público. Si un campo opcional pasa a ser obligatorio, conserva la versión original durante la migración. Registra una segunda operación con sufijo `_v2`, esquema, publicación, política y pruebas propios. [La convención](adr/0012-registrar-herramientas-explicitamente.md) no crea versiones adicionales en la demo.

Consulta la [matriz de cumplimiento](Matriz-de-cumplimiento-MCP.md) para repetir las pruebas del proyecto original y distinguir sus límites.
