# Verificar los lineamientos reutilizables con pytest

Separamos las pruebas de los controles comunes del MCP Server de las reglas de fraude. Así un equipo puede comprobar autenticación, autorización y publicación después de cambiar el catálogo. Las expectativas se definen por separado de las políticas que se prueban.

Con los [entornos preparados](../../README.md#ejecutar-la-demo-sin-conexión), ejecuta esta orden desde la raíz de la plantilla original en Windows.

```text
./mcp-server/.venv/Scripts/python.exe -m pytest -q --tb=short -c mcp-server/pyproject.toml tests/architecture
```

Tras sustituir fraude por la suma, [prueba primero tu paquete](../Adaptar-servidor.md#5-instalar-y-probar-tu-copia) y [repite los controles comunes](../Adaptar-servidor.md#6-repetir-la-suite-común). El segundo comando excluye el control de configuración del lanzador porque la copia ya no tiene el proveedor de modelo de la demo.

## Prueba de reutilización de la plantilla

Las [pruebas de adaptación](../../tests/architecture/test_adaptation.py) instalan el Server en entornos aislados. Cada caso usa el [registro explícito](0012-registrar-herramientas-explicitamente.md) con un único cálculo, suma o multiplicación. Así se comprueba la [independencia de las dependencias de fraude](0013-inicializar-dependencias-por-herramienta.md).

| Comprobación | Resultado esperado |
| --- | --- |
| Arranque | El servidor arranca con la configuración común de transporte y seguridad, sin módulos, parámetros ni prompts de fraude, sin API bancaria y sin proveedor de modelos. |
| Autenticación | El servidor rechaza una solicitud sin credenciales válidas. |
| Autorización | Una sesión sin permiso no descubre la herramienta ni puede ejecutarla mediante una llamada directa. |
| Descubrimiento | Una sesión autorizada obtiene únicamente la herramienta de cálculo en `tools/list`. |
| Ejecución | Una llamada autorizada a `tools/call` devuelve el resultado esperado del cálculo. |

Los cálculos de prueba quedan fuera del catálogo de la demo y del paquete que se entrega. Cada equipo debe probar también sus reglas de negocio y su paquete real. La [matriz de cumplimiento](../Matriz-de-cumplimiento-MCP.md) distingue las pruebas locales de los controles externos.
