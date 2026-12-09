# ADR-013: Timeouts, cancelaciones y límites de salida

- **Estado:** Aceptado
- **Fecha:** 2026-12-04

## Contexto

El motor de la fase 1 solo podía comprobar el tiempo límite **después** de que el adaptador
terminara. Un proceso externo puede bloquearse, generar salida ilimitada o dejar procesos hijos.

## Decisión

`SubprocessRunner`:

- recibe una lista de argumentos (`shell=False` siempre), un ejecutable con ruta absoluta y
  ejecutable, y un directorio de trabajo absoluto y existente; si no, rechaza la petición sin
  lanzar nada (`ProcessSpecError`);
- usa **exactamente** el entorno que recibe (nada heredado implícitamente); stdin cerrado;
- lee stdout y stderr **a la vez** con dos hilos, por bloques de 64 KiB, de modo que un proceso
  que llena una tubería no bloquea el runner;
- conserva como máximo `max_stdout_bytes`/`max_stderr_bytes`; al superarlos sigue vaciando la
  tubería, detiene el proceso y devuelve `OUTPUT_LIMIT_EXCEEDED` (la salida truncada nunca se
  interpreta como válida);
- aplica el timeout en el propio runner y atiende la cancelación mediante `threading.Event`;
- **POSIX:** lanza el proceso en una sesión nueva y, ante timeout, cancelación o exceso de salida,
  envía `SIGTERM` al grupo de procesos y `SIGKILL` tras un periodo de gracia (2 s). Al terminar,
  también se envía `SIGKILL` al grupo para no dejar descendientes;
- **Windows:** grupo de procesos nuevo, pero solo se termina el hijo directo (limitación
  documentada; Job Objects en la fase 5);
- no reintenta nunca.

El timeout efectivo es el **menor** entre la configuración del proveedor y
`ExecutionContext.timeout_seconds` (que ya es el menor entre el proyecto y la tarea): una tarea
puede acortarlo, nunca alargarlo.

Equivalencias de error: timeout → `EXECUTION_TIMEOUT`; cancelación → `EXECUTION_FAILED`
(`[cursor.cancelled]`); exceso de salida → `INVALID_RESULT` (`[cursor.output_limit_exceeded]`).

## Alternativas consideradas

- **`subprocess.run(timeout=..., capture_output=True)`:** no limita la memoria durante la lectura
  ni termina a los descendientes.
- **`asyncio`:** más complejo y prohibido en el paquete por la prueba de independencia.

## Consecuencias

- Positivas: timeout real, memoria acotada, sin interbloqueos, probado con procesos locales.
- Negativas: un descendiente que cree su propia sesión (`setsid`) escapa del grupo; el runner no
  limita CPU, memoria, red ni sistema de archivos.
