# Producto

## En un párrafo

El trabajo de Design Engineering combina cada vez más herramientas de diseño (Figma) y código, y los
agentes de IA ya pueden operar en ambos. Hacerlo de forma improvisada en cada proyecto es inseguro e
irrepetible: cada repositorio reinventa prompts, permisos y comprobaciones. Este proyecto ofrece una
única capa de orquestación reutilizable que cualquier proyecto puede adoptar: un orquestador que
razona y decide, un motor determinista que aplica contratos, permisos y validación, y agentes
ejecutores intercambiables que realizan el trabajo.

## Para quién es

| Usuario | Necesidad |
|---|---|
| Design engineers | Delegar tareas repetitivas entre diseño y código (leer, actualizar y verificar Figma) de forma segura |
| Responsables de proyectos consumidores | Adoptar el orquestador con configuración por proyecto, sin bifurcarlo |
| Contribuidores | Añadir adaptadores de ejecutores, workflows o skills sin modificar el core |

## Principios

1. **Motor agnóstico del agente.** El motor nunca depende de un ejecutor concreto ni del framework del proyecto consumidor.
2. **Contratos antes que prompts.** Los componentes se comunican mediante documentos JSON versionados y validados con JSON Schema.
3. **Seguro por defecto.** Las escrituras externas y las operaciones destructivas se deniegan salvo que se permitan y aprueben explícitamente.
4. **Verificar, no confiar.** La salida de los ejecutores es un dato no confiable; los resultados se validan y se registran evidencias.
5. **Dependencias mínimas.** Primero la biblioteca estándar de Python; sin frameworks de orquestación externos.

## Alcance

**Dentro del alcance (en el conjunto de fases):** orquestación de tareas, adaptadores de ejecutores
(primero Cursor CLI), uso de herramientas MCP (primero Figma), modelo de permisos y aprobación,
validación, logs y evidencias, configuración por proyecto e integración con skills de Design
Engineering mantenidas de forma independiente.

**Fuera del alcance:** construir un framework de agentes de propósito general, alojar modelos,
sustituir Figma o Cursor, almacenar credenciales y almacenar datos de proyectos consumidores en este repositorio.

## Estado actual

Fase 1 en revisión: motor determinista con contratos, configuración, política y evidencias, usando solo un adaptador y aprobaciones simulados. Consulta [README.md](README.md) y [ROADMAP.md](ROADMAP.md).

## Preguntas de producto abiertas

- Canal de distribución (PyPI, índice privado o instalación desde Git): se decide en la fase 8.
- Licencia: aún sin elegir; debe decidirse antes de cualquier distribución externa.
- Qué agentes ejecutores seguirán a Cursor CLI: se decide cuando la fase 2 valide la interfaz de adaptadores.
