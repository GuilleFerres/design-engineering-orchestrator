# Registro de cambios

Todos los cambios relevantes de este proyecto se documentan aquí. El formato sigue
[Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y el proyecto adoptará
[Versionado Semántico](https://semver.org/lang/es/) a partir de su primera versión publicada.

## [Sin publicar]

### Añadido

- Fundamentos de la fase 0: paquete `design_orchestrator` con estructura `src` y límites por
  responsabilidad (`core`, `adapters`, `contracts`, `workflows`, `security`, `skills`, `schemas`, `templates`).
- Documentación del proyecto en castellano: README, PRODUCT, ARCHITECTURE, ROADMAP, AGENTS, CLAUDE y SECURITY.
- Registros de decisiones de arquitectura ADR-001 a ADR-005.
- `pyproject.toml` (sin dependencias de ejecución; `pytest` como única dependencia de desarrollo),
  configuración de pytest, `.gitignore` y pruebas básicas de importación del paquete.
