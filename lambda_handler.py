"""AWS Lambda ASGI entrypoint for Identity Service using Mangum."""

from __future__ import annotations

import sys
from pathlib import Path

from mangum import Mangum

_SRC_DIR = Path(__file__).resolve().parent / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from core.app import app  # noqa: E402

handler = Mangum(app, lifespan="off")
lambda_handler = handler
