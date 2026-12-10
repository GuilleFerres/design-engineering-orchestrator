# ADR-008: Versionado de contratos

- **Estado:** Aceptado; la regla de versión menor única está sustituida por ADR-021
- **Fecha:** 2026-12-03

## Contexto

Orquestador, motor y adaptadores pueden evolucionar a ritmos distintos. Un documento creado para
otra versión de un contrato no debe interpretarse a medias ni con campos ignorados.

## Decisión

- Todos los contratos (tarea, resultado, aprobación, contexto de ejecución, capacidades, evidencia,
  configuración global y de proyecto) llevan el campo obligatorio `contract_version` con formato `"MAJOR.MINOR"`.
- Versión actual: **`1.0`**.
- El motor acepta un documento solo si `MAJOR == 1` y `MINOR <= 0`. Se rechazan tanto las versiones
  mayores distintas como las menores más nuevas, porque podrían traer campos que este motor no entiende.
- La comprobación de versión se hace **antes** de validar el esquema completo:
  - versión bien formada pero no soportada → `UNSUPPORTED_CONTRACT_VERSION`;
  - versión ausente o mal formada → `INVALID_TASK` / `INVALID_CONFIG` / `INVALID_APPROVAL`.
- Los esquemas no admiten campos adicionales (`additionalProperties: false`).
- Regla de evolución: añadir un campo opcional incrementa `MINOR`; eliminar o cambiar el significado
  de un campo incrementa `MAJOR`.

## Alternativas consideradas

- **Sin versión, solo esquema estricto:** el error sería un genérico "campo desconocido", sin indicar que el problema es de versión.
- **Aceptar versiones menores más nuevas ignorando campos desconocidos:** más flexible, pero contradice la regla de no ignorar errores potencialmente importantes.
- **Versionado semántico completo (`MAJOR.MINOR.PATCH`):** los contratos no tienen correcciones sin cambio de forma; `PATCH` no aporta.

## Consecuencias

- Positivas: rechazos explícitos y diagnósticos claros; sin interpretación parcial.
- Negativas: todo cambio de contrato exige actualizar a la vez orquestador, motor y adaptadores mientras solo se soporte una versión.
