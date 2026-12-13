"""Subtitle provenance: 剪映 AI masters, no authoritative flag, legacy labels.

Revision ID: 0021_subtitle_provenance
Revises: 0020_workbench_cut_2
Create Date: 2026-12-13

The 657-cue English/Chinese pair is 剪映 auto ASR plus machine translation.
This migration rewires existing rows to the renamed language masters
(``master_en.srt`` / ``master_zh.srt``), retires the derived ``cleaned``
reference copy, clears every ``is_authoritative`` flag, and scrubs legacy
"official/权威" wording from JSON metadata and user-facing text.

``source_path`` is one of the immutable subtitle columns, so the trigger is
disabled only inside this transaction and re-enabled before commit.  No row is
deleted; the cleaned copy and the bilingual merge asset are soft-retired.
"""

from __future__ import annotations

from alembic import op

revision = "0021_subtitle_provenance"
down_revision = "0020_workbench_cut_2"
branch_labels = None
depends_on = None

SCRUB_TEXT = """
CREATE FUNCTION public.langlab_scrub_text(value text) RETURNS text AS $$
DECLARE
    result text := value;
BEGIN
    IF result IS NULL THEN
        RETURN NULL;
    END IF;
    result := replace(result, 'official_bilingual_subtitles', 'jianying_ai_subtitles');
    result := replace(result, 'official_bilingual_srt', 'jianying_ai_subtitles');
    result := replace(result, 'official_en.srt', 'master_en.srt');
    result := replace(result, 'official_zh.srt', 'master_zh.srt');
    result := replace(result, 'official mp3', 'original mp3');
    result := replace(result, 'v2-official-srt-2026-12-12', 'v2-jianying-ai-srt-2026-12-12');
    result := replace(result, 'full-translations-official-v1', 'full-translations-jianying-ai-v1');
    result := replace(result, 'workbench-cut-0-1-official-v2', 'workbench-cut-0-1-jianying-ai-v2');
    result := replace(result, 'cut-0-1-official-v2', 'cut-0-1-jianying-ai-v2');
    result := replace(result, '完整版 · 官方字幕 v2', '完整版 · 剪映 AI 字幕 v2（自动识别 + 机翻）');
    result := replace(result, '官方中英双语字幕', '剪映 AI 中英双语字幕（自动识别 + 机翻）');
    result := replace(result, '官方中文字幕', '剪映 AI 机翻中文字幕');
    result := replace(result, '官方字幕', '剪映 AI 字幕');
    result := replace(result, '官方中译', '剪映 AI 机翻');
    result := replace(result, '官方 mp3', '原始 MP3');
    result := replace(result, 'official subtitle attribution', '剪映 AI 字幕说话人归属（推断）');
    result := replace(result, 'official-v2', 'jianying-ai-v2');
    RETURN result;
END;
$$ LANGUAGE plpgsql IMMUTABLE
"""

SCRUB_JSON = """
CREATE FUNCTION public.langlab_scrub_json(value jsonb) RETURNS jsonb AS $$
DECLARE
    result jsonb;
    item record;
    new_key text;
BEGIN
    IF value IS NULL THEN
        RETURN NULL;
    END IF;
    IF jsonb_typeof(value) = 'object' THEN
        result := '{}'::jsonb;
        FOR item IN SELECT * FROM jsonb_each(value) LOOP
            new_key := replace(item.key, 'official_cues', 'source_cues');
            new_key := replace(new_key, 'official_bilingual_subtitles', 'jianying_ai_subtitles');
            new_key := replace(new_key, 'official_bilingual_srt', 'jianying_ai_subtitles');
            new_key := replace(new_key, 'v2-official-srt-2026-12-12', 'v2-jianying-ai-srt-2026-12-12');
            result := result || jsonb_build_object(
                new_key, public.langlab_scrub_json(item.value)
            );
        END LOOP;
        RETURN result;
    ELSIF jsonb_typeof(value) = 'array' THEN
        SELECT coalesce(
                   jsonb_agg(public.langlab_scrub_json(elem) ORDER BY ord),
                   '[]'::jsonb
               )
          INTO result
          FROM jsonb_array_elements(value) WITH ORDINALITY AS t(elem, ord);
        RETURN result;
    ELSIF jsonb_typeof(value) = 'string' THEN
        RETURN to_jsonb(public.langlab_scrub_text(value #>> '{}'));
    END IF;
    RETURN value;
END;
$$ LANGUAGE plpgsql IMMUTABLE
"""

DROP_FUNCTIONS = """
DROP FUNCTION IF EXISTS public.langlab_scrub_json(jsonb);
DROP FUNCTION IF EXISTS public.langlab_scrub_text(text);
"""

# Tables whose JSON metadata mentions the retired subtitle revision.
JSON_COLUMNS = (
    ("public", "segments", "metadata"),
    ("public", "utterances", "metadata"),
    ("public", "speakers", "metadata"),
    ("public", "media_assets", "metadata"),
    ("public", "subtitle_versions", "metadata"),
    ("core", "content_items", "metadata"),
    ("core", "content_versions", "payload"),
    ("core", "structure_segments", "metadata"),
    ("core", "alignment_versions", "metadata"),
    ("core", "alignment_units", "metadata"),
)


def upgrade() -> None:
    op.execute(SCRUB_TEXT)
    op.execute(SCRUB_JSON)

    op.execute(
        "UPDATE public.segments SET title = public.langlab_scrub_text(title), "
        "summary = public.langlab_scrub_text(summary), "
        "metadata = public.langlab_scrub_json(metadata)"
    )
    op.execute(
        "UPDATE listening.previews SET title = public.langlab_scrub_text(title), "
        "summary = public.langlab_scrub_text(summary)"
    )
    for schema, table, column in JSON_COLUMNS:
        if (schema, table, column) == ("public", "segments", "metadata"):
            continue
        op.execute(
            f"UPDATE {schema}.{table} SET {column} = public.langlab_scrub_json({column}) "
            f"WHERE {column} IS NOT NULL"
        )
    # Old structure versions keep their node rows; only the material label text
    # is scrubbed (sentence text is content and must not be rewritten).
    op.execute(
        "UPDATE core.structure_segments SET "
        "label = public.langlab_scrub_text(label), "
        "text_surface = public.langlab_scrub_text(text_surface) "
        "WHERE level = 'material'"
    )

    op.execute(
        "ALTER TABLE public.subtitle_versions "
        "DISABLE TRIGGER trg_subtitle_versions_immutable"
    )
    op.execute(
        "UPDATE public.subtitle_versions SET "
        "source_path = replace(replace(source_path, "
        "'official_en.srt', 'master_en.srt'), 'official_zh.srt', 'master_zh.srt'), "
        "is_authoritative = false, "
        "metadata = public.langlab_scrub_json(metadata)"
    )
    # Retire the derived cleaned reference copy; keep the row for history.
    op.execute(
        "UPDATE public.subtitle_versions SET "
        "deleted_at = coalesce(deleted_at, now()), "
        "metadata = metadata || jsonb_build_object("
        "'archived', true, "
        "'retired_reason', 'derived reference copy; not a learning source') "
        "WHERE kind = 'cleaned'"
    )
    # The 66-cue slice is the only subtitle text with human corrections.
    op.execute(
        "UPDATE public.subtitle_versions SET metadata = metadata || "
        "jsonb_build_object('verification', 'human_corrected', "
        "'source', 'faster_whisper_asr', "
        "'correction_scope_seconds', jsonb_build_array(0.0, 224.6)) "
        "WHERE metadata ? 'corrections' "
        "AND coalesce((metadata->>'corrections')::int, 0) = 10"
    )
    op.execute(
        "UPDATE public.subtitle_versions SET metadata = metadata || "
        "jsonb_build_object('verification', 'unverified') "
        "WHERE metadata->>'verification' IS NULL"
    )
    op.execute(
        "UPDATE public.subtitle_versions SET metadata = metadata || "
        "jsonb_build_object('archived', true, 'source', 'faster_whisper_asr_draft', "
        "'verification', 'unverified') "
        "WHERE metadata->>'draft' = 'true'"
    )
    op.execute(
        "ALTER TABLE public.subtitle_versions "
        "ENABLE TRIGGER trg_subtitle_versions_immutable"
    )

    # The alignment artefact was renamed; the old bilingual merge is retired.
    op.execute(
        "UPDATE public.media_assets SET "
        "object_key = replace(object_key, "
        "'full_official_words.json', 'full_master_alignment.json'), "
        "uri = replace(uri, 'full_official_words.json', 'full_master_alignment.json'), "
        "metadata = public.langlab_scrub_json(metadata) "
        "WHERE object_key LIKE '%full_official_words.json'"
    )
    op.execute(
        "UPDATE public.media_assets SET "
        "deleted_at = coalesce(deleted_at, now()), "
        "metadata = metadata || jsonb_build_object("
        "'archived', true, "
        "'retired_reason', 'split into master_en.srt + master_zh.srt') "
        "WHERE object_key LIKE '%official_bilingual.srt'"
    )
    op.execute(
        "UPDATE public.media_assets SET "
        "deleted_at = coalesce(deleted_at, now()), "
        "metadata = metadata || jsonb_build_object("
        "'archived', true, 'retired_reason', 'renamed to master_en/master_zh') "
        "WHERE object_key LIKE '%official_en.srt' OR object_key LIKE '%official_zh.srt'"
    )
    # Keep the archived file path as history; only the misleading label changes.
    op.execute(
        "UPDATE public.media_assets SET "
        "metadata = jsonb_set(metadata, '{variant}', to_jsonb('jianying_ai_bilingual'::text)) "
        "WHERE metadata->>'variant' = 'official_bilingual'"
    )

    op.execute(DROP_FUNCTIONS)


def downgrade() -> None:
    op.execute(SCRUB_TEXT)
    op.execute(
        "ALTER TABLE public.subtitle_versions "
        "DISABLE TRIGGER trg_subtitle_versions_immutable"
    )
    op.execute(
        "UPDATE public.subtitle_versions SET "
        "source_path = replace(replace(source_path, "
        "'master_en.srt', 'official_en.srt'), 'master_zh.srt', 'official_zh.srt')"
    )
    op.execute(
        "UPDATE public.subtitle_versions SET is_authoritative = true "
        "WHERE (kind = 'verbatim' AND format = 'srt') "
        "OR (kind = 'translated' AND language = 'zh')"
    )
    op.execute(
        "UPDATE public.subtitle_versions SET deleted_at = NULL "
        "WHERE metadata->>'retired_reason' = 'derived reference copy; not a learning source'"
    )
    op.execute(
        "ALTER TABLE public.subtitle_versions "
        "ENABLE TRIGGER trg_subtitle_versions_immutable"
    )
    op.execute(
        "UPDATE public.media_assets SET deleted_at = NULL "
        "WHERE metadata->>'retired_reason' IN ("
        "'split into master_en.srt + master_zh.srt', "
        "'renamed to master_en/master_zh')"
    )
    op.execute(DROP_FUNCTIONS)
