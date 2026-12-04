# DEO-002 — Core y contratos (fase 1)

Objetivo: motor determinista agnóstico del agente con contratos, configuración, política, aprobaciones simuladas, evidencias, CLI y CI. Rama: `feat/core-contracts`. Entrega: sin commits ni push (instrucción explícita). Pruebas: `pytest` en `.venv`.

## Specs

- S1 Inspección inicial y verificación de la fase 0 (sección 1 de DEO-002).
- S2 ADR: formatos (TOML/JSON/JSON Schema/JSONL), `jsonschema` como dependencia, versionado de contratos, evidencias (sección 3).
- S3 Contratos tipados + JSON Schema: Task, TaskResult, ProjectConfig, ExecutionContext, Approval, Evidence, ErrorDetail, AgentCapabilities; ErrorCode (sección 4).
- S4 Máquina de estados con los 11 estados y transiciones ilegales bloqueadas; escritura sin verificar no es COMPLETED (sección 5).
- S5 Cargador de configuración global + proyecto, precedencia, sin ampliación silenciosa, claves desconocidas rechazadas (sección 6).
- S6 PolicyEngine con denegación por defecto y aprobaciones vinculadas a tarea, huella, proyecto, operación, recursos y caducidad (sección 7).
- S7 AgentAdapter, AdapterRegistry y MockAdapter con los 8 escenarios (sección 8).
- S8 Motor de ejecución sin IA, sin reintentos (sección 9).
- S9 Evidencias con lista de campos permitidos, ocultación de secretos y protección de rutas (sección 10).
- S10 CLI `design-orchestrator` (ayuda, versión, validar tarea/configuración, ejecutar con mock), stdout/stderr y códigos de salida (sección 11).
- S11 Pruebas unitarias, de integración y de aceptación de la sección 12.
- S12 CI GitHub Actions con Python 3.11 y 3.12 (sección 13).
- S13 Documentación actualizada (sección 14).
- S14 Validación final e informe (secciones 16 y 17).

## Tasks

| ID | Specs | Ruta | Estado |
|---|---|---|---|
| T1 | S1 | inline | hecho |
| T2 | S2, S3 | inline | hecho (sin commit, por instrucción) |
| T3 | S4–S9 | inline | hecho (sin commit, por instrucción) |
| T4 | S10, S12 | inline | hecho (sin commit, por instrucción) |
| T5 | S11 | inline | hecho (sin commit, por instrucción) |
| T6 | S13, S14 | inline | hecho; fase 1 en revisión |

Ruta inline: las unidades comparten contratos y no son independientes (sin motivo de escritor paralelo).

## Log

- L1 (2026-12-03): petición original DEO-002 (texto completo en la conversación; secciones 1–17).
- L2: `main` contiene la fase 0 mergeada (PR #1); se crea `feat/core-contracts`. Fase 0: 9 pruebas pasan en Python 3.12.3. Python 3.11 no disponible en local: se valida en CI.
- L3: implementación completa. 204 pruebas pasan (Python 3.12.3). Wheel/sdist incluyen los 11 esquemas y el entry point; instalación limpia ejecuta `run` correctamente. `git diff --check` limpio.
- L4: Risk: item 2 (seguridad: política, aprobaciones, evidencias) e item 5 (dependencia `jsonschema`, CI). Verificador independiente lanzado. Sin commits: la revisión nativa RDD no aplica (no hay commit candidato).
- L5: verificador independiente: 2 bloqueantes (F1 ids de recurso con `..`; F2 reutilización de aprobaciones entre ejecuciones de la CLI) y 10 menores. Una tanda de corrección: F1, F2, F4, F8, F9, F10, F11 corregidos con pruebas de regresión; F3, F5, F6, F7 documentados. Recomprobación limitada a F1/F2: ambos FIXED. 215 pruebas pasan.
- L6: validación final: instalación editable, 215 pruebas (148 unitarias, 43 integración, 24 aceptación), ejemplos y CLI ejecutados, wheel con esquemas, `git diff --check` limpio. Sin commits. Próximo paso: revisión del usuario.
