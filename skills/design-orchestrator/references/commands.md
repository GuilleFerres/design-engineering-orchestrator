# Comandos

Referencia canónica: `docs/cli.md` del repositorio. stdout lleva un único documento JSON; stderr,
diagnósticos. Códigos de salida: 0 correcto, 1 error interno, 2 uso, 3 entrada inválida,
4 bloqueado, 5 fallido, 6 requiere revisión.

Opciones: `--config <design-orchestrator.toml>` (obligatoria) y `--global-config <toml>` en todos;
`--limits <orchestration.toml>`, `--adapter-config <cursor.toml>` y `--figma-fixture <fixture.json>`
en todos salvo `decide-approval` y `show-evidence`. `list-workflows` y `build-plan` no leen
configuración.

| Comando | Para qué | Escribe |
|---|---|---|
| `capabilities` | Proyecto, adaptadores, límites y evidencias. | nada |
| `validate-plan <plan>` | Valida el plan y anticipa la autorización de cada paso. | nada |
| `run-step <plan> --step <id>` | Envía un paso al motor. Nunca reintenta. | intención (antes), evidencia y resultado del intento |
| `plan-status <plan>` | Intentos, aprobaciones, pasos de resultado desconocido y un siguiente paso orientativo (`run-step` puede rechazarlo por límites). | ningún registro (puede crear directorios vacíos) |
| `request-approval <plan> --step <id>` | Registra una solicitud para una persona. No concede nada. | solicitud |
| `decide-approval <request_id> --approve/--reject --by <nombre>` | **Solo una persona**, en un terminal interactivo. | decisión (una sola vez) |
| `show-evidence <run_id>` | Evidencia de una ejecución del proyecto. | nada |
| `list-workflows` | Workflows disponibles: identificador, versión, impacto y entradas. | nada |
| `build-plan --workflow <id> --project-id <id> --input NOMBRE=VALOR... [--input-json NOMBRE=JSON...]` | Genera el plan de un workflow (stdout). No concede nada. `--input` siempre es texto; usa `--input-json` para números y booleanos. | nada |
| `validate-task`, `validate-config` | Comandos de la fase 1. | nada |

No uses `run` para orquestar: su opción `--approvals` acepta aprobaciones simuladas sin decisión
humana (fase 1).

`cursor-doctor` es para diagnosticar la instalación de Cursor; no lo necesitas para orquestar.
