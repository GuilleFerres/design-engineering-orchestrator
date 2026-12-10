# Workflows

Un workflow genera un plan de forma determinista. **No concede permisos ni ejecuta nada**: el plan
pasa por `validate-plan` y `run-step` como cualquier otro (ADR-020).

```bash
design-orchestrator list-workflows
design-orchestrator build-plan --workflow figma-update-text --project-id <project_id> \
  --input file_key=<clave> --input node_id=<id> --input "text=<texto>" > "$PLAN_DIR/plan.json"
```

Genera el plan **una sola vez** y reutiliza el archivo: cada generación lleva otra hora de creación,
y un plan ya empezado no puede cambiar.

| Workflow | Impacto | Entradas | Pasos |
|---|---|---|---|
| `figma-inspect` | lectura | `file_key`; opcional uno de `node_id` o `variable_id` | `read` |
| `figma-update-text` | escritura localizada (un nodo de texto) | `file_key`, `node_id`, `text` | `read` → `write` → `verify` |
| `figma-set-variable` | escritura **compartida** (una variable que usan otros nodos o archivos) | `file_key`, `variable_id`, `value` (número o booleano con `--input-json`) | `read` → `write` → `verify` |

## Reglas

- No edites el plan generado: ni `tools`, ni `expected`, ni los recursos. Si no sirve para el
  objetivo, detente e informa.
- `write` necesita la aprobación de una persona (sección 5 de la skill). En `figma-set-variable` la
  solicitud marca la variable como recurso compartido: díselo a la persona con esas palabras.
- `verify` relee el recurso y el **motor** compara lo observado con lo esperado. Si no coincide, el
  paso queda en `REQUIRES_REVIEW` aunque el ejecutor diga que está verificado: detente; no repitas la
  escritura ni la verificación.
- Ningún workflow borra nada. Componentes, estilos y páginas de Figma aún no son operativos.
- En esta fase el único ejecutor de Figma es `figma-sim`, que trabaja sobre un archivo JSON local.
