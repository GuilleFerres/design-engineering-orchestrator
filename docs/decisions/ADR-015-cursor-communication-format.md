# ADR-015: Formato de comunicación con Cursor

- **Estado:** Aceptado
- **Fecha:** 2026-12-04

## Contexto

Hay que enviar a Cursor la tarea y recibir un resultado que el motor pueda validar. El texto del
modelo y el de los recursos son datos no confiables (ADR-005).

## Decisión

**Entrada:** un prompt determinista, pasado como **último argumento posicional** (sin shell). Empieza
por una cabecera fija, así que nunca parece una opción. Contiene: identificadores de correlación
(`task_id`, `run_id`, huella), operación autorizada, restricciones, recursos autorizados, objetivo y
reglas. Los datos de la tarea van entre delimitadores `<<<UNTRUSTED-DATA … UNTRUSTED-DATA>>>`; los
delimitadores que aparezcan en los datos se neutralizan. No se incluyen parámetros, configuración,
secretos ni valores del entorno. El prompt no es una garantía de seguridad.

**Salida:** `--output-format json`. El análisis (`CursorOutputParser`) tiene capas:

1. resultado del proceso (timeout, cancelación, exceso, código de salida ≠ 0 → error, aunque
   stdout sea JSON válido);
2. envoltorio de la CLI: un único objeto JSON con `type == "result"`, `subtype` (texto),
   `is_error` (booleano) y `result` (texto); `is_error` o `subtype != "success"` es un error;
   las claves desconocidas se toleran y se ignoran;
3. contenido del modelo: `result` debe ser un único objeto JSON (se admite un único bloque
   ```` ```json ````) con exactamente `schema` (`design-orchestrator.cursor-result/v1`), `task_id`,
   `run_id`, `status` (`succeeded|failed|needs_review`), `summary`, `findings` y, solo en `VERIFY`,
   `verified`; los identificadores deben coincidir;
4. eventos de ejecución: no se consumen; `stream-json` queda **planificado** (formato no
   documentado ni probado);
5. resultado normalizado: `AdapterResponse`, que el motor vuelve a validar.

Solo `json.loads`, con claves duplicadas y números no finitos rechazados; nunca `eval`, `exec` ni
deserialización insegura. El contenido con apariencia de instrucciones se pone en **cuarentena**:
el resultado pasa a `NEEDS_REVIEW`, el texto se retiene y `data.quarantined` es `true`.

## Alternativas consideradas

- **Prompt por stdin:** no verificado en `--help`.
- **Aceptar texto libre del modelo:** imposible de validar.
- **`stream-json`:** formato no comprobado; se aplazará hasta poder documentarlo y probarlo.

## Consecuencias

- Positivas: ninguna respuesta se acepta sin superar todas las capas.
- Negativas: la forma del envoltorio está pendiente de verificar con una ejecución real; la
  detección de instrucciones es heurística (puede dar falsos positivos y no detecta todo).
