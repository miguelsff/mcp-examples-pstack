# Descubrir herramientas por MCP y configurar las políticas locales en YAML

El Gateway y el simulador de OPA mantienen listas de herramientas en Python. Esto obliga a modificar varios componentes para probar una herramienta nueva en el [entorno local](0001-desplegar-solo-el-mcp-server.md).

El Gateway local descubre las [herramientas registradas explícitamente en el servidor](0012-registrar-herramientas-explicitamente.md) y sus esquemas mediante `tools/list`.

## Publicación en el Gateway local

El Gateway simula la lista de herramientas habilitadas en APIM de la sección 2.5.6 del borrador. Su YAML permite suspender una herramienta para todos los clientes sin cambiar el servidor ni los permisos de los perfiles. Por ejemplo, para probar la suspensión de `create_claim`:

```yaml
tools:
  get_transactions:
    published: true
  create_claim:
    published: false
```

Solo se habilitan las herramientas con `published: true` explícito. Para cada una, el Gateway consulta al simulador de OPA, que lee de su propio YAML los [roles, aplicaciones consumidoras y ambientes autorizados](0010-declarar-metadatos-en-python.md). El Gateway comprueba publicación y autorización tanto en `tools/list` como en cada `tools/call`. Si falta cualquiera de las dos, oculta la herramienta y bloquea su invocación directa antes de llegar al servidor.

## Consecuencias

En la demo habitual se publican las cinco herramientas. El cliente A puede descubrir las cinco y B solo las cuatro de lectura. Al suspender únicamente `create_claim`, ambos ven cuatro y el Gateway rechaza incluso una llamada directa de A a esa herramienta. El chat y MCP Inspector deben mostrar el mismo catálogo para sesiones con los mismos permisos efectivos.

Las políticas del simulador se quedan en el entorno local. El MCP Server conserva los [controles declarados por cada herramienta](0005-declarar-seguridad-por-herramienta.md), incluidos los de titularidad y consentimiento cuando correspondan.
