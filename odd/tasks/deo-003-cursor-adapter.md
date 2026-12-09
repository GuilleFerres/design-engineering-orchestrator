# DEO-003 — Adaptador Cursor CLI (fase 2)

Objetivo: adaptador de Cursor CLI validado solo con simulaciones y procesos locales; ejecución real bloqueada. Rama: `feat/cursor-adapter` (apilada sobre `feat/core-contracts`, PR #2 abierta). Entrega: sin commits ni push (instrucción explícita). Pruebas: `.venv/bin/python -m pytest`.

## Specs

- S1 Inspección inicial (sección 1): documentos, ADR, interfaces reales, Git, fase 1, pruebas ("Comprobar el número actual antes de comenzar").
- S2 Inspección de Cursor CLI sin inferencia (sección 3): "No ejecutar agent -p contra un modelo real." "No realizar autenticaciones nuevas."
- S3 ADR: procesos externos, formato con Cursor, permisos y aislamiento, compatibilidad de versiones, timeouts/cancelación/límites, configuración del proveedor (sección 4).
- S4 CursorAdapter conforme a AgentAdapter; sin WRITE ni DESTRUCTIVE; registrado por AdapterRegistry (sección 5).
- S5 Configuración del proveedor validada; Task.parameters no amplía nada (sección 6).
- S6 ProcessRunner: listas de argumentos, "Nunca utilizar shell=True", timeout, límites durante la lectura, sin interbloqueos, terminación de descendientes, sin reintentos (sección 7).
- S7 Constructor de instrucciones (sección 8).
- S8 CursorOutputParser por capas (sección 9).
- S9 Normalización de errores, incluido "ActionRequiredError: Your team has reached its usage limit Please reach out to an admin to enable on-demand usage, or return on 12/7/2026 when your limit resets." → USAGE_LIMIT (sección 10).
- S10 Diagnóstico separado, sin inferencia (sección 11).
- S11 Seguridad (sección 12): "Si no puede garantizarse el aislamiento necesario para ejecutar Cursor de forma segura, mantener bloqueada su ejecución real y documentarlo explícitamente."
- S12 Integración con el motor y CLI deshabilitada por defecto (sección 13).
- S13 Fixtures sintéticos (sección 14).
- S14 Pruebas (sección 15).
- S15 Documentación (sección 16).
- S16 Validación final e informe (secciones 18 y 19). "Dejar la fase 2 en revisión y detenerse."

## Tasks

| ID | Specs | Ruta | Estado |
|---|---|---|---|
| T1 | S1, S2 | inline | hecho |
| T2 | S6 | inline | hecho (sin commit, por instrucción) |
| T3 | S4, S5, S7, S8, S9, S11 | inline | hecho (sin commit, por instrucción) |
| T4 | S10, S12 | inline | hecho (sin commit, por instrucción) |
| T5 | S13, S14 | inline | hecho (sin commit, por instrucción) |
| T6 | S3, S15, S16 | inline | hecho (sin commit, por instrucción) |
| T7 | S1–S16 (revisión DEO-003-R) | inline | hecho (sin commit, por instrucción) |
| T8 | S15 (cierre técnico DEO-003-C) | inline | hecho (solo documentación, sin commit) |

Ruta inline: las unidades dependen entre sí (runner → adaptador → CLI); sin motivo de escritor paralelo.

## Log

- L1 (2026-12-04): petición original DEO-003 (texto completo en la conversación; secciones 1–19).
- L2: base de partida: 215 pruebas pasan (Python 3.12.3). La fase 1 está en revisión (PR #2 abierta, sin merge): no está cerrada; la fase 2 se apila sobre `feat/core-contracts` por instrucción explícita.
- L3: Cursor CLI instalado: `agent` y `cursor-agent` → mismo binario de la instalación local, versión 2026.12.02-8b70b6c. Comandos ejecutados: `agent --version`, `agent --help`, `agent help status|models|about|mcp|create-chat`. No ejecutados: `-p`, `status`, `models`, `about`, `login` (red o datos de cuenta).
- L4: hallazgo: `--print` "Has access to all tools, including write and shell"; no hay opción verificada para restringir herramientas individuales ni para desactivar la persistencia de chats. Decisión: ejecución real bloqueada en la raíz de composición (CLI).
- L5: `tests/unit/test_core_independence.py` prohíbe `subprocess` en todo el paquete; se restringe a `adapters/process.py` (ADR).
- L6: implementado `adapters/process.py`, `adapters/cursor/` (config, prompt, parser, errors, adapter, diagnostics), CLI `run --adapter-config` y `cursor-doctor`. Único cambio de contrato: `AdapterError` admite `INVALID_RESULT` (ADR-014). `core/`, `contracts/`, `security/` y `schemas/` sin cambios.
- L7: verificación: `pip install -e ".[dev]"` OK; `pytest` 410 passed (215 de base + 195 nuevas); `git diff --check` limpio. `cursor-doctor` contra el `agent` instalado: ok, versión 2026.12.02-8b70b6c, todas las opciones requeridas presentes (solo `--version`/`--help`).
- L8: mirror de Engram pendiente: `mem_save` rechazado por el clasificador del modo automático (un hook modifica la llamada).
- L9: fase 2 en revisión; detenerse (sin commits ni push).
- L10 (2026-12-04): petición DEO-003-R: auditoría técnica, funcional y de seguridad de la fase 2; "Corregir únicamente defectos comprobados dentro del alcance de la fase 2." "Detenerse después de completar la auditoría."
- L11: defectos reproducidos antes de corregir (script en un directorio temporal): D1 clasificación por números sueltos y nombres de archivo; D2 proceso iniciado con cancelación previa; D3 stderr truncado aceptado; D4 `prompt_too_large` alcanzable y etiquetado como INVALID_RESULT; D5 diagnóstico buscaba valores en toda la ayuda. Corregidos con 16 pruebas de regresión; D6 (bloqueo solo en la raíz de composición, ejecutable autorizado solo por nombre) documentado en SECURITY.md con prueba AST de la CLI.
- L12: verificación: `pytest` 426 passed; `cursor-doctor` contra el `agent` instalado ok (incluida `sandbox_option`). `unshare -rn` no permitido en este sistema: la ausencia de red se apoya en comprobaciones estáticas y el guardia de procesos.
- L13 (2026-12-04): petición DEO-003-C: "Actualizar exclusivamente la documentación"; "Resolverla distinguiendo entre cierre técnico y habilitación operativa." ROADMAP, README, CHANGELOG, ARCHITECTURE, SECURITY y docs/adapters/cursor.md actualizados; fase 2 cerrada técnicamente, habilitación operativa en la fase 5; fase 1 en revisión hasta la primera ejecución de GitHub Actions. Rutas de instalación locales eliminadas. Sin cambios de código ni pruebas.
