# Cambiar el modelo del chat o del resumen

El Host y el Server leen sus propios YAML. El Host pide propuestas de lectura; el Server solo pide al modelo que elija una redacción para `summarize_case`. El Gateway no necesita modelo. No hace falta reinstalar ni añadir paquetes de Azure para cambiar de destino.

## OpenAI en la demo

Con los [cuatro entornos instalados](Demo-local.md), guarda la clave completa en `OPENAI_API_KEY` en el entorno de la terminal o en el archivo `.env` de la raíz, excluido de Git. El entorno tiene prioridad. No pegues la clave en el chat, en un argumento de terminal, en el YAML ni en [la plantilla](../../.env.example). No hacen falta el identificador del proyecto, el de seguimiento ni los datos del propietario.

Desde la raíz, usa `./mcp-server/.venv/Scripts/python.exe -m dev demo` con una de estas opciones:

| Opción | Chat del Host | Resumen del Server |
| --- | --- | --- |
| Sin opción | Simulado, con botones | Simulado |
| `--openai server` | Simulado, con botones | OpenAI |
| `--openai host` | OpenAI, sin botones | Simulado |
| `--openai` | OpenAI, sin botones | OpenAI |

Por ejemplo, con `--openai`, entra como `cliente-a` y escribe «Me cobraron dos veces». En el recorrido completo hay cuatro propuestas de lectura y una selección de resumen. Cada llamada puede generar cargos. El Host envía la etapa y las lecturas permitidas, no el mensaje del cliente. El Server envía el prompt y dos redacciones compatibles con la evidencia, sin movimientos ni importes. Valida la respuesta y sustituye `{importe}` en el equipo. El modelo no puede registrar un reclamo. Usa solo datos ficticios.

El lanzador lee la clave al arrancar y solo la entrega a los procesos elegidos. Para cambiarla, actualiza su valor y reinicia. Sin la opción explícita, el lanzador no lee `.env`. El modo de depuración `dev` no admite esta opción. El [ADR 0015](../adr/0015-openai-en-demo-conectada.md) explica el aislamiento.

**Configuración manual por proceso.** Usa `APP_PROFILE=connected`, `security.allowed_hosts: [api.openai.com]` y `llm.provider: openai`. Los YAML de [Host](../../mcp-host/config/application-connected.yaml) y [Server](../../mcp-server/config/application-connected.yaml) ya definen `llm.openai.model: gpt-5.4-mini`. Al iniciar un proceso sin el lanzador, inyecta `OPENAI_API_KEY` en su entorno. El destino se fija en [Chat Completions de OpenAI](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create/). Esta clave no reemplaza al token de Microsoft Entra.

**Diagnóstico.** Una clave vacía o enmascarada impide el arranque. Una clave vencida puede pasar la validación local: si OpenAI la rechaza, la llamada falla sin cambiar al simulador. Ante `upstream_unavailable`, revisa el paso en **Trazabilidad**, la vigencia de la clave, el acceso al modelo y la cuota. Las [pruebas de conexión simulada](../../tests/fraud/test_connected.py) y [del resumen](../../tests/fraud/test_openai.py) no validan una cuenta real.

## Dos destinos locales

Con `APP_PROFILE=local`, ambos componentes usan `llm.provider: mock` y `llm.mock_url: http://127.0.0.1:8300/foundry`. El Host consulta `GET /scenarios` y el Server, `POST /summary` sobre esa base. El perfil `test` solo admite el simulador.

Para probar el protocolo de Azure sin salir de la máquina, usa un segundo servicio local compatible con Chat Completions. En el `application-local.yaml` del componente elegido, cambia estas claves dentro de la sección `llm` existente. El puerto y el despliegue son ilustrativos:

```yaml
llm:
  provider: foundry
  foundry:
    endpoint: http://127.0.0.1:8400
    deployment: prueba-resumen
```

Reinicia solo ese proceso. Para volver al simulador, restablece `provider: mock`. Puedes usar directorios absolutos externos con `HOST_CONFIG_DIR` o `SERVER_CONFIG_DIR`: copia allí `application.yaml` y el YAML del perfil. Los valores del entorno, por ejemplo `SERVER_LLM__PROVIDER`, prevalecen sobre el YAML. En local solo se permiten direcciones de loopback y no se envía ninguna credencial al modelo.

Para comprobar ambos destinos sin preparar un segundo servicio, ejecuta desde la raíz, con las dependencias instaladas:

```sh
uv run --offline --no-sync --project mcp-server python -m pytest -q -c mcp-server/pyproject.toml tests/fraud/test_foundry.py tests/fraud/test_server_package.py tests/fraud/test_connected.py
```

Las pruebas crean un segundo servicio en un puerto efímero. Una de ellas instala la wheel del Server una vez, verifica ambos simuladores, cambia solo el Host y luego solo el Server. Comprueba las solicitudes, el sentido del resumen, la cancelación y el registro tras consentir. Otras pruebas cubren la aclaración de un par, un intento fallido y la ausencia de conmutación.

## Foundry conectado: validación real pendiente

Prepara una sola vez el perfil de prueba `connected` en cada proceso que deba conectarse. No lo actives globalmente: el Gateway y los simuladores se quedan en local. Este perfil permite probar la [selección independiente por YAML](../adr/0002-seleccionar-foundry-por-yaml.md) sin habilitar tráfico externo en `local` o `test` ni simuladores en `prod`. Solo puede salir de la máquina la llamada al modelo autorizado. CAS, el banco, los demás servicios y la escucha HTTP siguen en loopback.

1. Usa `APP_PROFILE=connected` solo en el Host o el Server elegido. Copia su `application.yaml` y su `application-connected.yaml` a un directorio externo como se indicó arriba. En la sección `security` de este último establece `allowed_hosts` con el nombre exacto del recurso autorizado, sin protocolo ni ruta. Prepara el acceso externo indicado abajo. El perfil comienza con `provider: mock`.
2. Ejecuta primero con el simulador. Sin cambiar el perfil, el entorno ni la instalación, modifica **solo** `llm.provider`, `llm.foundry.endpoint` y `llm.foundry.deployment` en esa copia. Por ejemplo:

```yaml
llm:
  provider: foundry
  mock_url: http://127.0.0.1:8300/foundry
  foundry:
    endpoint: https://mi-recurso.openai.azure.com
    deployment: mi-despliegue
```

3. Reinicia solo el consumidor elegido. Para volver, basta con restablecer `provider: mock` y reiniciarlo. El perfil `prod` admite únicamente `foundry`. Ni `connected` ni `prod` aceptan loopback como destino del adaptador de Azure.

La URL HTTPS puede ser la raíz del recurso o su base `/openai/v1/`. No incluyas credenciales, parámetros de consulta ni fragmentos. El adaptador usa [Chat Completions v1 de Microsoft Foundry](https://learn.microsoft.com/en-us/azure/foundry/how-to/model-inference-to-openai-migration) por HTTP.

La identidad de servicio se gestiona fuera del repositorio. Inyecta un token de acceso de Microsoft Entra vigente en `HOST_FOUNDRY_ACCESS_TOKEN` o `SERVER_FOUNDRY_ACCESS_TOKEN` según el proceso. El adaptador lo lee al arrancar y añade el prefijo `Bearer`. La renovación es externa: reinicia el proceso con el token actualizado. No se utiliza una sesión de usuario, el token de CAS ni una credencial de la terminal.

- El Host requiere un despliegue con [modo JSON](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/json-mode). Envía la etapa y las lecturas admisibles, no el texto del cliente ni sus movimientos. El Host valida la propuesta, selecciona el par y controla el consentimiento. No hay botones del simulador.
- El Server envía el prompt y dos alternativas compatibles con la evidencia. Inserta el importe localmente tras validar la opción. El chat indica el origen del resumen.
- Cada llamada tiene un solo intento y un límite `llm.timeout_seconds` (5 s por defecto). Un error HTTP, un plazo vencido o una respuesta incompleta o inválida detienen la operación. No se siguen redirecciones ni se consulta otro proveedor.

Cuando tengas acceso aprobado, repite el recorrido con datos sintéticos. Registra por separado:

- La versión instalada, el componente y la fecha.
- Si el resumen coincide con el veredicto.
- Si el sistema respetó el consentimiento.

No registres tokens, cabeceras, mensajes ni datos de los cargos. Las pruebas de loopback y los transportes en memoria no acreditan conectividad ni permisos reales.
