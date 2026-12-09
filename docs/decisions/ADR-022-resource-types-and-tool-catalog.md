# ADR-022: Tipos de recurso de Figma y catálogo de herramientas

- **Estado:** Aceptado
- **Fecha:** 2026-12-09

## Contexto

Los workflows de la fase 4 operan sobre recursos de Figma mediante herramientas de un servidor MCP.
Decisiones de la persona (DEO-005):

- D1: contemplar seis tipos de recurso (archivo, nodo, variable, componente, estilo y página) e
  implementar solo archivo, nodo y variable, sin simular capacidades que no existen.
- D3: modelo híbrido. Catálogo central, versionado y revisado; configuración de cada proyecto que
  solo puede restringirlo; denegación por defecto; disponibilidad separada de autorización; el
  orquestador sigue siendo genérico.
- D4: no tocar Cursor CLI (ADR-014). La integración real con Figma MCP es de la fase 5.

ADR-003 impide nombrar ejecutores o herramientas concretas en `core`, `contracts`, `security` y
`orchestration`.

## Decisión

### Catálogo de herramientas

- Modelo genérico en `security/tools.py`: un catálogo tiene identificador, versión, tipos de recurso
  y herramientas. Cada tipo de recurso declara su **alcance** (`local` o `shared`) y si es
  **operativo**. Cada herramienta declara su **clase** (`READ`, `WRITE` o `DESTRUCTIVE`), los tipos
  de recurso a los que se aplica y si es **autorizable**.
- Los catálogos concretos son datos del paquete en `workflows/catalogs/`, revisados como código. El
  de esta fase es `figma-mcp` 1.0.
- **Disponibilidad ≠ autorización.** Que una herramienta esté en el catálogo la hace conocida; solo
  se puede usar si la configuración del proyecto la permite y la política la autoriza para la tarea.

### Configuración del proyecto (`project-config` 1.1)

```toml
[tools]
catalog = "figma-mcp"
allowed = ["get_node", "set_text"]
```

Se rechaza al cargarla (`INVALID_CONFIG`) si el catálogo no existe, si una herramienta no está en él,
si no es autorizable, o si su clase no está entre las operaciones permitidas del proyecto. Un
proyecto no puede ampliar el catálogo: solo elegir un subconjunto.

### Política (en código, antes de despachar)

Para cada tarea, además de las reglas existentes:

1. Un tipo de recurso que pertenece a algún catálogo conocido se deniega si el proyecto no configura
   ese catálogo en `[tools]`: omitir la sección nunca evita estas reglas.
2. Un tipo de recurso del catálogo que no sea operativo se deniega (`UNSUPPORTED_OPERATION`).
3. `DESTRUCTIVE` sobre cualquier tipo de recurso del catálogo se deniega, aunque el proyecto lo amplíe.
4. Una tarea sobre recursos del catálogo debe nombrar sus herramientas (`tools`).
5. Toda herramienta debe estar en el catálogo configurado, permitida por el proyecto y ser autorizable.
6. La clase de cada herramienta no puede superar la de la tarea: `READ` y `VERIFY` solo usan
   herramientas `READ`; `WRITE` usa `READ` o `WRITE`.
7. Cada recurso del catálogo debe estar cubierto por alguna herramienta nombrada que se aplique a
   su tipo.

Las denegaciones usan `PERMISSION_DENIED` o `UNSUPPORTED_OPERATION` (sin códigos nuevos).

### Tipos de recurso de Figma

| Tipo | Alcance | Operativo |
|---|---|---|
| `figma_file` | local | sí |
| `figma_node` | local | sí |
| `figma_variable` | shared | sí |
| `figma_component` | shared | no (previsto) |
| `figma_style` | shared | no (previsto) |
| `figma_page` | local | no (previsto) |

Identificadores: `figma_file` usa la clave del archivo; nodos y variables, `<clave>/<id>`.
Las escrituras en recursos compartidos necesitan su propia regla de recurso: una regla sobre
`figma_node` no cubre `figma_variable`. La solicitud de aprobación lista los recursos compartidos
afectados.

### Ejecutor simulado

- `figma-sim` (`adapters/figma/`) ejecuta las herramientas del catálogo sobre un documento de
  fixture local, sin red ni procesos. Rechaza herramientas que no conoce o que la tarea no nombra.
  Es la única prueba de esta fase de que la restricción de herramientas se aplica en el ejecutor.
- Los nombres de las herramientas del catálogo son los del orquestador. Su correspondencia con las
  herramientas reales del servidor Figma MCP, y la restricción real dentro del ejecutor, se
  resuelven en la fase 5 junto con el aislamiento.
- `CursorAdapter` y su configuración no cambian.

## Alternativas consideradas

- **Tipos de recurso en los esquemas de contrato:** nombraría Figma en `contracts` (ADR-003).
- **Solo configuración por proyecto, sin catálogo central:** un proyecto podría autorizar cualquier
  herramienta, incluidas las destructivas.
- **Solo catálogo central:** todos los proyectos tendrían todas las herramientas.
- **Implementar también componente, estilo y página:** fuera del alcance acordado (D1).

## Consecuencias

- Positivas: denegación por defecto en código; un proyecto no puede ampliar el catálogo; el motor
  sigue sin conocer Figma.
- Negativas: la eficacia real de la restricción depende del ejecutor real, que no existe en esta
  fase; los nombres de herramientas pueden cambiar al integrar el servidor real (nueva versión del
  catálogo).
