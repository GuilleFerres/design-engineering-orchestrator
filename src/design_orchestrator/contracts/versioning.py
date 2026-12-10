"""Contract version policy.

Every contract carries ``contract_version`` as ``"MAJOR.MINOR"``. The engine accepts a document
only when its major version equals ``SUPPORTED_MAJOR`` and its minor version is not newer than the
minor version supported for that contract (``SUPPORTED_MINORS``; ``SUPPORTED_MINOR`` for the rest).
Anything else is rejected with ``UNSUPPORTED_CONTRACT_VERSION`` before the document is validated
further (see ADR-008 and ADR-021).

``CONTRACT_VERSION`` is the version the engine emits when a document uses no newer field.
"""

from __future__ import annotations

import re
from typing import Any

CONTRACT_VERSION = "1.0"
CONTRACT_VERSION_1_1 = "1.1"
SUPPORTED_MAJOR = 1
SUPPORTED_MINOR = 0
# Contracts that gained optional fields in 1.1 (ADR-021).
SUPPORTED_MINORS = {"task": 1, "adapter-response": 1, "evidence": 1, "project-config": 1}


def supported_minor(contract: str | None) -> int:
    """Newest minor version accepted for ``contract`` (``SUPPORTED_MINOR`` when unknown or None)."""
    return SUPPORTED_MINORS.get(contract or "", SUPPORTED_MINOR)


def supported_version(contract: str | None) -> str:
    return f"{SUPPORTED_MAJOR}.{supported_minor(contract)}"

_VERSION_PATTERN = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")


class VersionCheck:
    """Result of checking a ``contract_version`` value."""

    __slots__ = ("supported", "well_formed")

    def __init__(self, *, well_formed: bool, supported: bool) -> None:
        self.well_formed = well_formed
        self.supported = supported


def check_contract_version(value: Any, contract: str | None = None) -> VersionCheck:
    """Classify a ``contract_version`` value for ``contract`` (the schema name).

    A value that is not a ``"MAJOR.MINOR"`` string is malformed (the document is invalid);
    a well-formed value outside the supported range is unsupported.
    """
    if not isinstance(value, str):
        return VersionCheck(well_formed=False, supported=False)
    match = _VERSION_PATTERN.match(value)
    if match is None:
        return VersionCheck(well_formed=False, supported=False)
    major, minor = int(match.group(1)), int(match.group(2))
    return VersionCheck(
        well_formed=True, supported=major == SUPPORTED_MAJOR and minor <= supported_minor(contract)
    )


def minor_of(value: Any) -> int | None:
    """Minor version of a well-formed ``contract_version``, or None."""
    if not isinstance(value, str):
        return None
    match = _VERSION_PATTERN.match(value)
    return int(match.group(2)) if match else None
