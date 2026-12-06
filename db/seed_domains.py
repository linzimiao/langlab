#!/usr/bin/env python3
"""Seed the reading and writing skeleton with one derived demo item each.

Both items point back to Segment 01 so the four-domain skeleton is exercisable
without inventing new content. IDs are deterministic UUIDv5 values; repeated
runs update in place.

Usage:
    python3 db/seed_domains.py [--segment-id UUID]
"""

from __future__ import annotations

import argparse
import json
import os
import uuid

import psycopg

NAMESPACE = uuid.UUID("5d8a2e52-5e7b-4a1c-9a06-6f4f2d3f0f01")
DEFAULT_DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql:///langlab").replace(
    "postgresql+psycopg://", "postgresql://", 1
)


def _plain_url(url: str) -> str:
    return url.replace("postgresql+psycopg://", "postgresql://", 1)


def _segment(conn: psycopg.Connection, segment_id: str | None) -> dict:
    if segment_id:
        row = conn.execute(
            """
            SELECT id, title, summary FROM segments
            WHERE id = %s AND deleted_at IS NULL
            """,
            (segment_id,),
        ).fetchone()
    else:
        row = conn.execute(
            """
            SELECT id, title, summary FROM segments
            WHERE deleted_at IS NULL ORDER BY idx LIMIT 1
            """
        ).fetchone()
    if row is None:
        raise SystemExit("no segment found; run make seed first")
    return {"id": str(row[0]), "title": row[1], "summary": row[2]}


def _passage_body(conn: psycopg.Connection, segment_id: str) -> str:
    rows = conn.execute(
        """
        SELECT sp.display_name, u.text
        FROM utterances u JOIN speakers sp ON sp.id = u.speaker_id
        WHERE u.segment_id = %s
        ORDER BY u.idx
        """,
        (segment_id,),
    ).fetchall()
    return "\n".join(f"{speaker}: {text}" for speaker, text in rows)


def seed(conn: psycopg.Connection, segment_id: str | None = None) -> dict:
    segment = _segment(conn, segment_id)
    body = _passage_body(conn, segment["id"])
    passage_id = str(uuid.uuid5(NAMESPACE, f"reading:{segment['id']}"))
    prompt_id = str(uuid.uuid5(NAMESPACE, f"writing:{segment['id']}"))

    conn.execute(
        """
        INSERT INTO reading.passages
            (id, segment_id, title, body, language, level, source, status, metadata)
        VALUES (%s, %s, %s, %s, 'en', 'B1', 'derived', 'published', %s)
        ON CONFLICT (id) DO UPDATE SET
            title = EXCLUDED.title,
            body = EXCLUDED.body,
            metadata = EXCLUDED.metadata,
            updated_at = now()
        """,
        (
            passage_id,
            segment["id"],
            f"{segment['title'] or 'Segment'} · 逐字稿精读",
            body,
            json.dumps({"generated_by": "seed_domains", "words": len(body.split())}, ensure_ascii=False),
        ),
    )

    rubric = {
        "task": "用英文复述对话中的主要事件与转折（120-180 词）",
        "criteria": [
            {"name": "内容完整度", "weight": 0.4, "checks": ["覆盖开头目的", "覆盖冲突", "覆盖结果"]},
            {"name": "语言准确度", "weight": 0.35, "checks": ["时态一致", "常用搭配", "拼写与标点"]},
            {"name": "组织连贯", "weight": 0.25, "checks": ["段落顺序", "连接词", "指代清晰"]},
        ],
        "reference_segment": segment["id"],
    }
    conn.execute(
        """
        INSERT INTO writing.prompts
            (id, title, prompt, genre, level, source_segment_id, rubric, status)
        VALUES (%s, %s, %s, 'retell', 'B1', %s, %s, 'published')
        ON CONFLICT (id) DO UPDATE SET
            title = EXCLUDED.title,
            prompt = EXCLUDED.prompt,
            rubric = EXCLUDED.rubric,
            updated_at = now()
        """,
        (
            prompt_id,
            f"{segment['title'] or 'Segment'} · 复述写作",
            "回看这段对话（可先做听力精听），然后用英文写一段复述："
            "谁在什么场景下想做什么、遇到什么阻碍、最后结果如何。"
            "尽量使用材料里出现过的表达，不要逐句抄写。",
            segment["id"],
            json.dumps(rubric, ensure_ascii=False),
        ),
    )
    conn.commit()
    return {
        "segment_id": segment["id"],
        "reading_passage_id": passage_id,
        "writing_prompt_id": prompt_id,
        "passage_words": len(body.split()),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--segment-id", default=None)
    parser.add_argument("--database-url", default=DEFAULT_DATABASE_URL)
    args = parser.parse_args()
    with psycopg.connect(_plain_url(args.database_url)) as conn:
        result = seed(conn, args.segment_id)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
