# ADR-014: Permisos y aislamiento del ejecutor Cursor

- **Estado:** Aceptado
- **Fecha:** 2026-12-04

## Contexto

La inspección de `agent --help` (versión 2026.12.02-8b70b6c) muestra que `--print` "Has access to
all tools, including write and shell". Existen los modos `ask` y `plan` (anunciados como de solo
lectura) y `--sandbox enabled|disabled`, pero **no hay ninguna opción verificada** para restringir
herramientas concretas, desactivar servidores MCP ya configurados ni impedir que se guarden los
chats. Un modo llamado `ask` no garantiza el aislamiento. El motor no dispone todavía de un mecanismo
de aislamiento (fase 5).

## Decisión

1. **La ejecución real de Cursor CLI queda bloqueada en la fase 2.** La CLI solo registra
   `CursorAdapter` si se pide con `--adapter-config`, y siempre con `BlockedProcessRunner`, que
   nunca lanza un proceso y produce `EXECUTION_FAILED` `[cursor.real_execution_blocked]`. Habilitarla
   exige un ADR nuevo con controles de aislamiento efectivos.
2. Capacidades declaradas: solo `READ` y `VERIFY`. `WRITE` y `DESTRUCTIVE` no se declaran, así que
   `PolicyEngine` las bloquea antes del despacho (`UNSUPPORTED_OPERATION`) aunque el proyecto las
   permita y haya aprobación. El adaptador lo comprueba otra vez (defensa en profundidad).
3. Invocación fija: `--print --output-format json --mode ask|plan --sandbox enabled --workspace
   <dir> [--model <m>] <prompt>`. Prohibido por código: `--force`, `--yolo`, `--approve-mcps`,
   `--trust`, `--auto-review`, `--resume`, `--continue`, `--api-key`, `--header`, `--endpoint`,
   `--worktree`, `--add-dir`, `--plugin-dir`.
4. `Task.parameters` nunca llega al comando ni al prompt; las claves que intentan dirigir la
   invocación (`executable`, `args`, `model`, `timeout`, `env`, `force`, ...) se rechazan.
5. Entorno mínimo: solo las variables de una lista cerrada que la configuración nombra (por
   defecto `HOME`, `PATH`, `LANG`), más `NO_OPEN_BROWSER=1`. Nunca se guardan valores.
6. El ejecutable debe tener ruta absoluta y llamarse `agent` o `cursor-agent`.
7. Contrato: `AdapterError` admite también `INVALID_RESULT`, para que un adaptador pueda rechazar
   salida no fiable con el mismo código que usa el motor (`adapters/base.py`). Es el único cambio
   de contrato de la fase; el esquema `AdapterResponse` no cambia.

## Alternativas consideradas

- **Habilitar la ejecución real en modo `ask` con sandbox:** descartado; ni `ask` ni `--sandbox`
  se han podido verificar como aislamiento, y `--print` anuncia acceso a escritura y shell.
- **Confiar en reglas Markdown o en el prompt:** no son controles de seguridad (ADR-005).
- **Ejecutar en un contenedor:** es la línea de la fase 5; requiere un ADR propio.

## Consecuencias

- Positivas: imposible usar Cursor con datos reales por accidente; todo es verificable con
  simulaciones.
- Negativas: el adaptador no aporta valor real hasta la fase 5; los criterios de la fase 2 que
  dependen de una ejecución real quedan pendientes.
