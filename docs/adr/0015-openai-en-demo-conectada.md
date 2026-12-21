# Elegir el proveedor en el YAML local del Host y del MCP Server

## Decisión

Retiramos el perfil `connected` porque duplicaba las direcciones y los ajustes del entorno local. El [Host](../../mcp-host/config/application-local.yaml) elige el modelo del chat y el [Server](../../mcp-server/config/application-local.yaml) el del resumen en su propio `application-local.yaml`. Así se puede probar otro proveedor sin cambiar de perfil, reinstalar ni modificar el otro proceso, conforme al [ADR 0002](0002-seleccionar-foundry-por-yaml.md).

## Límites del perfil local

Ambos YAML empiezan con `llm.provider: mock` y `security.allowed_hosts: []`. La [demo predeterminada](0001-desplegar-solo-el-mcp-server.md) funciona sin internet. Solo la llamada al modelo puede salir del equipo. La escucha HTTP, el Gateway, CAS, el banco, los pagos, el simulador y Ollama siguen en loopback. Cuando el componente necesita modelo, `test` admite únicamente el simulador y `prod` exige Foundry externo.

- Para OpenAI se selecciona `openai`, se indica el modelo y se autoriza `api.openai.com` en `security.allowed_hosts`. El destino es fijo, `https://api.openai.com/v1/chat/completions`.
- Para Foundry se selecciona `foundry` y se indican el destino y el despliegue. Un servicio de prueba en loopback funciona sin token. Un recurso externo exige HTTPS, el nombre exacto en `security.allowed_hosts` y un token de Microsoft Entra del proceso correspondiente.

## Credenciales y arranque

En Git Bash, [demo.sh](../../demo.sh) inicia y detiene los cuatro procesos. `bash demo.sh dev` inicia el mismo entorno dejando el Server a cargo del IDE. La [preparación local](../../dev/demo_config.py) conserva el perfil `local` y coordina los puertos. **Iniciar la demo con un proveedor externo configurado y autorizado permite llamadas con coste sin otra confirmación.** Para trabajar sin conexión, deja ambos proveedores en `mock`.

El script admite únicamente `APP_PROFILE=local`. Fuera del entorno local, el [Server instalado](../../mcp-server/README.md#arrancar-el-server-desplegado) arranca con sus YAML del ambiente y su propia identidad.

Por defecto, ambos modos usan el par PEM de prueba de `dev/fixtures`. Para indicar otro par de prueba, define `FRAUD_PRIVATE_KEY_FILE` y `FRAUD_PUBLIC_KEY_FILE`. La ruta privada se entrega al CAS. La pública se entrega al Gateway y al Server. Si falta uno de los archivos, el script detiene el arranque. [Claves de prueba](../fraud/Demo-local.md#claves-de-prueba-del-cas)

La demo y el modo `dev` usan contraseñas fijas para `cliente-a` y `cliente-b`. Cada uno de los cinco enlaces entre servicios usa su propio valor fijo de prueba, que el lanzador entrega a los dos procesos del enlace. Este reparto pertenece al arranque local de la demo. En un arranque independiente, cada proceso recibe las credenciales del entorno que lo inicia. [Cuentas de demo](../fraud/Demo-local.md#cuentas-de-demo)

Los YAML fijan el proveedor, el modelo y los destinos autorizados. En ambos modos, el lanzador carga la configuración local de Host, Gateway y Server, comprueba sus puertos y el de los simuladores (8300) e identifica cualquier conflicto antes de iniciar servicios. Respeta `HOST_CONFIG_DIR` y `SERVER_CONFIG_DIR` y descarta variables que cambiarían el proveedor, modelo o destinos. El [Server omite el modelo](0013-inicializar-dependencias-por-herramienta.md) cuando el catálogo no lo necesita.

| Proveedor activo | Credencial del Host | Credencial del Server |
| --- | --- | --- |
| `mock`, `ollama` o Foundry en loopback | Ninguna | Ninguna |
| `openai` | `HOST_OPENAI_API_KEY` | `SERVER_OPENAI_API_KEY` |
| Foundry externo | `HOST_FOUNDRY_ACCESS_TOKEN` | `SERVER_FOUNDRY_ACCESS_TOKEN` |

Con `bash demo.sh`, el [lanzador](../../dev/model_access.py) comprueba la presencia y el formato de las credenciales externas necesarias antes de iniciar los servicios. Si falta una o su formato es inválido, indica la variable y se detiene sin mostrar el valor. Solo el proveedor puede confirmar su vigencia. Cada consumidor recibe su clave de OpenAI como `OPENAI_API_KEY` o su token de Foundry con el nombre de la tabla.

Con [`bash demo.sh dev`](../fraud/Depurar-servidor.md), el lanzador solo comprueba la credencial externa del Host. El IDE inicia `dev.server`, que selecciona y valida la credencial del Server en el entorno del depurador en cada arranque. El archivo temporal `server.json` contiene la ruta del PEM público, las dos credenciales de enlace del Server y, si se indicó al lanzador, `SERVER_CONFIG_DIR`.

El archivo temporal, el Gateway y los simuladores nunca reciben credenciales externas. No se usa un `.env` compartido ni la clave global de OpenAI. Las [pruebas de arquitectura](../../tests/architecture/test_demo_configuration.py) verifican el aislamiento. La [guía del modelo](../fraud/Foundry.md) detalla la configuración de cada proceso.

El modelo solo propone lecturas o selecciona una redacción verificada. Las autorizaciones y el consentimiento siguen bajo control de la aplicación. Ante un fallo no se reintenta ni se cambia de proveedor, conforme al [ADR 0014](0014-centralizar-excepciones-en-el-mcp-server.md).
