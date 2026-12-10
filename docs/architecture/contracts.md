# Contratos (versiones 1.0 y 1.1)

Cada contrato tiene un **JSON Schema** (fuente de verdad) en `src/design_orchestrator/schemas/` y un
**modelo tipado** en `design_orchestrator.contracts`. Todos llevan `contract_version` (ADR-008) y
rechazan campos desconocidos. Cada contrato tiene su propia versión menor (ADR-021): `task`,
`adapter-response`, `evidence` y `project-config` admiten `1.1`; el resto, `1.0`. Un documento que
use un campo de 1.1 debe declarar `1.1`.

| Contrato | Esquema | Modelo | Quién lo produce | Estado |
|---|---|---|---|---|
| Task | `task.schema.json` | `Task` | Orquestador | Implementado |
| TaskResult | `task-result.schema.json` | `TaskResult` | Motor | Implementado |
| ProjectConfig | `project-config.schema.json` | `ProjectConfig` | Persona (TOML del proyecto) | Implementado |
| GlobalConfig | `global-config.schema.json` | `GlobalConfig` | Persona (TOML global opcional) | Implementado |
| ExecutionContext | `execution-context.schema.json` | `ExecutionContext` | Motor → adaptador | Implementado |
| Approval | `approval.schema.json` | `Approval` | `ApprovalProvider` | **Simulado** |
| Evidence | `evidence.schema.json` | `Evidence` | Motor | Implementado |
| ErrorDetail | `error-detail.schema.json` | `ErrorDetail` | Motor | Implementado |
| AgentCapabilities | `agent-capabilities.schema.json` | `AgentCapabilities` | Adaptador | Implementado |
| AdapterResponse | `adapter-response.schema.json` | — (dato no confiable) | Adaptador → motor | Implementado |
| Plan | `plan.schema.json` | `Plan` (`orchestration/plan.py`) | Orquestador | Implementado (fase 3, ADR-018); no concede permisos |

Las definiciones compartidas (identificadores, operación, recurso, fecha, código de error) están en
`common.schema.json`. Las pruebas `tests/unit/test_schema_consistency.py` comprueban que esquemas,
modelos y enumeraciones coinciden.

## Task

| Campo | Tipo | Notas |
|---|---|---|
| `contract_version` | `"1.0"` o `"1.1"` | Obligatorio; `"1.1"` si usa `tools`, `expected` o `workflow` |
| `task_id` | identificador | `^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$` |
| `project_id` | identificador de proyecto | `^[a-z0-9][a-z0-9-]{0,62}$`; debe coincidir con la configuración |
| `operation` | `READ` · `WRITE` · `VERIFY` · `DESTRUCTIVE` | |
| `objective` | texto (1–4000) | Nunca se guarda en evidencias |
| `adapter` | identificador | Debe coincidir con el adaptador configurado |
| `resources` | lista de `{type, id}` (1–100, sin duplicados) | Genéricos: `type` en minúsculas; `id` sin espacios, sin `/` inicial, sin `//` y sin segmentos `.` o `..` |
| `parameters` | objeto (opcional) | Específico del adaptador; nunca se guarda en evidencias |
| `constraints` | `{timeout_seconds?, rules?}` (opcional) | `timeout_seconds` solo puede **reducir** el configurado; `rules` es orientación para el ejecutor, no un control de seguridad |
| `created_at` | fecha RFC 3339 con zona | |
| `tools` | lista de identificadores de herramienta (1.1, opcional) | Las autoriza el motor contra el catálogo y la configuración del proyecto (ADR-022). Obligatoria en tareas sobre recursos de un catálogo |
| `expected` | objeto (1.1, opcional, solo `VERIFY`) | Lo que debe observarse al releer; el motor lo compara con `observed` (ADR-021). Nunca se guarda en evidencias, solo su huella |
| `workflow` | `{id, version}` (1.1, opcional) | Workflow que generó la tarea (ADR-020) |

No existe campo de aprobación: una tarea no puede autorizarse a sí misma.

**Huella:** SHA-256 del JSON canónico de la tarea (claves ordenadas, valores por defecto aplicados,
fecha normalizada a UTC). Cualquier cambio en la tarea cambia la huella. `design-orchestrator validate-task` la muestra.

## TaskResult

| Campo | Significado |
|---|---|
| `status` | Estado terminal: `COMPLETED`, `FAILED`, `BLOCKED`, `REQUIRES_REVIEW` |
| `execution_status` | `SUCCEEDED`, `FAILED`, `NOT_EXECUTED`: si el adaptador ejecutó la tarea |
| `verification_status` | `NOT_REQUIRED`, `PENDING`, `VERIFIED`, `FAILED`: si los efectos están confirmados |
| `requires_verification` | `true` cuando `verification_status` es `PENDING` |
| `data` | Datos del adaptador, validados en forma pero **no confiables** en contenido |
| `errors` | Lista de `ErrorDetail` |
| `duration_ms`, `evidence_ref` | Duración y ruta de la evidencia (o `null` si no se pudo guardar) |

`task_id` es `null` cuando la tarea recibida no era válida.

**Ejecución frente a verificación:**

| Operación | Adaptador con éxito | Adaptador con error |
|---|---|---|
| `READ` | `COMPLETED` · `NOT_REQUIRED` | `FAILED` |
| `VERIFY` | `COMPLETED` · `VERIFIED` (o `REQUIRES_REVIEW` · `FAILED` si `verified=false`) | `FAILED` |
| `WRITE` / `DESTRUCTIVE` | `REQUIRES_REVIEW` · `PENDING` + `VERIFICATION_REQUIRED` | `REQUIRES_REVIEW` · `PENDING` + `VERIFICATION_REQUIRED` |

## AdapterResponse

Respuesta en bruto de un adaptador: `contract_version`, `task_id`, `run_id`, `outcome`
(`SUCCEEDED`, `FAILED`, `NEEDS_REVIEW`), `data`, `errors` (códigos `EXECUTION_FAILED`,
`EXECUTION_TIMEOUT` o `USAGE_LIMIT`; `AdapterError` admite además `INVALID_RESULT` para que un
adaptador rechace salida no fiable del ejecutor, ADR-014) y, en tareas
`VERIFY`, `verified`. La respuesta debe ser JSON puro (sin `NaN` ni objetos de Python).
El motor rechaza con `INVALID_RESULT` cualquier respuesta que no cumpla el esquema, cuyos
identificadores no coincidan con la ejecución o que omita `verified` en una tarea `VERIFY`.
Los mensajes del adaptador se limpian (una línea, longitud acotada, ocultación de secretos) antes de
devolverse y nunca se guardan en evidencias.

## Códigos de error

| Código | Estado típico | Origen |
|---|---|---|
| `INVALID_TASK` | `FAILED` | Tarea que no cumple el esquema |
| `INVALID_CONFIG` | — (la CLI no ejecuta) | Configuración inválida |
| `UNSUPPORTED_CONTRACT_VERSION` | `FAILED` | Versión bien formada pero no soportada |
| `PERMISSION_DENIED` | `BLOCKED` | Política: proyecto, adaptador, operación o recurso no autorizados |
| `APPROVAL_REQUIRED` | `BLOCKED` | `WRITE`/`DESTRUCTIVE` sin aprobación |
| `INVALID_APPROVAL` | `BLOCKED` | Aprobación caducada, ya usada, de otra tarea o de una tarea modificada |
| `ADAPTER_NOT_FOUND` | `BLOCKED` | Adaptador no registrado |
| `UNSUPPORTED_OPERATION` | `BLOCKED` | El adaptador no declara la operación o el tipo de recurso |
| `EXECUTION_FAILED` | `FAILED` / `REQUIRES_REVIEW` | Error del ejecutor |
| `EXECUTION_TIMEOUT` | `FAILED` / `REQUIRES_REVIEW` | Tiempo límite superado |
| `USAGE_LIMIT` | `FAILED` / `REQUIRES_REVIEW` | Cuota del ejecutor agotada |
| `INVALID_RESULT` | `FAILED` / `REQUIRES_REVIEW` | Respuesta del adaptador inválida |
| `VERIFICATION_REQUIRED` | `REQUIRES_REVIEW` | **Aviso**, no fallo: efectos sin verificar |
| `EVIDENCE_ERROR` | `FAILED` / `REQUIRES_REVIEW` | No se pudo registrar la evidencia (ADR-009) |
| `INTERNAL_ERROR` | `FAILED` / `REQUIRES_REVIEW` | Error inesperado del motor |

`FAILED` / `REQUIRES_REVIEW`: `REQUIRES_REVIEW` cuando la operación modifica estado externo o la
tarea ya se había despachado.

**Revisión de la lista:** no se han encontrado códigos redundantes. `APPROVAL_REQUIRED` (falta) e
`INVALID_APPROVAL` (existe pero no vale) llevan a acciones distintas; `PERMISSION_DENIED` (política
del proyecto) y `UNSUPPORTED_OPERATION` (capacidad del adaptador) también. `VERIFICATION_REQUIRED`
se mantiene como aviso explícito. No se han añadido códigos nuevos.

## Novedades de la versión 1.1 (ADR-021)

- `adapter-response` 1.1 añade `observed`: lo que el ejecutor releyó. Obligatorio si la tarea lleva
  `expected`; si falta, el resultado es `INVALID_RESULT`.
- Comparación por contención: cada clave de `expected` debe existir en `observed` con un valor que
  coincida (los objetos, de forma recursiva; el resto, en JSON canónico). Si no coincide, el `VERIFY`
  termina en `REQUIRES_REVIEW` con verificación `FAILED` y un aviso `VERIFICATION_REQUIRED`, aunque
  el ejecutor diga `verified: true`.
- `evidence` 1.1 añade `trace` para las tareas 1.1: `workflow`, `tool_catalog`, `tools`, `impact`
  (`read`, `local_write`, `shared_write`, `destructive`; lo calcula el motor), `comparison`
  (`MATCHED`, `MISMATCHED`, `NOT_APPLICABLE`) y `expected_fingerprint`. Nunca valores.
- `project-config` 1.1 añade `[tools]` (ver [configuración](configuration.md#herramientas)).

## Límites de la versión 1.0

- La verificación de una escritura es una tarea `VERIFY` aparte; no hay vínculo persistente entre ambas.
- Sin persistencia ni reanudación de tareas: una tarea sin aprobación termina en `BLOCKED`.
- Los tamaños están acotados en los esquemas, pero el contenido de `parameters` y `data` es libre.
