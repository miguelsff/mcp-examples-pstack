# Adaptar la plantilla de MCP Server

Usa una copia limpia en Windows. No edites el proyecto de origen. Si ya tienes el repositorio local, ejecuta estas órdenes desde su raíz en Git Bash o PowerShell. Elige un destino nuevo.

```text
git clone --no-local . ../ensayo-mcp
cd ../ensayo-mcp
git status --short
```

La copia contiene la revisión confirmada, sin cambios locales. Espera una salida vacía de `git status`. Ejecuta las instrucciones siguientes desde la nueva raíz.

## 1. Comprobar el entorno

1. [Instala las dependencias y recorre la demo](fraud/Demo-local.md). A puede registrar un reclamo. B solo obtiene un resumen. Consulta **Trazabilidad** antes de salir.
2. Detén la demo. En [modo de desarrollo](fraud/Depurar-servidor.md), inicia y reinicia solo el Server desde el IDE. Cuando cierres el lanzador, detén también el Server en el IDE.
3. Si necesitas un cliente independiente, [prueba MCP Inspector](fraud/Inspector.md). No lo necesitas para los pasos siguientes.

Antes de modificar la copia, comprueba la sustitución automática:

```text
./mcp-server/.venv/Scripts/python.exe -m pytest -q --tb=short -c mcp-server/pyproject.toml tests/architecture
```

Espera `passed` sin errores ni omisiones. Pytest crea copias temporales del servidor y conserva el original. Cada catálogo de prueba contiene un solo cálculo. No necesitas iniciar ningún servicio. Los casos de sesión inician CAS en modo de seguridad. Los demás pueden usar respuestas controladas.

## 2. Incorporar una herramienta

Sigue la suma del ensayo para preparar tu propia operación. El código del cálculo vive en las pruebas, no en el paquete de entrega.

1. Define el contrato antes de implementar la regla. Fija nombre, argumentos válidos e inválidos, respuesta, permiso y comportamiento ante una denegación.
2. En el Server, agrupa esquemas, regla y declaración en `src/mcp_server/features/<nombre>/`. Separa la [regla pura](../tests/architecture/calculation.py) del [adaptador de la operación](../tests/architecture/operations.py). La suma recibe `left` y `right` enteros estrictos. Devuelve un objeto con `value` entero.
3. Declara la herramienta con `tool(...)`. Incluye título, descripción, esquemas, función, permiso, clasificación interna y anotaciones. La suma usa `math:add`, `Classification("read", "public", "low")`, `readOnlyHint=True` y `openWorldHint=False`. No requiere clientes externos. No copies el registro de ejecuciones de las pruebas a una herramienta de negocio.
4. Declara solo los recursos necesarios en `requires`. Para recursos nuevos adapta la configuración y la construcción del catálogo. No modifiques el transporte común. Si manejas productos protegidos o escrituras, define también los controles de titularidad y consentimiento. Las anotaciones nunca conceden permisos.

Para ensayar la suma en tu copia, crea `mcp-server/src/mcp_server/features/add/`. Copia allí [calculation.py](../tests/architecture/calculation.py). En esa misma carpeta crea `tool.py`:

```python
from pydantic import BaseModel, ConfigDict

from mcp_server.shared.context import Call
from mcp_server.shared.tool import Classification, tool
from .calculation import add


class Operands(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    left: int
    right: int


class Answer(BaseModel):
    value: int


async def addition(args: Operands, call: Call) -> Answer:
    return Answer(value=add(args.left, args.right))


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

**OPA:** [access.yaml de prueba](../tests/architecture/access.yaml). Esta regla de ejemplo limita el acceso al canal de A en local. Para la demo usa [mocks/opa/access.yaml](../mocks/opa/access.yaml).

```yaml
tools:
  add: {scope: 'math:add', roles: [customer_claims], applications: [host], environments: [local]}
```

Las pruebas usan el ambiente `test` y admiten además el rol técnico de su cliente de prueba. En la demo, inicia una sesión nueva tras conceder un permiso. CAS limita los permisos al emitir la sesión. El chat no invoca cualquier herramienta registrada. Para ofrecer una lectura por chat, [adapta el escenario del Host](../mcp-host/README.md#personalizar-los-ejemplos).

Comprueba las decisiones por MCP. Las pruebas cambian el YAML temporal durante la sesión, sin reiniciar el servidor.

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
2. Sustituye el contenido de `features/` de la demo por tu operación. Retira `shared/clients/`, `shared/models/` y `shared/llm/` si no los necesitas. Así eliminas los clientes de banco y pagos, los datos de fraude, el prompt y el modelo.
3. Reemplaza el registro completo, incluidas sus importaciones. Sigue el [registro de prueba](../tests/architecture/registry.py). Para una única suma, importa solo tu definición en vez de seleccionar catálogos por `TEST_CATALOG`. Por ejemplo, si declaraste `sum_tool` en `features/add/tool.py`:

```python
from .features.add.tool import sum_tool
from .settings import Settings
from .shared.security.identity import Credentials
from .shared.tool import Catalog

load_credentials = Credentials.load


def build_catalog(settings: Settings, http) -> Catalog:
    return Catalog([sum_tool])
```

4. Sustituye los YAML de fraude. Conserva solo las claves comunes. Para la prueba local usa estos dos archivos separados:

```yaml
# mcp-server/config/application.yaml
http: {host: 127.0.0.1, port: 8200, path: /mcp}
```

```yaml
# mcp-server/config/application-local.yaml
security: {cas_url: "http://127.0.0.1:8300/cas"}
```

5. Configura fuera del repositorio la clave pública `MCP_PUBLIC_KEY_FILE`, dos credenciales distintas (`MCP_GATEWAY_SERVER_TOKEN` y `MCP_SERVER_CAS_TOKEN`) y la audiencia `MCP_AUDIENCE`. Estas claves corresponden a `Credentials.load`, no al prefijo `FRAUD_` del ejemplo. El ensayo genera valores temporales y usa `application-test.yaml`. El lanzador de fraude no prepara estas credenciales genéricas.
6. Sustituye las entradas de publicación, políticas, contratos, escenarios y pruebas específicas por las de tu dominio. Conserva los componentes de pruebas locales fuera de la entrega. Elimina las entradas de fraude que ya no usas. No elimines los controles comunes.

## 5. Repetir la prueba e instalar el paquete

Ejecuta el ensayo de instalación en cualquiera de las dos terminales:

```text
./mcp-server/.venv/Scripts/python.exe -m pytest -q -c mcp-server/pyproject.toml tests/architecture/test_adaptation.py
```

[La prueba](../tests/architecture/test_adaptation.py) construye una wheel temporal sin los módulos de fraude. [El instalador](../tests/architecture/wheel_install.py) exporta las versiones de ejecución, instala el paquete en un entorno vacío y ejecuta `uv pip check`. El cliente, el Gateway y las políticas permanecen fuera del paquete.

Espera dos casos aprobados. En instalaciones separadas, la suma devuelve 7 y la multiplicación de 3 por 4 devuelve 12. Al suspender cada cálculo, el cliente autorizado pierde el acceso sin reiniciar el proceso. Estas wheels son material de prueba. **No las distribuyas.**

Repite el comando completo de `tests/architecture` del paso 1. Las expectativas de [conftest.py](../tests/architecture/conftest.py) son literales independientes. No las derives de la política, el catálogo ni la función que verificas.

**Límite de la prueba:** la suite común sustituye el registro y las herramientas por los de prueba. No acredita por sí sola tu nueva regla. Para probar otro cálculo:

1. Incorpora tu definición y sus módulos al instalador `registry` de `conftest.py`. Añade un catálogo al registro de prueba. Conserva los casos anteriores.
2. Añade un `Case` con entradas, salidas, anotaciones, permisos, respuesta esperada y otra operación no registrada. Añade su identificador en `ids`. Ajusta los dos YAML de prueba. El cliente de pruebas usa el rol `advisor` y las sesiones de A y B usan roles de cliente.
3. Comprueba la regla por separado. Si usas las aserciones de ejecución, conserva el contador de llamadas en el adaptador de prueba. Repite la suite completa y añade pruebas propias del paquete real.

Para distribuir el Server de tu dominio, sigue [la preparación de la entrega](../mcp-server/README.md#preparar-la-entrega-manual-en-powershell) con **tu** configuración y credenciales. La [prueba de la wheel de fraude](../tests/fraud/test_server_package.py) sirve de referencia antes del cambio. No la cuentes como prueba de tu dominio.

## Diagnóstico y evolución

| Síntoma | Qué comprobar |
| --- | --- |
| No inicia el Server | Busca el componente y la clave en el diagnóstico. Comprueba `APP_PROFILE`, el directorio absoluto `SERVER_CONFIG_DIR`, los dos YAML y las variables del proceso. El entorno prevalece sobre el YAML. |
| Falta `llm.provider` con `summarize_case` activa | Restaura proveedor y prompt o [retira el resumen](../mcp-server/README.md#cambiar-las-herramientas-activas). Con cuatro herramientas el Server no necesita modelo. El Host conserva el suyo. |
| Hay 401 o el catálogo está vacío | Renueva la sesión si la credencial venció. Comprueba registro, publicación explícita, permiso, rol, aplicación y ambiente. No copies tokens en comandos ni informes. |
| Una dependencia falla después del inicio | Busca el último paso en el panel. No confundas un error de ejecución con evidencia insuficiente. No repitas una escritura cuyo resultado no puedas confirmar. |
| Falla la instalación aislada | Comprueba CPython 3.13 y la caché de uv. Repite la preparación antes de desconectarte. No sustituyas el entorno vacío por el de desarrollo. |

Un cambio compatible conserva el nombre público. Si un campo opcional pasa a ser obligatorio, conserva la versión original durante la migración. Registra una segunda operación con sufijo `_v2`, esquema, publicación, política y pruebas propios. [La convención](adr/0012-registrar-herramientas-explicitamente.md) no crea versiones adicionales en la demo.

Consulta la [matriz de cumplimiento](Matriz-de-cumplimiento-MCP.md) para repetir las pruebas del proyecto original y distinguir sus límites.
