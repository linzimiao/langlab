"""Deterministic four-dimension scoring baseline for speaking attempts.

The scorer compares the learner's compact features with the reference clip
using dynamic time warping. It is intentionally model-free: pitch contour,
spectral band shape, energy envelope, duration and pause statistics are enough
for a runnable MVP, but no claim is made that the scores match human ratings.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Iterable

import numpy as np

from .features import (
    FEATURE_VERSION,
    HOP_MS,
    VoiceFeatures,
    summarize,
    trim_feature_edges,
)

RUBRIC_VERSION = "speech-1.0"
MODEL_VERSION = "local-baseline-1.0"
FEEDBACK_VERSION = "feedback-1.0"
WEIGHTS = {
    "segmental": 0.35,
    "prosody": 0.25,
    "fluency": 0.20,
    "completeness": 0.20,
}
DIMENSIONS = tuple(WEIGHTS)
MAX_DTW_FRAMES = 520
LOW_CONFIDENCE = 0.45


@dataclass(frozen=True)
class DimensionScore:
    dimension: str
    score: float
    weight: float
    confidence: float
    evidence: dict[str, Any]


@dataclass(frozen=True)
class ScoringResult:
    scores: tuple[DimensionScore, ...]
    overall: float
    confidence: float
    low_confidence: bool
    word_heatmap: list[dict[str, Any]]
    compare: dict[str, Any]
    metrics: dict[str, Any]
    feedback_candidate: dict[str, Any] | None

    def as_dict(self) -> dict[str, Any]:
        return {
            "scores": [
                {
                    "dimension": item.dimension,
                    "score": item.score,
                    "weight": item.weight,
                    "confidence": item.confidence,
                    "evidence": item.evidence,
                }
                for item in self.scores
            ],
            "overall": self.overall,
            "confidence": self.confidence,
            "low_confidence": self.low_confidence,
            "word_heatmap": self.word_heatmap,
            "compare": self.compare,
            "feedback_candidate": self.feedback_candidate,
        }


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def _pearson(left: np.ndarray, right: np.ndarray) -> float:
    if left.size < 3 or right.size < 3:
        return 0.0
    left = left - left.mean()
    right = right - right.mean()
    denominator = float(np.sqrt(np.sum(left**2) * np.sum(right**2)))
    if denominator < 1e-9:
        return 0.0
    return float(np.sum(left * right) / denominator)


def _thin(features: VoiceFeatures) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    step = max(1, math.ceil(features.frames / MAX_DTW_FRAMES))
    indices = np.arange(0, features.frames, step)
    if indices.size == 0 or indices[-1] != features.frames - 1:
        indices = np.append(indices, features.frames - 1)
    rms = np.asarray(features.rms, dtype=np.float64)[indices]
    f0 = np.asarray(features.f0, dtype=np.float64)[indices]
    bands = np.asarray(features.bands, dtype=np.float64)[indices]
    return rms, f0, bands


def _band_similarity(left: np.ndarray, right: np.ndarray) -> float:
    left_norm = float(np.linalg.norm(left))
    right_norm = float(np.linalg.norm(right))
    if left_norm < 1e-9 and right_norm < 1e-9:
        return 0.5
    if left_norm < 1e-9 or right_norm < 1e-9:
        return 0.0
    return float(np.dot(left, right) / (left_norm * right_norm))


def _band_distance(left: np.ndarray, right: np.ndarray) -> float:
    return 1.0 - _band_similarity(left, right)


def _dtw(
    ref_rms: np.ndarray,
    ref_context: np.ndarray,
    user_rms: np.ndarray,
    user_context: np.ndarray,
) -> list[tuple[int, int]]:
    rows, cols = len(ref_rms), len(user_rms)
    costs = np.full((rows + 1, cols + 1), np.inf, dtype=np.float64)
    back = np.zeros((rows + 1, cols + 1), dtype=np.uint8)
    costs[0, 0] = 0.0
    for row in range(1, rows + 1):
        ref_band = ref_context[row - 1]
        ref_level = math.log(max(ref_rms[row - 1], 1e-4))
        for col in range(1, cols + 1):
            band_cost = _band_distance(ref_band, user_context[col - 1])
            level_cost = min(abs(ref_level - math.log(max(user_rms[col - 1], 1e-4))), 2.0)
            local = band_cost + 0.08 * level_cost
            diagonal = costs[row - 1, col - 1]
            up = costs[row - 1, col]
            left = costs[row, col - 1]
            best = diagonal
            pointer = 0
            if up < best:
                best = up
                pointer = 1
            if left < best:
                best = left
                pointer = 2
            costs[row, col] = local + best
            back[row, col] = pointer
    path: list[tuple[int, int]] = []
    row, col = rows, cols
    while row > 0 and col > 0:
        path.append((row - 1, col - 1))
        pointer = back[row, col]
        if pointer == 0:
            row -= 1
            col -= 1
        elif pointer == 1:
            row -= 1
        else:
            col -= 1
    path.reverse()
    return path


def _context(bands: np.ndarray) -> np.ndarray:
    """Three-frame spectral context keeps temporal transitions comparable."""

    if len(bands) == 1:
        return np.concatenate([bands[0], bands[0], bands[0]]).reshape(1, -1)
    previous = np.vstack([bands[0:1], bands[:-1]])
    following = np.vstack([bands[1:], bands[-1:]])
    return np.concatenate([previous, bands, following], axis=1)


def _score_band_similarity(similarity: float) -> float:
    return round(100.0 * _clamp((similarity - 0.35) / 0.60), 1)


def _dimension_confidence(base: float, factor: float) -> float:
    return round(_clamp(0.5 * base + 0.5 * base * factor, 0.05, 0.99), 3)


def _word_heatmap(
    path: list[tuple[int, int]],
    ref_bands: np.ndarray,
    user_bands: np.ndarray,
    words: Iterable[dict[str, Any]],
    unit_start_ms: int,
    ref_step: int,
    frame_hop_ms: int,
) -> list[dict[str, Any]]:
    ref_frames = len(ref_bands)
    per_frame = np.zeros(ref_frames, dtype=np.float64)
    counts = np.zeros(ref_frames, dtype=np.float64)
    for ref_index, user_index in path:
        per_frame[ref_index] += _band_similarity(ref_bands[ref_index], user_bands[user_index])
        counts[ref_index] += 1
    with np.errstate(invalid="ignore", divide="ignore"):
        per_frame = np.divide(per_frame, counts, out=np.zeros_like(per_frame), where=counts > 0)
    # The path is monotonic and normally covers every reference frame; fill gaps
    # with the nearest visited frame so word spans always have a value.
    visited = counts > 0
    if visited.any():
        indices = np.arange(ref_frames)
        nearest = np.interp(indices, indices[visited], per_frame[visited])
    else:
        nearest = np.zeros(ref_frames)
    heatmap: list[dict[str, Any]] = []
    for word in words:
        start_ms = int(word.get("start_ms", unit_start_ms))
        end_ms = int(word.get("end_ms", start_ms + frame_hop_ms))
        low = int(round((start_ms - unit_start_ms) / frame_hop_ms / ref_step))
        high = int(round((end_ms - unit_start_ms) / frame_hop_ms / ref_step))
        low = max(0, min(ref_frames - 1, low))
        high = max(low + 1, min(ref_frames, high))
        score = _score_band_similarity(float(np.mean(nearest[low:high]))) if ref_frames else 0.0
        heatmap.append(
            {
                "text": str(word.get("text", "")),
                "start_ms": start_ms,
                "end_ms": end_ms,
                "score": score,
            }
        )
    return heatmap


def _compare_payload(
    path: list[tuple[int, int]],
    ref_rms: np.ndarray,
    ref_f0: np.ndarray,
    user_rms: np.ndarray,
    user_f0: np.ndarray,
    points: int = 120,
) -> dict[str, Any]:
    if not path:
        return {"points": []}
    ref_len = max(row for row, _ in path) + 1
    sampled: list[dict[str, float]] = []
    cursor = 0
    for index in range(points):
        target_row = round(index * (ref_len - 1) / max(1, points - 1))
        while cursor + 1 < len(path) and path[cursor + 1][0] <= target_row:
            cursor += 1
        row, col = path[cursor]
        sampled.append(
            {
                "t": round(index / max(1, points - 1), 4),
                "ref_rms": float(ref_rms[row]),
                "user_rms": float(user_rms[col]),
                "ref_f0": float(ref_f0[row]),
                "user_f0": float(user_f0[col]),
            }
        )
    peak = max(1e-4, max(max(item["ref_rms"], item["user_rms"]) for item in sampled))
    for item in sampled:
        item["ref_rms"] = round(item["ref_rms"] / peak, 4)
        item["user_rms"] = round(item["user_rms"] / peak, 4)
        item["ref_f0"] = round(item["ref_f0"], 1)
        item["user_f0"] = round(item["user_f0"], 1)
    return {"points": sampled}


def _feedback_candidate(
    scores: list[DimensionScore],
    direction: str,
    word_heatmap: list[dict[str, Any]],
) -> dict[str, Any] | None:
    eligible = [item for item in scores if item.confidence >= 0.5]
    pool = eligible or scores
    worst = min(pool, key=lambda item: item.score)
    if worst.score >= 85:
        return None
    severity = "block" if worst.score < 50 else "warn" if worst.score < 70 else "info"
    messages = {
        "segmental": (
            "speaking.feedback.segmental.shape",
            "个别音的口型和连读还不稳定。",
            "放慢到 0.75x，只跟读开头 5 个词；听清辅音结尾后再逐步加长。",
        ),
        "prosody": (
            "speaking.feedback.prosody.stress",
            "重音位置和语调走向与参考差距较大。",
            "先听两遍参考并标出重读词；重读音节提高音量、稍微拉长，其余词弱读。",
        ),
        "fluency": (
            "speaking.feedback.fluency.pauses",
            "停顿偏多，或者语速与当前播放速度不匹配。",
            "不要逐词蹦；用一口气把语块连起来，卡住时宁可整体放慢也不要中途停。",
        ),
        "completeness": (
            "speaking.feedback.completeness.tail",
            "句尾或中间有词没说完，内容覆盖不完整。",
            "先把整句听完再开口，确保最后一个词落下后再停；必要时分两段练。",
        ),
    }
    message_key, summary, suggestion = messages[worst.dimension]
    if direction == "reverse":
        summary = f"倒放模式：{summary}"
        suggestion = f"倒放只练音段与节奏，不追求语义。{suggestion}"
    start_ms = None
    end_ms = None
    token_ref = None
    if worst.dimension in {"segmental", "completeness"} and word_heatmap:
        weakest = min(word_heatmap, key=lambda item: item.get("score", 100))
        if weakest.get("score", 100) < 75:
            start_ms = weakest.get("start_ms")
            end_ms = weakest.get("end_ms")
            token_ref = str(weakest.get("text", "")) or None
    return {
        "dimension": worst.dimension,
        "severity": severity,
        "start_ms": start_ms,
        "end_ms": end_ms,
        "token_ref": token_ref,
        "message_key": message_key,
        "params": {
            "dimension": worst.dimension,
            "score": worst.score,
            "summary": summary,
            "direction": direction,
        },
        "suggestion": suggestion,
    }


def score_features(
    reference: VoiceFeatures,
    user: VoiceFeatures,
    *,
    direction: str,
    playback_rate: float,
    words: Iterable[dict[str, Any]] = (),
    unit_start_ms: int = 0,
) -> ScoringResult:
    """Score one attempt against the reference clip."""

    if direction not in {"forward", "reverse"}:
        raise ValueError("direction must be forward or reverse")
    if not 0.25 <= playback_rate <= 2.0:
        raise ValueError("playback_rate must be between 0.25 and 2.0")
    if direction == "reverse" and playback_rate > 1.0:
        raise ValueError("reverse playback_rate must not exceed 1.0")

    user = trim_feature_edges(user)
    if reference.frames < 3 or user.frames < 1:
        raise ValueError("not enough frames to score")

    # Reverse imitation: the learner hears time-reversed speech, so reversing
    # the recorded frame order restores the forward temporal structure before
    # comparing with the same reference. This is an acoustic normalisation, not
    # a claim that reverse scores are equivalent to forward scores.
    normalized_user = user
    if direction == "reverse":
        from .features import reverse_features

        normalized_user = reverse_features(user)

    ref_rms, ref_f0, ref_bands = _thin(reference)
    user_rms, user_f0, user_bands = _thin(normalized_user)
    ref_step = max(1, math.ceil(reference.frames / MAX_DTW_FRAMES))
    ref_context = _context(ref_bands)
    user_context = _context(user_bands)
    path = _dtw(ref_rms, ref_context, user_rms, user_context)
    if not path:
        raise ValueError("alignment failed")

    similarities = np.array(
        [_band_similarity(ref_context[row], user_context[col]) for row, col in path],
        dtype=np.float64,
    )
    band_similarity = float(np.mean(similarities))
    segmental_score = _score_band_similarity(band_similarity)

    ref_summary = summarize(reference)
    user_summary = summarize(user)
    expected_seconds = max(0.2, reference.duration_ms / 1000 / playback_rate)
    duration_ratio = user.duration_ms / 1000 / expected_seconds
    rate_similarity = math.exp(-2.2 * abs(math.log(max(duration_ratio, 0.05))))
    target_syllables = max(0.1, ref_summary.syllable_rate * playback_rate)
    syllable_similarity = math.exp(
        -1.8 * abs(math.log((user_summary.syllable_rate + 0.01) / (target_syllables + 0.01)))
    )
    user_pause_rate = user_summary.pause_count / max(0.5, user.duration_ms / 10_000)
    ref_pause_rate = ref_summary.pause_count / max(0.5, reference.duration_ms / 10_000)
    pause_penalty = max(0.0, user_pause_rate - ref_pause_rate - 1.0)
    pause_similarity = math.exp(-0.8 * pause_penalty)
    pause_ratio_penalty = max(0.0, user_summary.pause_ratio - ref_summary.pause_ratio - 0.08)
    pause_similarity *= math.exp(-3.0 * pause_ratio_penalty)
    fluency_score = round(
        100.0 * (0.45 * rate_similarity + 0.30 * syllable_similarity + 0.25 * pause_similarity),
        1,
    )

    aligned_ref_f0 = np.array([ref_f0[row] for row, _ in path])
    aligned_user_f0 = np.array([user_f0[col] for _, col in path])
    voiced_pairs = (aligned_ref_f0 > 0) & (aligned_user_f0 > 0)
    voiced_overlap = int(voiced_pairs.sum())
    aligned_ref_rms = np.array([ref_rms[row] for row, _ in path])
    aligned_user_rms = np.array([user_rms[col] for _, col in path])
    stress_correlation = _pearson(np.log(aligned_ref_rms + 1e-4), np.log(aligned_user_rms + 1e-4))
    stress_similarity = (stress_correlation + 1.0) / 2.0
    if voiced_overlap >= max(8, int(0.08 * len(path))):
        ref_semitone = 12.0 * np.log2(np.maximum(aligned_ref_f0[voiced_pairs], 1.0) / 100.0)
        user_semitone = 12.0 * np.log2(np.maximum(aligned_user_f0[voiced_pairs], 1.0) / 100.0)
        contour_correlation = _pearson(ref_semitone, user_semitone)
        contour_similarity = (contour_correlation + 1.0) / 2.0
        ref_std = float(np.std(ref_semitone))
        user_std = float(np.std(user_semitone))
        std_similarity = math.exp(-abs(math.log((user_std + 1.0) / (ref_std + 1.0))))
        prosody_score = round(
            100.0 * (0.55 * contour_similarity + 0.25 * stress_similarity + 0.20 * std_similarity),
            1,
        )
    else:
        contour_correlation = 0.0
        contour_similarity = 0.0
        std_similarity = 0.0
        prosody_score = round(100.0 * (0.55 * stress_similarity + 0.25 * 0.2), 1)

    expected_voiced = max(0.15, ref_summary.voiced_ratio * expected_seconds)
    actual_voiced = max(0.0, user_summary.voiced_ratio * user.duration_ms / 1000)
    voiced_coverage = _clamp(actual_voiced / expected_voiced)
    completeness_score = round(100.0 * (voiced_coverage**0.8), 1)

    p90 = float(user_summary.energy_peak)
    p20 = float(np.percentile(np.asarray(user.rms), 20)) if user.frames else 0.0
    snr_db = 20.0 * math.log10(max(p90, 1e-4) / max(p20, 1e-4))
    duration_confidence = _clamp(user.duration_ms / 1200.0)
    voiced_confidence = _clamp(voiced_overlap / 60.0)
    snr_confidence = _clamp((snr_db - 6.0) / 18.0)
    f0_confidence = _clamp(voiced_overlap / max(12.0, 0.12 * len(path)))
    alignment_confidence = _clamp((band_similarity - 0.3) / 0.7)
    confidence = round(
        _clamp(
            0.25 * duration_confidence
            + 0.20 * voiced_confidence
            + 0.20 * snr_confidence
            + 0.20 * f0_confidence
            + 0.15 * alignment_confidence,
            0.05,
            0.99,
        ),
        3,
    )
    if user.frames < 30 or p90 < 0.005:
        confidence = min(confidence, 0.3)
        snr_confidence = min(snr_confidence, 0.2)

    scores = [
        DimensionScore(
            dimension="segmental",
            score=segmental_score,
            weight=WEIGHTS["segmental"],
            confidence=_dimension_confidence(confidence, alignment_confidence),
            evidence={
                "band_similarity": round(band_similarity, 3),
                "mean_band_distance": round(1.0 - band_similarity, 3),
            },
        ),
        DimensionScore(
            dimension="prosody",
            score=prosody_score,
            weight=WEIGHTS["prosody"],
            confidence=_dimension_confidence(confidence, f0_confidence),
            evidence={
                "f0_contour_correlation": round(contour_correlation, 3),
                "contour_similarity": round(contour_similarity, 3),
                "stress_correlation": round(stress_correlation, 3),
                "voiced_overlap_frames": voiced_overlap,
                "f0_std_ratio_similarity": round(std_similarity, 3),
            },
        ),
        DimensionScore(
            dimension="fluency",
            score=fluency_score,
            weight=WEIGHTS["fluency"],
            confidence=_dimension_confidence(confidence, duration_confidence),
            evidence={
                "duration_ratio": round(duration_ratio, 3),
                "rate_similarity": round(rate_similarity, 3),
                "syllable_similarity": round(syllable_similarity, 3),
                "pause_similarity": round(pause_similarity, 3),
                "user_syllable_rate": round(user_summary.syllable_rate, 2),
                "reference_syllable_rate": round(ref_summary.syllable_rate, 2),
            },
        ),
        DimensionScore(
            dimension="completeness",
            score=completeness_score,
            weight=WEIGHTS["completeness"],
            confidence=_dimension_confidence(confidence, voiced_confidence),
            evidence={
                "voiced_coverage": round(voiced_coverage, 3),
                "expected_voiced_seconds": round(expected_voiced, 3),
                "actual_voiced_seconds": round(actual_voiced, 3),
            },
        ),
    ]
    overall = round(sum(item.score * item.weight for item in scores), 1)
    # Fluency alone must not hide missing content: scale the aggregate by
    # completeness and cap it when the spectral content barely matches.
    overall = round(overall * (0.65 + 0.35 * completeness_score / 100.0), 1)
    if segmental_score < 60.0:
        overall = min(overall, round(40.0 + 0.35 * segmental_score, 1))
    heatmap = _word_heatmap(
        path,
        ref_bands,
        user_bands,
        words,
        unit_start_ms,
        ref_step,
        HOP_MS,
    )
    compare = _compare_payload(path, ref_rms, ref_f0, user_rms, user_f0)
    candidate = _feedback_candidate(scores, direction, heatmap)
    metrics = {
        "reference_frames": reference.frames,
        "user_frames": user.frames,
        "dtw_frames": [len(ref_rms), len(user_rms)],
        "duration_ms": user.duration_ms,
        "expected_duration_ms": round(expected_seconds * 1000),
        "snr_db": round(snr_db, 1),
        "feature_version": FEATURE_VERSION,
        "rubric_version": RUBRIC_VERSION,
        "model_version": MODEL_VERSION,
    }
    return ScoringResult(
        scores=tuple(scores),
        overall=overall,
        confidence=confidence,
        low_confidence=confidence < LOW_CONFIDENCE,
        word_heatmap=heatmap,
        compare=compare,
        metrics=metrics,
        feedback_candidate=candidate,
    )
