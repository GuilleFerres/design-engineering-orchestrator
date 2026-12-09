# ADR-007: `jsonschema` como dependencia de ejecución

- **Estado:** Aceptado
- **Fecha:** 2026-12-03
- **Completa:** ADR-002 (seguimiento sobre la validación de JSON Schema)

## Contexto

ADR-002 exige un ADR para cualquier dependencia de ejecución. Los contratos se definen en JSON
Schema y deben validarse de forma fiable: tipos, patrones, enumeraciones, campos desconocidos y
referencias entre esquemas. La biblioteca estándar no incluye un validador.

## Decisión

Incorporar **`jsonschema>=4.18,<5`** como única dependencia de ejecución.

- Se usa `Draft202012Validator` con un registro local (`referencing`) que contiene todos los esquemas empaquetados; no se descarga nada.
- No se activa la validación de `format`, que dependería de paquetes opcionales: las fechas se validan con un patrón y después con `datetime.fromisoformat`.
- Los mensajes de error los construye el motor y nunca reproducen los valores recibidos, que podrían contener secretos.
- El límite superior `<5` evita adoptar sin revisión una versión mayor con cambios incompatibles.

## Alternativas consideradas

- **Validador propio de un subconjunto de JSON Schema:** sin dependencias, pero un validador de
  seguridad hecho a mano es más propenso a errores y obliga a documentar qué parte del estándar se cumple.
- **`fastjsonschema`:** rápido, pero genera y ejecuta código y su soporte de draft 2020-12 es incompleto.
- **`pydantic`:** modelos y validación juntos, pero es una dependencia pesada con extensión compilada y
  desplaza JSON Schema de fuente de verdad a artefacto derivado.
- **Sin esquemas, solo dataclasses con validación manual:** menos dependencias, pero sin un contrato
  publicable que otros agentes puedan validar.

## Consecuencias

- Positivas: validación estándar y probada; los esquemas son la fuente de verdad compartida.
- Negativas: `jsonschema` arrastra dependencias transitivas (`attrs`, `referencing`,
  `jsonschema-specifications`, `rpds-py`, esta última con extensión compilada); aumenta la superficie de cadena de suministro.
- Seguimiento: fijar versiones con un archivo de bloqueo antes de distribuir (fase 8).
