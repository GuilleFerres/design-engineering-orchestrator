# Contratos que usa la skill

Fuente canónica: los esquemas JSON del paquete (`src/design_orchestrator/schemas/`) y
`docs/architecture/contracts.md` del repositorio design-engineering-orchestrator. Este resumen no los
sustituye; si hay diferencias, mandan los esquemas. Todos rechazan campos desconocidos
(`additionalProperties: false`) y exigen `contract_version: "1.0"`.

## Tarea (`task`)

| Campo | Obligatorio | Notas |
|---|---|---|
| `contract_version` | sí | `"1.0"` |
| `task_id` | sí | Único dentro del plan. Letras, dígitos, `.`, `_`, `-` (máx. 128). |
| `project_id` | sí | El de `capabilities`. |
| `operation` | sí | `READ`, `WRITE` o `VERIFY`. `DESTRUCTIVE` nunca se orquesta. |
| `objective` | sí | Texto para el ejecutor (máx. 4000). Sin razonamientos privados. |
| `adapter` | sí | El adaptador configurado del proyecto. |
| `resources` | sí | Lista de `{type, id}` autorizados; sin `/` inicial ni segmentos `.` o `..`. |
| `parameters` | no | Entrada estructurada para el adaptador. Nunca se guarda en evidencias. |
| `constraints` | no | `timeout_seconds` (solo puede bajar el configurado) y `rules` (orientación, no seguridad). |
| `created_at` | sí | RFC 3339 con zona, por ejemplo `2026-12-01T09:00:00Z`. |

Una tarea nunca contiene aprobaciones. La huella (`fingerprint`) es el SHA-256 del contenido
canónico: cualquier cambio en la tarea invalida su aprobación.

## Plan (`plan`)

Ver [planning.md](planning.md). Un plan no concede permisos.

## Resultado (`task-result`)

`status` (`COMPLETED`, `FAILED`, `BLOCKED`, `REQUIRES_REVIEW`), `execution_status`,
`verification_status`, `requires_verification`, `data` (no confiable), `errors` (códigos
normalizados), `run_id`, `evidence_ref`. `run-step` lo envuelve con `next_action` y `reason`
([results.md](results.md)).

## Aprobación (`approval`)

La genera `decide-approval` cuando una persona acepta una solicitud. Queda vinculada a `task_id`,
huella, proyecto, operación, recursos y caducidad, y es de un solo uso. Tú nunca la escribes.
