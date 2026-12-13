#!/usr/bin/env python3
"""Build the 23:55 full-interview revision from the 剪映 AI subtitle pair.

Inputs:
  data/seed/master_en.srt          657 English cues (剪映 auto ASR, unverified)
  data/seed/master_zh.srt          657 Chinese cues (剪映 machine translation)
  data/seed/full_draft_words.json  v1 ASR words (real word timestamps)
  data/seed/seg01_verbatim_words.json
                                   66 human-corrected cues used as an overlay
  web/public/media/demo/full_draft/ original MP3 / screen recording / poster

The v1 segment is never modified in place: v2 is a new segment with new
utterance / word-occurrence ids, so research events that reference v1 keep
their original targets. The 657 cue pairs are grouped onto the 208
study-sentence windows of v1; sentence boundaries are chosen at real subtitle
cue boundaries. Word timings come from word-level ASR of the same audio,
aligned to the subtitle token stream; words without an ASR anchor are
interpolated inside their cue and are marked ``timing_source=cue_interpolated``.

Provenance: every text row is 剪映 AI output (automatic recognition + machine
translation) and is stored with ``verification=unverified``. The 66-cue
human-corrected slice is embedded in the derived alignment artefact as a
``human_corrections`` overlay; it does not change the two language masters.
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

ROOT = Path(__file__).resolve().parents[1]
for _path in (str(ROOT), str(ROOT / "db")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from db.seed_core import display, normalize, sha256_file, uid  # noqa: E402
from db.seed_lexicon import ensure_word  # noqa: E402
from db.seed_versioning import ensure_subtitle_version  # noqa: E402

from db import seed_listening  # noqa: E402

DATA = ROOT / "data" / "seed"
PUBLIC = ROOT / "web" / "public"
DSN = os.environ.get("DATABASE_URL", "postgresql:///langlab")

V1_SEGMENT_ID = uid("segment", "full-draft")
V1_CONTENT_ITEM_ID = uid("content-item", "full-draft")
SEGMENT_ID = uid("segment", "full-interview-official-v2")
CONTENT_ITEM_ID = uid("content-item", "full-interview-official-v2")
VIDEO_ID = uid("video", "seg01")
REVISION = "v2-jianying-ai-srt-2026-12-12"
SEGMENT_LABEL = "完整版 · 剪映 AI 字幕 v2（自动识别 + 机翻）"
SOURCE = "jianying_ai_subtitles"
VERIFICATION = "unverified"
MEDIA_DIR = PUBLIC / "media/demo/full_draft"
MEDIA = {
    "video": "/media/demo/full_draft/full_interview_1080p.mp4",
    "audio": "/media/demo/full_draft/full_interview_audio.mp3",
    "poster": "/media/demo/full_draft/full_interview_poster.jpg",
}

SRT_EN = DATA / "master_en.srt"
SRT_ZH = DATA / "master_zh.srt"
ALIGNMENT_JSON = DATA / "full_master_alignment.json"
HUMAN_SOURCE = DATA / "seg01_verbatim_words.json"

CUE_RE = re.compile(
    r"(\d+):(\d+):(\d+),(\d+) --> (\d+):(\d+):(\d+),(\d+)"
)


def parse_srt(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8-sig")
    blocks = re.split(r"\r?\n\r?\n", text.strip())
    cues = []
    for block in blocks:
        lines = block.splitlines()
        if len(lines) < 3:
            raise SystemExit(f"bad subtitle block in {path}: {block[:80]!r}")
        match = CUE_RE.fullmatch(lines[1].strip())
        if match is None:
            raise SystemExit(f"bad subtitle timing in {path}: {lines[1]!r}")
        parts = [int(value) for value in match.groups()]
        start = parts[0] * 3600 + parts[1] * 60 + parts[2] + parts[3] / 1000
        end = parts[4] * 3600 + parts[5] * 60 + parts[6] + parts[7] / 1000
        cues.append({"start": start, "end": end, "text": "\n".join(lines[2:]).strip()})
    return cues


def choose_boundaries(cues: list[dict], old_bounds: list[float], groups: int) -> list[int]:
    """Pick cue gap boundaries nearest to the v1 sentence boundaries.

    Returns the last cue index of every group; exactly ``groups`` entries with
    the final entry fixed to ``len(cues) - 1``.
    """
    cue_count = len(cues)
    if groups < 1 or groups > cue_count:
        raise SystemExit(f"cannot split {cue_count} cues into {groups} groups")
    if len(old_bounds) != groups - 1:
        raise SystemExit("old boundary count does not match group count")

    inf = float("inf")
    splits = groups - 1
    # dp[k][j]: best cost placing split k at cue j (0-based).
    dp = [[inf] * cue_count for _ in range(splits)]
    parent = [[-1] * cue_count for _ in range(splits)]
    for j in range(cue_count):
        dp[0][j] = abs(cues[j]["end"] - old_bounds[0])
    for k in range(1, splits):
        best = inf
        best_index = -1
        for j in range(cue_count):
            if j > 0 and dp[k - 1][j - 1] < best:
                best = dp[k - 1][j - 1]
                best_index = j - 1
            if best < inf:
                dp[k][j] = best + abs(cues[j]["end"] - old_bounds[k])
                parent[k][j] = best_index
    last = splits - 1
    # The last group needs at least one cue; earlier groups need one each.
    candidates = [j for j in range(splits - 1, cue_count - 1) if dp[last][j] < inf]
    if not candidates:
        raise SystemExit("no feasible subtitle split")
    end = min(candidates, key=lambda j: dp[last][j])
    chosen = [0] * splits
    chosen[last] = end
    for k in range(last, 0, -1):
        chosen[k - 1] = parent[k][chosen[k]]
    result = chosen + [cue_count - 1]
    for index in range(1, len(result)):
        if result[index] <= result[index - 1]:
            raise SystemExit("subtitle groups are not increasing")
    return result


def group_cues(cues: list[dict], boundaries: list[int]) -> list[list[dict]]:
    groups = []
    start = 0
    for end in boundaries:
        groups.append(cues[start : end + 1])
        start = end + 1
    return groups


def join_zh(parts: list[str]) -> str:
    out = ""
    for part in parts:
        part = part.strip()
        if not part:
            continue
        if out and out[-1].isascii() and out[-1].isalnum() and part[0].isascii() and part[0].isalnum():
            out += " "
        out += part
    return out


def human_correction_overlay() -> dict:
    payload = json.loads(HUMAN_SOURCE.read_text(encoding="utf-8"))
    cues = payload["cues"]
    if (
        len(cues) != 66
        or len(payload["words"]) != 701
        or len(payload["corrections"]) != 10
        or len(payload["uncertain"]) != 3
    ):
        raise SystemExit("unexpected seg01 human-correction baseline")
    return {
        "verification": "human_corrected",
        "segment": payload["segment"],
        "cue_count": len(cues),
        "word_count": len(payload["words"]),
        "corrections": payload["corrections"],
        "uncertain_spans": payload["uncertain"],
        "cues": [
            {
                "id": cue["id"],
                "start": cue["start"],
                "end": cue["end"],
                "speaker": cue["speaker"],
                "text": cue["text"],
            }
            for cue in cues
        ],
        "word_timestamps": "data/seed/seg01_verbatim_words.json",
    }


def align_words(
    cues: list[dict], old_words: list[dict]
) -> tuple[list[dict], Counter]:
    """Align subtitle tokens to v1 ASR words and return timed subtitle words."""
    new_words: list[dict] = []
    for cue_index, cue in enumerate(cues):
        for surface in cue["text"].split():
            new_words.append(
                {
                    "surface": surface,
                    "cue": cue_index,
                    "cue_start": cue["start"],
                    "cue_end": cue["end"],
                }
            )
    matcher = difflib.SequenceMatcher(
        None,
        [normalize(word["w"]) for word in old_words],
        [normalize(word["surface"]) for word in new_words],
        autojunk=False,
    )
    matched: dict[int, int] = {}
    for block in matcher.get_matching_blocks():
        for offset in range(block.size):
            matched[block.b + offset] = block.a + offset

    stats = Counter(matched=len(matched), interpolated=0)
    by_cue: dict[int, list[int]] = {}
    for index, word in enumerate(new_words):
        by_cue.setdefault(word["cue"], []).append(index)

    for indices in by_cue.values():
        cue_start = new_words[indices[0]]["cue_start"]
        cue_end = new_words[indices[-1]]["cue_end"]
        anchors = [i for i in indices if i in matched]
        points: list[tuple[int, float, float]] = [(-1, cue_start, cue_start)]
        for index in anchors:
            old = old_words[matched[index]]
            start = min(max(float(old["start"]), cue_start), max(cue_start, cue_end - 0.02))
            end = min(max(float(old["end"]), start + 0.02), cue_end)
            points.append((index, start, end))
            new_words[index].update(
                start=start,
                end=end,
                confidence=float(old.get("prob") or 0.9),
                timing_source="asr_match",
            )
        points.append((len(new_words), cue_end, cue_end))
        for left, right in zip(points, points[1:], strict=False):
            gap = [i for i in indices if left[0] < i < right[0]]
            if not gap:
                continue
            span_start = left[2]
            span_end = right[1]
            weights = [max(1, len(new_words[i]["surface"])) for i in gap]
            total = sum(weights)
            cursor = span_start
            for index, weight in zip(gap, weights, strict=True):
                share = (span_end - span_start) * weight / total
                start = cursor
                end = min(cue_end, max(start + 0.01, cursor + share))
                new_words[index].update(
                    start=start,
                    end=end,
                    confidence=0.45,
                    timing_source="cue_interpolated",
                )
                stats["interpolated"] += 1
                cursor = end

    # Enforce a strictly increasing, cue-bounded timeline in integer milliseconds.
    for indices in by_cue.values():
        cue_start = int(round(float(new_words[indices[0]]["cue_start"]) * 1000))
        cue_end = int(round(float(new_words[indices[-1]]["cue_end"]) * 1000))
        previous_end = cue_start
        total = len(indices)
        for position, index in enumerate(indices):
            word = new_words[index]
            remaining = total - position - 1
            ceil = cue_end - remaining
            start = max(int(round(float(word["start"]) * 1000)), previous_end)
            end = max(int(round(float(word["end"]) * 1000)), start + 1)
            if end > ceil:
                end = ceil
            if end <= start:
                start = max(cue_start, ceil - 1)
                end = start + 1
            word["start"] = start / 1000
            word["end"] = end / 1000
            previous_end = end
    return new_words, stats


def build_preview_payload() -> dict:
    payload = json.loads((DATA / "full_draft_preview.json").read_text(encoding="utf-8"))
    payload["title"] = "完整版 v2：好销售、购买心理与销售管理（剪映 AI 双语字幕）"
    payload["summary"] = (
        "这是 23:55 完整访谈的剪映 AI 中英双语字幕版。Nick White 从“好销售员的三个特质”讲起："
        "承诺、勇气、扛住痛苦；随后谈到中国销售团队的跟进节奏、价值型报价与降低买方风险；"
        "再延伸到互联网如何改变销售、情感购买与逻辑证明、东西方商业文化的差异；"
        "最后落到销售员的通病，以及销售经理从“看报表的监工”转向“场边教练”和“造星者”。"
        "英文文本来自剪映自动识别，中文为机器翻译，均未经人工认证；"
        "词级时间由同音频 ASR 对齐，未能锚定的词在 cue 内插值并标记为不确定；"
        "前 224.6 秒的 66 句人工修正作为独立片段保留；旧 ASR 草稿保留为历史版本。"
    )
    payload["version"] = "v2"
    payload["status"] = "published"
    payload["source"] = "llm"
    return payload


def upsert(cur, table: str, row_id: UUID, cols: dict) -> None:
    names = ["id", *cols]
    values = [row_id, *[Jsonb(v) if isinstance(v, dict) else v for v in cols.values()]]
    assignments = ", ".join(f"{name} = EXCLUDED.{name}" for name in cols)
    cur.execute(
        f"INSERT INTO {table} ({', '.join(names)}) "
        f"VALUES ({', '.join(['%s'] * len(names))}) "
        f"ON CONFLICT (id) DO UPDATE SET {assignments}",
        values,
    )


def sync_subtitle(cur, version_id, source_path: str, metadata: dict) -> None:
    """Converge legacy rows on the renamed master and provenance flags."""
    cur.execute(
        """
        UPDATE public.subtitle_versions
        SET source_path = %s, is_authoritative = false,
            metadata = metadata || %s
        WHERE id = %s
        """,
        (source_path, Jsonb(metadata), version_id),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", default=DSN)
    args = parser.parse_args()
    dsn = args.database_url.replace("postgresql+psycopg://", "postgresql://", 1)

    en_cues = parse_srt(SRT_EN)
    zh_cues = parse_srt(SRT_ZH)
    if len(en_cues) != 657 or len(zh_cues) != 657:
        raise SystemExit(f"expected 657 x en/zh cues, got {len(en_cues)}/{len(zh_cues)}")
    overlay = human_correction_overlay()

    with psycopg.connect(dsn) as conn:
        conn.execute("SET TIME ZONE 'UTC'")
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT u.idx, u.start_seconds, u.end_seconds, sp.label
                FROM utterances u JOIN speakers sp ON sp.id = u.speaker_id
                WHERE u.segment_id = %s ORDER BY u.idx
                """,
                (str(V1_SEGMENT_ID),),
            )
            old_utts = cur.fetchall()
        if len(old_utts) != 208:
            raise SystemExit(f"expected 208 v1 sentences, got {len(old_utts)}")

        old_source = json.loads((DATA / "full_draft_words.json").read_text(encoding="utf-8"))
        old_words = old_source["words"]
        if len(old_words) != 4379:
            raise SystemExit(f"expected 4379 v1 words, got {len(old_words)}")

        boundaries = choose_boundaries(en_cues, [float(row[2]) for row in old_utts[:-1]], 208)
        groups_en = group_cues(en_cues, boundaries)
        groups_zh = group_cues(zh_cues, boundaries)
        new_words, timing_stats = align_words(en_cues, old_words)
        if len(new_words) != 4455:
            raise SystemExit(f"expected 4455 subtitle words, got {len(new_words)}")

        # Per-sentence word slices follow the cue -> sentence grouping.
        words_by_sentence: list[list[dict]] = [[] for _ in range(208)]
        cue_index_sentence: list[int] = []
        for sentence_index, group in enumerate(groups_en):
            cue_index_sentence.extend([sentence_index] * len(group))
        for word in new_words:
            words_by_sentence[cue_index_sentence[word["cue"]]].append(word)

        sentence_texts = [
            " ".join(cue["text"].strip() for cue in group) for group in groups_en
        ]
        sentence_zh = [join_zh([cue["text"] for cue in group]) for group in groups_zh]
        for sentence_index, text in enumerate(sentence_texts):
            if not text:
                raise SystemExit(f"empty sentence text at {sentence_index + 1}")
            surfaces = [word["surface"] for word in words_by_sentence[sentence_index]]
            if text.split() != surfaces:
                raise SystemExit(f"sentence {sentence_index + 1} token mismatch")

        # Persist the deterministic alignment artefact for review / reuse.
        word_rows = []
        for word in new_words:
            word_rows.append(
                {
                    "w": word["surface"],
                    "start": word["start"],
                    "end": word["end"],
                    "prob": round(word["confidence"], 4),
                    "timing_source": word["timing_source"],
                    "cue": word["cue"],
                    "sentence": cue_index_sentence[word["cue"]] + 1,
                }
            )
        sentence_rows = []
        for index, group in enumerate(groups_en):
            sentence_rows.append(
                {
                    "idx": index + 1,
                    "start": round(group[0]["start"], 3),
                    "end": round(group[-1]["end"], 3),
                    "text": sentence_texts[index],
                    "translation_zh": sentence_zh[index],
                    "source_cues": len(group),
                }
            )
        ALIGNMENT_JSON.write_text(
            json.dumps(
                {
                    "revision": REVISION,
                    "source": SOURCE,
                    "verification": VERIFICATION,
                    "provenance": {
                        "english_master": "data/seed/master_en.srt",
                        "chinese_master": "data/seed/master_zh.srt",
                        "generator": "db/seed_full_ai_subtitles.py",
                        "asr_alignment_source": "data/seed/full_draft_words.json",
                    },
                    "source_cues": 657,
                    "human_corrections": overlay,
                    "sentences": sentence_rows,
                    "words": word_rows,
                    "timing_stats": dict(timing_stats),
                },
                ensure_ascii=False,
                indent=1,
            )
            + "\n",
            encoding="utf-8",
        )

        speaker_ids = {
            "Ksenia": uid("speaker", "full-interview-official-v2:ksenia"),
            "Nick": uid("speaker", "full-interview-official-v2:nick"),
        }
        utterance_ids = {
            index + 1: uid("utterance", f"full-interview-official-v2:{index + 1:03d}")
            for index in range(208)
        }
        occurrence_ids = [
            uid("occurrence", f"full-interview-official-v2:{index:04d}")
            for index in range(len(new_words))
        ]

        # Lemma / word-form identities for the new occurrence stream.
        lexical_groups: dict[str, dict] = {}
        for word in new_words:
            key = normalize(word["surface"])
            if not key:
                raise SystemExit(f"unexpected empty token: {word['surface']!r}")
            group = lexical_groups.setdefault(
                key,
                {"normalized": key, "display_form": display(word["surface"]), "count": 0, "first": word["start"]},
            )
            group["count"] += 1

        preview_payload = build_preview_payload()

        with conn.cursor() as cur:
            has_lexicon = cur.execute(
                "SELECT to_regclass('core.lemmas') IS NOT NULL"
            ).fetchone()[0]
            word_forms: dict[str, UUID] = {}
            word_ids: dict[str, UUID] = {
                key: uid("word", f"jianying-ai-v2:{key}") for key in lexical_groups
            }
            if has_lexicon:
                for key, group in lexical_groups.items():
                    word_id, _lemma_id, form_id = ensure_word(
                        cur,
                        language="en",
                        normalized=group["normalized"],
                        lemma=group["normalized"],
                        display_form=group["display_form"],
                        frequency=group["count"],
                        metadata={
                            "first_occurrence_seconds": group["first"],
                            "source": SOURCE,
                            "revision": REVISION,
                        },
                        rule_set_version="jianying-ai-v2",
                    )
                    word_ids[key] = word_id
                    word_forms[key] = form_id

            upsert(
                cur,
                "segments",
                SEGMENT_ID,
                {
                    "video_source_id": VIDEO_ID,
                    "idx": 3,
                    "start_seconds": 0.0,
                    "end_seconds": 1435.899,
                    "title": "好销售员、销售变化与销售管理（完整版 · 剪映 AI 字幕）",
                    "summary": (
                        "23:55 完整访谈剪映 AI 中英字幕版：从好销售员的承诺、勇气与抗压能力，"
                        "到中国团队的跟进与价值报价、购买心理与东西方商业文化，"
                        "再到销售经理从“看报表”转向“做教练”。英文为自动识别、中文为机翻，均未人工认证。"
                    ),
                    "status": "active",
                    "metadata": {
                        "draft": False,
                        "is_default": True,
                        "demo": False,
                        "segment_label": SEGMENT_LABEL,
                        "revision": REVISION,
                        "revision_kind": "jianying_ai_subtitles",
                        "verification": VERIFICATION,
                        "supersedes_segment_id": str(V1_SEGMENT_ID),
                        "review_note": (
                            "剪映 AI 自动识别 657 条 + 机翻中文；尚未人工认证；"
                            "前 224.6 秒 66 句人工修正作为独立片段保留"
                        ),
                        "source_audio": "original mp3 192 kbps stereo",
                        "coverage": {
                            "first_start": 0.0,
                            "last_end": en_cues[-1]["end"],
                            "duration": 1435.899,
                            "ratio": round(en_cues[-1]["end"] / 1435.899, 4),
                        },
                        "qc": {
                            "sentences": 208,
                            "source_cues": 657,
                            "words": len(new_words),
                            "asr_matched_words": timing_stats["matched"],
                            "interpolated_words": timing_stats["interpolated"],
                            "human_corrected_cues": overlay["cue_count"],
                        },
                        "transcript": {
                            "source": SOURCE,
                            "verification": VERIFICATION,
                            "cues": 657,
                            "languages": ["en", "zh"],
                            "revision": REVISION,
                        },
                    },
                    "deleted_at": None,
                },
            )

            speaker_meta = {
                "Ksenia": ("Ksenia", "host", "#D97757"),
                "Nick": ("Nick White", "guest", "#3B82F6"),
            }
            for label, (name, role, color) in speaker_meta.items():
                upsert(
                    cur,
                    "speakers",
                    speaker_ids[label],
                    {
                        "segment_id": SEGMENT_ID,
                        "label": label,
                        "display_name": name,
                        "role": role,
                        "color": color,
                        "metadata": {
                            "source": "剪映 AI 字幕说话人归属（推断）",
                            "verification": VERIFICATION,
                            "revision": REVISION,
                        },
                    },
                )

            # Subtitle versions: English master + machine-translated Chinese.
            human_corrections_meta = {
                "cues": overlay["cue_count"],
                "words": overlay["word_count"],
                "corrections": len(overlay["corrections"]),
                "uncertain_spans": len(overlay["uncertain_spans"]),
                "scope_seconds": [0.0, 224.6],
            }
            en_subtitle_id, _ = ensure_subtitle_version(
                conn,
                video_source_id=str(VIDEO_ID),
                segment_id=str(SEGMENT_ID),
                kind="verbatim",
                language="en",
                format="srt",
                source_path="data/seed/master_en.srt",
                content=SRT_EN.read_text(encoding="utf-8"),
                content_sha256=hashlib.sha256(SRT_EN.read_bytes()).hexdigest(),
                cue_count=657,
                word_count=len(new_words),
                is_authoritative=False,
                metadata={
                    "revision": REVISION,
                    "source": SOURCE,
                    "verification": VERIFICATION,
                    "language": "en",
                    "translation": "data/seed/master_zh.srt",
                    "translation_verification": VERIFICATION,
                    "human_corrections": human_corrections_meta,
                },
            )
            sync_subtitle(
                cur,
                en_subtitle_id,
                "data/seed/master_en.srt",
                {
                    "revision": REVISION,
                    "source": SOURCE,
                    "verification": VERIFICATION,
                    "language": "en",
                    "translation": "data/seed/master_zh.srt",
                    "translation_verification": VERIFICATION,
                    "human_corrections": human_corrections_meta,
                },
            )
            zh_subtitle_id, _ = ensure_subtitle_version(
                conn,
                video_source_id=str(VIDEO_ID),
                segment_id=str(SEGMENT_ID),
                kind="translated",
                language="zh",
                format="srt",
                source_path="data/seed/master_zh.srt",
                content=SRT_ZH.read_text(encoding="utf-8"),
                content_sha256=hashlib.sha256(SRT_ZH.read_bytes()).hexdigest(),
                cue_count=657,
                word_count=0,
                is_authoritative=False,
                metadata={
                    "revision": REVISION,
                    "source": SOURCE,
                    "verification": VERIFICATION,
                    "translation_verification": VERIFICATION,
                    "language": "zh",
                    "machine_translated": True,
                    "translated_from": "data/seed/master_en.srt",
                },
            )
            sync_subtitle(
                cur,
                zh_subtitle_id,
                "data/seed/master_zh.srt",
                {
                    "revision": REVISION,
                    "source": SOURCE,
                    "verification": VERIFICATION,
                    "translation_verification": VERIFICATION,
                    "language": "zh",
                    "machine_translated": True,
                },
            )

            # Utterances + words.
            global_word_index = 0
            for sentence_index in range(208):
                utterance_id = utterance_ids[sentence_index + 1]
                group = groups_en[sentence_index]
                sentence_words = words_by_sentence[sentence_index]
                start = round(group[0]["start"], 3)
                end = round(group[-1]["end"], 3)
                speaker = old_utts[sentence_index][3]
                confidence = sum(word["confidence"] for word in sentence_words) / len(sentence_words)
                upsert(
                    cur,
                    "utterances",
                    utterance_id,
                    {
                        "segment_id": SEGMENT_ID,
                        "idx": sentence_index + 1,
                        "speaker_id": speaker_ids[speaker],
                        "start_seconds": start,
                        "end_seconds": end,
                        "text": sentence_texts[sentence_index],
                        "word_count": len(sentence_words),
                        "confidence_avg": round(confidence, 4),
                        "is_uncertain": False,
                        "subtitle_version_id": en_subtitle_id,
                        "metadata": {
                            "source": SOURCE,
                            "verification": VERIFICATION,
                            "revision": REVISION,
                            "source_cues": f"{group[0]['start']:.3f}-{group[-1]['end']:.3f}",
                            "cue_count": len(group),
                            "translation_zh": sentence_zh[sentence_index],
                            "translation_verification": VERIFICATION,
                            "draft": False,
                        },
                    },
                )

                for word in sentence_words:
                    key = normalize(word["surface"])
                    cols = {
                        "word_id": word_ids[key],
                        "segment_id": SEGMENT_ID,
                        "utterance_id": utterance_id,
                        "speaker_id": speaker_ids[speaker],
                        "idx": global_word_index,
                        "start_seconds": word["start"],
                        "end_seconds": word["end"],
                        "surface": word["surface"],
                        "confidence": round(word["confidence"], 4),
                        "is_uncertain": word["timing_source"] == "cue_interpolated",
                        "correction_note": None,
                        "uncertainty_note": (
                            "word timing interpolated inside subtitle cue"
                            if word["timing_source"] == "cue_interpolated"
                            else None
                        ),
                    }
                    if has_lexicon:
                        cols["word_form_id"] = word_forms[key]
                    upsert(cur, "word_occurrences", occurrence_ids[global_word_index], cols)
                    global_word_index += 1

            # Media assets.
            def add_asset(asset_id, path: Path, root: Path, asset_type, mime, extra=None):
                if not path.exists():
                    raise FileNotFoundError(path)
                key = str(path.relative_to(root))
                meta = {"original_path": str(path), "role": asset_type, "revision": REVISION}
                meta.update(extra or {})
                upsert(
                    cur,
                    "media_assets",
                    asset_id,
                    {
                        "video_source_id": VIDEO_ID,
                        "segment_id": SEGMENT_ID,
                        "asset_type": asset_type,
                        "storage_backend": "local",
                        "storage_root": str(root),
                        "object_key": key,
                        "uri": f"local://{key}",
                        "sha256": sha256_file(path),
                        "bytes": path.stat().st_size,
                        "mime_type": mime,
                        "width": (extra or {}).get("width"),
                        "height": (extra or {}).get("height"),
                        "duration_seconds": (extra or {}).get("duration_seconds"),
                        "metadata": meta,
                        "deleted_at": None,
                    },
                )

            add_asset(
                uid("asset", "official-v2:video"),
                MEDIA_DIR / "full_interview_1080p.mp4",
                PUBLIC,
                "video",
                "video/mp4",
                {
                    "width": 1620,
                    "height": 1080,
                    "duration_seconds": 1435.856,
                    "burned_in_subtitles": True,
                    "note": "real screen recording exported from 剪映; probe reports 1620x1080",
                },
            )
            add_asset(
                uid("asset", "official-v2:audio"),
                MEDIA_DIR / "full_interview_audio.mp3",
                PUBLIC,
                "audio",
                "audio/mpeg",
                {"codec": "MP3", "bitrate": "192k", "sample_rate": 44100, "channels": 2, "duration_seconds": 1435.899},
            )
            add_asset(
                uid("asset", "official-v2:poster"),
                MEDIA_DIR / "full_interview_poster.jpg",
                PUBLIC,
                "image",
                "image/jpeg",
                {"width": 1280, "height": 720},
            )
            add_asset(
                uid("asset", "jianying-ai-v2:master-en"),
                SRT_EN,
                ROOT,
                "subtitle",
                "application/x-subrip",
                {"cues": 657, "language": "en", "verification": VERIFICATION},
            )
            add_asset(
                uid("asset", "jianying-ai-v2:master-zh"),
                SRT_ZH,
                ROOT,
                "subtitle",
                "application/x-subrip",
                {
                    "cues": 657,
                    "language": "zh",
                    "machine_translated": True,
                    "verification": VERIFICATION,
                },
            )
            add_asset(
                uid("asset", "official-v2:words-json"),
                ALIGNMENT_JSON,
                ROOT,
                "json",
                "application/json",
                {
                    "words": len(new_words),
                    "sentences": 208,
                    "source_cues": 657,
                    "asr_matched": timing_stats["matched"],
                    "interpolated": timing_stats["interpolated"],
                    "human_corrected_cues": overlay["cue_count"],
                    "verification": VERIFICATION,
                },
            )
            # The bilingual merge file is retired; keep the row for history.
            cur.execute(
                """
                UPDATE public.media_assets
                SET deleted_at = now(),
                    metadata = metadata || %s
                WHERE id = %s AND deleted_at IS NULL
                """,
                (
                    Jsonb(
                        {
                            "archived": True,
                            "retired_reason": "split into master_en.srt + master_zh.srt",
                            "replaced_by": [
                                "data/seed/master_en.srt",
                                "data/seed/master_zh.srt",
                            ],
                        }
                    ),
                    str(uid("asset", "official-v2:srt-bilingual")),
                ),
            )
            # The old single-track assets (if any) are superseded by the masters.
            cur.execute(
                """
                UPDATE public.media_assets
                SET deleted_at = now(),
                    metadata = metadata || %s
                WHERE object_key IN ('data/seed/official_en.srt', 'data/seed/official_zh.srt')
                  AND deleted_at IS NULL
                """,
                (
                    Jsonb(
                        {
                            "archived": True,
                            "retired_reason": "renamed to data/seed/master_en.srt / master_zh.srt",
                        }
                    ),
                ),
            )

            content_meta = {
                "draft": False,
                "is_default": True,
                "demo": False,
                "segment_label": SEGMENT_LABEL,
                "revision": REVISION,
                "revision_kind": "jianying_ai_subtitles",
                "verification": VERIFICATION,
                "supersedes_segment_id": str(V1_SEGMENT_ID),
                "media": {**MEDIA, "audio_only": False, "captions_burned_in": True},
                "transcript": {
                    "source": SOURCE,
                    "verification": VERIFICATION,
                    "source_cues": 657,
                    "sentences": 208,
                    "words": len(new_words),
                    "asr_matched_words": timing_stats["matched"],
                    "interpolated_words": timing_stats["interpolated"],
                    "human_corrected_cues": overlay["cue_count"],
                },
                "source": {
                    "audio": "original mp3 192 kbps",
                    "duration_seconds": 1435.899,
                    "video": "real screen recording (1620x1080) with burned-in 剪映 subtitles",
                },
            }
            cur.execute(
                """
                INSERT INTO core.content_items (id, module, kind, source_id, metadata)
                VALUES (%s, 'listening', 'segment', %s, %s)
                ON CONFLICT (id) DO UPDATE SET metadata = EXCLUDED.metadata
                """,
                (CONTENT_ITEM_ID, str(SEGMENT_ID), Jsonb(content_meta)),
            )
            cur.execute(
                """
                INSERT INTO language.content_tags (content_type, content_id, language, is_primary, source)
                VALUES ('material', %s, 'en', true, 'seed')
                ON CONFLICT (content_type, content_id, language) DO UPDATE SET
                    is_primary = true, source = 'seed'
                """,
                (str(SEGMENT_ID),),
            )

            # Demote v1 to a clearly labelled historical revision, keep its data intact.
            cur.execute(
                """
                UPDATE core.content_items
                SET metadata = metadata || %s
                WHERE id = %s
                """,
                (
                    Jsonb(
                        {
                            "draft": True,
                            "is_default": False,
                            "segment_label": "完整版 v1 · ASR 草稿（历史）",
                            "superseded_by_segment_id": str(SEGMENT_ID),
                            "revision": "v1-asr-draft",
                            "metadata_status": "archived",
                            "verification": VERIFICATION,
                            "media": {
                                "video": "/media/demo/full_draft/full_draft_placeholder.mp4",
                                "audio": "/media/demo/full_draft/full_draft_16k_mono.m4a",
                                "poster": "/media/demo/full_draft/full_draft_poster.jpg",
                                "audio_only": True,
                            },
                        }
                    ),
                    str(V1_CONTENT_ITEM_ID),
                ),
            )
            cur.execute(
                """
                UPDATE segments SET metadata = metadata || %s WHERE id = %s
                """,
                (
                    Jsonb(
                        {
                            "draft": True,
                            "is_default": False,
                            "segment_label": "完整版 v1 · ASR 草稿（历史）",
                            "superseded_by_segment_id": str(SEGMENT_ID),
                            "metadata_status": "archived",
                            "verification": VERIFICATION,
                        }
                    ),
                    str(V1_SEGMENT_ID),
                ),
            )

        # Alignment units + preview + subtitle link for the v2 segment.
        result = seed_listening.seed(conn, str(SEGMENT_ID), preview_payload)
        conn.commit()

    with psycopg.connect(dsn) as conn, conn.cursor() as cur:
        def scalar(sql, params=None):
            cur.execute(sql, params or ())
            return cur.fetchone()[0]

        stats = {
            "segment_id": str(SEGMENT_ID),
            "content_item_id": str(CONTENT_ITEM_ID),
            "utterances": scalar("SELECT count(*) FROM utterances WHERE segment_id = %s", (SEGMENT_ID,)),
            "word_occurrences": scalar("SELECT count(*) FROM word_occurrences WHERE segment_id = %s", (SEGMENT_ID,)),
            "source_cues": 657,
            "interpolated_words": timing_stats["interpolated"],
            "asr_matched_words": timing_stats["matched"],
            "human_corrected_cues": overlay["cue_count"],
            "alignment": result,
        }
        assert stats["utterances"] == 208, stats
        assert stats["word_occurrences"] == 4455, stats
        print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
