"""Calibrate the local speaking scoring baseline against a fixed tiny set.

Run:

    python3 -m api.domains.speaking.calibration --output artifacts/v0.3/stage3-calibration.json

The "test set" is generated deterministically from the demo reference clip:
exact copy, slower tempo, pitch shift, additive noise, truncation, a different
sentence, and a time-reversed copy used as a reverse-direction attempt. The
report measures ranking and separation against design-target anchors.

Important limitation: these anchors are synthetic, not human ratings. The
number is a regression/ordering check, not evidence of pedagogical validity.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from .features import (
    FEATURE_VERSION,
    VoiceFeatures,
    extract_features,
    load_wav,
)
from .scoring import MODEL_VERSION, RUBRIC_VERSION, WEIGHTS, score_features

ROOT = Path(__file__).resolve().parents[3]
DEMO_WAV = ROOT / "web" / "public" / "media" / "demo" / "seg01" / "seg01_16k_mono.wav"
REFERENCE_START_MS = 2840
REFERENCE_END_MS = 5400
REFERENCE_TEXT = "I am Ksenia and I am joined today by Nick White."
TRUNCATE_RATIO = 0.7

# Design-target anchors used only to report ordering error, not human validity.
ANCHORS = {
    "exact": 100.0,
    "pitch_up": 95.0,
    "tempo_080": 85.0,
    "noise": 90.0,
    "different_sentence": 55.0,
    "truncated": 65.0,
    "silent": 10.0,
    "reversed_imitation": 95.0,
}
NOISE_SIGMA = 0.06


@dataclass(frozen=True)
class Variant:
    name: str
    features: VoiceFeatures
    direction: str = "forward"
    playback_rate: float = 1.0
    note: str = ""


def _write_wav(path: Path, samples: np.ndarray, sample_rate: int = 16_000) -> None:
    import wave

    clipped = np.clip(samples, -1.0, 1.0)
    data = (clipped * 32767.0).astype("<i2").tobytes()
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(data)


def _ffmpeg_variant(source: Path, output: Path, filters: str) -> None:
    subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(source),
            "-af",
            filters,
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            str(output),
        ],
        check=True,
        capture_output=True,
        text=True,
    )


def _reference_clip() -> tuple[np.ndarray, int]:
    samples, rate = load_wav(DEMO_WAV)
    start = int(round(REFERENCE_START_MS * rate / 1000))
    end = int(round(REFERENCE_END_MS * rate / 1000))
    return samples[start:end], rate


def _different_sentence() -> np.ndarray:
    samples, rate = load_wav(DEMO_WAV)
    start = int(round(5580 * rate / 1000))
    end = int(round(9200 * rate / 1000))
    return samples[start:end]


def _spearman(left: list[float], right: list[float]) -> float:
    if len(left) != len(right) or len(left) < 2:
        return 0.0
    rank_left = np.argsort(np.argsort(np.asarray(left, dtype=float)))
    rank_right = np.argsort(np.argsort(np.asarray(right, dtype=float)))
    if np.std(rank_left) < 1e-9 or np.std(rank_right) < 1e-9:
        return 0.0
    return float(np.corrcoef(rank_left, rank_right)[0, 1])


def _probe_asr() -> dict[str, Any]:
    result: dict[str, Any] = {"used": False}
    try:
        import faster_whisper  # noqa: F401

        result["faster_whisper_installed"] = True
    except Exception:
        result["faster_whisper_installed"] = False
    try:
        import torch  # noqa: F401

        result["torch_installed"] = True
    except Exception:
        result["torch_installed"] = False
    result["reason"] = (
        "No local ASR model is pinned for the MVP; scoring uses acoustic "
        "features only so the environment stays lightweight and reproducible."
    )
    return result


def build_variants() -> list[Variant]:
    reference_samples, rate = _reference_clip()
    reference_features = extract_features(
        reference_samples,
        rate,
        duration_ms=int(round(reference_samples.size / rate * 1000)),
    )
    variants: list[Variant] = [
        Variant("exact", reference_features, note="extracted reference features"),
    ]

    with tempfile.TemporaryDirectory(prefix="langlab-speech-cal-") as temp:
        temp_dir = Path(temp)
        source = temp_dir / "reference.wav"
        _write_wav(source, reference_samples, rate)
        if shutil.which("ffmpeg"):
            tempo_path = temp_dir / "tempo_080.wav"
            _ffmpeg_variant(source, tempo_path, "atempo=0.8")
            tempo_samples, tempo_rate = load_wav(tempo_path)
            variants.append(
                Variant(
                    "tempo_080",
                    extract_features(
                        tempo_samples,
                        tempo_rate,
                        duration_ms=int(round(tempo_samples.size / tempo_rate * 1000)),
                    ),
                    note="slower tempo, same content",
                )
            )

            pitch_path = temp_dir / "pitch_up.wav"
            _ffmpeg_variant(
                source,
                pitch_path,
                "asetrate=16960,aresample=16000,atempo=0.9434",
            )
            pitch_samples, pitch_rate = load_wav(pitch_path)
            variants.append(
                Variant(
                    "pitch_up",
                    extract_features(
                        pitch_samples,
                        pitch_rate,
                        duration_ms=int(round(pitch_samples.size / pitch_rate * 1000)),
                    ),
                    note="+6% pitch, duration restored",
                )
            )

    rng = np.random.default_rng(20261206)
    noise_samples = reference_samples + rng.normal(0, NOISE_SIGMA, reference_samples.size)
    variants.append(
        Variant(
            "noise",
            extract_features(
                noise_samples,
                rate,
                duration_ms=int(round(noise_samples.size / rate * 1000)),
            ),
            note=f"white noise, sigma={NOISE_SIGMA}",
        )
    )

    truncated = reference_samples[: int(reference_samples.size * TRUNCATE_RATIO)]
    variants.append(
        Variant(
            "truncated",
            extract_features(
                truncated,
                rate,
                duration_ms=int(round(truncated.size / rate * 1000)),
            ),
            note=f"first {int(TRUNCATE_RATIO * 100)}% of the clip",
        )
    )

    different = _different_sentence()
    variants.append(
        Variant(
            "different_sentence",
            extract_features(
                different,
                rate,
                duration_ms=int(round(different.size / rate * 1000)),
            ),
            note="another verified sentence in the same segment",
        )
    )

    reversed_samples = reference_samples[::-1].copy()
    reversed_features = extract_features(
        reversed_samples,
        rate,
        duration_ms=int(round(reversed_samples.size / rate * 1000)),
    )
    variants.append(
        Variant(
            "reversed_imitation",
            reversed_features,
            direction="reverse",
            note="time-reversed clip scored as a reverse attempt",
        )
    )

    silent = np.zeros(reference_samples.size, dtype=np.float32)
    variants.append(
        Variant(
            "silent",
            extract_features(
                silent,
                rate,
                duration_ms=int(round(silent.size / rate * 1000)),
            ),
            note="negative control",
        )
    )
    return variants


def run_calibration() -> dict[str, Any]:
    if not DEMO_WAV.exists():
        raise SystemExit(f"demo media missing: {DEMO_WAV}")
    reference_samples, rate = _reference_clip()
    reference = extract_features(
        reference_samples,
        rate,
        duration_ms=int(round(reference_samples.size / rate * 1000)),
    )
    variants = build_variants()
    rows: list[dict[str, Any]] = []
    for variant in variants:
        started = time.perf_counter()
        result = score_features(
            reference,
            variant.features,
            direction=variant.direction,
            playback_rate=variant.playback_rate,
        )
        elapsed = (time.perf_counter() - started) * 1000
        rows.append(
            {
                "name": variant.name,
                "direction": variant.direction,
                "note": variant.note,
                "overall": result.overall,
                "confidence": result.confidence,
                "low_confidence": result.low_confidence,
                "scores": {item.dimension: item.score for item in result.scores},
                "latency_ms": round(elapsed, 1),
            }
        )

    observed = [row["overall"] for row in rows]
    anchors = [ANCHORS.get(row["name"], 50.0) for row in rows]
    errors = [abs(obs - anchor) for obs, anchor in zip(observed, anchors, strict=False)]
    pair_correct = 0
    pair_total = 0
    for left in range(len(rows)):
        for right in range(left + 1, len(rows)):
            expected = anchors[left] - anchors[right]
            actual = observed[left] - observed[right]
            if abs(expected) < 1e-6:
                continue
            pair_total += 1
            if expected * actual > 0:
                pair_correct += 1
    by_name = {row["name"]: row for row in rows}
    return {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "feature_version": FEATURE_VERSION,
        "rubric_version": RUBRIC_VERSION,
        "model_version": MODEL_VERSION,
        "weights": WEIGHTS,
        "reference": {
            "file": str(DEMO_WAV.relative_to(ROOT)),
            "start_ms": REFERENCE_START_MS,
            "end_ms": REFERENCE_END_MS,
            "text": REFERENCE_TEXT,
            "duration_ms": REFERENCE_END_MS - REFERENCE_START_MS,
        },
        "variants": rows,
        "metrics": {
            "baseline_error_vs_design_anchors": round(float(np.mean(errors)), 1),
            "mean_absolute_error": round(float(np.mean(errors)), 1),
            "max_absolute_error": round(float(np.max(errors)), 1),
            "spearman_vs_design_anchors": round(_spearman(observed, anchors), 3),
            "pairwise_order_accuracy": round(pair_correct / max(1, pair_total), 3),
            "pairs": pair_total,
            "exact_vs_truncated_gap": round(
                by_name["exact"]["overall"] - by_name["truncated"]["overall"], 1
            ),
            "exact_vs_different_gap": round(
                by_name["exact"]["overall"] - by_name["different_sentence"]["overall"], 1
            ),
            "reverse_normalisation_gap": round(
                by_name["exact"]["overall"] - by_name["reversed_imitation"]["overall"], 1
            ),
            "silent_confidence": by_name["silent"]["confidence"],
        },
        "asr": _probe_asr(),
        "limitations": [
            "Design-target anchors are not human ratings; baseline_error is a regression check.",
            "No phoneme recognition, forced alignment or text comparison is used in this MVP.",
            "Different voices, accents, microphone gain and background noise shift the acoustic features.",
            "Reverse scoring reverses frame order only; it is an experimental normalisation, not validated equivalence.",
            "Confidence is a heuristic quality gate, not a calibrated probability.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the speaking scoring calibration set")
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    report = run_calibration()
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + "\n", encoding="utf-8")
        print(f"wrote {args.output}")
    print(text)


if __name__ == "__main__":
    main()
