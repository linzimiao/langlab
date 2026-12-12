"""Generate compact waveform peaks for the Preview demo stage."""

from __future__ import annotations

import json
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "web/public/media/demo/seg01/seg01_16k_mono.wav"
TARGET = ROOT / "web/public/media/demo/seg01/waveform.json"
BUCKETS = 800


def main() -> None:
    with wave.open(str(SOURCE), "rb") as handle:
        frames = handle.readframes(handle.getnframes())
    samples = memoryview(frames).cast("h")
    size = max(1, len(samples) // BUCKETS)
    peaks = []
    for index in range(BUCKETS):
        chunk = samples[index * size : (index + 1) * size]
        peak = max((abs(value) for value in chunk), default=0)
        peaks.append(round(peak / 32768, 3))
    TARGET.write_text(json.dumps({"buckets": BUCKETS, "peaks": peaks}, separators=(",", ":")))
    print(f"wrote {TARGET} ({TARGET.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
