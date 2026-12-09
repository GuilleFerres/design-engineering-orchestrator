# ADR-011: Integración de ejecutores mediante procesos externos

- **Estado:** Aceptado
- **Fecha:** 2026-12-04

## Contexto

El primer ejecutor real, Cursor CLI, es un programa externo (`agent`) sin biblioteca Python. El
motor debe seguir siendo agnóstico del agente (ADR-003) y la fase 1 prohibía importar `subprocess`
en todo el paquete.

## Decisión

- Los ejecutores externos se integran **lanzando un proceso** por tarea, a través de una
  abstracción propia, `ProcessRunner` (`adapters/process.py`), que es el **único** módulo del
  paquete autorizado a importar `subprocess`. Lo comprueba una prueba (`test_core_independence.py`).
- El adaptador de cada proveedor (`adapters/cursor/`) construye la invocación, delega en un
  `ProcessRunner` inyectado e interpreta el resultado. El análisis de la salida está separado de la
  ejecución del proceso.
- `core`, `contracts` y `security` no importan ni `ProcessRunner` ni ningún adaptador concreto.
  Solo la raíz de composición (la CLI) instancia `CursorAdapter`.
- Un proceso por tarea, sin procesos persistentes en segundo plano ni reintentos.
- Sin dependencias nuevas: solo la biblioteca estándar (`subprocess`, `threading`, `signal`, `os`).

## Alternativas consideradas

- **SDK del proveedor o API HTTP:** requeriría credenciales y red en el motor, y una dependencia nueva.
- **Ejecutar con `shell=True` y una cadena de comando:** expone a la inyección de comandos.
- **Procesos persistentes (modo servidor o `agent worker`):** estado compartido entre tareas y
  superficie de ataque mayor; fuera del alcance de esta fase.

## Consecuencias

- Positivas: el contrato `AgentAdapter` no cambia; el runner es reutilizable por otros ejecutores y
  sustituible por simulaciones en las pruebas.
- Negativas: cada tarea paga el arranque del proceso; el runner **no es un sandbox** (ver ADR-014).
