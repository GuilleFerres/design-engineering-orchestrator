# CLI `design-orchestrator`

Se instala con el paquete (`pip install -e ".[dev]"`) y también puede ejecutarse con
`python -m design_orchestrator`.

> **Fase 2:** `run` usa el adaptador simulado `MockAdapter` y, solo con `--adapter-config`, el
> adaptador `cursor` con la **ejecución real bloqueada**. Las aprobaciones son simuladas. No ejecuta
> agentes reales ni accede a la red.

## Comandos

| Comando | Qué hace |
|---|---|
| `design-orchestrator --help` | Ayuda (texto) |
| `design-orchestrator --version` | Versión (texto) |
| `design-orchestrator validate-task [ARCHIVO\|-]` | Valida una tarea y muestra su huella |
| `design-orchestrator validate-config PROYECTO.toml [--global-config GLOBAL.toml]` | Valida y combina la configuración y muestra la configuración efectiva |
| `design-orchestrator run [ARCHIVO\|-] --config PROYECTO.toml [--global-config GLOBAL.toml] [--approvals APROBACIONES.json] [--adapter-config CURSOR.toml]` | Ejecuta una tarea; `--adapter-config` registra además el adaptador `cursor` (ejecución real bloqueada) |
| `design-orchestrator cursor-doctor --adapter-config CURSOR.toml` | Diagnostica la instalación de Cursor CLI ejecutando solo `--version` y `--help` |

`-` (o no indicar archivo) lee de la entrada estándar. Las entradas mayores de 1 MiB se rechazan.
La tarea y `--approvals` no pueden leerse ambas de la entrada estándar (código 2).

## Salida

- **stdout:** exactamente un documento JSON por comando (`--help` y `--version` imprimen texto).
  `run` imprime un `TaskResult`. Los errores de uso (código 2) no imprimen nada en stdout.
- **stderr:** diagnósticos con el prefijo `design-orchestrator: `, nunca JSON de resultado ni trazas
  de error (podrían contener secretos).

## Códigos de salida

| Código | Significado |
|---|---|
| 0 | Correcto: entrada válida o tarea `COMPLETED` |
| 1 | Error interno |
| 2 | Uso incorrecto de la CLI (argumentos) |
| 3 | Entrada no válida: tarea, configuración, aprobaciones, versión no soportada o archivo ilegible |
| 4 | Tarea `BLOCKED` (política, aprobación o adaptador) |
| 5 | Tarea `FAILED` en la ejecución |
| 6 | Tarea `REQUIRES_REVIEW` (por ejemplo, escritura pendiente de verificación) |

## Aprobaciones simuladas

`--approvals` recibe un array JSON de documentos `Approval`. Se cargan en memoria, sin identidad ni
autenticación, y la CLI lo advierte en stderr. **No es un mecanismo de aprobación humana seguro.**

Cada aprobación se puede usar una sola vez: su uso queda marcado en
`<raíz de evidencias>/<project_id>/approvals-used/`, así que repetir el mismo `run` con la misma
aprobación termina en `BLOCKED` con `INVALID_APPROVAL` (código 4). Si el archivo de aprobaciones no
es válido, no se ejecuta nada y no se genera evidencia (código 3).

## Adaptador Cursor CLI

- Sin `--adapter-config`, una tarea con `"adapter": "cursor"` termina en `BLOCKED` con
  `ADAPTER_NOT_FOUND` (código 4): el adaptador está deshabilitado por defecto.
- Con `--adapter-config`, la configuración se valida (código 3 si no es válida, sin ejecutar nada) y
  el adaptador se registra con `BlockedProcessRunner`: la tarea termina en `FAILED` con
  `EXECUTION_FAILED` `[cursor.real_execution_blocked]` (código 5), o `[cursor.not_installed]` si el
  ejecutable no existe. No se lanza ningún proceso.
- `cursor-doctor` imprime un informe JSON (`ok`, `version`, `checks`, `inference_performed: false`,
  `real_execution: "blocked"`); código 0 si todas las comprobaciones pasan, 5 si alguna falla, 3 si
  la configuración no es válida. La autenticación no se comprueba (requiere comunicación externa).

Detalles: [adapters/cursor.md](adapters/cursor.md).

## Evidencias

Se guardan en `evidence.root` de la configuración o, por defecto, en
`$XDG_STATE_HOME/design-orchestrator/evidence/<project_id>/`. La ruta se muestra en stderr y en
`evidence_ref`.

## Ejemplo

```bash
design-orchestrator run examples/tasks/write-document.json \
  --config examples/projects/demo-docs/design-orchestrator.toml \
  --global-config examples/global/global.toml \
  --approvals examples/approvals/write-document.json
# exit 6: REQUIRES_REVIEW, verification_status PENDING
```
