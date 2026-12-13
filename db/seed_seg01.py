#!/usr/bin/env python3
"""Seed the langlab v0.1 database with segment 01 (real, derived data only).

Input (read-only):
  /data/shared/media-lab/out/seg01_verbatim_words.json
  /data/shared/media-lab/out/seg01_verbatim.srt
  optionally /data/shared/media-lab/out/seg01_cleaned_reference_only.srt,
  kept only as a historical export artefact (no subtitle version is seeded)
  plus the referenced media/artefact files for sha256 metadata.

The script is idempotent: all ids are deterministic UUIDv5 values and every
insert is an upsert. It intentionally seeds no practice sessions, practice
events, mastery states, learning goals, point-ledger entries or fake
embeddings. Only the demo identity exists so the optional write API can be
tested without inventing learner history.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from seed_core import display, normalize, png_size, sha256_file, uid
from seed_lexicon import ensure_word
from seed_versioning import ensure_subtitle_version

ROOT = Path(__file__).resolve().parents[1]
MEDIA = Path(os.environ.get("LANG_LAB_MEDIA_ROOT", "/data/shared/media-lab"))
OUT = MEDIA / "out"
DATA = Path(os.environ.get("LANG_LAB_SEED_DATA", ROOT / "data" / "seed"))
DSN = os.environ.get("DATABASE_URL", "postgresql:///langlab")


def seed_input(name: str) -> Path:
    """Prefer the original working copy, fall back to the committed seed copy."""
    original = OUT / name
    if original.exists():
        return original
    candidate = DATA / name
    if candidate.exists():
        return candidate
    raise FileNotFoundError(f"seed input missing: {original} and {candidate}")

SEED_TS = datetime.now(UTC).replace(microsecond=0)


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
    source = json.loads(seed_input("seg01_verbatim_words.json").read_text(encoding="utf-8"))
    words = source["words"]
    cues = source["cues"]
    pauses = source["pauses"]
    corrections = source["corrections"]
    uncertain = source["uncertain"]

    assert len(words) == 701, len(words)
    assert len(cues) == 66, len(cues)
    assert len(pauses) == 13, len(pauses)
    assert len(corrections) == 10, len(corrections)
    assert len(uncertain) == 3, len(uncertain)
    assert sum(len(c["words"]) for c in cues) == len(words)

    # ---- ids -------------------------------------------------------------
    platform_id = uid("platform", "bilibili")
    video_id = uid("video", "seg01")
    segment_id = uid("segment", "seg01:01")
    demo_id = uid("user", "demo")
    query_id = uid("discovery-query", "seg01")
    selection_id = uid("selection", "seg01")
    raw_audio_id = uid("asset", "seg01:raw-audio")
    wav_id = uid("asset", "seg01:wav")
    verbatim_srt_id = uid("asset", "seg01:verbatim-srt")
    cleaned_srt_id = uid("asset", "seg01:cleaned-srt")
    words_json_id = uid("asset", "seg01:words-json")
    prototype_html_id = uid("asset", "seg01:prototype-html")
    desktop_png_id = uid("asset", "seg01:prototype-desktop")
    mobile_png_id = uid("asset", "seg01:prototype-mobile")

    speaker_ids = {
        "Ksenia": uid("speaker", "seg01:ksenia"),
        "Nick": uid("speaker", "seg01:nick"),
    }

    # ---- derived corpus structures --------------------------------------
    occurrences = []
    per_cue = []
    global_idx = 0
    for cue in cues:
        cue_start = global_idx
        for cue_word in cue["words"]:
            word = words[global_idx]
            assert cue_word["w"] == word["w"]
            assert abs(cue_word["start"] - word["start"]) < 1e-9
            assert word["speaker"] == cue["speaker"]
            occurrences.append(
                {
                    "global_idx": global_idx,
                    "speaker": word["speaker"],
                    "w": word["w"],
                    "start": word["start"],
                    "end": word["end"],
                    "prob": word["prob"],
                    "utterance_idx": int(cue["id"]),
                }
            )
            global_idx += 1
        per_cue.append((int(cue["id"]), cue_start, global_idx - 1))

    # Group occurrences into lexical words (case/punctuation-insensitive).
    groups: dict[str, dict] = {}
    for occ in occurrences:
        key = normalize(occ["w"])
        assert key, occ
        group = groups.setdefault(
            key,
            {"normalized": key, "display_form": display(occ["w"]), "count": 0, "first": occ["start"]},
        )
        group["count"] += 1

    word_ids = {key: uid("word", f"seg01:{key}") for key in groups}
    occurrence_ids = [uid("occurrence", f"seg01:{i:04d}") for i in range(len(occurrences))]

    # Attach provenance notes from the transcript QC layer.
    temporal_corrections = [
        c for c in corrections if not (c["start"] == 0.0 and c["end"] >= source["segment"]["end"])
    ]
    for occ in occurrences:
        notes = []
        for c in corrections:
            if c in temporal_corrections and occ["start"] < c["end"] and occ["end"] > c["start"]:
                notes.append(f"{c['from_']} → {c['to']}（{c['reason']}）")
        if notes:
            occ["correction_note"] = "; ".join(dict.fromkeys(notes))
        u_notes = [
            u["note"]
            for u in uncertain
            if occ["start"] < u["end"] and occ["end"] > u["start"]
        ]
        if u_notes:
            occ["is_uncertain"] = True
            occ["uncertainty_note"] = " | ".join(dict.fromkeys(u_notes))

    cue_uncertain = {cue_id: False for cue_id, _, _ in per_cue}
    for occ in occurrences:
        if occ.get("is_uncertain"):
            cue_uncertain[occ["utterance_idx"]] = True

    # Phrase / grammar occurrence helpers over the running word sequence.
    def find_sequence(text: str) -> list[tuple[int, int]]:
        tokens = [normalize(t) for t in text.split()]
        found = []
        for i in range(0, len(occurrences) - len(tokens) + 1):
            if [normalize(o["w"]) for o in occurrences[i : i + len(tokens)]] == tokens:
                found.append((i, i + len(tokens) - 1))
        return found

    def utterance_for(idx: int) -> int:
        for cue_id, first, last in per_cue:
            if first <= idx <= last:
                return cue_id
        raise KeyError(idx)

    # ---- identity --------------------------------------------------------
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
                            "source": "seg01_asr",
                            "normalization": "lowercase + strip edge punctuation",
                        },
                        rule_set_version="seed-v1",
                    )
                    word_ids[key] = word_id
                    word_forms[key] = form_id

            upsert(
                cur,
                "users",
                demo_id,
                {
                    "email": "demo@langlab.local",
                    "display_name": "演示学习者",
                    "role": "learner",
                    "locale": "zh-CN",
                    "timezone": "Asia/Shanghai",
                    "is_demo": True,
                    "deleted_at": None,
                },
            )
            cur.execute(
                """
                INSERT INTO user_profiles (user_id, bio, native_language, target_language, level, interests, preferences)
                VALUES (%s, %s, 'zh', 'en', 'B1', %s, %s)
                ON CONFLICT (user_id) DO UPDATE SET
                    bio = EXCLUDED.bio,
                    native_language = EXCLUDED.native_language,
                    target_language = EXCLUDED.target_language,
                    level = EXCLUDED.level,
                    interests = EXCLUDED.interests,
                    preferences = EXCLUDED.preferences
                """,
                (
                    demo_id,
                    "用于 API 写入验证的演示账号，不包含真实个人数据。",
                    ["sales", "communication"],
                    Jsonb({"captions": "english", "playback_rate": 1.0}),
                ),
            )

            # ---- catalog / discovery ------------------------------------
            upsert(
                cur,
                "platforms",
                platform_id,
                {
                    "slug": "bilibili",
                    "name": "哔哩哔哩",
                    "base_url": "https://www.bilibili.com",
                    "api_base_url": "https://api.bilibili.com",
                    "terms_url": None,
                    "metadata": {"language": "zh-CN", "region": "CN"},
                },
            )
            upsert(
                cur,
                "video_sources",
                video_id,
                {
                    "platform_id": platform_id,
                    "external_id": source["source"]["bvid"],
                    "url": source["source"]["url"],
                    "title": source["source"]["title"],
                    "description": "HQTS 播客空间第四期（上），嘉宾 Nick White，讨论好销售员的特质、性格与后天训练。",
                    "channel_name": source["source"]["uploader"],
                    "channel_url": None,
                    "language": source["source"]["language"],
                    "duration_seconds": source["source"]["duration_s"],
                    "published_at": None,
                    "thumbnail_url": None,
                    "license_status": "unknown_public",
                    "license_note": "公开可访问视频，未声明开放许可证；仅作本地学习语料，不再分发原始媒体。",
                    "retention_policy": "metadata_and_derived_audio",
                    "availability_status": "available",
                    "metadata": {
                        "bvid": source["source"]["bvid"],
                        "video_quality_public": source["source"]["video_quality_public"],
                        "audio_stream": source["source"]["audio_stream"],
                        "source_language": source["source"]["language"],
                    },
                    "first_seen_at": SEED_TS,
                    "last_checked_at": SEED_TS,
                    "deleted_at": None,
                },
            )

            topics = [
                ("sales", "Sales", "销售", "销售方法、销售职业与销售团队。", 0.95),
                ("communication", "Communication", "沟通", "提问、倾听、表达与对话策略。", 0.80),
                ("personality", "Personality", "性格", "性格特质、内向/外向与职业匹配。", 0.85),
                ("career", "Career", "职业发展", "职业选择、能力培养与长期成长。", 0.60),
            ]
            for slug, name_en, name_zh, description, relevance in topics:
                topic_id = uid("topic", slug)
                upsert(
                    cur,
                    "topics",
                    topic_id,
                    {
                        "slug": slug,
                        "name_en": name_en,
                        "name_zh": name_zh,
                        "parent_id": None,
                        "description": description,
                    },
                )
                cur.execute(
                    """
                    INSERT INTO video_topics (video_source_id, topic_id, relevance, source)
                    VALUES (%s, %s, %s, 'manual')
                    ON CONFLICT (video_source_id, topic_id) DO UPDATE SET
                        relevance = EXCLUDED.relevance,
                        source = EXCLUDED.source
                    """,
                    (video_id, topic_id, relevance),
                )

            upsert(
                cur,
                "discovery_queries",
                query_id,
                {
                    "user_id": demo_id,
                    "query_type": "manual_url",
                    "query_text": source["source"]["url"],
                    "filters": {
                        "language": "en",
                        "max_duration_s": 1800,
                        "access": "public_no_login",
                        "topic": "sales",
                    },
                    "result_count": 1,
                },
                update_cols=[
                    "user_id",
                    "query_type",
                    "query_text",
                    "filters",
                    "result_count",
                ],
            )
            upsert(
                cur,
                "discovery_results",
                uid("discovery-result", "seg01"),
                {
                    "query_id": query_id,
                    "video_source_id": video_id,
                    "rank": 1,
                    "score": 1.0,
                    "method": "manual_url",
                },
            )
            cur.execute(
                """
                INSERT INTO content_selections
                    (id, user_id, video_source_id, query_id, reason, status, selected_at, metadata)
                VALUES (%s, %s, %s, %s, %s, 'processed', %s, %s)
                ON CONFLICT (id) DO UPDATE SET
                    user_id = EXCLUDED.user_id,
                    video_source_id = EXCLUDED.video_source_id,
                    query_id = EXCLUDED.query_id,
                    reason = EXCLUDED.reason,
                    status = EXCLUDED.status,
                    metadata = EXCLUDED.metadata,
                    deleted_at = NULL
                """,
                (
                    selection_id,
                    demo_id,
                    video_id,
                    query_id,
                    "第1段字幕加工验证",
                    SEED_TS,
                    Jsonb(
                        {
                            "segment_idx": 1,
                            "segment_end_s": 224.6,
                            "purpose": "verbatim subtitle prototype and data-foundation validation",
                        }
                    ),
                ),
            )

            # ---- media / corpus -----------------------------------------
            upsert(
                cur,
                "segments",
                segment_id,
                {
                    "video_source_id": video_id,
                    "idx": 1,
                    "start_seconds": source["segment"]["start"],
                    "end_seconds": source["segment"]["end"],
                    "title": "开场与“好销售员”的特质",
                    "summary": "Ksenia 与 Nick White 讨论好销售员的核心特质：承诺、勇气、承受痛苦，以及性格与后天训练的关系。",
                    "status": "active",
                    "metadata": {
                        "boundary_note": source["segment"]["note"],
                        "asr": source["asr"],
                        "qc": {
                            "corrections": len(corrections),
                            "uncertain_spans": len(uncertain),
                            "pauses": len(pauses),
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
                        "segment_id": segment_id,
                        "label": label,
                        "display_name": name,
                        "role": role,
                        "color": color,
                        "metadata": {"source": "ASR speaker labels"},
                    },
                )

            cur.execute(
                "SELECT 1 FROM information_schema.columns "
                "WHERE table_schema = 'public' AND table_name = 'subtitle_versions' "
                "AND column_name = 'content_hash'"
            )
            versioned_subtitles = cur.fetchone() is not None

            for cue in cues:
                cue_id = int(cue["id"])
                cue_words = [o for o in occurrences if o["utterance_idx"] == cue_id]
                avg = sum(o["prob"] for o in cue_words) / len(cue_words)
                spoken_text = re.sub(r"\s*\[pause [^\]]+\]\s*", " ", cue["text"]).strip()
                spoken_text = re.sub(r"\s{2,}", " ", spoken_text)
                utterance_id = uid("utterance", f"seg01:{cue_id:02d}")
                if versioned_subtitles:
                    cur.execute(
                        "SELECT text, subtitle_version_id FROM public.utterances WHERE id = %s",
                        (utterance_id,),
                    )
                    existing_utterance = cur.fetchone()
                    if (
                        existing_utterance is not None
                        and existing_utterance[1] is not None
                        and existing_utterance[0] != spoken_text
                    ):
                        raise SystemExit(
                            f"utterance {utterance_id} text changed; 2A keeps utterances "
                            "pinned to their subtitle version (see ADR 0017)"
                        )
                upsert(
                    cur,
                    "utterances",
                    utterance_id,
                    {
                        "segment_id": segment_id,
                        "idx": cue_id,
                        "speaker_id": speaker_ids[cue["speaker"]],
                        "start_seconds": cue["start"],
                        "end_seconds": cue["end"],
                        "text": spoken_text,
                        "word_count": len(cue_words),
                        "confidence_avg": round(avg, 4),
                        "is_uncertain": cue_uncertain[cue_id],
                        "metadata": {
                            "cue_id": cue_id,
                            "source": "faster-whisper + burned-in subtitle QC",
                            "source_text_with_pause_markers": cue["text"],
                        },
                    },
                )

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
                                "source": "seg01_asr",
                                "normalization": "lowercase + strip edge punctuation",
                            },
                        },
                    )

            for occ, occ_id in zip(occurrences, occurrence_ids, strict=True):
                key = normalize(occ["w"])
                occurrence_cols = {
                    "word_id": word_ids[key],
                    "segment_id": segment_id,
                    "utterance_id": uid("utterance", f"seg01:{occ['utterance_idx']:02d}"),
                    "speaker_id": speaker_ids[occ["speaker"]],
                    "idx": occ["global_idx"],
                    "start_seconds": occ["start"],
                    "end_seconds": occ["end"],
                    "surface": occ["w"],
                    "confidence": round(occ["prob"], 4),
                    "is_uncertain": occ.get("is_uncertain", False),
                    "correction_note": occ.get("correction_note"),
                    "uncertainty_note": occ.get("uncertainty_note"),
                }
                if has_lexicon:
                    occurrence_cols["word_form_id"] = word_forms[key]
                upsert(cur, "word_occurrences", occ_id, occurrence_cols)

            for i, pause in enumerate(pauses):
                link = pause["after"] if pause["kind"] == "between_words" else None
                if link is not None:
                    # `after` is a 0-based index of the word before the gap.
                    assert abs(words[link]["end"] - pause["start"]) < 0.02
                upsert(
                    cur,
                    "pauses",
                    uid("pause", f"seg01:{i:02d}"),
                    {
                        "segment_id": segment_id,
                        "after_occurrence_id": occurrence_ids[link] if link is not None else None,
                        "start_seconds": pause["start"],
                        "end_seconds": pause["end"],
                        "kind": "between_words" if pause["kind"] == "between_words" else "other",
                    },
                )

            # ---- object metadata ---------------------------------------
            available_assets: set[UUID] = set()
            skipped_assets: list[str] = []

            def add_asset(asset_id, path, asset_type, mime, *, segment=True, extra=None):
                source = path if path.exists() else DATA / path.name
                if not source.exists():
                    skipped_assets.append(str(path))
                    print(f"[seed_seg01] skip media asset (file not present): {path}", flush=True)
                    return
                digest = sha256_file(source)
                size = source.stat().st_size
                key = str(Path("media-lab") / path.relative_to(MEDIA))
                meta = {"original_path": str(path), "role": asset_type}
                if source != path:
                    meta["metadata_source"] = f"committed seed copy {source}"
                if extra:
                    meta.update(extra)
                upsert(
                    cur,
                    "media_assets",
                    asset_id,
                    {
                        "video_source_id": video_id,
                        "segment_id": segment_id if segment else None,
                        "asset_type": asset_type,
                        "storage_backend": "local",
                        "storage_root": "/data/shared",
                        "object_key": key,
                        "uri": f"local://{key}",
                        "sha256": digest,
                        "bytes": size,
                        "mime_type": mime,
                        "width": extra.get("width") if extra else None,
                        "height": extra.get("height") if extra else None,
                        "duration_seconds": extra.get("duration_seconds") if extra else None,
                        "metadata": meta,
                        "deleted_at": None,
                    },
                )
                available_assets.add(asset_id)

            add_asset(
                raw_audio_id,
                MEDIA / "src/audio_raw.m4s",
                "audio",
                "audio/mp4",
                segment=False,
                extra={"role": "source_audio_stream", "stream": "DASH 30280", "codec": "AAC"},
            )
            add_asset(
                wav_id,
                MEDIA / "audio/seg01_16k_mono.wav",
                "audio",
                "audio/wav",
                extra={"sample_rate": 16000, "channels": 1, "duration_seconds": 224.6},
            )
            add_asset(
                verbatim_srt_id,
                OUT / "seg01_verbatim.srt",
                "subtitle",
                "application/x-subrip",
                extra={"cues": 66, "variant": "verbatim"},
            )
            add_asset(
                cleaned_srt_id,
                OUT / "seg01_cleaned_reference_only.srt",
                "subtitle",
                "application/x-subrip",
                extra={"cues": 66, "variant": "cleaned_reference_only"},
            )
            add_asset(
                words_json_id,
                OUT / "seg01_verbatim_words.json",
                "json",
                "application/json",
                extra={"words": 701, "cues": 66, "pauses": 13},
            )
            add_asset(
                prototype_html_id,
                OUT / "seg01_prototype.html",
                "html",
                "text/html",
                extra={"note": "single-file prototype with base64 audio"},
            )
            desktop = OUT / "prototype_desktop.png"
            if desktop.exists():
                w, h = png_size(desktop)
                add_asset(
                    desktop_png_id,
                    desktop,
                    "image",
                    "image/png",
                    extra={"width": w, "height": h, "viewport": "desktop"},
                )
            else:
                skipped_assets.append(str(desktop))
                print(f"[seed_seg01] skip media asset (file not present): {desktop}", flush=True)
            mobile = OUT / "prototype_mobile.png"
            if mobile.exists():
                w, h = png_size(mobile)
                add_asset(
                    mobile_png_id,
                    mobile,
                    "image",
                    "image/png",
                    extra={"width": w, "height": h, "viewport": "mobile"},
                )
            else:
                skipped_assets.append(str(mobile))
                print(f"[seed_seg01] skip media asset (file not present): {mobile}", flush=True)

            # ---- processing jobs ---------------------------------------
            jobs = [
                (
                    "download-audio",
                    "download_audio",
                    None,
                    raw_audio_id,
                    {
                        "platform": "bilibili",
                        "bvid": source["source"]["bvid"],
                        "stream": "30280",
                        "access": "public, no login",
                    },
                ),
                (
                    "cut-segment",
                    "cut_segment",
                    raw_audio_id,
                    wav_id,
                    {"start_s": 0.0, "end_s": 224.6, "sample_rate": 16000, "channels": 1},
                ),
                (
                    "asr",
                    "asr",
                    wav_id,
                    words_json_id,
                    {
                        **source["asr"],
                        "word_count": 701,
                        "cue_count": 66,
                        "pause_count": 13,
                        "correction_count": 10,
                        "uncertain_spans": 3,
                    },
                ),
                (
                    "build-prototype",
                    "build_artifact",
                    words_json_id,
                    prototype_html_id,
                    {"kind": "single_page_html", "audio": "base64"},
                ),
                (
                    "export-verbatim",
                    "export",
                    words_json_id,
                    verbatim_srt_id,
                    {"format": "srt", "variant": "verbatim", "cues": 66},
                ),
                (
                    "export-cleaned",
                    "export",
                    words_json_id,
                    cleaned_srt_id,
                    {"format": "srt", "variant": "cleaned_reference_only", "cues": 66},
                ),
            ]
            for key, job_type, input_id, output_id, params in jobs:
                if (input_id is not None and input_id not in available_assets) or output_id not in available_assets:
                    print(f"[seed_seg01] skip processing job (assets absent): {key}", flush=True)
                    continue
                upsert(
                    cur,
                    "processing_jobs",
                    uid("job", f"seg01:{key}"),
                    {
                        "video_source_id": video_id,
                        "job_type": job_type,
                        "status": "succeeded",
                        "input_asset_id": input_id,
                        "output_asset_id": output_id,
                        "params": {k: v for k, v in params.items() if v is not None},
                        "error": None,
                        "started_at": SEED_TS,
                        "finished_at": SEED_TS,
                    },
                )

            # ---- subtitle versions ------------------------------------
            def add_subtitle(key, kind, fmt, path, *, cue_count, word_count, content, metadata, version="v1"):
                raw = seed_input(path.name).read_bytes()
                if not versioned_subtitles:
                    upsert(
                        cur,
                        "subtitle_versions",
                        uid("subtitle", f"seg01:{key}"),
                        {
                            "video_source_id": video_id,
                            "segment_id": segment_id,
                            "kind": kind,
                            "language": "en",
                            "format": fmt,
                            "version": version,
                            "source_path": str(path),
                            "content": content,
                            "content_sha256": hashlib.sha256(raw).hexdigest(),
                            "cue_count": cue_count,
                            "word_count": word_count,
                            "is_authoritative": False,
                            "metadata": metadata,
                            "deleted_at": None,
                        },
                    )
                    return uid("subtitle", f"seg01:{key}")
                version_id, _created = ensure_subtitle_version(
                    conn,
                    video_source_id=str(video_id),
                    segment_id=str(segment_id),
                    kind=kind,
                    language="en",
                    format=fmt,
                    source_path=str(path),
                    content=content,
                    content_sha256=hashlib.sha256(raw).hexdigest(),
                    cue_count=cue_count,
                    word_count=word_count,
                    is_authoritative=False,
                    metadata=metadata,
                )
                cur.execute(
                    """
                    UPDATE public.subtitle_versions
                    SET is_authoritative = false, metadata = metadata || %s
                    WHERE id = %s
                    """,
                    (Jsonb(metadata), version_id),
                )
                return version_id

            verbatim_version_id = add_subtitle(
                "verbatim-srt",
                "verbatim",
                "srt",
                OUT / "seg01_verbatim.srt",
                cue_count=66,
                word_count=701,
                content=seed_input("seg01_verbatim.srt").read_text(encoding="utf-8"),
                metadata={
                    "speaker_labels": True,
                    "asr": source["asr"],
                    "fillers_kept": True,
                    "corrections": 10,
                    "uncertain_spans": 3,
                    "source": "faster_whisper_asr",
                    "verification": "human_corrected",
                    "correction_scope_seconds": [0.0, 224.6],
                },
            )
            add_subtitle(
                "verbatim-words-json",
                "verbatim",
                "json",
                OUT / "seg01_verbatim_words.json",
                cue_count=66,
                word_count=701,
                content=None,
                metadata={
                    "word_timestamps": True,
                    "pauses": 13,
                    "corrections": 10,
                    "uncertain_spans": 3,
                    "asr": source["asr"],
                    "source": "faster_whisper_asr",
                    "verification": "human_corrected",
                    "correction_scope_seconds": [0.0, 224.6],
                },
                version="words-v1",
            )

            if versioned_subtitles:
                cur.execute(
                    "UPDATE public.utterances SET subtitle_version_id = %s "
                    "WHERE segment_id = %s AND subtitle_version_id IS NULL",
                    (str(verbatim_version_id), segment_id),
                )

            # ---- phrases ----------------------------------------------
            phrases = [
                (
                    "welcome-back",
                    "Welcome back",
                    "welcome back",
                    "collocation",
                    find_sequence("welcome back"),
                    {"note": "greeting used at the opening of the show"},
                ),
                (
                    "sit-down",
                    "Sit Down",
                    "sit down",
                    "title",
                    find_sequence("sit down"),
                    {"note": "The Sit Down is the show title", "show_title": "The Sit Down"},
                ),
                (
                    "you-know",
                    "you know",
                    "you know",
                    "discourse_marker",
                    find_sequence("you know"),
                    {"note": "spoken filler / discourse marker"},
                ),
            ]
            for key, text, normalized, phrase_type, hits, metadata in phrases:
                phrase_id = uid("phrase", f"seg01:{key}")
                upsert(
                    cur,
                    "phrases",
                    phrase_id,
                    {
                        "language": "en",
                        "text": text,
                        "normalized": normalized,
                        "phrase_type": phrase_type,
                        "frequency": len(hits),
                        "metadata": metadata,
                    },
                )
                for start, end in hits:
                    cur.execute(
                        """
                        INSERT INTO phrase_occurrences
                            (id, phrase_id, segment_id, start_occurrence_id, end_occurrence_id,
                             start_seconds, end_seconds)
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (id) DO UPDATE SET
                            phrase_id = EXCLUDED.phrase_id,
                            segment_id = EXCLUDED.segment_id,
                            start_occurrence_id = EXCLUDED.start_occurrence_id,
                            end_occurrence_id = EXCLUDED.end_occurrence_id,
                            start_seconds = EXCLUDED.start_seconds,
                            end_seconds = EXCLUDED.end_seconds
                        """,
                        (
                            uid("phrase-occurrence", f"seg01:{key}:{start:04d}"),
                            phrase_id,
                            segment_id,
                            occurrence_ids[start],
                            occurrence_ids[end],
                            occurrences[start]["start"],
                            occurrences[end]["end"],
                        ),
                    )

            # ---- grammar patterns -------------------------------------
            grammar = [
                (
                    "what-makes-np",
                    "What makes + noun phrase?",
                    "What makes ...?",
                    "是什么让……？",
                    "Ask about the cause or defining quality of someone or something.",
                    "B1",
                    ["question", "causative"],
                    [
                        {"text": "What makes a good salesman?", "utterance_idx": 8},
                        {"text": "what makes them a good salesperson", "utterance_idx": 22},
                    ],
                    find_sequence("what makes"),
                ),
                (
                    "do-you-think",
                    "Do you think (that) + clause?",
                    "Do you think ...?",
                    "你认为……吗？",
                    "Ask for the listener's opinion, optionally softened with that.",
                    "B1",
                    ["question", "opinion"],
                    [
                        {"text": "Do you think that being a good salesman has something to do with the personality?", "utterance_idx": 30},
                        {"text": "Do you think that is true or not?", "utterance_idx": 31},
                    ],
                    find_sequence("do you think"),
                ),
                (
                    "first-conditional",
                    "If + present simple, ... going to + verb",
                    "First conditional",
                    "第一条件句",
                    "A real future condition: if the present situation holds, a future result follows.",
                    "B2",
                    ["conditional", "future"],
                    [
                        {
                            "text": "If they don't have commitment and that's missing, they're going to try a career in sales.",
                            "utterance_idx": 11,
                        }
                    ],
                    find_sequence("if they don't have commitment"),
                ),
            ]
            for slug, pattern, name_en, name_zh, desc, level, tags, examples, hits in grammar:
                pattern_id = uid("grammar", slug)
                upsert(
                    cur,
                    "grammar_patterns",
                    pattern_id,
                    {
                        "slug": slug,
                        "pattern": pattern,
                        "name_en": name_en,
                        "name_zh": name_zh,
                        "description": desc,
                        "level": level,
                        "tags": tags,
                        "examples": Jsonb(examples),
                    },
                )
                for start, end in hits:
                    cur.execute(
                        """
                        INSERT INTO grammar_occurrences
                            (id, pattern_id, segment_id, utterance_id,
                             start_occurrence_id, end_occurrence_id, note)
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (id) DO UPDATE SET
                            pattern_id = EXCLUDED.pattern_id,
                            segment_id = EXCLUDED.segment_id,
                            utterance_id = EXCLUDED.utterance_id,
                            start_occurrence_id = EXCLUDED.start_occurrence_id,
                            end_occurrence_id = EXCLUDED.end_occurrence_id,
                            note = EXCLUDED.note
                        """,
                        (
                            uid("grammar-occurrence", f"seg01:{slug}:{start:04d}"),
                            pattern_id,
                            segment_id,
                            uid("utterance", f"seg01:{utterance_for(start):02d}"),
                            occurrence_ids[start],
                            occurrence_ids[end],
                            f"matched words {start}-{end}",
                        ),
                    )

            # ---- sample senses and notes (editorial drafts) -----------
            senses = [
                (
                    "commitment",
                    1,
                    "a promise or dedication to a cause, activity, or relationship",
                    "承诺；投入；献身",
                    "Well, first thing would be commitment.",
                ),
                (
                    "you",
                    1,
                    "the person or people being spoken to; also used generically for an unspecified person",
                    "你；你们；（泛指）任何人",
                    "You know, sales is one of the most painful careers that you could be in.",
                ),
                (
                    "sit",
                    1,
                    "to rest with the body supported on the buttocks; here part of the show title 'The Sit Down'",
                    "坐；（节目名 The Sit Down）",
                    "Welcome back to the Sit Down, powered by HQTS.",
                ),
            ]
            for key, sense_no, definition, definition_zh, example in senses:
                upsert(
                    cur,
                    "word_senses",
                    uid("sense", f"seg01:{key}:{sense_no}"),
                    {
                        "word_id": word_ids[key],
                        "sense_no": sense_no,
                        "definition": definition,
                        "definition_zh": definition_zh,
                        "example": example,
                        "source": "editorial",
                        "review_status": "draft",
                    },
                )

            notes = [
                (
                    "commitment-etymology",
                    "etymology",
                    {"word_id": word_ids["commitment"]},
                    "commitment 的词源",
                    "commitment 由 commit + -ment 构成；commit 源自古法语 commetre，进一步来自拉丁语 committere（com- “共同” + mittere “送出、托付”），原义为“托付、交付”，后引申为“承诺、投入”。",
                ),
                (
                    "commitment-usage",
                    "usage",
                    {"word_id": word_ids["commitment"]},
                    "commitment 的常见搭配",
                    "常见搭配有 make a commitment（做出承诺）、commit to something（投入某事）。本段中 Nick 用 commitment 指对销售工作的长期投入，而不只是一次承诺。",
                ),
                (
                    "you-generic",
                    "culture",
                    {"word_id": word_ids["you"]},
                    "泛指 you",
                    "口语中 you 常泛指“任何人”，并不特指听者，如 “sales is one of the most painful careers that you could be in”。",
                ),
                (
                    "sit-down-title",
                    "culture",
                    {"phrase_id": uid("phrase", "seg01:sit-down")},
                    "节目名 The Sit Down",
                    "The Sit Down 是节目名，字面意为“坐下来谈”；开场句 “Welcome back to the Sit Down” 同时包含字面动作与节目名，字幕中用斜体/引号区分更清晰。",
                ),
            ]
            for key, note_type, target, title, body in notes:
                upsert(
                    cur,
                    "language_notes",
                    uid("note", f"seg01:{key}"),
                    {
                        "note_type": note_type,
                        "word_id": target.get("word_id"),
                        "phrase_id": target.get("phrase_id"),
                        "grammar_pattern_id": target.get("grammar_pattern_id"),
                        "title": title,
                        "body": body,
                        "source": "editorial",
                        "review_status": "draft",
                        "visibility": "public",
                        "deleted_at": None,
                    },
                )

        conn.commit()

    # ---- report ----------------------------------------------------------
    with psycopg.connect(DSN) as conn, conn.cursor() as cur:
        def scalar(sql):
            cur.execute(sql)
            return cur.fetchone()[0]

        counts = {
            "users": scalar("SELECT count(*) FROM users"),
            "video_sources": scalar("SELECT count(*) FROM video_sources"),
            "topics": scalar("SELECT count(*) FROM topics"),
            "discovery_queries": scalar("SELECT count(*) FROM discovery_queries"),
            "content_selections": scalar("SELECT count(*) FROM content_selections"),
            "segments": scalar("SELECT count(*) FROM segments"),
            "speakers": scalar("SELECT count(*) FROM speakers"),
            "utterances": scalar("SELECT count(*) FROM utterances"),
            "words": scalar("SELECT count(*) FROM words"),
            "word_occurrences": scalar("SELECT count(*) FROM word_occurrences"),
            "pauses": scalar("SELECT count(*) FROM pauses"),
            "media_assets": scalar("SELECT count(*) FROM media_assets"),
            "processing_jobs": scalar("SELECT count(*) FROM processing_jobs"),
            "subtitle_versions": scalar("SELECT count(*) FROM subtitle_versions"),
            "phrases": scalar("SELECT count(*) FROM phrases"),
            "phrase_occurrences": scalar("SELECT count(*) FROM phrase_occurrences"),
            "grammar_patterns": scalar("SELECT count(*) FROM grammar_patterns"),
            "grammar_occurrences": scalar("SELECT count(*) FROM grammar_occurrences"),
            "word_senses": scalar("SELECT count(*) FROM word_senses"),
            "language_notes": scalar("SELECT count(*) FROM language_notes"),
            "practice_sessions": scalar("SELECT count(*) FROM practice_sessions"),
            "practice_events": scalar("SELECT count(*) FROM practice_events"),
            "mastery_states": scalar("SELECT count(*) FROM mastery_states"),
            "point_ledger": scalar("SELECT count(*) FROM point_ledger"),
            "embeddings": scalar("SELECT count(*) FROM embeddings"),
        }
        stats = {
            "cue_count": scalar(f"SELECT count(*) FROM utterances WHERE segment_id = '{segment_id}'"),
            "word_occurrence_count": scalar(
                f"SELECT count(*) FROM word_occurrences WHERE segment_id = '{segment_id}'"
            ),
            "distinct_word_count": scalar(
                f"SELECT count(DISTINCT word_id) FROM word_occurrences WHERE segment_id = '{segment_id}'"
            ),
            "pause_count": scalar(f"SELECT count(*) FROM pauses WHERE segment_id = '{segment_id}'"),
            "speaker_count": scalar(
                f"SELECT count(*) FROM speakers WHERE segment_id = '{segment_id}'"
            ),
            "uncertain_occurrences": scalar(
                f"SELECT count(*) FROM word_occurrences WHERE segment_id = '{segment_id}' AND is_uncertain"
            ),
            "corrected_occurrences": scalar(
                f"SELECT count(*) FROM word_occurrences WHERE segment_id = '{segment_id}' AND correction_note IS NOT NULL"
            ),
        }

    print(json.dumps({"counts": counts, "segment_stats": stats}, ensure_ascii=False, indent=2))
    assert stats["cue_count"] == 66
    assert stats["word_occurrence_count"] == 701
    assert stats["distinct_word_count"] == 275
    assert stats["pause_count"] == 13
    assert stats["speaker_count"] == 2
    assert counts["practice_sessions"] == 0
    assert counts["practice_events"] == 0
    assert counts["mastery_states"] == 0
    assert counts["point_ledger"] == 0
    assert counts["embeddings"] == 0


if __name__ == "__main__":
    main()
