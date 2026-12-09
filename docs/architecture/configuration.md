# Configuración

## Capas y precedencia

```text
valores integrados  <  configuración global (TOML opcional)  <  configuración del proyecto (TOML)
```

| Ajuste | Integrado | Global | Proyecto | Regla |
|---|---|---|---|---|
| `execution.adapter` | — | — | **obligatorio** | Solo en el proyecto |
| `execution.timeout_seconds` | 60 | opcional | opcional | Gana la capa más específica (1–3600) |
| `policy.allowed_operations` | `READ`, `VERIFY` | opcional (techo) | opcional | El proyecto puede **restringir**; ampliar exige `widen_operations` |
| `policy.widen_operations` | — | — | opcional | Ampliación explícita del techo global; queda registrada en cada evidencia |
| `policy.resources` | — | — | **obligatorio** (lista, puede estar vacía) | Sin reglas, todo se deniega |
| `evidence.root` | `$XDG_STATE_HOME/design-orchestrator/evidence` | opcional | opcional | Gana la capa más específica; rutas relativas al archivo que las declara |

La configuración global se pasa con `--global-config`. Todavía no se lee de una ubicación por
defecto ni de variables de entorno (fase 6).

## Sin ampliación silenciosa

- Si el proyecto permite una operación que no está en el techo global y no la incluye en
  `widen_operations`, la configuración se **rechaza**.
- `widen_operations` debe estar contenido en `allowed_operations`.
- Cada regla de recurso solo puede conceder operaciones permitidas en el proyecto.
- `WRITE` y `DESTRUCTIVE` requieren aprobación aunque estén permitidas.

## Reglas de recursos

```toml
[[policy.resources]]
type = "document"            # tipo genérico de recurso
id = "doc-*"                 # id exacto, prefijo terminado en "*", o "*"
operations = ["READ", "WRITE"]
```

Los identificadores (de reglas y de tareas) no pueden empezar por `/`, contener `//` ni segmentos
`.` o `..`, para que un prefijo como `docs/*` no autorice `docs/../otro`.

`evidence.root` puede apuntar a cualquier directorio accesible para el usuario que ejecuta el motor;
la protección frente a rutas manipuladas se aplica dentro de esa raíz (ADR-009).

## Herramientas

Desde `project-config` 1.1, un proyecto elige un subconjunto de un catálogo central de herramientas
(ADR-022). Los catálogos son datos revisados del paquete (`workflows/catalogs/`); el de esta fase es
`figma-mcp` 1.0.

```toml
contract_version = "1.1"

[tools]
catalog = "figma-mcp"
allowed = ["get_node", "set_text"]
```

La configuración se rechaza (`INVALID_CONFIG`) si el catálogo no existe, si una herramienta no está
en él o no es autorizable (las `DESTRUCTIVE` nunca lo son), o si su clase no está entre las
operaciones permitidas del proyecto. Que una herramienta esté permitida no basta: el motor autoriza
cada tarea (herramientas conocidas, permitidas, de clase no superior a la operación y aplicables a
sus recursos).

Un proyecto sin `[tools]` no puede usar tipos de recurso de ningún catálogo (`figma_*`): el motor
los deniega antes de despachar.

Los recursos compartidos (`figma_variable`) necesitan su propia regla de recurso: una regla sobre
`figma_node` no los cubre.

## Validación

Se rechazan las claves desconocidas, los tipos incorrectos, los valores fuera de rango y las
versiones de contrato no soportadas (`INVALID_CONFIG` o `UNSUPPORTED_CONTRACT_VERSION`).

Ejemplos sintéticos: `examples/global/global.toml`, `examples/projects/*/design-orchestrator.toml`.

## Configuración del proveedor

La configuración específica de un ejecutor no forma parte de estos archivos (ADR-016). Cursor CLI
usa su propio `cursor.toml`, validado por el adaptador y pasado con `--adapter-config`; ver
[docs/adapters/cursor.md](../adapters/cursor.md#configuración). La precedencia global/proyecto
todavía no se aplica a la configuración del proveedor (fase 6).
