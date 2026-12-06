"""Deterministic helpers shared by the segment seed and its tests.

Kept dependency-free so mutation testing can target the import/normalisation
logic without pulling in psycopg or touching a database.
"""

from __future__ import annotations

import hashlib
import re
import struct
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

NS = uuid5(NAMESPACE_URL, "https://langlab.local/ids")


def uid(kind: str, key: str) -> UUID:
    return uuid5(NS, f"{kind}:{key}")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def png_size(path: Path) -> tuple[int, int]:
    data = path.read_bytes()[:24]
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"not a PNG: {path}")
    return struct.unpack(">II", data[16:24])


def normalize(surface: str) -> str:
    core = re.sub(r"^[^\w']+|[^\w']+$", "", surface, flags=re.UNICODE)
    return core.lower()


def display(surface: str) -> str:
    return re.sub(r"^[^\w']+|[^\w']+$", "", surface, flags=re.UNICODE)
