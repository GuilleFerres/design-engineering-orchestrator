"""Contract version policy.

Every contract carries ``contract_version`` as ``"MAJOR.MINOR"``. The engine accepts a document
only when its major version equals ``SUPPORTED_MAJOR`` and its minor version is not newer than
``SUPPORTED_MINOR``. Anything else is rejected with ``UNSUPPORTED_CONTRACT_VERSION`` before the
document is validated further (see ADR-008).
"""

from __future__ import annotations

import re
from typing import Any

CONTRACT_VERSION = "1.0"
SUPPORTED_MAJOR = 1
SUPPORTED_MINOR = 0

_VERSION_PATTERN = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")


class VersionCheck:
    """Result of checking a ``contract_version`` value."""

    __slots__ = ("supported", "well_formed")

    def __init__(self, *, well_formed: bool, supported: bool) -> None:
        self.well_formed = well_formed
        self.supported = supported


def check_contract_version(value: Any) -> VersionCheck:
    """Classify a ``contract_version`` value.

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
        well_formed=True, supported=major == SUPPORTED_MAJOR and minor <= SUPPORTED_MINOR
    )
