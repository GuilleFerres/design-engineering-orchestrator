# Fixtures de Cursor CLI

**Todos los fixtures de este directorio son sintéticos** (`"synthetic": true`). Ninguno es una
captura de una ejecución real de Cursor CLI: en la fase 2 no se ejecutó `agent -p` contra ningún
modelo. La forma del envoltorio JSON (`type`, `subtype`, `is_error`, `result`, ...) es una
suposición pendiente de verificar con una ejecución real (ver `docs/adapters/cursor.md`).

- `{{task_id}}` y `{{run_id}}` se sustituyen en las pruebas.
- `usage_limit.json` reproduce, anonimizado, el texto de un error observado anteriormente; no
  contiene datos de ninguna organización.
- No contienen datos de proyectos consumidores, credenciales ni identificadores reales.
