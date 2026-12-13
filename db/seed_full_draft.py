#!/usr/bin/env python3
"""Seed the full-length draft course (23:55) as a second listening segment.

Input: data/seed/full_draft_words.json, produced by
/data/shared/media-lab/work/build_full_transcript.py from ASR + diarization.
The original 3:45 demo segment is never modified; its content item only gets
metadata that marks it as the non-default segment.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from seed_core import display, normalize, sha256_file, uid
from seed_lexicon import ensure_word
from seed_versioning import ensure_subtitle_version

ROOT = Path(__file__).resolve().parents[1]
MEDIA = Path(os.environ.get("LANG_LAB_MEDIA_ROOT", "/data/shared/media-lab"))
DATA = ROOT / "data" / "seed"
PUBLIC = ROOT / "web" / "public"
DSN = os.environ.get("DATABASE_URL", "postgresql:///langlab")

DEMO_SEGMENT_ID = UUID("68a23d2b-f631-525e-a77b-aadb94ea7db5")
DEMO_CONTENT_ITEM_ID = UUID("4f6639db-cec5-4f4c-8948-8c9c31f15743")
DEMO_MEDIA = {
    "video": "/media/demo/seg01/proto_media.mp4",
    "audio": "/media/demo/seg01/seg01_16k_mono.wav",
    "poster": "/media/demo/seg01/poster.jpg",
}
FULL_MEDIA = {
    "video": "/media/demo/full_draft/full_draft_placeholder.mp4",
    "audio": "/media/demo/full_draft/full_draft_16k_mono.m4a",
    "poster": "/media/demo/full_draft/full_draft_poster.jpg",
}
FULL_SEGMENT_LABEL = "完整版（草稿）"
DRAFT_NOTE = "草稿版 · 转写可能有个别误差"


def upsert(cur, table: str, row_id: UUID, cols: dict, *, update_cols=None) -> None:
    names = ["id", *cols]
    values = [row_id, *[Jsonb(v) if isinstance(v, dict) else v for v in cols.values()]]
    if update_cols is None:
        update_cols = list(cols)
    assignments = ", ".join(f"{name} = EXCLUDED.{name}" for name in update_cols)
    sql = (
        f"INSERT INTO {table} ({', '.join(names)}) "
        f"VALUES ({', '.join(['%s'] * len(names))}) "
        f"ON CONFLICT (id) DO UPDATE SET {assignments}"
    )
    cur.execute(sql, values)


def main() -> None:
    source = json.loads((DATA / "full_draft_words.json").read_text(encoding="utf-8"))
    words = source["words"]
    cues = source["cues"]
    pauses = source["pauses"]
    corrections = source["corrections"]
    uncertain = source["uncertain"]

    duration = float(source["segment"]["duration"])
    assert len(words) == 4379, len(words)
    assert len(cues) == 208, len(cues)
    assert len(pauses) == 43, len(pauses)
    assert len(corrections) == 2, len(corrections)
    assert len(uncertain) == 12, len(uncertain)
    assert sum(len(c["words"]) for c in cues) == len(words)
    assert cues[0]["start"] == 0.0
    assert cues[-1]["end"] <= duration

    segment_id = uid("segment", "full-draft")
    content_item_id = uid("content-item", "full-draft")
    video_id = uid("video", "seg01")
    speaker_ids = {
        "Ksenia": uid("speaker", "full-draft:ksenia"),
        "Nick": uid("speaker", "full-draft:nick"),
    }
    utterance_ids = {
        int(c["id"]): uid("utterance", f"full-draft:{int(c['id']):03d}") for c in cues
    }
    occurrence_ids = [
        uid("occurrence", f"full-draft:{i:04d}") for i in range(len(words))
    ]

    # Group word occurrences by normalized lexical form.
    groups: dict[str, dict] = {}
    for word in words:
        key = normalize(word["w"])
        assert key, word
        group = groups.setdefault(
            key,
            {
                "normalized": key,
                "display_form": display(word["w"]),
                "count": 0,
                "first": word["start"],
            },
        )
        group["count"] += 1
    word_ids = {key: uid("word", f"full-draft:{key}") for key in groups}

    correction_ranges = [
        (c["start"], c["end"], f"{c['from_']} → {c['to']}（{c['reason']}）")
        for c in corrections
    ]
    uncertain_ranges = [(u["start"], u["end"], u["note"]) for u in uncertain]

    word_cue: dict[int, int] = {}
    word_pos = 0
    for cue in cues:
        for _word in cue["words"]:
            word_cue[word_pos] = int(cue["id"])
            word_pos += 1
    assert word_pos == len(words)

    with psycopg.connect(DSN) as conn:
        with conn.cursor() as cur:
            has_lexicon = cur.execute(
                "SELECT to_regclass('core.lemmas') IS NOT NULL"
            ).fetchone()[0]
            word_forms: dict[str, UUID] = {}
            if has_lexicon:
                for key, group in groups.items():
                    word_id, _lemma_id, form_id = ensure_word(
                        cur,
                        language="en",
                        normalized=group["normalized"],
                        lemma=group["normalized"],
                        display_form=group["display_form"],
                        frequency=group["count"],
                        metadata={
                            "first_occurrence_seconds": group["first"],
                            "source": "full_draft_asr",
                            "normalization": "lowercase + strip edge punctuation",
                        },
                        rule_set_version="full-draft-v1",
                    )
                    word_ids[key] = word_id
                    word_forms[key] = form_id

            upsert(
                cur,
                "segments",
                segment_id,
                {
                    "video_source_id": video_id,
                    "idx": 2,
                    "start_seconds": 0.0,
                    "end_seconds": duration,
                    "title": "好销售员、销售变化与销售管理（完整版草稿）",
                    "summary": (
                        "23:55 完整访谈草稿：从好销售员的承诺、勇气与抗压能力，"
                        "到中国团队的跟进与价值报价、购买心理与东西方商业文化，"
                        "再到销售经理从“看报表”转向“做教练”。"
                    ),
                    "status": "active",
                    "metadata": {
                        "draft": True,
                        "is_default": True,
                        "demo": False,
                        "segment_label": FULL_SEGMENT_LABEL,
                        "draft_note": DRAFT_NOTE,
                        "source_audio": "full_16k_mono.wav",
                        "coverage": {
                            "first_start": 0.0,
                            "last_end": cues[-1]["end"],
                            "duration": duration,
                            "ratio": round(cues[-1]["end"] / duration, 4),
                        },
                        "qc": {
                            "sentences": len(cues),
                            "words": len(words),
                            "corrected_occurrences": len(corrections),
                            "uncertain_spans": len(uncertain),
                            "pauses": len(pauses),
                        },
                        "transcript": source["asr"],
                        "diarization": source["diarization"],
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
                        "segment_id": segment_id,
                        "label": label,
                        "display_name": name,
                        "role": role,
                        "color": color,
                        "metadata": {"source": "diarization + manual corrections", "draft": True},
                    },
                )

            # Subtitle version ------------------------------------------------
            srt_path = DATA / "full_draft.srt"
            srt_text = srt_path.read_text(encoding="utf-8")
            subtitle_version_id, _created = ensure_subtitle_version(
                conn,
                video_source_id=str(video_id),
                segment_id=str(segment_id),
                kind="verbatim",
                language="en",
                format="srt",
                source_path=str(srt_path),
                content=srt_text,
                content_sha256=hashlib.sha256(srt_path.read_bytes()).hexdigest(),
                cue_count=len(cues),
                word_count=len(words),
                is_authoritative=False,
                metadata={
                    "draft": True,
                    "archived": True,
                    "source": "faster_whisper_asr_draft",
                    "verification": "unverified",
                    "speaker_labels": True,
                    "asr": source["asr"],
                    "diarization": source["diarization"],
                    "corrections": len(corrections),
                    "uncertain_spans": len(uncertain),
                    "note": DRAFT_NOTE,
                },
            )
            cur.execute(
                """
                UPDATE public.subtitle_versions
                SET is_authoritative = false,
                    metadata = metadata || %s
                WHERE id = %s
                """,
                (
                    Jsonb(
                        {
                            "draft": True,
                            "archived": True,
                            "source": "faster_whisper_asr_draft",
                            "verification": "unverified",
                        }
                    ),
                    subtitle_version_id,
                ),
            )

            # Utterances ------------------------------------------------------
            for cue in cues:
                cue_id = int(cue["id"])
                cue_words = cue["words"]
                avg = sum(o["prob"] for o in cue_words) / len(cue_words)
                is_uncertain = any(
                    w["start"] < u_end and w["end"] > u_start
                    for w in cue_words
                    for u_start, u_end, _note in uncertain_ranges
                )
                upsert(
                    cur,
                    "utterances",
                    utterance_ids[cue_id],
                    {
                        "segment_id": segment_id,
                        "idx": cue_id,
                        "speaker_id": speaker_ids[cue["speaker"]],
                        "start_seconds": round(cue["start"], 3),
                        "end_seconds": round(cue["end"], 3),
                        "text": cue["text"],
                        "word_count": len(cue_words),
                        "confidence_avg": round(avg, 4),
                        "is_uncertain": is_uncertain,
                        "subtitle_version_id": subtitle_version_id,
                        "metadata": {
                            "cue_id": cue_id,
                            "source": "faster-whisper medium.en + diarization draft",
                            "draft": True,
                            "speaker_share": cue.get("speaker_share"),
                        },
                    },
                    update_cols=[
                        "segment_id",
                        "idx",
                        "speaker_id",
                        "start_seconds",
                        "end_seconds",
                        "text",
                        "word_count",
                        "confidence_avg",
                        "is_uncertain",
                        "subtitle_version_id",
                        "metadata",
                    ],
                )

            # Words -----------------------------------------------------------
            if not has_lexicon:
                for key, group in groups.items():
                    upsert(
                        cur,
                        "words",
                        word_ids[key],
                        {
                            "language": "en",
                            "lemma": group["normalized"],
                            "normalized": group["normalized"],
                            "display_form": group["display_form"],
                            "part_of_speech": None,
                            "frequency": group["count"],
                            "morphology": {},
                            "relations": {},
                            "metadata": {
                                "first_occurrence_seconds": group["first"],
                                "source": "full_draft_asr",
                            },
                        },
                    )

            for global_idx, word in enumerate(words):
                key = normalize(word["w"])
                cue_id = word_cue[global_idx]
                note_parts = []
                for c_start, c_end, note in correction_ranges:
                    if word["start"] < c_end and word["end"] > c_start:
                        note_parts.append(note)
                uncertain_parts = []
                for u_start, u_end, note in uncertain_ranges:
                    if word["start"] < u_end and word["end"] > u_start:
                        uncertain_parts.append(note)
                cols = {
                    "word_id": word_ids[key],
                    "segment_id": segment_id,
                    "utterance_id": utterance_ids[cue_id],
                    "speaker_id": speaker_ids[word["speaker"]],
                    "idx": global_idx,
                    "start_seconds": round(word["start"], 3),
                    "end_seconds": round(word["end"], 3),
                    "surface": word["w"],
                    "confidence": round(word["prob"], 4),
                    "is_uncertain": bool(uncertain_parts),
                    "correction_note": "; ".join(dict.fromkeys(note_parts)) or None,
                    "uncertainty_note": " | ".join(dict.fromkeys(uncertain_parts)) or None,
                }
                if has_lexicon:
                    cols["word_form_id"] = word_forms[key]
                upsert(cur, "word_occurrences", occurrence_ids[global_idx], cols)

            # Pauses ----------------------------------------------------------
            for i, pause in enumerate(pauses):
                link = pause.get("after") if pause.get("kind") == "between_words" else None
                if link is not None:
                    assert abs(words[link]["end"] - pause["start"]) < 0.02, (i, pause, words[link])
                upsert(
                    cur,
                    "pauses",
                    uid("pause", f"full-draft:{i:02d}"),
                    {
                        "segment_id": segment_id,
                        "after_occurrence_id": occurrence_ids[link] if link is not None else None,
                        "start_seconds": round(pause["start"], 3),
                        "end_seconds": round(pause["end"], 3),
                        "kind": "between_words" if pause.get("kind") == "between_words" else "other",
                    },
                )

            # Media assets ----------------------------------------------------
            def add_asset(asset_id, path: Path, root: Path, asset_type, mime, extra=None):
                if not path.exists():
                    raise FileNotFoundError(path)
                key = str(path.relative_to(root))
                meta = {"original_path": str(path), "role": asset_type, "draft": True}
                if extra:
                    meta.update(extra)
                upsert(
                    cur,
                    "media_assets",
                    asset_id,
                    {
                        "video_source_id": video_id,
                        "segment_id": segment_id,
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

            source_wav = MEDIA / "audio/full_16k_mono.wav"
            if source_wav.exists():
                add_asset(
                    uid("asset", "full-draft:source-wav"),
                    source_wav,
                    MEDIA,
                    "audio",
                    "audio/wav",
                    {"sample_rate": 16000, "channels": 1, "duration_seconds": duration},
                )
            add_asset(
                uid("asset", "full-draft:audio-m4a"),
                PUBLIC / "media/demo/full_draft/full_draft_16k_mono.m4a",
                PUBLIC,
                "audio",
                "audio/mp4",
                {"codec": "AAC", "bitrate": "82k", "duration_seconds": duration},
            )
            add_asset(
                uid("asset", "full-draft:placeholder-mp4"),
                PUBLIC / "media/demo/full_draft/full_draft_placeholder.mp4",
                PUBLIC,
                "video",
                "video/mp4",
                {
                    "width": 1280,
                    "height": 720,
                    "duration_seconds": duration,
                    "note": "poster + audio placeholder; no original video",
                },
            )
            add_asset(
                uid("asset", "full-draft:poster"),
                PUBLIC / "media/demo/full_draft/full_draft_poster.jpg",
                PUBLIC,
                "image",
                "image/jpeg",
                {"width": 1280, "height": 720},
            )
            add_asset(
                uid("asset", "full-draft:srt"),
                srt_path,
                ROOT,
                "subtitle",
                "application/x-subrip",
                {"cues": len(cues), "variant": "verbatim_draft"},
            )
            add_asset(
                uid("asset", "full-draft:words-json"),
                DATA / "full_draft_words.json",
                ROOT,
                "json",
                "application/json",
                {"words": len(words), "cues": len(cues), "pauses": len(pauses)},
            )

            # Content item ----------------------------------------------------
            content_meta = {
                "draft": True,
                "is_default": True,
                "demo": False,
                "segment_label": FULL_SEGMENT_LABEL,
                "draft_note": DRAFT_NOTE,
                "media": {**FULL_MEDIA, "audio_only": True},
                "transcript": {
                    "asr": source["asr"],
                    "diarization": source["diarization"],
                    "sentences": len(cues),
                    "words": len(words),
                    "chunks": None,
                    "uncertain_spans": len(uncertain),
                    "corrections": len(corrections),
                },
                "source": {
                    "audio": "full_16k_mono.wav",
                    "duration_seconds": duration,
                    "contains_demo_prefix": True,
                },
            }
            cur.execute(
                """
                INSERT INTO core.content_items (id, module, kind, source_id, metadata)
                VALUES (%s, 'listening', 'segment', %s, %s)
                ON CONFLICT (id) DO UPDATE SET metadata = EXCLUDED.metadata
                """,
                (content_item_id, str(segment_id), Jsonb(content_meta)),
            )
            cur.execute(
                """
                INSERT INTO language.content_tags
                    (content_type, content_id, language, is_primary, source)
                VALUES ('material', %s, 'en', true, 'seed')
                ON CONFLICT (content_type, content_id, language) DO UPDATE SET
                    is_primary = true,
                    source = 'seed'
                """,
                (str(segment_id),),
            )

            # Mark the original demo as non-default without touching its corpus.
            demo_meta = {
                "demo": True,
                "draft": False,
                "is_default": False,
                "segment_label": "演示片段",
                "draft_note": None,
                "media": {**DEMO_MEDIA, "audio_only": False},
            }
            cur.execute(
                """
                UPDATE core.content_items
                SET metadata = metadata || %s
                WHERE id = %s
                  AND module = 'listening' AND kind = 'segment' AND source_id = %s
                """,
                (
                    Jsonb(demo_meta),
                    str(DEMO_CONTENT_ITEM_ID),
                    str(DEMO_SEGMENT_ID),
                ),
            )
            cur.execute(
                """
                UPDATE core.content_items
                SET metadata = metadata || %s
                WHERE module = 'listening' AND kind = 'segment' AND source_id = %s
                """,
                (Jsonb(demo_meta), str(DEMO_SEGMENT_ID)),
            )

        conn.commit()

    # Verification ---------------------------------------------------------
    with psycopg.connect(DSN) as conn, conn.cursor() as cur:
        def scalar(sql, params=None):
            cur.execute(sql, params or ())
            return cur.fetchone()[0]

        stats = {
            "segment_id": str(segment_id),
            "content_item_id": str(content_item_id),
            "utterances": scalar(
                "SELECT count(*) FROM utterances WHERE segment_id = %s", (segment_id,)
            ),
            "word_occurrences": scalar(
                "SELECT count(*) FROM word_occurrences WHERE segment_id = %s", (segment_id,)
            ),
            "distinct_words": scalar(
                "SELECT count(DISTINCT word_id) FROM word_occurrences WHERE segment_id = %s",
                (segment_id,),
            ),
            "pauses": scalar("SELECT count(*) FROM pauses WHERE segment_id = %s", (segment_id,)),
            "speakers": scalar(
                "SELECT count(*) FROM speakers WHERE segment_id = %s", (segment_id,)
            ),
            "first_start": float(
                scalar(
                    "SELECT min(start_seconds) FROM utterances WHERE segment_id = %s",
                    (segment_id,),
                )
            ),
            "last_end": float(
                scalar(
                    "SELECT max(end_seconds) FROM utterances WHERE segment_id = %s",
                    (segment_id,),
                )
            ),
        }
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    assert stats["utterances"] == 208
    assert stats["word_occurrences"] == 4379
    assert stats["pauses"] == 43
    assert stats["speakers"] == 2
    assert stats["first_start"] == 0.0
    assert abs(stats["last_end"] - 1434.84) < 0.02


if __name__ == "__main__":
    main()
