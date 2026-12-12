"""Filesystem availability rules for the Segment 01 seed.

`db/seed_seg01.py` inserts a media asset only when its file is present, and
inserts a processing job only when both sides of the job are present. CI does
not have the external `/data/shared/media-lab` tree, so tests and the health
gate compute their expected counts with the same rules instead of hard-coding
the workstation counts.
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def media_root() -> Path:
    return Path(os.environ.get("LANG_LAB_MEDIA_ROOT", "/data/shared/media-lab"))


def seed_data_root() -> Path:
    return Path(os.environ.get("LANG_LAB_SEED_DATA", ROOT / "data" / "seed"))


def asset_specs() -> dict[str, tuple[Path, bool]]:
    media = media_root()
    out = media / "out"
    return {
        "raw-audio": (media / "src/audio_raw.m4s", True),
        "wav": (media / "audio/seg01_16k_mono.wav", True),
        "verbatim-srt": (out / "seg01_verbatim.srt", True),
        "cleaned-srt": (out / "seg01_cleaned_reference_only.srt", True),
        "words-json": (out / "seg01_verbatim_words.json", True),
        "prototype-html": (out / "seg01_prototype.html", True),
        "desktop-png": (out / "prototype_desktop.png", False),
        "mobile-png": (out / "prototype_mobile.png", False),
    }


def asset_available(path: Path, allow_seed_copy: bool = True) -> bool:
    return path.exists() or (allow_seed_copy and (seed_data_root() / path.name).exists())


def job_specs() -> dict[str, tuple[str | None, str]]:
    return {
        "download-audio": (None, "raw-audio"),
        "cut-segment": ("raw-audio", "wav"),
        "asr": ("wav", "words-json"),
        "build-prototype": ("words-json", "prototype-html"),
        "export-verbatim": ("words-json", "verbatim-srt"),
        "export-cleaned": ("words-json", "cleaned-srt"),
    }


def asset_present(name: str) -> bool:
    path, allow_seed_copy = asset_specs()[name]
    return asset_available(path, allow_seed_copy)


def expected_media_counts() -> tuple[int, int]:
    assets = asset_specs()
    available = {
        name for name, (path, allow_seed_copy) in assets.items() if asset_available(path, allow_seed_copy)
    }
    jobs = sum(
        1
        for input_name, output_name in job_specs().values()
        if (input_name is None or input_name in available) and output_name in available
    )
    return len(available), jobs
