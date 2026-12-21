# Inicio de sesión y autorización del extorno

> **Diseño histórico del asesor.** La demo vigente usa [cinco herramientas y dos clientes](../../contracts/fraud/README.md#catálogo-de-clientes). El flujo siguiente solo se conserva para [pruebas de regresión](../../tests/advisor/README.md).

**UC-FRAUD-001 · Anexo de diseño offline · 18 de diciembre de 2026**

El asesor inicia sesión una vez. La clienta es un personaje del chat simulado. El asesor puede investigar el caso al ingresar. Para devolver dinero, debe confirmar una operación concreta desde el panel privado.

La prueba de concepto usa datos ficticios. CAS representa al emisor local de credenciales. OPA representa al servicio de políticas. Ambos se simulan dentro de `mocks`. El JWT sí lleva una firma verificable. Esta propuesta simplifica el login para una demo sin internet. No describe el mecanismo de producción del banco ni implementa un proveedor OAuth completo.

## 1. Qué ve el asesor

1. El asesor abre `http://127.0.0.1:8000/` y ve el formulario «Ingreso del asesor».
2. Escribe el usuario ficticio `asesor` y una contraseña de demostración. El simulador la obtiene de una configuración local fuera del repositorio.
3. Pulsa «Iniciar sesión». Si el ingreso falla, la pantalla permanece bloqueada. Si funciona, aparece «A01 · Atención ATT-01».
4. A la izquierda, la clienta simulada escribe «Me cobraron dos veces por una sola compra». A la derecha, el asesor ve los movimientos y la evidencia.
5. La clienta acepta crear el reclamo. El asesor revisa el segundo cargo y pulsa «Confirmar extorno de S/ 899.00» o «Dejar pendiente».
6. Si confirma y el banco acepta el extorno, aparece la constancia `EXT-0001`. El aviso al cliente se registra por separado.

**Tres identificadores diferentes.** `A01` es el asesor. `ATT-01` es una atención asignada antes del reclamo. `REC-0001` se crea después del consentimiento. La tarjeta asignada a la atención termina en 4521.

## 2. Cómo se crea el JWT

| Paso | Solicitud o respuesta | Acción |
| --- | --- | --- |
| 1 | Navegador → Host · `POST /api/advisor/session` | El navegador envía las credenciales ficticias al Host. El Host comprueba el origen y evita registrar la contraseña. |
| 2 | Host → CAS · `POST /cas/login` | El Host se identifica como servicio de la demo. CAS comprueba las credenciales contra el usuario local y carga los permisos definidos para A01. |
| 3 | CAS → Host | Si son válidas, CAS registra una sesión activa y firma el JWT de acceso. Si son incorrectas, devuelve 401 sin emitir token. |
| 4 | Host → navegador | El Host guarda el JWT en memoria. Devuelve una cookie opaca, aleatoria y distinta del identificador interno de CAS. No envía el JWT al navegador. |
| 5 | Navegador → Host | Las solicitudes posteriores llevan la cookie. El Host recupera su sesión. En operaciones de escritura verifica también el origen y la protección CSRF. |

### Ejemplo de los datos que firma CAS

Este ejemplo representa el contenido decodificado de un token de demostración. Las fechas son ilustrativas. Se omiten la firma y las credenciales utilizables.

```json
{
  "iss": "http://127.0.0.1:8300/cas",
  "sub": "A01",
  "aud": "http://127.0.0.1:8100/tools",
  "sid": "S-DEMO-01",
  "jti": "J-DEMO-01",
  "role": "advisor",
  "purpose": "session",
  "scope": "tools:list transactions:read payments:verify cases:summarize claims:create notifications:send",
  "iat": 1800000000,
  "exp": 1800000900
}
```

CAS arma el encabezado y los datos del token. PyJWT firma ambos con RS256 y la clave privada del emisor. Gateway y Server comprueban la firma con la clave pública configurada para CAS. La firma permite detectar cambios. El contenido se puede leer, por lo que excluye contraseñas, expedientes y números de tarjeta.

| Campo | Pregunta que responde |
| --- | --- |
| `iss`, `sub`, `aud` | ¿Quién lo emitió, a quién representa y qué recurso puede aceptarlo? |
| `sid`, `jti` | ¿A qué sesión pertenece y cuál es el identificador de este token? |
| `purpose`, `role`, `scope` | ¿Cuál es su finalidad, cuál es el rol y qué permisos generales tiene? |
| `iat`, `exp` | ¿Cuándo se emitió y cuándo vence? En el ejemplo transcurren 900 segundos. |

Los permisos proceden de CAS. La asignación se comprueba en cada solicitud porque puede cambiar. El Host obtiene el identificador de atención de su sesión y el servidor comprueba la relación con A01. Una instrucción del chat no puede reemplazar ese contexto.

## 3. Cómo se autoriza una consulta

El agente propone `get_transactions`. El cliente MCP del Host obtiene el JWT y añade la cabecera `Authorization: Bearer <JWT de acceso>` a la petición al Gateway. El modelo no recibe la contraseña, la cookie ni los tokens.

1. **Gateway en el puerto 8100.** Comprueba algoritmo permitido, firma, emisor, audiencia, vencimiento y sesión activa. Una credencial inválida produce 401.
2. **OPA simulado en el puerto 8300.** Evalúa el asesor, la atención, la herramienta y la acción. Para A01, ATT-01 y `transactions:read`, la decisión es permitir. Una atención ajena produce 403.
3. **Server en el puerto 8200.** Acepta solo al Gateway autenticado. Vuelve a validar el JWT y comprueba qué tarjeta pertenece a la atención.
4. **Canje en CAS.** El Server se identifica como servicio y solicita un JWT dirigido al banco con permiso de lectura para ATT-01. CAS limita el permiso y la vigencia.
5. **Banco simulado.** Comprueba su propio token y devuelve los movimientos autorizados. El resultado vuelve por Server, Gateway y Host. El chat recibe el mensaje público. La evidencia queda en el panel.

El Gateway opera como proxy del mismo recurso MCP que publica el Server. Ambos esperan como audiencia la URL pública local `http://127.0.0.1:8100/tools`. El banco exige otra audiencia. El JWT recibido del cliente MCP nunca se reenvía al banco, a pagos ni a mensajería. Cada destino recibe su propio token delegado.

La autenticación de servicio es independiente de A01. Para el prototipo se proponen credenciales aleatorias por enlace, cargadas localmente al arrancar. El Gateway elimina cabeceras de identidad aportadas por el navegador. El Server rechaza peticiones directas sin identidad del Gateway. El identificador de sesión del transporte MCP tampoco sustituye al JWT.

### Política mínima de las siete herramientas

| Herramienta | Permiso | Comprobación adicional |
| --- | --- | --- |
| `get_transactions` | `transactions:read` | Tarjeta de la atención asignada. |
| `detect_duplicates` | `transactions:read` | Cálculo local. El resultado solo identifica candidatos. |
| `verify_payment` | `payments:verify` | Ambos cargos pertenecen a la atención. |
| `summarize_case` | `cases:summarize` | Solo datos necesarios del caso autorizado. |
| `create_claim` | `claims:create` | Consentimiento de la clienta vinculado al par. |
| `reverse_transaction` | `transactions:reverse` | JWT específico de confirmación y evidencia vigente. Este permiso falta en el JWT inicial. |
| `notify_customer` | `notifications:send` | Destinatario y estado obtenidos del banco. |

El permiso `tools:list` permite consultar el catálogo filtrado. El agente ordinario puede descubrir las seis operaciones iniciales. El panel usa la séptima por la ruta de confirmación. El Gateway aplica la política también a llamadas directas por nombre. Las anotaciones MCP describen efectos y no conceden permisos.

## 4. Por qué el login no autoriza el extorno

La clienta consiente el reclamo. El procesador confirma dos cargos de una sola compra. La API registra `REC-0001` en estado `awaiting_confirmation`. El primer cargo es `MOV-1002`. Solo se propone devolver `MOV-1007`.

1. El asesor revisa el cargo y el importe. El botón privado invoca `POST /api/advisor/claims/REC-0001/confirm`. El Host verifica la sesión, la atención y la solicitud del panel.
2. El Host solicita al CAS un permiso de confirmación. CAS consulta los datos autorizados de la simulación. Registra una referencia para A01, sesión, ATT-01, REC-0001, MOV-1007, 899.00 y PEN.
3. CAS devuelve un JWT MCP especial con `purpose=confirmation`, `scope=transactions:reverse` y la referencia de aprobación `approval_ref`. El Host lo usa en la cabecera de esa llamada. El JWT ordinario sigue intacto.
4. El cliente MCP llama a `reverse_transaction` con el único argumento `{"claim_id":"REC-0001"}`. El Gateway, OPA y el Server verifican el propósito y el reclamo exacto.
5. CAS canjea el permiso para el Server por otro JWT con audiencia bancaria y `bank:reverse`. Conserva la identidad del asesor, la referencia de aprobación y el alcance del reclamo.
6. El banco valida la identidad y el acceso al recurso antes de buscar una constancia previa. Para un abono nuevo, contrasta movimiento, importe, moneda, evidencia y vigencia.
7. Bajo el mismo bloqueo en memoria, el banco consume el permiso, registra un único abono y guarda `EXT-0001`. Un reintento autorizado recupera la constancia. El aviso no se repite automáticamente.

El ejemplo delega en el Host la comprobación de la acción privada. CAS y banco comparten el proceso de simulación y pueden comprobar la misma referencia. El clic simula la confirmación humana. No equivale a un segundo factor bancario.

### Duración y cierre de sesión

| Elemento | Quién lo administra | Vigencia propuesta |
| --- | --- | --- |
| Cookie de sesión | Navegador y Host | Hasta 15 minutos. Identificador opaco, `HttpOnly`, `SameSite=Strict` y `Secure` bajo HTTPS. |
| JWT ordinario de MCP | CAS y Host | 15 minutos. Al vencer, se solicita un nuevo ingreso. |
| JWT MCP de confirmación | CAS y Host | Hasta 60 segundos y un único efecto monetario permitido. |
| JWT delegado de API | CAS y Server | Hasta 30 segundos. Nunca supera el vencimiento de la autorización que lo originó. |

`DELETE /api/advisor/session` elimina la sesión del Host y la cookie. El Host pide a CAS que invalide el identificador interno `sid` y las aprobaciones pendientes. El Gateway, el Server y las APIs deben verificar que la sesión continúe activa. La firma de un JWT por sí sola no detecta el cierre de sesión.

Si CAS u OPA no están disponibles, se bloquean las operaciones que requieren su decisión. Se propone 503 para esta indisponibilidad. Si falla la revocación, el Host bloquea el acceso local y conserva la solicitud para reintentarla. No debe anunciar una revocación global sin confirmación.

La demo limita HTTP a la interfaz local de la máquina y a datos ficticios. El navegador usa únicamente el Host. En un entorno compartido se requieren HTTPS, identidad de servicio robusta y un flujo corporativo de autenticación aprobado.


## 5. Cómo demostrarlo sin internet

**Recomendación inicial.** Ejecutar cuatro procesos Python en la misma máquina. Usar una sesión del asesor, un solo trabajador para los simuladores, un modelo simulado y una base en memoria.

| Orden | Proceso | Función al iniciar |
| --- | --- | --- |
| 1 | `mocks` en 8300 | Carga el usuario ficticio, ATT-01 y los dos cargos. Prepara las claves locales y las decisiones de autorización. |
| 2 | `mcp-server` en 8200 | Carga las siete herramientas y comprueba la configuración de CAS y APIs. |
| 3 | `mcp-gateway` en 8100 | Comprueba el destino del Server y las reglas de acceso. |
| 4 | `mcp-host` en 8000 | Sirve los archivos locales de la interfaz y muestra el formulario de acceso. |

El paquete de demostración debe prepararse con Python, dependencias y archivos web disponibles en el equipo. Un archivo de bloqueo por sí solo no aporta los paquetes. El modo `uv --offline` solo utiliza archivos locales o en caché.

Se propone `APP_PROFILE=local`, `HOST_LLM__PROVIDER=mock` y `SERVER_LLM__PROVIDER=mock`. El caso no necesita Azure, Entra ID, Foundry ni Ollama. La opción Ollama requiere tener instalado el modelo antes de desconectar internet. Reiniciar el simulador borra las sesiones y los abonos simulados.

**Restricción de ejecución.** Las pruebas y las demostraciones locales se ejecutan de forma nativa en Windows. No se usa Docker, Compose ni un motor de contenedores. Los artefactos de instalación deben estar disponibles antes de desconectar la máquina.

**Fase de nube.** Docker se reserva para construir imágenes en CI remota al preparar el despliegue futuro. El Host recibe el tráfico web. Los demás componentes son privados. La identidad y las claves de la demo se sustituyen por las aprobadas para el entorno conectado. No se incluye despliegue en esta fase de diseño.

## 6. Evidencia y límites de la prueba

Se ejecutó una prueba aislada sin red con PyJWT 2.15.1, una clave efímera y decisiones simuladas en Python. Se empleó un subconjunto de permisos para comprobar lectura y extorno. Las 16 comprobaciones pasaron.

| Grupo | Comprobaciones efectuadas |
| --- | --- |
| Ingreso · 2 | Credenciales incorrectas sin sesión. Credenciales válidas con referencia opaca distinta del JWT. |
| Autorización · 5 | Lectura asignada. Atención ajena. Política indisponible. Intento de extorno con token ordinario. Ausencia de confirmación privada. |
| Validez · 3 | Token MCP rechazado por el banco. Token vencido. Token bancario rechazado por el recurso MCP. |
| Extorno · 5 | Reclamo diferente. Movimiento distinto. Importe inconsistente. Falta de evidencia. Dos solicitudes simultáneas con una sola constancia. |
| Revocación · 1 | Tras cerrar la sesión, se rechazaron los tres tipos de token vinculados a ella. |

El experimento usó funciones y estructuras en memoria. No levantó una aplicación web ni ejecutó OPA real. Tampoco comprobó cookies en navegador, transporte HTTP, despliegue o integración completa con FastMCP.

Para aceptar la implementación, repetir el caso sin salida a internet. Revisar las solicitudes del navegador, los registros depurados de cada servicio y el estado final del banco. Debe existir exactamente un abono de S/ 899.00 para MOV-1007 y ninguno para MOV-1002.

## 7. Fuentes y alcance

El diseño complementa los apartados de frontend, recorrido de llamada y control del extorno de la arquitectura UC-FRAUD-001. Los nombres internos, los plazos y las rutas de CAS son propuestas para el simulador.

- [MCP · Validación del destinatario y separación de tokens](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization)
- [RFC 8725 · Validación de JWT](https://www.rfc-editor.org/rfc/rfc8725.html)
- [RFC 8693 · Modelo de canje de tokens](https://www.rfc-editor.org/rfc/rfc8693.html)
- [PyJWT · Emisión y validación](https://pyjwt.readthedocs.io/en/stable/usage.html)
- [OPA · Integración y decisiones](https://www.openpolicyagent.org/docs/integration)
- [OWASP · Sesiones web](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html)
- [OWASP · Autorización por transacción](https://cheatsheetseries.owasp.org/cheatsheets/Transaction_Authorization_Cheat_Sheet.html)
- [uv · Uso de los paquetes locales](https://docs.astral.sh/uv/reference/cli/)
