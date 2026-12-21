# Cambiar el modelo del chat o del resumen

El [Host](../../mcp-host/config/application-local.yaml) usa un modelo para proponer lecturas del chat. El [Server](../../mcp-server/config/application-local.yaml) lo usa para elegir la redacción de `summarize_case`. Cada uno lee `application.yaml` y su propio `application-local.yaml`. El Gateway no necesita modelo.

Tras [preparar los entornos](../../README.md#1-prepara-los-cuatro-entornos-una-vez), elige `llm.provider` en el YAML local de cada componente que quieras cambiar. Mantén `APP_PROFILE=local`. El arranque sigue siendo `bash demo.sh` desde la raíz en Git Bash. Reinicia la demo para aplicar cambios.

| Proveedor | Configuración en `application-local.yaml` | Acceso necesario |
| --- | --- | --- |
| `mock` | `llm.mock_url` apunta al simulador de la demo | Ninguno. Es la opción inicial |
| `ollama` | `llm.ollama.base_url` y `llm.ollama.model` | Servicio y modelo instalados en tu equipo |
| `openai` | `llm.openai.model` y autorización de `api.openai.com` | Clave propia del componente |
| `foundry` | `llm.foundry.endpoint` y `llm.foundry.deployment` | En loopback, ninguno. Para Azure, HTTPS, destino autorizado y token del componente |

Solo el modelo autorizado puede usar un destino externo. CAS, banco, pagos, Gateway y la escucha HTTP siguen en loopback. Si el Server no registra ninguna herramienta que necesite un modelo, omite la configuración del proveedor. Consulta el [ADR 0015](../adr/0015-openai-en-demo-conectada.md) para los perfiles y la migración del antiguo perfil `connected`.

## Credenciales de la demo

**Un proveedor externo puede generar cargos.** Usa datos ficticios. En la demo, el lanzador valida el formato de la credencial de cada consumidor antes de iniciar los servicios. El proveedor comprueba su vigencia cuando recibe una petición.

| `llm.provider` | Entorno del lanzador para el chat | Entorno del lanzador para el resumen |
| --- | --- | --- |
| `mock`, `ollama` o `foundry` en loopback | Ninguna | Ninguna |
| `openai` | `HOST_OPENAI_API_KEY` | `SERVER_OPENAI_API_KEY` |
| `foundry` en Azure | `HOST_FOUNDRY_ACCESS_TOKEN` | `SERVER_FOUNDRY_ACCESS_TOKEN` |

Puedes trabajar con copias externas. Copia `application.yaml` y `application-local.yaml` a un directorio distinto por componente. Define la ruta absoluta en `HOST_CONFIG_DIR` o `SERVER_CONFIG_DIR`. Tanto la validación previa como el proceso iniciado usan esa misma ubicación.

Introduce las credenciales mediante el entorno de la terminal. El lanzador ignora el archivo `.env`, la clave global `OPENAI_API_KEY` y las variables que cambiarían el modelo o los destinos autorizados. El Gateway y los simuladores quedan sin credenciales externas. En [modo de depuración](Depurar-servidor.md), el Server obtiene su credencial del entorno del IDE al arrancar. Consulta el [ADR 0015](../adr/0015-openai-en-demo-conectada.md).

## OpenAI en la demo

Para conectar solo el resumen, deja el Host con `mock`. En el `application-local.yaml` del Server, cambia `llm.provider` a `openai` y `security.allowed_hosts` a `[api.openai.com]`. Conserva `llm.openai.model` o elige otro modelo permitido. Desde la raíz, usa Git Bash con entrada oculta.

```bash
read -rsp "Clave del resumen: " SERVER_OPENAI_API_KEY
printf '\n'
export SERVER_OPENAI_API_KEY
bash demo.sh
```

Mientras el Host use `mock`, el chat conserva los botones del simulador. Para conectar también el chat, configura el YAML del Host con un modelo que admita respuestas JSON y exporta `HOST_OPENAI_API_KEY` antes de ejecutar la misma orden. El script entrega a cada consumidor su propia clave como `OPENAI_API_KEY`. Cierra la sesión de Git Bash al terminar. Para renovar una credencial, actualiza su variable y reinicia la demo.

Con ambos YAML configurados para OpenAI, los botones de ejemplo desaparecen. Entra como `cliente-a` y escribe «Me cobraron dos veces». En el recorrido completo hay cuatro propuestas de lectura y una selección de resumen. El Host envía la etapa y las lecturas permitidas. El Server envía el prompt y dos redacciones compatibles con la evidencia, sin movimientos ni importes. Valida la respuesta y sustituye `{importe}` en el equipo. El modelo no puede registrar un reclamo.

**Diagnóstico.** Si el destino no está autorizado o falta la credencial necesaria, la demo se detiene antes de iniciar servicios. Una credencial vencida puede pasar la validación local. Si el proveedor la rechaza, la llamada falla sin cambiar al simulador. Ante `upstream_unavailable`, revisa el paso en **Trazabilidad**, la vigencia de la credencial, el acceso al modelo y la cuota. Las [pruebas de conexión simulada](../../tests/fraud/test_local_providers.py) y [del resumen](../../tests/fraud/test_openai.py) no validan cuentas reales.

Para probar un proceso por separado, el [adaptador de OpenAI](../../mcp-host/src/mcp_host/shared/llm/providers/chat_completions.py) usa `OPENAI_API_KEY` en el entorno de ese proceso. En la demo usa las variables por componente de la tabla.

## Dos destinos locales

Con la configuración inicial, ambos componentes usan `llm.provider: mock` y `llm.mock_url: http://127.0.0.1:8300/foundry`. El Host consulta `GET /scenarios` y el Server, `POST /summary` sobre esa base.

Para probar el protocolo de Azure sin salir de la máquina, usa un segundo servicio local compatible con Chat Completions. En el `application-local.yaml` del componente elegido, actualiza la sección `llm` existente con el puerto y el despliegue de ese servicio. Por ejemplo, un servicio en el puerto 8400 podría usar esta configuración.

```yaml
llm:
  provider: foundry
  foundry:
    endpoint: http://127.0.0.1:8400
    deployment: prueba-resumen
```

Con Foundry en loopback, el adaptador omite la credencial aunque el proceso tenga un token. Si inicias el componente manualmente, retira las variables de entorno que sobrescriban el proveedor o los destinos autorizados.

Las siguientes pruebas comprueban ambos destinos desde la raíz sin preparar un segundo servicio.

```sh
uv run --offline --no-sync --project mcp-server python -m pytest -q -c mcp-server/pyproject.toml tests/fraud/test_foundry.py tests/fraud/test_server_package.py tests/fraud/test_local_providers.py
```

Las pruebas crean un segundo servicio en un puerto efímero. Una de ellas instala la wheel del Server una vez, verifica ambos simuladores, cambia solo el Host y luego solo el Server. Comprueba las solicitudes, el sentido del resumen, la cancelación y el registro tras consentir. Otras pruebas cubren la aclaración de un par, un intento fallido y la ausencia de conmutación.

## Foundry en Azure

Puedes combinar Azure en el Host con OpenAI en el Server. En ese caso, prepara el YAML del Host como se indica abajo y el del Server según el [ejemplo de OpenAI](#openai-en-la-demo).

En `application-local.yaml`, modifica las secciones existentes. Sustituye el recurso y el despliegue del ejemplo por los autorizados. En `security.allowed_hosts` va el nombre exacto del recurso, sin protocolo ni ruta.

```yaml
llm:
  provider: foundry
  mock_url: http://127.0.0.1:8300/foundry
  foundry:
    endpoint: https://mi-recurso.openai.azure.com
    deployment: mi-despliegue
security:
  allowed_hosts: [mi-recurso.openai.azure.com]
```

El componente rechaza destinos externos que no usen HTTPS o que falten en la lista de destinos autorizados. La configuración de ejemplo debe conservar las demás claves, entre ellas `security.cas_url`.

La URL HTTPS puede ser la raíz del recurso o su base `/openai/v1/`. No incluyas credenciales, parámetros de consulta ni fragmentos. El adaptador usa [Chat Completions v1 de Microsoft Foundry](https://learn.microsoft.com/en-us/azure/foundry/how-to/model-inference-to-openai-migration) por HTTP.

La identidad de servicio se gestiona fuera del repositorio. El adaptador añade el prefijo `Bearer` al token de Microsoft Entra del componente. Para el ejemplo mixto, con OpenAI en el Server y Azure en el Host, inicia la demo desde la raíz.

```bash
read -rsp "Token de Microsoft Entra del chat: " HOST_FOUNDRY_ACCESS_TOKEN
printf '\n'
read -rsp "Clave del resumen: " SERVER_OPENAI_API_KEY
printf '\n'
export HOST_FOUNDRY_ACCESS_TOKEN SERVER_OPENAI_API_KEY
bash demo.sh
```

Para usar Azure también en el Server, configura su recurso y despliegue en su propio YAML y proporciona `SERVER_FOUNDRY_ACCESS_TOKEN`. Cada vez que renueves el token, reinicia el proceso correspondiente.

- El Host requiere un despliegue con [modo JSON](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/json-mode). Envía la etapa y las lecturas admisibles, no el texto del cliente ni sus movimientos. El Host valida la propuesta, selecciona el par y controla el consentimiento. No hay botones del simulador.
- El Server envía el prompt y dos alternativas compatibles con la evidencia. Inserta el importe localmente tras validar la opción. El chat indica el origen del resumen.
- Cada llamada tiene un solo intento y un límite `llm.timeout_seconds` (5 s por defecto). Un error HTTP, un plazo vencido o una respuesta incompleta o inválida detienen la operación. No se siguen redirecciones ni se consulta otro proveedor.

La validación real sigue pendiente. Cuando tengas acceso aprobado, repite el recorrido con datos sintéticos y registra por separado los siguientes datos.

- La versión instalada, el componente y la fecha.
- Si el resumen coincide con el veredicto.
- Si el sistema respetó el consentimiento.

No registres tokens, cabeceras, mensajes ni datos de los cargos. Las pruebas de loopback y los transportes en memoria no acreditan conectividad ni permisos reales.

## Volver al simulador

1. Restaura `llm.provider: mock` en el YAML local de cada componente modificado. Si añadiste un bloque `llm.foundry` externo, retíralo o vuelve a comentarlo antes de vaciar `security.allowed_hosts`. El componente valida los destinos de Foundry configurados al arrancar.
2. Restablece `security.allowed_hosts: []` y comprueba que `llm.mock_url` apunte a `http://127.0.0.1:8300/foundry`. Cierra la sesión donde introdujiste credenciales.
3. Desde la raíz en Git Bash, ejecuta `bash demo.sh`. Comprueba que el chat muestra los ejemplos y que el resumen indica el origen simulado.
