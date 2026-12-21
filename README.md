# Plantilla de MCP Server en Python

Usa esta plantilla para crear un servidor de **Model Context Protocol (MCP)** con tus propias herramientas. Primero [levanta el entorno local](#ejecutar-la-demo-sin-conexión). Luego [adapta el servidor a otro proyecto](#reutilizar-la-plantilla-en-otro-proyecto).

## Ejecutar la demo sin conexión

En **Windows**, abre **Git Bash** en la raíz del repositorio. Con la configuración incluida, todo se ejecuta en `127.0.0.1`. No necesitas Docker, claves de nube ni descargar un modelo.

### 1. Prepara los cuatro entornos una vez

Necesitas CPython 3.12 y [uv](https://docs.astral.sh/uv/). Cada componente fija la versión institucional de Python en su `.python-version` e instala en su `.venv` las dependencias fijadas en `uv.lock`. Si ya tienes los cuatro entornos actualizados con Python 3.12, pasa al [paso 2](#2-arranca-la-demo).

Abre una terminal nueva si configuraste `UV_PYTHON` para 3.13 en la sesión actual.

Con la caché de uv completa, ejecuta estas órdenes sin conexión. **Si faltan paquetes**, quita `--offline` de cada `uv sync` y ejecuta el bloque una vez con internet.

```bash
uv sync --locked --offline --project mocks
uv sync --locked --offline --project mcp-server
uv sync --locked --offline --project mcp-gateway
uv sync --locked --offline --project mcp-host
```

### 2. Arranca la demo

El [Host](mcp-host/config/application-local.yaml) y el [Server](mcp-server/config/application-local.yaml) traen `llm.provider: mock`. Si cambiaste de proveedor, [restaura el simulador en ambos](docs/fraud/Foundry.md#volver-al-simulador). Ya puedes desconectar internet.

```bash
bash demo.sh
```

Cuando aparezca **Demo lista**, abre la dirección de **Chat** que imprime la terminal. Por defecto es [http://127.0.0.1:8000/](http://127.0.0.1:8000/). Deja la terminal abierta. Si el lanzador indica un [puerto ocupado](docs/fraud/Demo-local.md#puertos-y-destinos), resuelve el conflicto y repite la orden.

### 3. Comprueba que funciona y detén la demo

Entra con `cliente-a` y `demo-a`. Pulsa **Me cobraron dos veces** y luego **Enviar**. Si ves el resumen y **Trazabilidad** termina en `summarize_case`, el recorrido funciona. Puedes pulsar **Cancelar** para terminar sin registrar nada.

Pulsa **Intro** o **Ctrl+C** en la terminal para cerrar los cuatro procesos. Para probar los dos perfiles y el registro, consulta la [guía del ejemplo](docs/fraud/Demo-local.md#cuentas-de-demo).

## Reutilizar la plantilla en otro proyecto

**Copia el repositorio completo para desarrollar y probar. Despliega solo [mcp-server/](mcp-server/README.md).** El chat, el Gateway y los simuladores te permiten probar permisos y llamadas sin depender de los servicios reales.

### 1. Crea una copia de trabajo

Desde la raíz del repositorio original, elige un directorio nuevo. Esta orden copia el último commit local. Los cambios sin confirmar y los entornos `.venv` quedan fuera.

```bash
git clone --no-local . ../mi-servidor-mcp
cd ../mi-servidor-mcp
git status --short
```

`git status --short` debe quedar vacío. El remoto `origin` apunta al repositorio local de origen. Desde la nueva raíz, [prepara los cuatro entornos](#1-prepara-los-cuatro-entornos-una-vez) y ejecuta las pruebas antes de editar.

```bash
./mcp-server/.venv/Scripts/python.exe -m pytest -q -c mcp-server/pyproject.toml tests/architecture
```

### 2. Sustituye el ejemplo por tu primera herramienta

Cuando pasen las pruebas, sigue la [guía de adaptación con código completo](docs/Adaptar-servidor.md#2-incorporar-una-herramienta). El ejemplo `add` suma dos enteros y solo necesita Python para el cálculo. Conserva el transporte MCP, la validación de identidad, las trazas y el manejo de errores.

| Paso | Qué modificar en la copia |
| --- | --- |
| Define la herramienta | Crea `mcp-server/src/mcp_server/features/<nombre>/`. Define entradas y salidas en `schemas.py`, la operación en `handler.py` y sus permisos, controles y recursos en `tool.py`. |
| Regístrala | En [registry.py](mcp-server/src/mcp_server/registry.py) importa tu herramienta y sustituye el catálogo del ejemplo. [Retira los módulos y la configuración de fraude](docs/Adaptar-servidor.md#4-retirar-el-ejemplo-completo) que ya no uses. |
| Publica y autoriza | Habilita la herramienta en [publication.yaml](mcp-gateway/config/publication.yaml). En [access.yaml](mocks/opa/access.yaml) indica qué roles, aplicaciones y ambientes pueden usarla. |
| Adapta el cliente | Si vas a usar el chat, [configura las lecturas del Host y sus escenarios](mcp-host/README.md#personalizar-los-ejemplos). Para probar `add` basta con el cliente MCP del paso siguiente. |

### 3. Verifica el paquete y prepara la entrega

Si sustituiste el catálogo por `add`, ejecuta esta prueba desde la nueva raíz. La prueba instala el paquete en un entorno vacío y levanta sus propios servicios. Deja `demo.sh` detenido.

```bash
./mcp-server/.venv/Scripts/python.exe -m pytest -q -c mcp-server/pyproject.toml tests/architecture/check_adapted.py
```

Espera **`1 passed`**. El cliente autorizado descubre `add` con `tools/list` y obtiene `{"value":7}` al enviar `{"left":2,"right":5}` con `tools/call`. El otro perfil no puede descubrir ni ejecutar la herramienta.

Para otra operación, [adapta las pruebas al nuevo contrato y repite los controles comunes](docs/Adaptar-servidor.md#6-repetir-la-suite-común). [Empaqueta el Server](mcp-server/README.md#preparar-la-entrega-manual-en-powershell) y [arráncalo](mcp-server/README.md#arrancar-el-server-desplegado) con los YAML del ambiente y las credenciales que requiere tu registro. `demo.sh`, las cuentas ficticias y las claves de prueba se quedan en local.

## Arquitectura local

El [Host](mcp-host/README.md) llama al [Gateway](mcp-gateway/README.md), que filtra el catálogo y autoriza cada llamada. El [Server](mcp-server/README.md) aplica los controles de la herramienta y ejecuta su lógica. Las flechas punteadas indican funciones que comparten el proceso de [simuladores](mocks/README.md) en el puerto **8300**.

```mermaid
flowchart TB
    U["Navegador"] --> H["MCP Host<br/>Chat · 8000"]
    H --> G["Gateway · APIM IA<br/>8100/tools"]
    G --> S["MCP Server<br/>8200/mcp"]
    H -.-> F["Foundry<br/>Modelo simulado"]
    H -.-> A["Auth Server · CAS<br/>Sesión y canjes"]
    G -.-> O["OPA<br/>/opa/decision"]
    G -.-> A
    S -.-> A
    S -.-> X["API de Seguridad<br/>de Contexto<br/>/cas/context"]
    S -.-> B["APIs de negocio<br/>Banco y pagos"]
    S -.-> F
    A -.- I["Función del IdP<br/>/cas/login"]
    classDef control fill:#e6f4ff,stroke:#146297,color:#0d3857
    classDef local fill:#e6f6ef,stroke:#137859,color:#104531
    class A,I,O,X control
    class F,B local
```

## Cómo se autoriza una herramienta

El CAS local simula el inicio de sesión del proveedor de identidad (IdP) y actúa como servidor de autorización. El Gateway representa a APIM IA y consulta a Open Policy Agent (OPA) por separado para descubrir y ejecutar herramientas. Si la herramienta solo realiza un cálculo local, se omite el acceso a datos protegidos.

```mermaid
sequenceDiagram
    participant H as Host
    participant A as Auth Server<br/>CAS
    participant G as Gateway<br/>APIM IA
    participant O as OPA
    participant S as MCP Server
    participant X as API de<br/>contexto
    H->>A: Acceso local (IdP) y canje
    A-->>H: Token MCP
    H->>G: tools/list
    G->>A: Valida sesión
    G->>O: ¿Puede listar?
    O-->>G: Decisión por herramienta
    G->>S: Solicita catálogo
    S-->>G: Herramientas de la sesión
    G-->>H: Catálogo filtrado
    H->>G: tools/call
    G->>A: Valida sesión
    G->>O: ¿Puede ejecutar?
    O-->>G: Permitir o denegar
    alt Acceso denegado
        G-->>H: Rechazo sin invocar el Server
    else Acceso permitido
        G->>S: tools/call
        S->>A: Revalida sesión
        opt Requiere datos protegidos
            S->>X: Comprueba titularidad
            S->>A: Canje para la API de negocio
        end
        S-->>G: Resultado
        G-->>H: Resultado
    end
```

## Guías y pruebas

- [Depurar solo el Server](docs/fraud/Depurar-servidor.md) · [Usar MCP Inspector](docs/fraud/Inspector.md) · [Cambiar de proveedor](docs/fraud/Foundry.md)
- [Ejecutar todas las pruebas](docs/Matriz-de-cumplimiento-MCP.md#repetir-las-pruebas) · [Decisiones de arquitectura](docs/adr/) · [Glosario](GLOSSARY.md)
- [Comparar la demo con ARQ_REF_A1](docs/fraud/Arquitectura-MCP-Fraude.md#del-borrador-a-la-demo-local) · [Ver la secuencia del ejemplo de fraude](docs/fraud/Arquitectura-MCP-Fraude.md#cómo-se-investiga-un-cobro)
