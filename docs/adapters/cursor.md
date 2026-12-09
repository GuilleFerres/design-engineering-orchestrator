# Adaptador Cursor CLI

> **Estado (fase 2): cerrado técnicamente.** Implementado y validado **solo con simulaciones y
> procesos locales de prueba**. La **ejecución real está bloqueada** (ADR-014): ninguna tarea llega a
> lanzar Cursor CLI. No se ha ejecutado `agent -p` contra ningún modelo ni se ha consumido cuota. La
> habilitación operativa corresponde a la fase 5 (ver
> [ROADMAP.md](../../ROADMAP.md#cierre-técnico-y-habilitación-operativa)).

## Evidencias de cierre técnico

| Evidencia | Resultado |
|---|---|
| Pruebas automatizadas | 426 superadas, sin red ni ejecutables reales |
| Pruebas de regresión (revisión DEO-003-R) | 16, tras reproducir y corregir cinco defectos |
| Cursor CLI localizado | Versión 2026.12.02-8b70b6c |
| `cursor-doctor` (solo `--version` y `--help`) | `ok=true` |
| Autenticación | **No comprobada** (requiere comunicación externa) |
| Inferencia real | **Ninguna** |
| Ejecución real | **Bloqueada** |

## Qué es real, qué es simulado y qué está bloqueado

| Capacidad | Estado |
|---|---|
| `CursorAdapter` conforme a `AgentAdapter`, registrado en `AdapterRegistry` | ✅ Implementado y probado |
| Configuración del proveedor (`cursor.toml`) validada | ✅ Implementado |
| `ProcessRunner` (timeout, cancelación, límites, descendientes) | ✅ Implementado; probado con procesos locales |
| Constructor de instrucciones y `CursorOutputParser` | ✅ Implementado; probado con fixtures **sintéticos** |
| Normalización de errores (incluido el límite de uso) | ✅ Implementado; probado con fixtures sintéticos |
| Diagnóstico `cursor-doctor` (`--version`, `--help`) | ✅ Implementado; comprobado contra la versión instalada |
| Ejecución real de tareas con Cursor CLI | ⛔ **Bloqueada** (`BlockedProcessRunner`) |
| Forma real del JSON de `--print --output-format json` | ⚠️ Pendiente de verificar (sin inferencia) |
| Comprobación de autenticación (`agent status`) | ⚠️ No implementada: requiere comunicación externa |
| `stream-json` | Planificado |
| `WRITE`, `DESTRUCTIVE`, MCP, Figma | No soportado en esta fase |

## Inspección de Cursor CLI (2026-12-04)

Versión inspeccionada: **`2026.12.02-8b70b6c`** (ejecutables `agent` y `cursor-agent`, enlaces al
mismo binario de la instalación local).

Comandos ejecutados (ninguno realiza inferencia ni autenticación):

```text
agent --version
agent --help
agent help status | models | about | mcp | create-chat
design-orchestrator cursor-doctor   (solo --version y --help)
```

No ejecutados a propósito: `agent -p` (inferencia), `agent status`, `agent models`, `agent about`
(red o datos de la cuenta), `agent login`, `agent update`.

Capacidades **comprobadas** en `--help`:

| Opción | Uso en el adaptador |
|---|---|
| `-p, --print` — "Has access to all tools, including write and shell" | Usada; motivo del bloqueo de la ejecución real |
| `--output-format text \| json \| stream-json` (solo con `--print`) | `json` |
| `--mode plan \| ask` (anunciados como solo lectura) | `ask` por defecto; `plan` admitido |
| `--sandbox enabled \| disabled` | `enabled` |
| `--model <model>` (admite `nombre[clave=valor,...]`), `--list-models` | `--model` si se configura |
| `--workspace <path>` | Directorio de trabajo configurado |
| `--resume`, `--continue` (sesiones) | Prohibidas |
| `-f/--force`, `--yolo`, `--auto-review`, `--approve-mcps`, `--trust` | Prohibidas |
| `--api-key`, `-H/--header`, `-e/--endpoint` | Prohibidas |
| `-w/--worktree`, `--add-dir`, `--plugin-dir` | Prohibidas |
| Subcomandos `status` (`--format json`), `models`, `about`, `mcp`, `create-chat`, `login`, `update` | No usados |

**No existe** (en esta versión) ninguna opción verificada para limitar herramientas concretas,
desactivar servidores MCP ya configurados ni impedir que los chats se guarden. Por eso
`tools.allowed` debe estar vacío, `session_persistence` solo admite `none` (el adaptador no reanuda
sesiones, pero no puede impedir que Cursor las guarde) y la ejecución real sigue bloqueada.

## Arquitectura

```text
Engine ──execute(task, context)──▶ CursorAdapter
                                     ├─ comprobaciones: operación READ/VERIFY, parámetros reservados, ejecutable
                                     ├─ build_prompt(task, context)            (prompt.py)
                                     ├─ build_command(config, prompt)          (argv fijo, sin shell)
                                     ├─ ProcessRunner.run(request)  una vez    (process.py | BlockedProcessRunner | simulado)
                                     └─ CursorOutputParser.parse(result)       (parser.py → AdapterResponse)
                                            └─ errores → CursorFailure → ErrorCode (errors.py)
```

| Módulo | Responsabilidad |
|---|---|
| `adapters/process.py` | `ProcessRunner`, `SubprocessRunner`, validación de ejecutable y directorio, entorno mínimo |
| `adapters/cursor/config.py` | `CursorConfig` y carga de `cursor.toml` |
| `adapters/cursor/prompt.py` | Instrucciones deterministas con datos no confiables delimitados |
| `adapters/cursor/adapter.py` | `CursorAdapter`, `build_command`, `BlockedProcessRunner` |
| `adapters/cursor/parser.py` | Análisis por capas y cuarentena |
| `adapters/cursor/errors.py` | `CursorFailure`, clasificación y mensajes fijos |
| `adapters/cursor/diagnostics.py` | `diagnose` (sin inferencia) |

Invocación construida (la tarea no puede alterarla):

```text
<executable> --print --output-format json --mode ask --sandbox enabled --workspace <dir> [--model <m>] <prompt>
```

Entorno: solo los nombres de `environment.passthrough` (por defecto `HOME`, `PATH`, `LANG`) más
`NO_OPEN_BROWSER=1`.

## Configuración

Archivo propio del proveedor, separado de la configuración del proyecto (ADR-016). Ejemplo
sintético: [`examples/projects/demo-cursor/cursor.toml`](../../examples/projects/demo-cursor/cursor.toml).

| Campo | Valores | Por defecto |
|---|---|---|
| `config_version` | `"1.0"` | obligatorio |
| `cursor.executable` | ruta absoluta a `agent` o `cursor-agent` | obligatorio |
| `cursor.model` | nombre (`auto`, `nombre`, `nombre[k=v,...]`) | sin `--model` |
| `cursor.working_directory` | directorio existente (relativo al archivo); no la raíz | `.` |
| `cursor.mode` | `ask`, `plan` | `ask` |
| `cursor.sandbox` | `enabled` | `enabled` |
| `cursor.output_format` | `json` | `json` |
| `cursor.timeout_seconds` | 1–3600 | 120 |
| `cursor.max_stdout_bytes` | 1024–8 MiB | 1 MiB |
| `cursor.max_stderr_bytes` | 1024–1 MiB | 64 KiB |
| `cursor.session_persistence` | `none` | `none` |
| `cursor.tools.allowed` | `[]` | `[]` |
| `cursor.tools.mcp` | `deny` | `deny` |
| `cursor.environment.passthrough` | nombres de una lista cerrada (`HOME`, `PATH`, `LANG`, `LC_*`, `TMPDIR`, `XDG_*`, `CURSOR_API_KEY`) | `HOME`, `PATH`, `LANG` |

Sin credenciales en el archivo. El modelo es por proyecto; nunca se cambia automáticamente.

## Contrato de respuesta

El prompt pide exactamente este objeto (ADR-015):

```json
{
  "schema": "design-orchestrator.cursor-result/v1",
  "task_id": "<task_id>",
  "run_id": "<run_id>",
  "status": "succeeded | failed | needs_review",
  "summary": "texto",
  "findings": ["texto"],
  "verified": true
}
```

`verified` solo existe en `VERIFY`. Se normaliza a `AdapterResponse` con
`data = {executor, summary, findings, quarantined}`. El contenido con apariencia de instrucciones se
retiene: `NEEDS_REVIEW` y `data = {executor, quarantined: true, quarantine_reason}`.

## Errores

Los mensajes son fijos (`[cursor.<motivo>] …`); el texto original del ejecutor solo se clasifica,
nunca se copia.

| Motivo (`CursorFailure`) | `ErrorCode` |
|---|---|
| `not_installed`, `unauthorized_executable`, `authentication_required`, `model_unavailable`, `permission_denied`, `cancelled`, `process_failed`, `unsupported_operation`, `parameter_override_rejected`, `prompt_too_large`, `real_execution_blocked`, `unknown` | `EXECUTION_FAILED` |
| `usage_limit` | `USAGE_LIMIT` |
| `timeout` | `EXECUTION_TIMEOUT` |
| `output_limit_exceeded`, `invalid_json`, `incompatible_format`, `invalid_result` | `INVALID_RESULT` |

Los códigos HTTP (429, 401, 403) solo se tienen en cuenta junto a `HTTP`, `status` o `error code`,
para no confundir números de línea o tamaños con errores de cuota o autenticación. Un texto no
reconocido se clasifica como `unknown` (o `process_failed` si el código de salida no es 0).

El límite de uso (por ejemplo `ActionRequiredError: Your team has reached its usage limit …`) se
normaliza como `USAGE_LIMIT`: sin reintentos, sin cambio de modelo, cuenta ni proveedor, sin activar
consumo bajo demanda y sin deducir qué categoría de modelos se ha agotado.

## Diagnóstico

```bash
design-orchestrator cursor-doctor --adapter-config cursor.toml
```

| Comprobación | Requiere comunicación externa |
|---|---|
| configuración, ejecutable, versión, opciones, `json` en `--output-format`, `ask` y `plan` en `--mode`, `enabled` en `--sandbox` | No |
| autenticación | Sí (`agent status`): **no se comprueba** |
| cuota disponible, modelos de la cuenta | Sí: **no se comprueba** |

## Capacidades comprobadas frente a supuestas

| Aspecto | Comprobado | Cómo |
|---|---|---|
| Existencia de las opciones usadas y prohibidas | Sí | `--help` de 2026.12.02-8b70b6c y `cursor-doctor` |
| Valores `json`, `ask`/`plan`, `enabled` en sus opciones | Sí | `cursor-doctor` (entrada de cada opción) |
| Forma del envoltorio JSON de `--print` | **No** (supuesta) | Requiere inferencia |
| Que `--mode ask` sea realmente de solo lectura | **No** | Solo lo afirma la ayuda |
| Que `--sandbox enabled` aísle algo en Linux | **No** | Sin ejecución real |
| Servidores MCP cargados desde la configuración de Cursor del usuario (con `HOME` heredado) | **No** | Sin ejecución real |
| Texto real de los errores de autenticación, modelo y permisos | **No** | Fixtures sintéticos; solo el de cuota procede de un error observado |
| Persistencia de chats con `--print` | **No** | Sin opción para desactivarla |

## Requisitos para habilitar la ejecución real

Son los criterios de habilitación operativa de la fase 2, que se resuelven en la fase 5 y siempre
con **aprobación humana previa**:

1. Mecanismo de aislamiento efectivo (contenedor o usuario dedicado, sin red salvo la del proveedor,
   sistema de archivos de solo lectura salvo un directorio temporal) decidido en un ADR (fase 5).
2. Verificar con una ejecución controlada y aprobada la forma real del JSON de
   `--print --output-format json` y actualizar parser y fixtures con capturas **reales** marcadas como tales.
3. Verificar el comportamiento real de `--mode ask` y `--sandbox enabled`, y de los servidores MCP
   configurados en el equipo.
4. Separar cuentas personales y corporativas, y gestión de credenciales (fase 5).
5. Un ADR que sustituya la decisión 1 de ADR-014 y registre el `ProcessRunner` real en la CLI.
