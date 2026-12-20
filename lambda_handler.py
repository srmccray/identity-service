"""AWS Lambda ASGI entrypoint for Identity Service using Mangum."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Any

from mangum import Mangum

_SRC_DIR = Path(__file__).resolve().parent / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from composition.app import app  # noqa: E402

_mangum = Mangum(app, lifespan="off")


def handler(event: dict[str, Any], context: Any) -> Any:
    """Invoke the Mangum ASGI adapter, ensuring a Python 3.13 thread event loop exists."""
    try:
        asyncio.get_event_loop()
    except RuntimeError:
        asyncio.set_event_loop(asyncio.new_event_loop())
    return _mangum(event, context)


lambda_handler = handler
