# Design Engineering Orchestrator

Sistema reutilizable y agnóstico del agente para orquestar agentes de IA en tareas de Design Engineering.
Claude Code planifica y supervisa; un motor en Python ejecuta, valida y registra; los agentes
ejecutores (el primero: Cursor CLI con Figma MCP) realizan el trabajo a través de adaptadores independientes.

> **Estado: fase 0 — fundamentos.** El repositorio contiene la estructura, la documentación y un
> paquete importable vacío. **Todavía no existe ninguna funcionalidad de orquestación, adaptadores,
> workflows ni Figma.**

## Inicio rápido

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
pytest
```

Si `python3 -m venv` no está disponible (en algunos sistemas Debian/Ubuntu falta `ensurepip`), utiliza
`uv venv .venv && uv pip install --python .venv/bin/python -e ".[dev]"` en su lugar.

Requiere Python 3.11 o superior. El paquete no tiene dependencias de ejecución; `pytest` es la única
dependencia de desarrollo.

## Qué existe hoy y qué está planificado

| Capacidad | Estado | Fase |
|---|---|---|
| Estructura del paquete, documentación, ADR y pruebas básicas | ✅ Existe | 0 |
| Core del motor y contratos JSON | Planificado | 1 |
| Adaptador Cursor CLI | Planificado | 2 |
| Integración con Claude Code | Planificado | 3 |
| Workflows con Figma MCP | Planificado | 4 |
| Seguridad reforzada, aislamiento y observabilidad | Planificado | 5 |
| Configuración multiproyecto e instalación | Planificado | 6 |
| Integración con Design Engineering Skills | Planificado | 7 |
| Distribución y estabilidad | Planificado | 8 |

## Mapa del repositorio

| Ruta | Propósito |
|---|---|
| `src/design_orchestrator/` | Paquete del motor; un subpaquete por responsabilidad (ver `ARCHITECTURE.md`) |
| `tests/unit`, `tests/integration`, `tests/acceptance` | Niveles de prueba; ninguno llama a modelos de IA reales ni a Figma |
| `docs/architecture/` | Notas de arquitectura detalladas |
| `docs/decisions/` | Registros de decisiones de arquitectura (ADR) |
| `examples/` | Solo ejemplos sintéticos |
| `scripts/` | Scripts auxiliares de desarrollo |

## Lecturas siguientes

- [PRODUCT.md](PRODUCT.md) — qué problema resuelve y para quién
- [ARCHITECTURE.md](ARCHITECTURE.md) — componentes, límites y flujo de datos
- [ROADMAP.md](ROADMAP.md) — fases con criterios de aceptación
- [SECURITY.md](SECURITY.md) — principios de seguridad y notificación de vulnerabilidades
- [AGENTS.md](AGENTS.md) — reglas para los agentes de IA que trabajan en este repositorio
- [CHANGELOG.md](CHANGELOG.md)
