"""Reviewed, versioned tool catalogs shipped with the package (ADR-022).

Each catalog is a JSON file in this directory, named ``<catalog_id>.json``. Changing one is a code
change: it is reviewed like code and its ``version`` is raised. Projects can only restrict them.
"""

from __future__ import annotations

import json
from functools import cache
from importlib import resources

from ...security.tools import ToolCatalog


def catalog_ids() -> list[str]:
    """Identifiers of the packaged catalogs."""
    folder = resources.files(__name__)
    return sorted(
        entry.name[: -len(".json")] for entry in folder.iterdir() if entry.name.endswith(".json")
    )


def all_catalogs() -> tuple[ToolCatalog, ...]:
    """Every packaged catalog (the engine denies their resource types unless configured)."""
    return tuple(c for c in (load_catalog(i) for i in catalog_ids()) if c is not None)


@cache
def load_catalog(catalog_id: str) -> ToolCatalog | None:
    """The packaged catalog ``catalog_id``, or None if there is none with that id."""
    if catalog_id not in catalog_ids():
        return None
    text = resources.files(__name__).joinpath(f"{catalog_id}.json").read_text(encoding="utf-8")
    catalog = ToolCatalog.from_dict(json.loads(text))
    if catalog.catalog_id != catalog_id:
        raise ValueError(f"catalog file {catalog_id}.json declares another catalog_id")
    return catalog
