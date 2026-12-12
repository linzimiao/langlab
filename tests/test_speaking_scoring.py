"""Feature extraction and scoring baseline tests (no database)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from api.domains.speaking import features, scoring

WAV = "web/public/media/demo/seg01/seg01_16k_mono.wav"

pytestmark = pytest.mark.skipif(
    not Path(WAV).exists(),
    reason=(
        "demo wav absent (media is not committed); scoring baseline needs the "
        "local seg01_16k_mono.wav fixture"
    ),
)


def _reference() -> features.VoiceFeatures:
    return features.extract_features_from_wav(WAV, 66, 2560)


def _silence(duration_ms: int = 900) -> features.VoiceFeatures:
    frames = duration_ms // features.HOP_MS
    return features.VoiceFeatures(
        sample_rate=features.SAMPLE_RATE,
        duration_ms=duration_ms,
        frame_hop_ms=features.HOP_MS,
        rms=(0.0,) * frames,
        f0=(0.0,) * frames,
        bands=tuple((0.0,) * 16 for _ in range(frames)),
    )


def _slice(source: features.VoiceFeatures, ratio: float) -> features.VoiceFeatures:
    count = max(1, int(round(source.frames * ratio)))
    return replace(
        source,
        duration_ms=max(features.MIN_DURATION_MS, count * source.frame_hop_ms),
        rms=source.rms[:count],
        f0=source.f0[:count],
        bands=source.bands[:count],
    )


def test_extract_tone_features_and_roundtrip():
    rate = features.SAMPLE_RATE
    seconds = 1.2
    time = np.arange(int(rate * seconds), dtype=np.float32) / rate
    envelope = np.minimum(1.0, np.minimum(time / 0.05, (seconds - time) / 0.05))
    tone = (0.3 * np.sin(2 * np.pi * 220.0 * time) * envelope).astype(np.float32)
    padded = np.concatenate([np.zeros(int(0.15 * rate), np.float32), tone, np.zeros(int(0.15 * rate), np.float32)])

    extracted = features.extract_features(padded, rate)
    assert extracted.frames > 100
    assert extracted.duration_ms == 1500
    voiced = [value for value in extracted.f0 if value > 0]
    assert voiced and abs(float(np.median(voiced)) - 220.0) < 8.0
    assert all(abs(sum(frame) - 1.0) < 0.02 for frame in extracted.bands if sum(frame) > 0)
    assert features.summarize(extracted).voiced_ratio > 0.5

    trimmed = features.trim_feature_edges(extracted)
    assert trimmed.frames < extracted.frames
    assert trimmed.duration_ms < extracted.duration_ms

    payload = extracted.to_dict()
    restored = features.features_from_payload(payload)
    assert restored.frames == extracted.frames
    assert restored.duration_ms == extracted.duration_ms
    assert restored.feature_version == features.FEATURE_VERSION


def test_reverse_features_reverse_frame_order():
    source = _reference()
    reversed_features = features.reverse_features(source)
    assert reversed_features.frames == source.frames
    assert reversed_features.rms == tuple(reversed(source.rms))
    assert reversed_features.bands[0] == source.bands[-1]


def test_scoring_separates_exact_degraded_and_silent():
    reference = _reference()
    exact = scoring.score_features(reference, reference, direction="forward", playback_rate=1.0)
    truncated = scoring.score_features(
        reference, _slice(reference, 0.7), direction="forward", playback_rate=1.0
    )
    silent = scoring.score_features(
        reference, _silence(), direction="forward", playback_rate=1.0
    )

    assert exact.overall >= 95.0
    assert exact.confidence > 0.7
    assert truncated.overall < exact.overall - 10.0
    assert silent.overall < 40.0
    assert silent.low_confidence is True
    assert silent.confidence <= 0.3
    assert exact.overall > truncated.overall > silent.overall


def test_reverse_scoring_normalises_frame_order():
    reference = _reference()
    forward = scoring.score_features(reference, reference, direction="forward", playback_rate=1.0)
    reversed_user = features.reverse_features(reference)
    reverse = scoring.score_features(reference, reversed_user, direction="reverse", playback_rate=1.0)
    assert abs(reverse.overall - forward.overall) <= 3.0


def test_pitch_damage_releases_one_feedback_point():
    reference = _reference()
    damaged = replace(
        reference,
        f0=tuple(0.0 if index % 2 else value for index, value in enumerate(reference.f0)),
    )
    result = scoring.score_features(reference, damaged, direction="forward", playback_rate=1.0)
    assert result.low_confidence is False
    assert result.feedback_candidate is not None
    candidate = result.feedback_candidate
    assert candidate["dimension"] in {"prosody", "segmental", "fluency", "completeness"}
    assert candidate["message_key"].startswith("speaking.feedback.")
    assert candidate["suggestion"]


def test_feedback_cadence_schedule():
    from api.domains.speaking import service

    assert service._next_feedback_in(1, True) == 0
    assert service._next_feedback_in(2, False) == 3
    assert service._next_feedback_in(4, False) == 1
    assert service._next_feedback_in(5, True) == 0


def test_scoring_rejects_unknown_direction():
    reference = _reference()
    with pytest.raises(ValueError):
        scoring.score_features(reference, reference, direction="sideways", playback_rate=1.0)
