# Design Engineering Orchestrator

Sistema reutilizable y agnóstico del agente para orquestar agentes de IA en tareas de Design Engineering.
Claude Code planifica y supervisa; un motor en Python ejecuta, valida y registra; los agentes
ejecutores (el primero: Cursor CLI con Figma MCP) realizan el trabajo a través de adaptadores independientes.

> **Estado: fase 2 — adaptador Cursor CLI, cerrada técnicamente.** El motor valida, autoriza,
> despacha y registra tareas con un adaptador simulado y con el adaptador de Cursor CLI, validado
> **solo con simulaciones y procesos locales de prueba**. Su **ejecución real está bloqueada**: la
> habilitación operativa (aislamiento, comprobación del JSON real y aprobación humana) es parte de la
> fase 5. La fase 1 sigue en revisión hasta confirmar la primera ejecución de GitHub Actions. Las
> aprobaciones son simuladas. No hay Figma MCP ni llamadas de red. Ver
> [ROADMAP.md](ROADMAP.md#cierre-técnico-y-habilitación-operativa).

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
| Contratos JSON Schema + modelos tipados (versión 1.0) | ✅ Implementado | 1 |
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
| Integración con Claude Code | Planificado | 3 |
| Workflows con Figma MCP | Planificado | 4 |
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
| `src/design_orchestrator/cli.py` | CLI |
| `tests/unit`, `tests/integration`, `tests/acceptance` | Pruebas deterministas, sin red |
| `tests/fixtures/cursor/` | Fixtures **sintéticos** de Cursor CLI |
| `examples/` | Configuraciones, tareas y aprobaciones sintéticas |
| `docs/architecture/`, `docs/adapters/`, `docs/cli.md`, `docs/decisions/` | Contratos, configuración, adaptadores, CLI y ADR |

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
