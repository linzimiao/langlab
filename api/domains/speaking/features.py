"""Frame-level acoustic features for the speaking MVP.

The browser extracts the same compact representation from the learner's
recording and uploads only these numbers (never raw audio by default). The
server extracts the reference clip from the demo WAV with the same framing so
scores are comparable.

Feature vector per 25 ms frame (10 ms hop):
- ``rms``: root-mean-square amplitude of the raw frame;
- ``f0``: autocorrelation pitch estimate in Hz, 0 for unvoiced frames;
- ``bands``: sixteen log-spaced spectral band shares in [0, 1].

This is deliberately lightweight: no phoneme recogniser, no text embedding and
no speaker adaptation. Limitations are surfaced through ``confidence`` and the
calibration report rather than hidden.
"""

from __future__ import annotations

import math
import wave
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Iterable

import numpy as np

FEATURE_VERSION = "feat-1.0"
FRAME_MS = 25
HOP_MS = 10
SAMPLE_RATE = 16_000
FRAME_SAMPLES = SAMPLE_RATE * FRAME_MS // 1000  # 400
HOP_SAMPLES = SAMPLE_RATE * HOP_MS // 1000  # 160
FFT_SIZE = 512
F0_MIN_HZ = 60.0
F0_MAX_HZ = 400.0
BAND_EDGES_HZ = (
    80,
    106,
    139,
    184,
    243,
    321,
    423,
    559,
    738,
    974,
    1285,
    1697,
    2240,
    2956,
    3902,
    5151,
    6800,
)
MAX_FRAMES = 2001  # 20 s at a 10 ms hop
MAX_DURATION_MS = 20_000
MIN_DURATION_MS = 300


@dataclass(frozen=True)
class VoiceFeatures:
    sample_rate: int
    duration_ms: int
    frame_hop_ms: int
    rms: tuple[float, ...]
    f0: tuple[float, ...]
    bands: tuple[tuple[float, ...], ...]
    feature_version: str = FEATURE_VERSION

    @property
    def frames(self) -> int:
        return len(self.rms)

    def to_dict(self) -> dict[str, Any]:
        return {
            "feature_version": self.feature_version,
            "sample_rate": self.sample_rate,
            "duration_ms": self.duration_ms,
            "frame_hop_ms": self.frame_hop_ms,
            "rms": [round(float(value), 5) for value in self.rms],
            "f0": [round(float(value), 1) for value in self.f0],
            "bands": [
                [round(float(value), 4) for value in frame]
                for frame in self.bands
            ],
        }


@dataclass(frozen=True)
class FeatureSummary:
    voiced_ratio: float
    pause_count: int
    pause_ratio: float
    syllable_rate: float
    f0_mean: float
    f0_std: float
    energy_peak: float
    duration_ms: int


def load_wav(path: str | Path) -> tuple[np.ndarray, int]:
    """Read a PCM WAV file as mono float32 samples in [-1, 1]."""

    with wave.open(str(path), "rb") as handle:
        channels = handle.getnchannels()
        width = handle.getsampwidth()
        rate = handle.getframerate()
        frames = handle.getnframes()
        raw = handle.readframes(frames)
    if width != 2:
        raise ValueError(f"unsupported WAV sample width: {width * 8} bit")
    data = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    if channels > 1:
        data = data.reshape(-1, channels).mean(axis=1)
    return data, rate


def resample_linear(samples: np.ndarray, source_rate: int, target_rate: int = SAMPLE_RATE) -> np.ndarray:
    if source_rate == target_rate or samples.size == 0:
        return samples.astype(np.float32, copy=False)
    target_length = max(1, int(round(samples.size * target_rate / source_rate)))
    source_positions = np.arange(samples.size, dtype=np.float64)
    target_positions = np.linspace(0, samples.size - 1, target_length, dtype=np.float64)
    return np.interp(target_positions, source_positions, samples).astype(np.float32)


def _frame_matrix(samples: np.ndarray) -> np.ndarray:
    if samples.size == 0:
        return np.zeros((1, FRAME_SAMPLES), dtype=np.float32)
    if samples.size < FRAME_SAMPLES:
        padded = np.zeros(FRAME_SAMPLES, dtype=np.float32)
        padded[: samples.size] = samples
        return padded.reshape(1, -1)
    count = 1 + (samples.size - FRAME_SAMPLES) // HOP_SAMPLES
    view = np.lib.stride_tricks.as_strided(
        samples,
        shape=(count, FRAME_SAMPLES),
        strides=(samples.strides[0] * HOP_SAMPLES, samples.strides[0]),
    )
    return view.copy()


def _band_edges() -> list[tuple[int, int]]:
    edges = []
    for left, right in zip(BAND_EDGES_HZ, BAND_EDGES_HZ[1:], strict=False):
        low = min(FFT_SIZE // 2, max(0, int(round(left * FFT_SIZE / SAMPLE_RATE))))
        high = min(FFT_SIZE // 2, max(low + 1, int(round(right * FFT_SIZE / SAMPLE_RATE))))
        edges.append((low, high))
    return edges


BAND_BINS = _band_edges()
_HANN = np.hanning(FRAME_SAMPLES).astype(np.float32)
_AUTOCORR_FFT = 1024
_LAG_MIN = int(math.ceil(SAMPLE_RATE / F0_MAX_HZ))
_LAG_MAX = int(math.floor(SAMPLE_RATE / F0_MIN_HZ))


def _f0_for_frames(frames: np.ndarray, rms: np.ndarray) -> np.ndarray:
    centered = frames - frames.mean(axis=1, keepdims=True)
    windowed = centered * _HANN
    spectrum = np.fft.rfft(windowed, n=_AUTOCORR_FFT, axis=1)
    autocorr = np.fft.irfft(spectrum * np.conj(spectrum), n=_AUTOCORR_FFT, axis=1)
    autocorr = autocorr[:, :FRAME_SAMPLES]
    energy = autocorr[:, :1]
    denom = np.maximum(energy, 1e-9)
    normalized = autocorr / denom
    search = normalized[:, _LAG_MIN : _LAG_MAX + 1]
    lags = np.argmax(search, axis=1) + _LAG_MIN
    scores = search[np.arange(search.shape[0]), np.argmax(search, axis=1)]
    f0 = np.zeros(frames.shape[0], dtype=np.float32)
    voiced = (scores >= 0.45) & (rms >= 0.004)
    f0[voiced] = SAMPLE_RATE / lags[voiced]
    return f0


def extract_features(
    samples: np.ndarray,
    sample_rate: int = SAMPLE_RATE,
    *,
    duration_ms: int | None = None,
) -> VoiceFeatures:
    """Extract the shared frame representation from mono float samples."""

    wave_samples = resample_linear(np.asarray(samples, dtype=np.float32), sample_rate)
    if wave_samples.size == 0:
        raise ValueError("empty audio")
    frames = _frame_matrix(wave_samples)
    if frames.shape[0] > MAX_FRAMES:
        frames = frames[:MAX_FRAMES]
    frame_rms = np.sqrt(np.mean(frames.astype(np.float64) ** 2, axis=1))
    f0 = _f0_for_frames(frames, frame_rms)

    windowed = frames * _HANN
    spectrum = np.fft.rfft(windowed, n=FFT_SIZE, axis=1)
    power = spectrum.real**2 + spectrum.imag**2
    band_values = np.zeros((frames.shape[0], len(BAND_BINS)), dtype=np.float32)
    for index, (low, high) in enumerate(BAND_BINS):
        band_values[:, index] = power[:, low:high].sum(axis=1)
    totals = band_values.sum(axis=1, keepdims=True)
    band_values = np.divide(
        band_values,
        totals,
        out=np.zeros_like(band_values),
        where=totals > 1e-12,
    )

    computed_duration = int(round(wave_samples.size / SAMPLE_RATE * 1000))
    if duration_ms is None:
        duration_ms = computed_duration
    duration_ms = max(MIN_DURATION_MS, min(MAX_DURATION_MS, int(duration_ms)))
    return VoiceFeatures(
        sample_rate=SAMPLE_RATE,
        duration_ms=duration_ms,
        frame_hop_ms=HOP_MS,
        rms=tuple(float(value) for value in frame_rms),
        f0=tuple(float(value) for value in f0),
        bands=tuple(tuple(float(value) for value in row) for row in band_values),
    )


def extract_features_from_wav(path: str | Path, start_ms: int, end_ms: int) -> VoiceFeatures:
    samples, rate = load_wav(path)
    start = max(0, int(round(start_ms * rate / 1000)))
    end = min(samples.size, int(round(end_ms * rate / 1000)))
    if end <= start:
        raise ValueError("empty audio interval")
    return extract_features(
        samples[start:end],
        rate,
        duration_ms=max(MIN_DURATION_MS, int(round((end - start) / rate * 1000))),
    )


def _resolve_threshold(rms: np.ndarray) -> float:
    if rms.size == 0:
        return 0.0035
    p90 = float(np.percentile(rms, 90))
    return max(0.0035, p90 * 0.07)


def trim_feature_edges(features: VoiceFeatures) -> VoiceFeatures:
    """Drop leading/trailing near-silence introduced by pressing record."""

    if features.frames == 0:
        return features
    rms = np.asarray(features.rms)
    threshold = _resolve_threshold(rms)
    active = np.flatnonzero(rms >= threshold)
    if active.size == 0:
        return features
    start = max(0, int(active[0]) - 5)
    end = min(features.frames, int(active[-1]) + 6)
    if start == 0 and end == features.frames:
        return features
    duration_ms = int(round((end - start) * features.frame_hop_ms + FRAME_MS - HOP_MS))
    return VoiceFeatures(
        sample_rate=features.sample_rate,
        duration_ms=max(MIN_DURATION_MS, duration_ms),
        frame_hop_ms=features.frame_hop_ms,
        rms=features.rms[start:end],
        f0=features.f0[start:end],
        bands=features.bands[start:end],
        feature_version=features.feature_version,
    )


def reverse_features(features: VoiceFeatures) -> VoiceFeatures:
    """Time-reverse frame order for reverse imitation normalisation."""

    return replace(
        features,
        rms=tuple(reversed(features.rms)),
        f0=tuple(reversed(features.f0)),
        bands=tuple(reversed(features.bands)),
    )


def summarize(features: VoiceFeatures) -> FeatureSummary:
    if features.frames == 0:
        return FeatureSummary(0.0, 0, 0.0, 0.0, 0.0, 0.0, 0.0, features.duration_ms)
    rms = np.asarray(features.rms, dtype=np.float64)
    f0 = np.asarray(features.f0, dtype=np.float64)
    hop_seconds = features.frame_hop_ms / 1000
    voiced = f0 > 0
    voiced_seconds = max(0.2, voiced.sum() * hop_seconds)
    p90 = float(np.percentile(rms, 90))
    threshold = _resolve_threshold(rms)

    silent = rms < threshold
    runs: list[tuple[int, int]] = []
    index = 0
    while index < silent.size:
        if not silent[index]:
            index += 1
            continue
        start = index
        while index < silent.size and silent[index]:
            index += 1
        if start > 0 and index < silent.size:
            runs.append((start, index))
    pause_frames = sum(end - start for start, end in runs)
    pause_count = sum(1 for start, end in runs if end - start >= 14)
    pause_ratio = pause_frames / max(1, features.frames)

    smoothed = np.convolve(rms, np.ones(5) / 5, mode="same")
    peak_floor = max(threshold * 2, p90 * 0.22)
    peak_indices: list[int] = []
    for idx in range(2, smoothed.size - 2):
        value = smoothed[idx]
        if value < peak_floor:
            continue
        if value < smoothed[idx - 1] or value < smoothed[idx + 1]:
            continue
        if peak_indices and idx - peak_indices[-1] < 9:
            if value > smoothed[peak_indices[-1]]:
                peak_indices[-1] = idx
            continue
        peak_indices.append(idx)
    syllable_rate = len(peak_indices) / voiced_seconds

    voiced_f0 = f0[voiced]
    if voiced_f0.size:
        f0_mean = float(np.mean(voiced_f0))
        f0_std = float(np.std(voiced_f0))
    else:
        f0_mean = 0.0
        f0_std = 0.0
    return FeatureSummary(
        voiced_ratio=float(voiced.mean()),
        pause_count=pause_count,
        pause_ratio=float(pause_ratio),
        syllable_rate=float(syllable_rate),
        f0_mean=f0_mean,
        f0_std=f0_std,
        energy_peak=p90,
        duration_ms=features.duration_ms,
    )


def downsample_frames(features: VoiceFeatures, limit: int = 180) -> list[dict[str, Any]]:
    if features.frames == 0:
        return []
    step = max(1, math.ceil(features.frames / limit))
    indices = list(range(0, features.frames, step))
    if indices[-1] != features.frames - 1:
        indices.append(features.frames - 1)
    return [
        {
            "t_ms": index * features.frame_hop_ms,
            "rms": round(features.rms[index], 4),
            "f0": round(features.f0[index], 1),
            "bands": [round(value, 3) for value in features.bands[index]],
        }
        for index in indices
    ]


def preview_payload(features: VoiceFeatures) -> dict[str, Any]:
    summary = summarize(features)
    return {
        "feature_version": features.feature_version,
        "frame_hop_ms": features.frame_hop_ms,
        "duration_ms": features.duration_ms,
        "frames": downsample_frames(features),
        "summary": {
            "voiced_ratio": round(summary.voiced_ratio, 3),
            "pause_count": summary.pause_count,
            "pause_ratio": round(summary.pause_ratio, 3),
            "syllable_rate": round(summary.syllable_rate, 2),
            "f0_mean": round(summary.f0_mean, 1),
            "f0_std": round(summary.f0_std, 1),
            "energy_peak": round(summary.energy_peak, 4),
        },
    }


def features_from_payload(payload: Any) -> VoiceFeatures:
    """Build features from a Pydantic model or a plain dictionary."""

    if hasattr(payload, "model_dump"):
        payload = payload.model_dump()
    bands: Iterable[Iterable[float]] = payload.get("bands", [])
    return VoiceFeatures(
        sample_rate=int(payload["sample_rate"]),
        duration_ms=int(payload["duration_ms"]),
        frame_hop_ms=int(payload.get("frame_hop_ms", HOP_MS)),
        rms=tuple(float(value) for value in payload["rms"]),
        f0=tuple(float(value) for value in payload["f0"]),
        bands=tuple(tuple(float(value) for value in row) for row in bands),
        feature_version=str(payload.get("feature_version", FEATURE_VERSION)),
    )
