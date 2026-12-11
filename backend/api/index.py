"""Vercel serverless entrypoint for the FastAPI app.

Vercel's Python runtime imports this module and serves the module-level
ASGI ``app`` for every request routed here by ``vercel.json``.
"""

import sys
from pathlib import Path

# The Vercel project root is ``backend/``; make the ``app`` package importable.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.main import app  # noqa: E402
