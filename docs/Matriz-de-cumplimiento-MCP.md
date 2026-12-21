# Matriz de cumplimiento de la plantilla MCP

Esta matriz relaciona los lineamientos de **ARQ_REF_A1** con las pruebas locales y los controles externos pendientes. El [contrato de la demo](../contracts/fraud/README.md) define cinco herramientas para dos clientes ficticios. El cliente A puede registrar un reclamo. B termina con el resumen.

## Repetir las pruebas

En una copia limpia de Windows, [instala los cuatro entornos](../README.md#1-prepara-los-cuatro-entornos-una-vez). Usa la raíz del repositorio en Git Bash o PowerShell. Las pruebas de integración de la demo localizan el Bash de Git para Windows e inician `demo.sh` con el par PEM de prueba incluido. Cierra la demo y el Inspector. Conserva la caché de uv para las instalaciones aisladas.

```text
./mcp-server/.venv/Scripts/python.exe -m pytest -q -ra --tb=short -c mcp-server/pyproject.toml tests/architecture tests/fraud
./mcp-host/.venv/Scripts/python.exe -m pytest -q -ra --tb=short -c mcp-host/pyproject.toml tests/contracts tests/integration
./mcp-server/.venv/Scripts/python.exe -m pytest -q -ra --tb=short -c mcp-server/pyproject.toml mcp-server/tests
./mcp-gateway/.venv/Scripts/python.exe -m pytest -q -ra --tb=short -c mcp-gateway/pyproject.toml mcp-gateway/tests
./mcp-host/.venv/Scripts/python.exe -m pytest -q -ra --tb=short -c mcp-host/pyproject.toml mcp-host/tests
./mocks/.venv/Scripts/python.exe -m pytest -q -ra --tb=short -c mocks/pyproject.toml mocks/tests
```

Para repetir una fila, sustituye los directorios finales por las rutas de sus pruebas. Usa el intérprete y la configuración de la línea correspondiente. No combines las seis órdenes: hay módulos de prueba con el mismo nombre en distintos componentes.

Para comprobar también la interfaz con Node 24, ejecuta `node --test mcp-host/tests/ui/*.test.mjs`. Node no es necesario para pytest ni para el chat.

Espera código de salida cero y casos `passed`. Investiga cada `failed` o `error`. Registra por separado las omisiones, los casos sin ejecutar y los fallos esperados. Ninguno cuenta como aprobado. Anota revisión de Git, entorno, comando, resultado y limitaciones. No guardes archivos de sesión, cabeceras, conversaciones ni datos sensibles.

## Evidencia por criterio

**A**: prueba automática local. **S**: usa simuladores, destinos controlados o credenciales efímeras. **M**: verificación manual asistida en la interfaz real, aceptada para el cierre local, no una repetición humana independiente. **E**: validación externa pendiente. La última columna recoge observaciones locales, no una certificación. Los enlaces identifican pruebas o procedimientos de repetición.

| Criterio | Responsable técnico | Ámbito | Procedimiento y evidencia | Resultado local |
| --- | --- | --- | --- | --- |
| CA-01 | Lanzador y Host | A/S | Iniciar la [demo](fraud/Demo-local.md). Repetir las [sesiones, la comprobación de puertos y el cierre](../tests/integration/test_demo.py). | A obtiene `REC-0001` desde el puerto configurado en el YAML del Host. B recibe un resumen. Las dos cuentas vuelven a iniciar sesión con las mismas contraseñas tras reiniciar la demo. El arranque detecta un puerto ocupado. Los procesos Python instrumentados solo contactan destinos locales. El cierre libera los puertos propios. |
| CA-02 | Lanzador y desarrollador del Server | A/S + M | [Iniciar el Gateway antes que el Server](../tests/integration/test_dev.py). [Retirar y restaurar una herramienta desde el IDE](fraud/Depurar-servidor.md#prueba-opcional-de-retirada-de-una-herramienta) y cerrar el lanzador. | Sin Server, el servicio no está disponible. Al reiniciar tras modificar el registro, cambia el catálogo. El banco conserva el número y el proceso externo sobrevive al cierre. |
| CA-03 | Equipo del Server | A/S | [Construir e instalar la wheel](../tests/fraud/test_server_package.py) en un entorno vacío. Arrancar directamente con los YAML de `prod` y credenciales de prueba fuera del YAML. En otra prueba, arrancar con `local`, consultar y reiniciar con dependencias simuladas externas al paquete. | El perfil `prod` arranca en el puerto configurado, exige la credencial externa de Foundry y devuelve HTTP 401 a peticiones sin credenciales. En `local`, A consulta dos movimientos y después cuatro al cambiar la asignación y reiniciar. |
| CA-04 | Server y Gateway | A/S | [Sustituir fraude por un cálculo](Adaptar-servidor.md). Probar el [catálogo](../tests/architecture/test_catalog.py), las [sesiones](../tests/architecture/test_sessions.py) y el [Gateway](../tests/architecture/test_gateway.py). | Solo `add`: 2 + 5 devuelve 7. B no ve ni ejecuta la suma. Sin credenciales: 401. No hay banco, pagos, modelo ni prompt. |
| CA-05 | Inicio del Server | A/S | Omitir la [clave común](../tests/architecture/test_common_startup.py) y el [proveedor](../mcp-server/tests/config/test_server_settings.py). [Retirar el resumen](../tests/fraud/test_startup.py). | Antes de publicar, el Server identifica la clave o la herramienta afectada. Sin resumen, inicia con cuatro herramientas y sin modelo. |
| CA-06 | Host y Foundry simulado | A/S | [Comparar botón, texto, referencia inválida y lista vacía](../tests/fraud/test_scenarios.py). | El escenario coincide. Una frase desconocida no activa herramientas. Una referencia inválida detiene la secuencia. La lista vacía sí llega a la detección. |
| CA-07 | Server, Gateway y OPA | A/S | [Comparar los catálogos con el contrato e invocar directamente como B](../tests/fraud/test_customer_catalog.py). | A ve cinco herramientas y B cuatro. Coinciden esquemas y anotaciones. El catálogo omite la clasificación interna. El Gateway no reenvía el registro de B. |
| CA-08 | Gateway y OPA | A/S | [Suspender y restaurar el registro](../tests/fraud/test_customer_catalog.py). Probar sin regla y con rol, aplicación o ambiente no admitidos. | Incluso con consentimiento de A, desaparece la herramienta y falla la llamada directa. Restaurar el YAML devuelve el acceso sin reiniciar el Server. |
| CA-09 | Host, CAS, Gateway y Server | A/S | [Seguir ambos canjes](../tests/fraud/test_transactions.py). [Alterar o vencer el token, cambiar emisor o audiencia y simular fallo de validación](../tests/architecture/test_sessions.py). | Los canjes conservan la identidad y limitan destino y permisos. El componente que no puede validar rechaza la operación antes de ejecutarla. |
| CA-10 | Server y API de contexto | A/S | [Enviar como A un cargo de B](../tests/fraud/test_verification.py). [Interrumpir el acceso al contexto](../tests/fraud/test_transactions.py). | Sin titularidad comprobada no hay canje para la operación protegida, acceso al procesador ni divulgación de movimientos ajenos. |
| CA-11 | Regla de detección del Server | A/S | [Repetir cargos de S/ 899](../tests/fraud/test_detection.py) y [variar tarjeta, comercio, moneda o importe](../mcp-server/tests/features/test_detect_duplicates.py). | A 8, 60 y 61 segundos aparecen 1, 1 y 0 pares. Cambiar uno de esos atributos excluye el par. |
| CA-12 | Host, procesador y Server | A/S | [No hallar pares](../tests/fraud/test_scenarios.py), [aclarar entre dos](../tests/fraud/test_selection.py) y [contrastar tres veredictos](../tests/fraud/test_summary.py). | Sin par no hay verificación. El chat verifica el par elegido una sola vez en el procesador. El resumen distingue duplicidad, compras distintas y evidencia insuficiente. |
| CA-13 | Host, CAS, Server y banco | A/S | [Aceptar, cancelar, repetir e invalidar el consentimiento](../tests/fraud/test_claim.py). [Probar con B](../tests/fraud/test_summary.py). | A obtiene un identificador único incluso al invertir el par. Sin aceptación vigente del cliente para ese par no hay escritura. B recibe solo el resumen. |
| CA-14 | Adaptadores del Server y Host | A/S | Fallar [banco](../tests/fraud/test_transactions.py), [procesador](../tests/fraud/test_verification.py) y [modelo](../tests/fraud/test_summary.py). [Perder la respuesta del registro](../tests/fraud/test_claim.py). | Un intento por llamada fallida. No hay resultados inventados ni cambio de proveedor. El Host informa que no pudo confirmar el registro y no lo reenvía. |
| CA-15 | Host, Gateway, OPA, Server y servicios | A/S | [Comparar permiso y denegación](../tests/fraud/test_tracing.py), seguir marcadores sintéticos y [verificar la recepción de la traza](../mcp-host/tests/ui/traces.test.mjs). | Una correlación agrupa componente, operación, duración y resultado. El rechazo por tamaño y la denegación de OPA terminan en el Gateway. Sin titularidad, la consulta termina en `Server · ownership`; si se pierde antes de confirmar, el rechazo termina en `CAS · consents`. Los marcadores sensibles no aparecen en trazas ni errores. |
| CA-16 | CAS y Gateway | A/S + M | [Probar sesiones independientes](../tests/fraud/test_inspector.py) y [repetir sin chat con Inspector](fraud/Inspector.md). | Catálogos equivalentes de cinco y cuatro. Caduca la credencial, otra permite consultar. A sin consentimiento y B sin permiso no registran reclamos. |
| CA-17 | Host y Server | A/S + E | [Cambiar el proveedor](fraud/Foundry.md) en el YAML local de cada proceso. Contrastar [dos destinos](../tests/fraud/test_foundry.py), [misma instalación](../tests/fraud/test_server_package.py), [proveedores autorizados](../tests/fraud/test_local_providers.py), [aislamiento de claves y tokens](../tests/architecture/test_demo_configuration.py), [procesos de la demo](../tests/integration/test_demo.py), [arranque del IDE](../tests/integration/test_dev.py) y [resumen de OpenAI](../tests/fraud/test_openai.py). | Cada YAML selecciona el proveedor sin opciones de terminal. Se prueban también proveedores distintos en el Host y el Server. Se comprueban las peticiones y el sentido de las respuestas con transporte simulado para Azure y OpenAI. |
| CA-18 | Equipo que adapta el Server | A/S | Desde otra copia limpia, [instalar](fraud/Demo-local.md), [adaptar](Adaptar-servidor.md) y [probar el paquete modificado](../tests/architecture/check_adapted.py). Repetir el [ensayo de suspensión](../tests/architecture/test_adaptation.py). | La wheel adaptada devuelve 7 para A. El Gateway bloquea a B incluso con `math:add`. Tras retirar fraude, pasan las [pruebas comunes](Adaptar-servidor.md#6-repetir-la-suite-común) sin el control exclusivo de la demo. Al suspender el cálculo, el Gateway bloquea también al perfil autorizado. |

## Correspondencia con el PRD

La primera columna enumera los 15 criterios del documento de requisitos (PRD). La segunda indica qué controles de la tabla anterior aportan evidencia para cada criterio.

| Criterio del PRD | Evidencia local |
| --- | --- |
| 1. Arranque sin nube ni Docker y ambas terminales | CA-01. Preparación y pruebas en Git Bash o PowerShell. Lanzador verificado en Git Bash. |
| 2. Reinicio desde el IDE y cierre independiente | CA-02 |
| 3. Paquete aislado y sustitución completa | CA-03, CA-04, CA-18 |
| 4. Dependencias obligatorias según herramientas activas | CA-05 |
| 5. Catálogos y denegación directa sin efectos | CA-07, CA-13, CA-16 |
| 6. Suspensión por configuración | CA-08, CA-18 |
| 7. Vencimiento, titularidad y consentimiento | CA-09, CA-10, CA-13, CA-16 |
| 8. Texto, botón, referencias y aclaración | CA-06, CA-12 |
| 9. Detección determinística y tres veredictos | CA-11, CA-12 |
| 10. Confirmación, cancelación e idempotencia | CA-13 |
| 11. Respuesta de escritura perdida sin reintento | CA-14 |
| 12. Trazabilidad sin datos sensibles | CA-15 |
| 13. Paridad del Inspector y pruebas sin abrirlo | CA-07, CA-16 |
| 14. Dos destinos de prueba por configuración | CA-17; conexión real pendiente |
| 15. Guía de uso, adaptación y verificación | CA-01, CA-02, CA-18 y [diagnóstico](Adaptar-servidor.md#diagnóstico-y-evolución) |

## Alcance de la validación local

- **CA-01.** La suite ejecuta `demo.sh` con Git Bash, repite el recorrido HTTP con el mismo par PEM y verifica el cierre de los procesos. La prueba restringe a loopback los procesos Python instrumentados. Para repetir sin red física, desconecta internet después de preparar la caché.
- **CA-02.** En el [recorrido en VS Code](fraud/Depurar-servidor.md#resultado-del-ensayo-interactivo-del-ide), el punto de interrupción mostró 5 → 4 → 5 herramientas. El chat en Chromium conservó el número de reclamo. Solo el Server del IDE sobrevivió al cierre. Pytest repite el ciclo con un proceso externo, sin abrir el IDE.
- **CA-06.** Pytest compara los mensajes de la API. Para repetir el clic real y la entrada de texto, usa [la prueba de Chromium](../mcp-host/README.md#verificar-el-chat-de-clientes) con `--scenarios`. Esta automatización del navegador usa un escenario de prueba.
- **CA-15.** Pytest contrasta los pasos HTTP con los simuladores y los registros. Node comprueba que el cliente recibe el rechazo. En [Chromium con `--gateway-limit`](fraud/Demo-local.md#seguir-una-petición-y-localizar-un-rechazo), el panel terminó en el límite de tamaño del Gateway sin ejecutar la detección.
- **CA-16.** [Recorrido en MCP Inspector 2.20.0](fraud/Inspector.md#comprobación-interactiva-del-inspector): la TUI real mostró ambos catálogos, el 401 al vencer y la lectura tras reconectar. El registro oculto para B no prueba por sí solo la denegación. Pytest envía la llamada directa y comprueba que no hubo escrituras.
- **CA-18.** Ejecuta las seis órdenes iniciales antes de retirar fraude. En la copia con la suma, la [prueba del paquete instalado](Adaptar-servidor.md#5-instalar-y-probar-tu-copia) valida tu registro. Las [pruebas comunes](Adaptar-servidor.md#6-repetir-la-suite-común) usan sus propios catálogos y excluyen `test_demo_configuration.py`, que requiere la configuración de la demo original. En Windows con CPython 3.13.14 y uv 0.11.29 pasaron la prueba del paquete y 95 pruebas comunes. El control negativo con `features/context.py` detectó el archivo de fraude antes de instalar la wheel. Estos resultados solo cubren la copia de suma.

## Controles externos pendientes

Las referencias corresponden al borrador de arquitectura. Los responsables de esta tabla son funciones propuestas para reunir evidencia. No representan asignaciones ni aprobaciones corporativas.

| Control | Referencia local | Responsable propuesto y evidencia que falta |
| --- | --- | --- |
| Identidad, canjes, autorización y contexto (§2.4.2, §§2.5.2–2.5.4, §2.5.8) | CA-07 a CA-10, CA-13 y CA-16. [Correspondencia con los simuladores](fraud/Arquitectura-MCP-Fraude.md#del-borrador-a-la-demo-local). | Seguridad e Integraciones deben comprobar la federación del IdP con el Auth Server, los canjes y las audiencias, las políticas de APIM IA y OPA, la titularidad en la API de Seguridad de Contexto y el acceso a las APIs mediante APIM BS. |
| Descubrimiento, clasificación y ciclo de vida (§2.5.1, §2.5.6) | CA-04, CA-07, CA-08 y CA-18 | Arquitectura y Seguridad: confirmar clasificación, criticidad, dominio BIAN y equipo por herramienta. Documentar aprobación, publicación, migración y retiro en el catálogo. |
| Auditoría y protección (§2.5.5 y §2.6) | CA-10, CA-13 y CA-15 | Seguridad y Operaciones: verificar custodia de credenciales, transporte, minimización, retención, alertas y acceso a registros. |
| Resiliencia y disponibilidad (§2.5.7 y §2.6) | CA-02, CA-03, CA-05 y CA-14 | Operaciones: probar carga, recuperación, redundancia, escalado y continuidad al retirar una réplica. Reiniciar una instancia no prueba alta disponibilidad. |
| Modelo externo | CA-17 | Integraciones: con acceso autorizado, repetir [la prueba conectada](fraud/Foundry.md) por separado con Foundry y OpenAI. Verificar ambos consumidores, peticiones y respuestas sin registrar datos sensibles. |

**Clasificación local.** Las cinco herramientas tratan movimientos o solicitudes. La demo usa sensibilidad restringida (`restricted`). El valor del [ejemplo del ADR 0010](adr/0010-declarar-metadatos-en-python.md) no es una clasificación definitiva.

**Exclusiones.** No hay servidores MCP de terceros (§2.5.9). El Inspector es cliente. La demo termina con el resumen o el registro del reclamo, sin devolución de dinero. Solo el Server adaptado es desplegable. No existe una ruptura del contrato que requiera versiones paralelas. La suspensión local no decide el procedimiento corporativo de retiro ni lo automatiza.
