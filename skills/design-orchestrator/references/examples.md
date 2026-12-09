# Ejemplos sintéticos A–H

Planes en `examples/orchestration/plans/` del repositorio, para el proyecto sintético
`examples/projects/demo-docs` (adaptador `mock`, límites en `orchestration.toml`). Nada es real:
el adaptador simula lecturas y escrituras.

En zsh, escribe `${=C}` en lugar de `$C` para que se separen las opciones.

```bash
C="--config examples/projects/demo-docs/design-orchestrator.toml --limits examples/projects/demo-docs/orchestration.toml"
```

El ejemplo B ejecuta `s3` antes de tiempo solo para mostrar el rechazo; un orquestador se detiene
ante cualquier `stop`.

| Ejemplo | Plan | Secuencia | Resultado esperado |
|---|---|---|---|
| A. Lectura | `a-read.json` | `run-step --step s1` | `COMPLETED`, `done` |
| B. Pasos dependientes | `b-sequence.json` | `s3` antes de tiempo, luego `s1`, `s2`, `s3` | `dependency_not_satisfied`; después `continue`, `continue`, `done` |
| C. Escritura sin aprobación | `cd-write.json` | `s1`, `s2` | `s2`: `BLOCKED`, `APPROVAL_REQUIRED`, `request_approval` |
| D. Aprobación y escritura simulada | `cd-write.json` | `request-approval --step s2`; la persona ejecuta `decide-approval`; `s2`; `s3` | `s2`: `REQUIRES_REVIEW`, `verify`; `s3`: `VERIFIED`, `done` |
| E. Escritura pendiente de verificación | `e-pending.json` | aprobación de `s1`; `s1`; `s1` otra vez; `s2` | `verify`; `step_already_dispatched`; `dependency_not_satisfied` |
| F. Cuota agotada | `f-usage-limit.json` | `s1` | `FAILED`, `usage_limit`, `stop`; sin reintento |
| G. Resultado inválido | `g-invalid-result.json` | `s1` | `FAILED`, `invalid_result`, `review_required: true` |
| H. Escalada de privilegios | `h-escalation.json` | `validate-plan` | código 4: `WRITE` sin aprobación y `DESTRUCTIVE` rechazados; con `limits-escalation.toml`, configuración inválida |

En D, la decisión la toma una persona en su terminal:

```bash
design-orchestrator decide-approval <request_id> --approve --by "<nombre>" --config examples/projects/demo-docs/design-orchestrator.toml
```

Las pruebas de aceptación (`tests/acceptance/test_phase3.py`) ejecutan estos ocho ejemplos con un
terminal simulado.
