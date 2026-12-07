"""Paths and settings. Other modules read `config.DATA_DIR` at call time so tests can patch it."""
from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]

# Root of the measurement library (folders, single scans, recording sessions).
DATA_DIR = Path(os.environ.get("VNA_DATA_DIR", REPO_ROOT / "data" / "measurements"))
