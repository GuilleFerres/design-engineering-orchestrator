# ADR-016: Separación entre configuración del proveedor y configuración genérica

- **Estado:** Aceptado
- **Fecha:** 2026-12-04

## Contexto

Cursor necesita ajustes propios (ejecutable, modelo, modo, límites de salida, entorno). La
configuración del proyecto (ADR-004) y sus esquemas no deben nombrar proveedores (ADR-003).

## Decisión

- La configuración del proveedor está en **un archivo TOML propio** (`cursor.toml`, `config_version
  = "1.0"`), validado por el adaptador (`adapters/cursor/config.py`), no por los esquemas del motor.
  Se pasa a la CLI con `--adapter-config`. El esquema `project-config` no cambia.
- Campos: `executable`, `model`, `working_directory`, `mode`, `sandbox`, `output_format`,
  `timeout_seconds`, `max_stdout_bytes`, `max_stderr_bytes`, `session_persistence`,
  `tools.allowed`, `tools.mcp` y `environment.passthrough`. Las claves desconocidas se rechazan.
- Valores aceptados hoy: `mode` `ask|plan`; `sandbox` `enabled`; `output_format` `json`;
  `session_persistence` `none`; `tools.allowed` vacío; `tools.mcp` `deny`; variables de entorno de
  una lista cerrada (solo nombres).
- El modelo se elige **por proyecto** (cada proyecto tiene su `cursor.toml`). No se asume que
  `auto` pertenezca a una categoría de consumo ni que tenga cuota; ante un límite de uso no se
  cambia de modelo, cuenta ni proveedor.
- Sin credenciales: el archivo no admite secretos; `CURSOR_API_KEY` solo puede nombrarse para
  pasarlo desde el entorno.
- La tarea no puede cambiar ningún valor: el timeout efectivo es el menor entre proveedor y motor.

## Alternativas consideradas

- **Sección `[adapters.cursor]` en la configuración del proyecto:** obligaría a cambiar el esquema
  genérico y a nombrar un proveedor en el contrato.
- **Opciones de CLI por ejecución:** dispersaría la configuración y permitiría ampliarla por tarea.

## Consecuencias

- Positivas: el contrato genérico no cambia; cada proveedor valida lo suyo.
- Negativas: dos archivos por proyecto; la precedencia global/proyecto de ADR-004 no se aplica
  todavía a la configuración del proveedor (fase 6).
