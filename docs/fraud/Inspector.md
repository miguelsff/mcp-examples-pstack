# Probar la demo con MCP Inspector

El [Inspector oficial](https://modelcontextprotocol.io/docs/tools/inspector) es opcional. En esta prueba se conecta por **Streamable HTTP al Gateway**, no al Server ni al chat. Hace falta la contraseña ficticia del cliente del arranque actual, nunca la credencial de servicio del Host.

## Verificación manual con la interfaz de terminal

1. [Prepara los entornos Python](Demo-local.md). Para esta prueba manual únicamente, instala también [Inspector 2.20.0](https://github.com/modelcontextprotocol/inspector/releases/tag/2.20.0) en una carpeta privada **fuera del repositorio**. Con Node 24.24.0, desde esa carpeta: `npm install --ignore-scripts @modelcontextprotocol/inspector@2.20.0`.
2. Guarda el siguiente fragmento como `abrir.mjs` en esa carpeta, junto a `node_modules`. Usa la [TUI oficial](https://modelcontextprotocol.io/docs/2026-07-28/tools/inspector/tui). Su punto de entrada interno `runTui` depende de la versión indicada. No implementa un cliente MCP. Pasa la cabecera solo en memoria: no escribas el token en una orden del sistema, URL, [catálogo](https://modelcontextprotocol.io/docs/2026-07-28/tools/inspector/configuration), archivo, registro ni captura.

```js
import { spawnSync } from "node:child_process";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const [client, cas = "8300", gateway = "8100"] = process.argv.slice(2);
if (!process.stdin.isTTY || !process.stdout.isTTY) throw Error("Usa una terminal privada");
for (const port of [cas, gateway]) {
  if (!/^[1-9]\d{0,4}$/.test(port) || Number(port) > 65535) throw Error("Puerto inválido");
}
const dir = mkdtempSync(join(tmpdir(), "inspector-"));
delete process.env.MCP_CATALOG_PATH;
Object.assign(process.env, {
  MCP_STORAGE_DIR: dir, MCP_INSPECTOR_LOG_DIR: dir, LOG_LEVEL: "silent",
  MCP_CLIENT_CONFIG_PATH: join(dir, "client.json"), NO_PROXY: "127.0.0.1",
  MCP_INSPECTOR_SECRET_STORE: "memory", MCP_INSPECTOR_PERSIST_TOKENS: "none",
  MCP_AUTO_OPEN_ENABLED: "false"
});
const { runTui } = await import("./node_modules/@modelcontextprotocol/inspector/clients/tui/build/index.js");
const result = spawnSync("./mcp-server/.venv/Scripts/python.exe",
  ["-m", "dev.token", "--client", client, "--cas-port", cas],
  { stdio: ["inherit", "pipe", "inherit"], encoding: "utf8" });
if (result.status !== 0) process.exit(1);
await runTui([process.execPath, process.argv[1],
  "--server-url", "http://127.0.0.1:" + gateway + "/tools",
  "--transport", "http", "--protocol-era", "legacy",
  "--header", "Authorization: Bearer " + result.stdout.trim()]);
```

3. En PowerShell, desde la raíz del repositorio, ejecuta `./mcp-server/.venv/Scripts/python.exe -m dev demo`. Espera **Demo lista** sin abrir el chat. Localiza **Cuentas**, **CAS** y **Gateway**.
4. Desde otra terminal privada en la misma raíz ejecuta `node C:/ruta/privada/abrir.mjs A`. Sustituye la ruta. Si usaste `--dynamic-ports`, añade los puertos anunciados, primero CAS y después Gateway. Lee en **Cuentas** la contraseña de `cliente-a` y escríbela cuando se solicite, no en la orden. El fragmento ejecuta `python -m dev.token --client A` con el intérprete del proyecto y captura su única línea de salida. Si ejecutas la utilidad por separado, **esa salida es una credencial**.
5. Pulsa **c** para conectar y **t** para abrir Tools. Pulsa **Tab**, selecciona una herramienta con las flechas y pulsa **Intro**. En `get_transactions`, deja ambas fechas vacías, baja hasta **Submit form** y pulsa **Intro**. Comprueba el resultado de la tabla. **Esc** cierra el diálogo. Para `create_claim` introduce el par indicado sin adjuntar prueba de consentimiento.
6. Sin desconectar, espera más de 120 segundos desde la emisión y repite la consulta. Debe fallar con `invalid_credentials`. Cierra la TUI con **Esc** y repite el paso 4 para obtener otra credencial, reconectar y volver a consultar. No inicies un flujo OAuth ni guardes perfiles.
7. Repite con `B` y la contraseña de `cliente-b`. Cierra la TUI y después la demo con **Intro** en su terminal.

| Perfil | Tools | Movimientos de `get_transactions` | Registro |
| --- | --- | --- | --- |
| A | 5 | MOV-1002, MOV-1007 | `consent_required` |
| B | 4 | MOV-2001 a MOV-2004 | `create_claim` no aparece |

En ambos perfiles se esperan las cuatro lecturas del [contrato](../../contracts/fraud/README.md). Para A, el argumento de registro es `{"pair":{"original_id":"MOV-1002","disputed_id":"MOV-1007"}}`. Intenta también `verify_payment` con un par del otro cliente: debe dar `forbidden`.

La [CLI oficial](https://modelcontextprotocol.io/docs/2026-07-28/tools/inspector/cli) conecta de nuevo por invocación. Al intentar el registro de B en la versión 2.20.0, la CLI informa `tool_not_found` al consultar el catálogo, antes de llamar al Gateway. Esto **no demuestra** el rechazo de una llamada directa ni la caducidad dentro de la misma conexión.

## Pruebas automáticas sin Inspector ni Node

Con el Inspector cerrado, ejecuta desde la raíz:

```text
./mcp-server/.venv/Scripts/python.exe -m pytest -q -c mcp-server/pyproject.toml tests/fraud/test_inspector.py tests/fraud/test_customer_catalog.py
./mcp-server/.venv/Scripts/python.exe -m pytest -q -c mcp-host/pyproject.toml tests/integration/test_demo.py
```

La primera orden compara los contratos completos del canal y de la sesión independiente. Envía `tools/call` directamente como B y como A sin consentimiento válido, comprueba que el banco no recibió registros y prueba la caducidad en la sesión abierta. Solo la prueba de vencimiento configura el CAS aislado para cuatro segundos. La segunda levanta y cierra la demo y recorre el chat de ambos clientes.
