"""Entry point for starter_kit/ps2-selling-to-machines/harness.py and evaluate.py."""

from __future__ import annotations

import sys
from pathlib import Path

_SRC = str(Path(__file__).resolve().parent / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from agentx.seller import Seller  # noqa: E402

__all__ = ["Seller"]
