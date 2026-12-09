# Seguridad: qué garantiza el código y qué depende de ti

Referencia canónica: `SECURITY.md` y los ADR-005, ADR-010, ADR-017 y ADR-018 del repositorio.

| Control | Dónde se aplica | ¿Puedes saltártelo con la CLI? |
|---|---|---|
| Denegación por defecto de operaciones y recursos | Motor (política) | No |
| Aprobación obligatoria para `WRITE`, vinculada a la huella, con caducidad y de un solo uso | Motor | No |
| `DESTRUCTIVE` nunca se orquesta; los límites solo reducen permisos | `orchestration` | No |
| Límites de tareas, intentos y duración, vinculados al plan desde su primer paso | `orchestration` | No mediante `run-step` |
| Un paso despachado no se reenvía; un plan iniciado no cambia | `orchestration` | No |
| Registros de intentos y decisiones de solo escritura y atómicos; la intención se registra antes del despacho; un registro corrupto detiene el plan | `orchestration` | No mediante la CLI |
| Ejecución real de Cursor bloqueada | Raíz de composición de la CLI | No mediante la CLI |
| `decide-approval` exige terminal interactivo y la huella tecleada | CLI | **Sí, en teoría**: es una demostración |
| Solo comandos `design-orchestrator`, sin tocar configuraciones ni evidencias | Esta skill | **Sí**: es una instrucción |
| No usar `run --approvals` (aprobaciones simuladas de la fase 1, sin decisión humana) | Esta skill | **Sí**: es una instrucción |

## Límites reales

- Tu proceso se ejecuta con el mismo usuario que la persona. Puede leer y escribir los mismos
  archivos y ejecutar los mismos comandos. El mecanismo de aprobación local es una **demostración**
  del flujo, no una frontera de seguridad: no verifica identidades.
- La skill no es un sandbox. Las instrucciones en Markdown no garantizan su cumplimiento.
- Por eso no hay escrituras reales: el adaptador `mock` las simula y Cursor está bloqueado. Las
  escrituras reales necesitan separación de privilegios efectiva (fase 5): aprobaciones emitidas
  por un proceso o usuario que el orquestador no controle y evidencias que no pueda modificar.
