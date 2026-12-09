# Design Engineering Orchestrator

Sistema reutilizable y agnóstico del agente para orquestar agentes de IA en tareas de Design Engineering.
Claude Code planifica y supervisa; un motor en Python ejecuta, valida y registra; los agentes
ejecutores (el primero: Cursor CLI con Figma MCP) realizan el trabajo a través de adaptadores independientes.

> **Estado: fase 4 — integración con Figma MCP, en desarrollo.** Las fases 1 a 3 están cerradas
> técnicamente. Claude Code puede actuar como orquestador con la skill `design-orchestrator` y
> comandos genéricos de la CLI (planes, límites, aprobaciones locales y consulta de evidencias),
> probada con simulaciones y en una sesión real de Claude Code con `MockAdapter`. Las escrituras son
> simuladas, la ejecución real de Cursor CLI sigue **bloqueada** y la aprobación local es una
> demostración, no una frontera de seguridad (fase 5). Los workflows de Figma (fase 4) funcionan solo
> con el ejecutor simulado `figma-sim` sobre un archivo JSON local: todavía no hay Figma MCP real ni
> llamadas de red. Ver
> [ROADMAP.md](ROADMAP.md#cierre-técnico-y-habilitación-operativa) y
> [docs/orchestration/](docs/orchestration/README.md).

## Inicio rápido

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
pytest
design-orchestrator run examples/tasks/read-document.json \
  --config examples/projects/demo-docs/design-orchestrator.toml \
  --global-config examples/global/global.toml
```

Si `python3 -m venv` no está disponible (en algunos sistemas Debian/Ubuntu falta `ensurepip`), utiliza
`uv venv .venv && uv pip install --python .venv/bin/python -e ".[dev]"` en su lugar.

Requiere Python 3.11 o superior. Única dependencia de ejecución: `jsonschema` (ADR-007).
Dependencia de desarrollo: `pytest`.

## Qué es real, qué es simulado y qué está planificado

| Capacidad | Estado | Fase |
|---|---|---|
| Contratos JSON Schema + modelos tipados (versión 1.0; `task`, `adapter-response`, `evidence` y `project-config` en 1.1) | ✅ Implementado | 1, 4 |
| Configuración global y por proyecto (TOML) con precedencia | ✅ Implementado | 1 |
| Política de denegación por defecto (`PolicyEngine`) | ✅ Implementado | 1 |
| Máquina de estados de las tareas | ✅ Implementado | 1 |
| Evidencias JSON y logs JSONL con minimización de datos | ✅ Implementado | 1 |
| CLI `design-orchestrator` | ✅ Implementado | 1 |
| Integración continua (Python 3.11 y 3.12) | ✅ Implementado; primera ejecución en GitHub pendiente | 1 |
| Adaptador de ejecución | 🧪 **Simulado** (`MockAdapter`) | 1 |
| Aprobaciones | 🧪 **Simuladas** (sin identidad ni autenticación) | 1 |
| Adaptador Cursor CLI (`CursorAdapter`, `READ` y `VERIFY`) | 🧪 **Cerrado técnicamente con simulaciones; ejecución real bloqueada** | 2 |
| Habilitación operativa de Cursor CLI (aislamiento, JSON real, aprobación humana) | ⛔ Pendiente | 5 |
| `ProcessRunner` (timeout, cancelación, límites de salida) | ✅ Implementado | 2 |
| Diagnóstico `cursor-doctor` (sin inferencia) | ✅ Implementado | 2 |
| Comandos genéricos de orquestación (planes, límites, aprobaciones locales, evidencias) | ✅ Implementado; probado con simulaciones | 3 |
| Skill de Claude Code `design-orchestrator` | ✅ Implementada; probada con simulaciones y en una sesión real de Claude Code con `MockAdapter` | 3 |
| Workflows de Figma (`figma-inspect`, `figma-update-text`, `figma-set-variable`), catálogo de herramientas y verificación por comparación | 🧪 Implementado; probado solo con el ejecutor simulado `figma-sim` | 4 |
| Integración real con Figma MCP | ⛔ Pendiente | 5 |
| Aislamiento, aprobación humana real, retención de evidencias | Planificado | 5 |
| Instalación multiproyecto (`init`) | Planificado | 6 |
| Integración con Design Engineering Skills | Planificado | 7 |
| Distribución y estabilidad | Planificado | 8 |

## Mapa del repositorio

| Ruta | Propósito |
|---|---|
| `src/design_orchestrator/contracts/` | Modelos tipados, versionado y validación de contratos |
| `src/design_orchestrator/schemas/` | JSON Schemas (datos del paquete) |
| `src/design_orchestrator/core/` | Motor, configuración, ciclo de vida y evidencias |
| `src/design_orchestrator/security/` | Política, aprobaciones y ocultación de secretos |
| `src/design_orchestrator/adapters/` | Interfaz `AgentAdapter`, registro, `MockAdapter` y `ProcessRunner` |
| `src/design_orchestrator/adapters/cursor/` | Adaptador Cursor CLI (configuración, instrucciones, parser, diagnóstico) |
| `src/design_orchestrator/orchestration/` | Planes, límites, registro de intentos y solicitudes de aprobación (genérico) |
| `src/design_orchestrator/cli.py` | CLI |
| `skills/design-orchestrator/` | Skill de Claude Code (instalación manual) |
| `tests/unit`, `tests/integration`, `tests/acceptance` | Pruebas deterministas, sin red |
| `tests/fixtures/cursor/` | Fixtures **sintéticos** de Cursor CLI |
| `examples/` | Configuraciones, tareas, aprobaciones y planes sintéticos (`examples/orchestration/`) |
| `docs/architecture/`, `docs/adapters/`, `docs/orchestration/`, `docs/cli.md`, `docs/decisions/` | Contratos, configuración, adaptadores, orquestación, CLI y ADR |

## Lecturas siguientes

- [PRODUCT.md](PRODUCT.md) — qué problema resuelve y para quién
- [ARCHITECTURE.md](ARCHITECTURE.md) — componentes, límites y flujo de datos
- [docs/architecture/contracts.md](docs/architecture/contracts.md) — contratos y códigos de error
- [docs/cli.md](docs/cli.md) — comandos y códigos de salida
- [docs/adapters/cursor.md](docs/adapters/cursor.md) — adaptador Cursor CLI: capacidades comprobadas, configuración y límites
- [ROADMAP.md](ROADMAP.md) — fases con criterios de aceptación
- [SECURITY.md](SECURITY.md) — principios de seguridad y límites actuales
- [AGENTS.md](AGENTS.md) — reglas para los agentes de IA que trabajan en este repositorio
- [CHANGELOG.md](CHANGELOG.md)
