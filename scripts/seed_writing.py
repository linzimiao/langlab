#!/usr/bin/env python3
"""Seed deterministic writing tasks built from the demo learned content.

The JSON file is the source of truth. Task instructions and rubrics are produced
by the same rules used by the runtime generator, so seed and generated prompts
stay consistent. IDs are UUIDv5 values derived from the slug, making reruns and
test databases agree.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import create_engine, text

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from api.domains.writing.service import build_instruction_text, build_rubric  # noqa: E402
from api.settings import settings  # noqa: E402

SEED_PATH = ROOT / "data" / "writing" / "prompts_seed.json"
NAMESPACE = NAMESPACE_URL


def main() -> None:
    payload = json.loads(SEED_PATH.read_text(encoding="utf-8"))
    engine = create_engine(settings.database_url, future=True)
    seeded = 0
    with engine.begin() as conn:
        for prompt in payload["prompts"]:
            prompt_id = str(uuid5(NAMESPACE, payload["namespace"] + prompt["slug"]))
            targets = prompt["target_items"]
            instructions = build_instruction_text(
                prompt["genre"],
                prompt["difficulty"],
                prompt["level"],
                prompt.get("goal"),
                prompt.get("interests", []),
                targets,
            )
            rubric = build_rubric(prompt["difficulty"], targets)
            metadata = {
                "generator_version": "writing-rules-v1",
                "genre": prompt["genre"],
                "difficulty": prompt["difficulty"],
                "target_count": len(targets),
                "seed_slug": prompt["slug"],
            }
            conn.execute(
                text(
                    """
                    INSERT INTO writing.prompts
                        (id, title, prompt, genre, level, rubric, status, difficulty,
                         goal, interests, target_items, instructions_zh, source,
                         generator_version, metadata)
                    VALUES
                        (:id, :title, :prompt, :genre, :level, CAST(:rubric AS jsonb),
                         'published', :difficulty, :goal, :interests,
                         CAST(:target_items AS jsonb), :instructions_zh, 'seed',
                         :generator_version, CAST(:metadata AS jsonb))
                    ON CONFLICT (id) DO UPDATE SET
                        title = EXCLUDED.title,
                        prompt = EXCLUDED.prompt,
                        genre = EXCLUDED.genre,
                        level = EXCLUDED.level,
                        rubric = EXCLUDED.rubric,
                        status = 'published',
                        difficulty = EXCLUDED.difficulty,
                        goal = EXCLUDED.goal,
                        interests = EXCLUDED.interests,
                        target_items = EXCLUDED.target_items,
                        instructions_zh = EXCLUDED.instructions_zh,
                        source = EXCLUDED.source,
                        generator_version = EXCLUDED.generator_version,
                        metadata = EXCLUDED.metadata,
                        updated_at = now()
                    """
                ),
                {
                    "id": prompt_id,
                    "title": prompt["title"],
                    "prompt": instructions,
                    "genre": prompt["genre"],
                    "level": prompt["level"],
                    "rubric": json.dumps(rubric, ensure_ascii=False),
                    "difficulty": prompt["difficulty"],
                    "goal": prompt.get("goal"),
                    "interests": prompt.get("interests", []),
                    "target_items": json.dumps(targets, ensure_ascii=False),
                    "instructions_zh": instructions,
                    "generator_version": "writing-rules-v1",
                    "metadata": json.dumps(metadata, ensure_ascii=False),
                },
            )
            seeded += 1
        total = conn.execute(
            text("SELECT count(*) FROM writing.prompts WHERE status = 'published'")
        ).scalar_one()
    print(
        json.dumps(
            {
                "version": payload["version"],
                "prompts_processed": seeded,
                "published_prompts": total,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
