-- LangLab data verification (9 schemas, 114 base tables, 12 views).
-- Run after migrations + seeds:
--   psql -d langlab -v ON_ERROR_STOP=1 -f db/verify.sql
-- Any failed assertion raises an exception and exits non-zero.

\echo '== schema'
DO $$
DECLARE
    n integer;
    expected record;
BEGIN
    SELECT count(*) INTO n
    FROM information_schema.tables
    WHERE table_schema IN ('public','core','listening','speaking','reading',
                           'writing','guidance','language','research')
      AND table_type = 'BASE TABLE';
    IF n <> 114 THEN RAISE EXCEPTION 'expected 114 base tables, got %', n; END IF;

    SELECT count(*) INTO n
    FROM information_schema.tables
    WHERE table_schema IN ('public','core','listening','speaking','reading',
                           'writing','guidance','language','research')
      AND table_type = 'VIEW';
    IF n <> 12 THEN RAISE EXCEPTION 'expected 12 views, got %', n; END IF;

    SELECT count(DISTINCT table_schema) INTO n
    FROM information_schema.tables
    WHERE table_schema IN ('public','core','listening','speaking','reading',
                           'writing','guidance','language','research');
    IF n <> 9 THEN RAISE EXCEPTION 'expected 9 schemas, got %', n; END IF;

    FOR expected IN
        SELECT * FROM (VALUES
            ('public',36),('core',17),('listening',4),('speaking',6),('reading',12),
            ('writing',9),('guidance',7),('language',7),('research',16)
        ) AS t(schema_name, table_count)
    LOOP
        SELECT count(*) INTO n
        FROM information_schema.tables
        WHERE table_schema = expected.schema_name AND table_type = 'BASE TABLE';
        IF n <> expected.table_count THEN
            RAISE EXCEPTION 'schema % expected % base tables, got %',
                expected.schema_name, expected.table_count, n;
        END IF;
    END LOOP;

    FOR expected IN
        SELECT * FROM (VALUES ('public',2),('core',7),('research',3))
            AS t(schema_name, view_count)
    LOOP
        SELECT count(*) INTO n
        FROM information_schema.tables
        WHERE table_schema = expected.schema_name AND table_type = 'VIEW';
        IF n <> expected.view_count THEN
            RAISE EXCEPTION 'schema % expected % views, got %',
                expected.schema_name, expected.view_count, n;
        END IF;
    END LOOP;

    SELECT count(*) INTO n
    FROM information_schema.tables
    WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
      AND table_name <> 'alembic_version';
    IF n <> 35 THEN RAISE EXCEPTION 'expected 35 application tables in public, got %', n; END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector') THEN
        RAISE EXCEPTION 'pgvector extension missing';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_indexes
        WHERE schemaname = 'public' AND indexname = 'idx_embeddings_hnsw'
          AND indexdef ILIKE '%hnsw%'
    ) THEN
        RAISE EXCEPTION 'HNSW index missing';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_views WHERE schemaname = 'public' AND viewname = 'v_segment_stats') THEN
        RAISE EXCEPTION 'v_segment_stats missing';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_views WHERE schemaname = 'public' AND viewname = 'v_video_catalog') THEN
        RAISE EXCEPTION 'v_video_catalog missing';
    END IF;
END $$;

\echo '== auth / identity'
DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['user_identities','user_credentials','sessions','magic_link_tokens','auth_events'] LOOP
        IF to_regclass('public.' || t) IS NULL THEN
            RAISE EXCEPTION 'auth table % missing', t;
        END IF;
    END LOOP;
    IF (SELECT is_nullable FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'users' AND column_name = 'email') <> 'YES' THEN
        RAISE EXCEPTION 'users.email must be nullable (primary email is a binding)';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_indexes
        WHERE schemaname = 'public' AND indexname = 'uq_user_identities_active'
    ) THEN
        RAISE EXCEPTION 'active identity uniqueness index missing';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_indexes
        WHERE schemaname = 'public' AND indexname = 'uq_user_identities_one_primary'
    ) THEN
        RAISE EXCEPTION 'one-primary identity index missing';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_trigger
        WHERE tgname = 'trg_auth_events_immutable' AND NOT tgisinternal
    ) THEN
        RAISE EXCEPTION 'auth_events immutability trigger missing';
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'auth_events'::regclass AND contype = 'f'
    ) THEN
        RAISE EXCEPTION 'auth_events must not have FKs that rewrite audit rows';
    END IF;
END $$;

\echo '== segment corpus'
DO $$
DECLARE
    s record;
BEGIN
    SELECT * INTO s FROM v_segment_stats;
    IF s.utterance_count <> 66 THEN RAISE EXCEPTION 'utterances %, expected 66', s.utterance_count; END IF;
    IF s.word_occurrence_count <> 701 THEN RAISE EXCEPTION 'occurrences %, expected 701', s.word_occurrence_count; END IF;
    IF s.distinct_word_count <> 275 THEN RAISE EXCEPTION 'distinct words %, expected 275', s.distinct_word_count; END IF;
    IF s.speaker_count <> 2 THEN RAISE EXCEPTION 'speakers %, expected 2', s.speaker_count; END IF;
    IF s.pause_count <> 13 THEN RAISE EXCEPTION 'pauses %, expected 13', s.pause_count; END IF;
    IF s.start_seconds <> 0 OR s.end_seconds <> 224.6 THEN
        RAISE EXCEPTION 'unexpected segment bounds %-%', s.start_seconds, s.end_seconds;
    END IF;
END $$;

\echo '== catalog / provenance'
DO $$
DECLARE
    n integer;
    title text;
BEGIN
    IF (SELECT count(*) FROM video_sources WHERE external_id = 'BV136HQ6WEY8') <> 1 THEN
        RAISE EXCEPTION 'expected exactly one BV136HQ6WEY8';
    END IF;
    SELECT v.title INTO title
    FROM video_sources v JOIN platforms p ON p.id = v.platform_id
    WHERE p.slug = 'bilibili' AND v.external_id = 'BV136HQ6WEY8';
    IF title IS NULL OR title NOT LIKE '%HQTS%' THEN
        RAISE EXCEPTION 'unexpected video title %', title;
    END IF;
    SELECT count(*) INTO n FROM content_selections WHERE reason = '第1段字幕加工验证';
    IF n <> 1 THEN RAISE EXCEPTION 'expected one selection reason, got %', n; END IF;
    IF (SELECT count(*) FROM discovery_queries) < 1 THEN RAISE EXCEPTION 'discovery query missing'; END IF;
    IF (SELECT count(*) FROM video_topics) <> 4 THEN RAISE EXCEPTION 'expected 4 video topics'; END IF;
END $$;

\echo '== assets / subtitles / jobs'
DO $$
DECLARE
    n integer;
    expected_assets integer := coalesce(
        nullif(current_setting('langlab.expected_assets', true), '')::int, 8);
    expected_jobs integer := coalesce(
        nullif(current_setting('langlab.expected_jobs', true), '')::int, 6);
BEGIN
    IF (SELECT count(*) FROM media_assets WHERE deleted_at IS NULL) <> expected_assets THEN
        RAISE EXCEPTION 'expected % assets', expected_assets;
    END IF;
    IF (SELECT count(*) FROM media_assets WHERE sha256 !~ '^[0-9a-f]{64}$') <> 0 THEN
        RAISE EXCEPTION 'invalid sha256 value';
    END IF;
    IF (SELECT count(*) FROM subtitle_versions WHERE deleted_at IS NULL) <> 2 THEN
        RAISE EXCEPTION 'expected 2 subtitle versions';
    END IF;
    IF (SELECT count(*) FROM subtitle_versions WHERE is_authoritative) <> 0 THEN
        RAISE EXCEPTION 'expected no authoritative subtitle';
    END IF;
    IF EXISTS (
        SELECT 1 FROM subtitle_versions
        WHERE deleted_at IS NULL AND metadata->>'verification' IS NULL
    ) THEN
        RAISE EXCEPTION 'subtitle version without verification status';
    END IF;
    IF (SELECT count(*) FROM processing_jobs WHERE status <> 'succeeded') <> 0 THEN
        RAISE EXCEPTION 'unexpected non-succeeded job';
    END IF;
    IF (SELECT count(*) FROM processing_jobs) <> expected_jobs THEN
        RAISE EXCEPTION 'expected % processing jobs', expected_jobs;
    END IF;
END $$;

\echo '== data identity (2A)'
DO $$
DECLARE
    n integer;
    t text;
BEGIN
    IF to_regclass('core.alignment_versions') IS NULL THEN
        RAISE EXCEPTION 'core.alignment_versions missing';
    END IF;
    IF to_regclass('core.content_items') IS NULL THEN
        RAISE EXCEPTION 'core.content_items missing';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'utterances'
          AND column_name = 'subtitle_version_id'
    ) THEN
        RAISE EXCEPTION 'utterances.subtitle_version_id missing';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'core' AND table_name = 'alignment_units'
          AND column_name = 'alignment_version_id'
    ) THEN
        RAISE EXCEPTION 'core.alignment_units.alignment_version_id missing';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_trigger
        WHERE tgname = 'trg_subtitle_versions_immutable' AND NOT tgisinternal
    ) THEN
        RAISE EXCEPTION 'subtitle immutability trigger missing';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_trigger
        WHERE tgname = 'trg_alignment_units_immutable' AND NOT tgisinternal
    ) THEN
        RAISE EXCEPTION 'alignment immutability trigger missing';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_indexes
        WHERE schemaname = 'public' AND indexname = 'uq_utterances_version_idx'
    ) THEN
        RAISE EXCEPTION 'utterances version uniqueness index missing';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_indexes
        WHERE schemaname = 'core' AND indexname = 'uq_alignment_units_version'
    ) THEN
        RAISE EXCEPTION 'alignment version uniqueness index missing';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM core.alignment_versions) THEN
        RAISE EXCEPTION 'no alignment version rows (run seed-listening)';
    END IF;
    IF EXISTS (
        SELECT 1 FROM public.subtitle_versions
        WHERE content_hash IS DISTINCT FROM
              encode(sha256(convert_to(COALESCE(content, ''), 'UTF8')), 'hex')
    ) THEN
        RAISE EXCEPTION 'subtitle content_hash mismatch';
    END IF;
    IF EXISTS (SELECT 1 FROM public.utterances WHERE subtitle_version_id IS NULL) THEN
        RAISE EXCEPTION 'utterances without subtitle_version_id';
    END IF;
    IF EXISTS (SELECT 1 FROM core.alignment_units WHERE alignment_version_id IS NULL) THEN
        RAISE EXCEPTION 'alignment units without alignment_version_id';
    END IF;

    FOREACH t IN ARRAY ARRAY[
        'core.activity_events', 'core.hint_states', 'core.onboarding_states',
        'guidance.events', 'guidance.sessions', 'reading.events',
        'writing.events', 'writing.item_usage', 'writing.sessions'
    ] LOOP
        EXECUTE format(
            'SELECT count(*) FROM %s x JOIN core.content_items ci ON ci.id = x.content_item_uuid '
            'WHERE x.content_item_id IS NOT NULL AND ci.source_id <> x.content_item_id', t
        ) INTO n;
        IF n <> 0 THEN
            RAISE EXCEPTION '% has % content_item_uuid/content_item_id mismatches', t, n;
        END IF;
    END LOOP;
END $$;

\echo '== research envelope + lexicon (2B)'
DO $$
DECLARE
    words_n integer;
    lemmas_n integer;
    forms_n integer;
BEGIN
    IF to_regclass('core.lemmas') IS NULL THEN
        RAISE EXCEPTION 'core.lemmas missing';
    END IF;
    IF to_regclass('core.word_forms') IS NULL THEN
        RAISE EXCEPTION 'core.word_forms missing';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'listening' AND table_name = 'events'
          AND column_name = 'envelope_version'
    ) THEN
        RAISE EXCEPTION 'listening.events.envelope_version missing';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'listening' AND table_name = 'events'
          AND column_name = 'content_version_id'
    ) THEN
        RAISE EXCEPTION 'listening.events.content_version_id missing';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'core' AND table_name = 'activity_events'
          AND column_name = 'content_version_id'
    ) THEN
        RAISE EXCEPTION 'core.activity_events.content_version_id missing';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'words'
          AND column_name IN ('lemma_id', 'word_form_id')
        GROUP BY table_name HAVING count(*) = 2
    ) THEN
        RAISE EXCEPTION 'words.lemma_id/word_form_id missing';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'word_occurrences'
          AND column_name = 'word_form_id'
    ) THEN
        RAISE EXCEPTION 'word_occurrences.word_form_id missing';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'listening.events'::regclass AND contype = 'c'
          AND pg_get_constraintdef(oid) LIKE '%envelope_version%'
    ) THEN
        RAISE EXCEPTION 'listening.events envelope_version check missing';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'core.activity_events'::regclass
          AND conname = 'activity_events_event_type_check'
          AND pg_get_constraintdef(oid) LIKE '%session_start%'
    ) THEN
        RAISE EXCEPTION 'core.activity_events event_type whitelist missing listening types';
    END IF;

    SELECT count(*) INTO words_n FROM words;
    SELECT count(*) INTO lemmas_n FROM core.lemmas;
    SELECT count(*) INTO forms_n FROM core.word_forms;
    IF lemmas_n <> words_n OR forms_n <> words_n THEN
        RAISE EXCEPTION 'lemma/form/word counts differ: %/%/%', lemmas_n, forms_n, words_n;
    END IF;
    IF EXISTS (SELECT 1 FROM words WHERE lemma_id IS NULL OR word_form_id IS NULL) THEN
        RAISE EXCEPTION 'words without lemma/form link';
    END IF;
    IF EXISTS (
        SELECT 1 FROM words w JOIN core.lemmas l ON l.id = w.lemma_id
        WHERE l.language <> w.language OR l.normalized <> w.normalized
    ) THEN
        RAISE EXCEPTION 'words.lemma_id points at a mismatched lemma';
    END IF;
    IF EXISTS (
        SELECT 1 FROM words w JOIN core.word_forms f ON f.id = w.word_form_id
        WHERE f.lemma_id <> w.lemma_id
           OR f.language <> w.language
           OR f.normalized <> w.normalized
    ) THEN
        RAISE EXCEPTION 'words.word_form_id points at a mismatched form';
    END IF;
    IF EXISTS (SELECT 1 FROM word_occurrences WHERE word_form_id IS NULL) THEN
        RAISE EXCEPTION 'word occurrences without word_form_id';
    END IF;
    IF EXISTS (
        SELECT 1 FROM word_occurrences wo JOIN words w ON w.id = wo.word_id
        WHERE wo.word_form_id <> w.word_form_id
    ) THEN
        RAISE EXCEPTION 'occurrence word_form_id differs from its word';
    END IF;

    IF EXISTS (
        SELECT 1 FROM listening.events le
        LEFT JOIN core.activity_events ae
          ON ae.module_id = 'listening'
         AND ae.session_id = le.session_id
         AND ae.client_event_id = le.client_event_id
        WHERE le.envelope_version = 1 AND ae.id IS NULL
    ) THEN
        RAISE EXCEPTION 'new listening events without core envelope copy';
    END IF;
    IF EXISTS (
        SELECT 1 FROM core.activity_events ae
        LEFT JOIN listening.events le
          ON le.session_id = ae.session_id
         AND le.client_event_id = ae.client_event_id
        WHERE ae.module_id = 'listening' AND le.id IS NULL
    ) THEN
        RAISE EXCEPTION 'core listening envelope copies without module event';
    END IF;
    IF EXISTS (
        SELECT 1 FROM listening.events le
        JOIN core.activity_events ae
          ON ae.module_id = 'listening'
         AND ae.session_id = le.session_id
         AND ae.client_event_id = le.client_event_id
        WHERE le.envelope_version = 1 AND (
            ae.event_type IS DISTINCT FROM le.event_type
            OR ae.research_id IS DISTINCT FROM le.research_id
            OR ae.content_item_id IS DISTINCT FROM le.segment_id::text
            OR ae.content_version_id IS DISTINCT FROM le.content_version_id
            OR ae.annotation_id IS DISTINCT FROM le.alignment_unit_id::text
            OR ae.client_ts IS DISTINCT FROM le.client_ts
            OR (le.segment_id IS NOT NULL AND NOT EXISTS (
                SELECT 1 FROM core.content_items ci
                WHERE ci.id = ae.content_item_uuid
                  AND ci.module = 'listening' AND ci.kind = 'segment'
                  AND ci.source_id = le.segment_id::text))
        )
    ) THEN
        RAISE EXCEPTION 'new listening envelope field mismatch';
    END IF;
    IF EXISTS (
        SELECT 1 FROM listening.events le
        LEFT JOIN core.alignment_versions av ON av.id = le.content_version_id
        WHERE le.envelope_version = 1 AND le.content_version_id IS NOT NULL AND av.id IS NULL
    ) THEN
        RAISE EXCEPTION 'listening event content_version_id points at a missing version';
    END IF;
END $$;


DO $$
BEGIN
    IF (SELECT count(*) FROM words WHERE normalized = 'commitment') <> 1 THEN
        RAISE EXCEPTION 'commitment word missing/duplicated';
    END IF;
    IF (SELECT count(*) FROM word_occurrences wo JOIN words w ON w.id = wo.word_id WHERE w.normalized = 'commitment') <> 3 THEN
        RAISE EXCEPTION 'commitment occurrence count mismatch';
    END IF;
    IF (SELECT count(*) FROM word_occurrences wo JOIN words w ON w.id = wo.word_id WHERE w.normalized = 'you') <> 11 THEN
        RAISE EXCEPTION 'you occurrence count mismatch';
    END IF;
    IF (SELECT count(*) FROM word_occurrences wo JOIN words w ON w.id = wo.word_id WHERE w.normalized = 'sit') <> 1 THEN
        RAISE EXCEPTION 'sit occurrence count mismatch';
    END IF;
    IF (SELECT count(*) FROM phrases) <> 3 THEN RAISE EXCEPTION 'expected 3 phrases'; END IF;
    IF (SELECT count(*) FROM grammar_patterns) <> 3 THEN RAISE EXCEPTION 'expected 3 grammar patterns'; END IF;
    IF (SELECT count(*) FROM word_senses) <> 3 THEN RAISE EXCEPTION 'expected 3 senses'; END IF;
    IF (SELECT count(*) FROM language_notes WHERE review_status <> 'draft') <> 0 THEN
        RAISE EXCEPTION 'seed notes must remain drafts';
    END IF;
END $$;

\echo '== search'
DO $$
DECLARE
    n integer;
BEGIN
    SELECT count(*) INTO n
    FROM utterances
    WHERE text_tsv @@ websearch_to_tsquery('english', 'commitment');
    IF n <> 4 THEN RAISE EXCEPTION 'commitment FTS expected 4, got %', n; END IF;
END $$;

\echo '== empty-by-design tables'
DO $$
DECLARE
    t text;
    n integer;
BEGIN
    FOREACH t IN ARRAY ARRAY['learning_goals','practice_sessions','practice_events','mastery_states','point_ledger','embeddings'] LOOP
        EXECUTE format('SELECT count(*) FROM %I', t) INTO n;
        IF n <> 0 THEN RAISE EXCEPTION '% must be empty, got %', t, n; END IF;
    END LOOP;
END $$;

\echo '== summary'
SELECT 'schemas' AS metric, count(DISTINCT table_schema)::text AS value
FROM information_schema.tables
WHERE table_schema IN ('public','core','listening','speaking','reading',
                       'writing','guidance','language','research')
UNION ALL SELECT 'tables', count(*)::text
FROM information_schema.tables
WHERE table_schema IN ('public','core','listening','speaking','reading',
                       'writing','guidance','language','research')
  AND table_type = 'BASE TABLE'
UNION ALL SELECT 'views', count(*)::text
FROM information_schema.tables
WHERE table_schema IN ('public','core','listening','speaking','reading',
                       'writing','guidance','language','research')
  AND table_type = 'VIEW'
UNION ALL SELECT 'utterances', count(*)::text FROM utterances
UNION ALL SELECT 'word_occurrences', count(*)::text FROM word_occurrences
UNION ALL SELECT 'distinct_words', count(*)::text FROM words
UNION ALL SELECT 'speakers', count(*)::text FROM speakers
UNION ALL SELECT 'pauses', count(*)::text FROM pauses
UNION ALL SELECT 'assets', count(*)::text FROM media_assets WHERE deleted_at IS NULL
UNION ALL SELECT 'jobs', count(*)::text FROM processing_jobs
UNION ALL SELECT 'subtitle_versions', count(*)::text FROM subtitle_versions
UNION ALL SELECT 'alignment_versions', count(*)::text FROM core.alignment_versions
UNION ALL SELECT 'content_items', count(*)::text FROM core.content_items
UNION ALL SELECT 'content_items_legacy', count(*)::text FROM core.content_items WHERE is_legacy
UNION ALL SELECT 'listening_envelope_new', count(*)::text FROM listening.events WHERE envelope_version = 1
UNION ALL SELECT 'lemmas', count(*)::text FROM core.lemmas
UNION ALL SELECT 'word_forms', count(*)::text FROM core.word_forms
UNION ALL SELECT 'occurrences_with_form', count(*)::text FROM word_occurrences WHERE word_form_id IS NOT NULL
UNION ALL SELECT 'commitment_hits', count(*)::text FROM utterances
          WHERE text_tsv @@ websearch_to_tsquery('english', 'commitment');

\echo 'ALL CHECKS PASSED'
