# Regresión del asesor

Este directorio no forma parte del servidor distribuido. El registro de la demo siempre conserva cinco herramientas, incluso en el perfil `test`. El Gateway y OPA usan por defecto los YAML del cliente.

Las pruebas históricas añaden dos operaciones y estados de revisión a ese catálogo mediante `advisor.server`, no mediante una variable de configuración del Server. `contracts.py` combina los contratos vigentes con las diferencias de esta carpeta. Los YAML de regresión se usan desde las pruebas del asesor, con una credencial de prueba y sin contraseñas de clientes.

- `reverse_transaction` solo admite un reclamo con aprobación vigente. Ante un resultado incierto, consulta la constancia del banco sin reenviar el abono.
- `notify_customer` toma del banco los datos de notificación. Ante un fallo, consulta el intento con el mismo identificador.
- [Verificación del Gateway](../../mcp-gateway/README.md#regresión-aislada-del-asesor) y [pruebas del Host](../../mcp-host/README.md#verificar-la-interfaz-histórica-del-asesor) ejercitan la concurrencia, la pérdida de respuestas y las confirmaciones.

Para probar la demo sin esta extensión, usa la [suite de clientes](../../contracts/fraud/README.md#catálogo-de-clientes).
