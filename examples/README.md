# Ejemplos

Ejemplos sintéticos y reproducibles. Solo usan datos ficticios: nunca proyectos, archivos de Figma,
personas ni organizaciones reales.

| Ruta | Contenido |
|---|---|
| `global/global.toml` | Configuración global: techo `READ` + `VERIFY` |
| `projects/demo-docs/` | Proyecto que lee, escribe (ampliación explícita) y verifica documentos `doc-*` |
| `projects/demo-readonly/` | Proyecto de solo lectura sobre cualquier documento |
| `projects/demo-cursor/` | Proyecto con el adaptador `cursor` y su `cursor.toml` sintético (ejecución real bloqueada) |
| `tasks/*.json` | Tareas de lectura, escritura y verificación (`read-cursor.json` para el adaptador `cursor`) |
| `approvals/write-document.json` | Aprobación **simulada** de `tasks/write-document.json` (su huella exacta) |
| `projects/demo-docs/orchestration.toml` | Límites de orquestación del proyecto `demo-docs` (fase 3) |
| `orchestration/plans/*.json` | Planes sintéticos A–H de la fase 3 (lectura, dependencias, escritura con aprobación, verificación pendiente, cuota agotada, resultado inválido, escalada) |
| `orchestration/limits-escalation.toml` | Intento de ampliar permisos mediante límites (se rechaza) |

Si modificas `tasks/write-document.json`, su huella cambia y la aprobación deja de valer: genera la
nueva huella con `design-orchestrator validate-task` (la prueba `test_example_approval_matches_example_task` lo comprueba).

```bash
design-orchestrator run examples/tasks/read-document.json \
  --config examples/projects/demo-docs/design-orchestrator.toml \
  --global-config examples/global/global.toml
```
