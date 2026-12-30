"""AI quality, fairness and injection evals (SOURCING_AI_SPEC §11). Run from the repo root:
`uv run --project apps/api python -m evals.run`. The API package and its .env live in apps/api."""

import os
import sys
from pathlib import Path

_API = Path(__file__).resolve().parent.parent / "apps" / "api"
sys.path.insert(0, str(_API))
os.chdir(_API)  # settings read apps/api/.env
