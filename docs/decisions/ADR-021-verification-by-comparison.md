# ADR-021: Verificación por comparación y versión menor por contrato

- **Estado:** Aceptado
- **Fecha:** 2026-12-09
- **Sustituye en parte a:** ADR-008 (la regla «`MINOR <= 0` para todos los contratos»)

## Contexto

Hasta ahora un `VERIFY` termina en `COMPLETED` si el ejecutor responde `verified: true`. Es su
propia afirmación: el motor no comprueba lo releído. La fase 4 exige que las escrituras se verifiquen
releyendo el resultado (ROADMAP), y la salida de un ejecutor es un dato no confiable (ADR-005).

Para comparar hacen falta campos nuevos en `task` y `adapter-response`, y para trazarlo, en
`evidence`. ADR-008 admite una sola versión menor (`0`) para todos los contratos, así que añadir un
campo opcional a un contrato obligaría a subir todos.

## Decisión

### Versión menor por contrato

- Cada contrato tiene su propia versión menor máxima soportada. La versión mayor sigue siendo `1`.

  | Contrato | Versión soportada | Novedad |
  |---|---|---|
  | `task` | 1.1 | `tools`, `expected`, `workflow` |
  | `adapter-response` | 1.1 | `observed` |
  | `evidence` | 1.1 | `trace` |
  | `project-config` | 1.1 | sección `tools` (ADR-022) |
  | resto | 1.0 | — |

- Un documento 1.0 se sigue aceptando. Un documento que use un campo de 1.1 debe declarar `1.1`; si
  declara `1.0` se rechaza como inválido (no se interpreta a medias).
- El motor emite 1.0 cuando no usa nada nuevo y 1.1 cuando sí (por ejemplo, la evidencia de una
  tarea que nombra herramientas o un workflow).

### Comparación

- Una tarea `VERIFY` puede incluir `expected`: un objeto con lo que debe observarse. Solo se admite
  en `VERIFY`.
- Si la tarea lleva `expected`, la respuesta del adaptador debe incluir `observed`; si falta, el
  resultado es inválido (`INVALID_RESULT`).
- El motor compara por contención: cada clave de `expected` debe existir en `observed` y su valor
  debe coincidir. Los objetos se comparan igual, de forma recursiva, y las claves adicionales de
  `observed` no cuentan; cualquier otro valor (texto, número, lista) debe ser igual en JSON canónico.
- `verified: true` **y** coincidencia → `COMPLETED`, verificación `VERIFIED`.
  Cualquier otro caso → `REQUIRES_REVIEW`, verificación `FAILED`. Si el ejecutor afirma
  `verified: true` pero lo observado no coincide, se añade un aviso `VERIFICATION_REQUIRED` que lo
  explica. No hay reintento.
- Sin `expected`, el comportamiento es el de la versión 1.0.

### Trazabilidad sin valores (ADR-009)

- La evidencia 1.1 añade `trace`: workflow y versión, catálogo y versión, herramientas, clase de
  impacto calculada por el motor, resultado de la comparación (`MATCHED`, `MISMATCHED`,
  `NOT_APPLICABLE`) y la **huella** SHA-256 de `expected`. Nunca guarda `expected` ni `observed`.

## Alternativas consideradas

- **Subir todos los contratos a 1.1:** obliga a cambiar aprobaciones, planes y configuraciones
  globales sin motivo.
- **Lo esperado en `parameters`:** `parameters` es específico del adaptador y no se puede trazar ni
  tratar como regla del motor.
- **Confiar en `verified`:** es la situación que esta fase debe cerrar.
- **Guardar lo esperado y lo observado en la evidencia:** contradice ADR-009 y puede contener datos
  del proyecto consumidor.

## Consecuencias

- Positivas: el motor decide la verificación con datos que controla; compatibilidad con 1.0.
- Negativas: la comparación es literal (no entiende tolerancias ni equivalencias de formato); un
  adaptador que devuelva un `observed` falso sigue pudiendo engañarla. Eso solo se mitiga con
  aislamiento y con un ejecutor de lectura independiente (fase 5).
