# GitHub Issues

Las especificaciones y los tickets se registran en [miguelsff/mcp-examples-pstack](https://github.com/miguelsff/mcp-examples-pstack/issues). Usa `gh` desde la raíz o la integración de GitHub para el mismo repositorio.

## Operaciones

- Antes de publicar, verifica el destino con `gh repo view --json nameWithOwner` o comprueba el nombre completo en la integración. Si difiere, confirma el destino con el usuario.
- Para publicar una especificación o tarea, crea un issue con título y descripción. Con `gh`, usa `gh issue create --title "<título>" --body-file <archivo>`.
- Para consultar un ticket, usa `gh issue view <n> --json number,title,body,labels,comments`. Si solo recibes un número, verifica si corresponde a un PR o a un issue.
- Para listar tickets abiertos, usa `gh issue list --state open --json number,title,labels`. Filtra por estado de triage con `--label <etiqueta>`.
- Para cambiar el estado, usa `gh issue edit <n> --remove-label <anterior> --add-label <nuevo>` según [las etiquetas de triage](triage-labels.md). Omite la eliminación si aún no tiene estado.
- Para cerrar un ticket, registra primero el motivo con `gh issue comment <n> --body "<motivo>"` y luego ejecuta `gh issue close <n>`.

## Subtareas y bloqueos

Vincula cada tarea de implementación como sub-issue de su especificación. Registra los bloqueos con las dependencias nativas de GitHub. Si estas relaciones no están disponibles, añade `Part of #<padre>` y, cuando corresponda, `Blocked by: #<n>, #<m>` al inicio del ticket. Una tarea queda desbloqueada cuando se cierran todos sus bloqueadores.

## Pull requests

**PRs as a request surface: no.**

Excluye los PR externos de la cola de solicitudes de triage.

## Wayfinder

Usa un issue con la etiqueta `wayfinder:map` como mapa. Registra notas, decisiones y preguntas abiertas. Crea una subtarea por pregunta con la etiqueta correspondiente entre `wayfinder:research`, `wayfinder:prototype`, `wayfinder:grilling` y `wayfinder:task`.

Sigue el orden del mapa. Elige la primera subtarea abierta, sin responsable y sin bloqueos pendientes. Asígnala al desarrollador antes de empezar. Al resolverla, comenta la respuesta, cierra la subtarea y enlaza la conclusión desde la sección de decisiones del mapa.
