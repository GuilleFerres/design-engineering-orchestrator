# ADR-002: Python como lenguaje del motor

- **Estado:** Aceptado
- **Fecha:** 2026-12-03

## Contexto

El motor se ejecuta en local junto al orquestador y a las CLI de los ejecutores, procesa JSON, lanza
procesos y debe ser fácil de instalar en muchos repositorios con una exposición mínima a la cadena
de suministro.

## Decisión

Implementar el motor en **Python ≥ 3.11**, con estructura `src`, empaquetado con `pyproject.toml`
(backend setuptools) y probado con `pytest`. Priorizar la biblioteca estándar (`json`, `subprocess`,
`tomllib`, `logging`, `pathlib`, `dataclasses`). Cualquier dependencia de ejecución requiere un ADR
que la justifique. Sin frameworks de orquestación externos.

Python 3.11 es la versión mínima porque incluye `tomllib` (lectura de TOML en la biblioteca estándar,
útil para la configuración) y mejores mensajes de error.

## Alternativas consideradas

- **TypeScript / Node.js:** buena ergonomía con JSON y SDK de MCP, pero una cadena de herramientas
  más pesada de instalar en proyectos consumidores que no son JavaScript y más dependencias por defecto.
- **Go:** binario estático único y buena gestión de procesos, pero iteración más lenta para un
  prototipo centrado en contratos y menos familiar para los contribuidores previstos.
- **Scripts de shell:** sin instalación, pero imposibles de mantener para validación, estado y evidencias.

## Consecuencias

- Positivas: amplia disponibilidad, biblioteca estándar completa, iteración rápida y pruebas sencillas.
- Negativas: los usuarios necesitan un Python compatible; la biblioteca estándar no incluye un
  validador de JSON Schema, por lo que la fase 1 debe validar un subconjunto documentado del esquema
  con código propio o justificar una dependencia (por ejemplo, `jsonschema`) mediante un ADR.
- Seguimiento: enfoque de validación de JSON Schema (fase 1).
