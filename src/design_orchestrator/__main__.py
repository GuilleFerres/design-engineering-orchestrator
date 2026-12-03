"""Allow ``python -m design_orchestrator``."""

import sys

from .cli import main

sys.exit(main())
