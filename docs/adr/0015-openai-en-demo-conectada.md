# Elegir el proveedor en el YAML local del Host y del MCP Server

## Decisión

Retiramos el perfil `connected` porque duplicaba las direcciones y los ajustes del entorno local. El [Host](../../mcp-host/config/application-local.yaml) elige el modelo del chat y el [Server](../../mcp-server/config/application-local.yaml) el del resumen en su propio `application-local.yaml`. Así se puede probar otro proveedor sin cambiar de perfil, reinstalar ni modificar el otro proceso, conforme al [ADR 0002](0002-seleccionar-foundry-por-yaml.md).

## Límites del perfil local

Ambos YAML empiezan con `llm.provider: mock` y `security.allowed_hosts: []`. La [demo predeterminada](0001-desplegar-solo-el-mcp-server.md) funciona sin internet. Solo la llamada al modelo puede salir del equipo. La escucha HTTP, el Gateway, CAS, el banco, los pagos, el simulador y Ollama siguen en loopback. El perfil `test` admite únicamente el simulador y `prod` exige Foundry externo.

- Para OpenAI se selecciona `openai`, se indica el modelo y se autoriza `api.openai.com` en `security.allowed_hosts`. El destino es fijo, `https://api.openai.com/v1/chat/completions`.
- Para Foundry se selecciona `foundry` y se indican el destino y el despliegue. Un servicio de prueba en loopback funciona sin token. Un recurso externo exige HTTPS, el nombre exacto en `security.allowed_hosts` y un token de Microsoft Entra del proceso correspondiente.

## Credenciales y arranque

En Git Bash, [demo.sh](../../demo.sh) inicia y detiene los cuatro procesos. `bash demo.sh dev` inicia el mismo entorno dejando el Server a cargo del IDE. La [preparación local](../../dev/demo_config.py) conserva el perfil `local` y coordina los puertos. **Iniciar la demo con un proveedor externo configurado y autorizado permite llamadas con coste sin otra confirmación.** Para trabajar sin conexión, deja ambos proveedores en `mock`.

El script admite únicamente `APP_PROFILE=local`. Fuera del entorno local, el [Server instalado](../../mcp-server/README.md#arrancar-el-server-desplegado) arranca con sus YAML del ambiente y su propia identidad.

Ambos modos reutilizan el par PEM de prueba incluido en `dev/fixtures`. La ruta privada se entrega al CAS. La pública se entrega al Gateway y al Server. Si falta uno de los archivos, el script detiene el arranque. [Claves de prueba](../fraud/Demo-local.md#claves-de-prueba-del-cas)

La demo y el modo `dev` usan contraseñas fijas para `cliente-a` y `cliente-b`. Cada uno de los cinco enlaces entre servicios usa su propio valor fijo de prueba, que el lanzador entrega a los dos procesos del enlace. Este reparto pertenece al arranque local de la demo. En un arranque independiente, cada proceso recibe las credenciales del entorno que lo inicia. [Cuentas de demo](../fraud/Demo-local.md#cuentas-de-demo)

Los YAML fijan el proveedor, el modelo, los destinos autorizados y las direcciones locales. En ambos modos, el lanzador lee la escucha efectiva de Host, Gateway y Server en el perfil `local`. Los simuladores usan su puerto habitual, `8300`. Antes de iniciar servicios, comprueba que sus puertos estén libres y, ante un conflicto, indica el servicio y el puerto. Cada proceso lee sus propios YAML y recibe del lanzador las rutas PEM y credenciales que le correspondan.

Antes de iniciar servicios, cada componente valida sus propios YAML locales e identifica la credencial que necesita. El lanzador respeta `HOST_CONFIG_DIR` y `SERVER_CONFIG_DIR`. Descarta las variables de la terminal que cambiarían el proveedor, modelo o destinos autorizados. El Server omite el modelo si el catálogo no lo requiere, según el [ADR 0013](0013-inicializar-dependencias-por-herramienta.md).

| Proveedor activo | Credencial del Host | Credencial del Server |
| --- | --- | --- |
| `mock`, `ollama` o Foundry en loopback | Ninguna | Ninguna |
| `openai` | `HOST_OPENAI_API_KEY` | `SERVER_OPENAI_API_KEY` |
| Foundry externo | `HOST_FOUNDRY_ACCESS_TOKEN` | `SERVER_FOUNDRY_ACCESS_TOKEN` |

El [lanzador](../../dev/model_access.py) entrega la clave de OpenAI como `OPENAI_API_KEY` solo al proceso que la requiere. Los tokens de Foundry conservan su nombre. Una credencial ausente o con formato inválido detiene el arranque antes de iniciar servicios. El diagnóstico identifica la variable sin mostrar su valor. Para cada proveedor externo, la terminal indica el componente y avisa de los posibles cargos.

En modo `dev`, el lanzador prepara el Host. El lanzador comprueba que el puerto del Server esté libre para el IDE, que lo abre al iniciar `dev.server`. `server.json` contiene la ruta al PEM público y las dos credenciales de enlace del Server. También guarda `SERVER_CONFIG_DIR` si el lanzador recibió esa ruta. El Server obtiene su credencial del entorno del depurador en cada reinicio. El archivo temporal del IDE, el Gateway y los simuladores nunca reciben claves ni tokens externos. Se ignoran el `.env` compartido y la clave global de OpenAI. Las [pruebas de arquitectura](../../tests/architecture/test_demo_configuration.py) verifican el aislamiento y la [guía del modelo](../fraud/Foundry.md) explica cómo configurar cada proceso.

El modelo solo propone lecturas o selecciona una redacción verificada. Las autorizaciones y el consentimiento siguen bajo control de la aplicación. Ante un fallo no se reintenta ni se cambia de proveedor, conforme al [ADR 0014](0014-centralizar-excepciones-en-el-mcp-server.md).
