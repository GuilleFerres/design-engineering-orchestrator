# Adaptadores

Un adaptador implementa `AgentAdapter` (`adapters/base.py`) y se registra en `AdapterRegistry`.
El core nunca importa un adaptador concreto: los registra la CLI (raíz de composición).

| Adaptador | Identificador | Operaciones | Estado |
|---|---|---|---|
| `MockAdapter` | `mock` | `READ`, `WRITE` (simulada), `VERIFY` | 🧪 Simulado (fase 1) |
| [`CursorAdapter`](cursor.md) | `cursor` | `READ`, `VERIFY` | 🧪 Validado con simulaciones; **ejecución real bloqueada** (fase 2) |

Los ejecutores externos se lanzan con `ProcessRunner` (`adapters/process.py`), el único módulo del
paquete que puede iniciar procesos (ADR-011, ADR-013).
