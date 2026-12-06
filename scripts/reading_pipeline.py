#!/usr/bin/env python3
"""Generate the three-layer reading document for the demo segment.

The generation logic lives in ``api.domains.reading.pipeline`` so tests and the
seed command share exactly one implementation.

Usage:
    python3 scripts/reading_pipeline.py [--version reading-rules-v1] [--force]
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from api.domains.reading.pipeline import main  # noqa: E402

if __name__ == "__main__":
    main()
