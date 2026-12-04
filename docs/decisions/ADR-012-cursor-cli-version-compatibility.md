# ADR-012: Compatibilidad entre versiones de Cursor CLI

- **Estado:** Aceptado
- **Fecha:** 2026-12-04

## Contexto

Cursor CLI se actualiza con frecuencia (versiones con formato `AAAA.MM.DD-hash`) y sus opciones
pueden cambiar. No hay una política de compatibilidad publicada que se haya podido comprobar.

## Decisión

- **Las opciones anunciadas por `--help` deciden la compatibilidad**, no el número de versión. El
  diagnóstico (`cursor-doctor`) comprueba que existan `--print`, `--output-format`, `--mode`,
  `--sandbox`, `--workspace` y `--model`, que se anuncie el formato `json` y los modos `ask` y `plan`.
- Se mantiene la lista de versiones inspeccionadas (`TESTED_VERSIONS`, hoy `2026.12.02-8b70b6c`).
  Una versión no inspeccionada produce un aviso, no un fallo, si las opciones son compatibles.
- El adaptador solo usa opciones verificadas en `--help`. Nunca usa opciones de la lista
  `FORBIDDEN_FLAGS` (por ejemplo `--force`, `--yolo`, `--approve-mcps`, `--trust`, `--resume`).
- La forma del envoltorio JSON de `--print --output-format json` **no está verificada** con una
  ejecución real (no se ha ejecutado inferencia): el parser acepta una forma concreta, rechaza el
  resto como `incompatible_format` y los fixtures son sintéticos. Verificarla es un requisito
  previo para habilitar la ejecución real.
- No se actualiza Cursor CLI automáticamente ni se ejecuta `agent update`.

## Alternativas consideradas

- **Fijar una versión exacta:** demasiado frágil ante actualizaciones automáticas del proveedor.
- **Confiar en documentación o conocimiento previo:** descartado; solo cuenta lo comprobado.

## Consecuencias

- Positivas: una actualización que elimine una opción necesaria se detecta antes de ejecutar.
- Negativas: un cambio del formato de salida que mantenga las opciones solo se detecta al analizar
  la respuesta (falla de forma segura como `INVALID_RESULT`).
