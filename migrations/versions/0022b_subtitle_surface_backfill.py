"""Normalise ``viewer_states.subtitle_mode`` from ``app`` to ``flow``.

Revision ID: 0022b_subtitle_surface_backfill
Revises: 0022a_subtitle_surface_expand
Create Date: 2026-12-14

Data-only follow-up to ``0022a``.  Required deploy order:

1. ``0022a`` — constraint widened, the old frontend keeps working;
2. frontend + API that speak ``flow`` / ``caption`` are served;
3. this migration.

Running it before step 2 makes the old frontend read ``flow`` for rows it used
to interpret as ``app`` (App subtitle surface disappears), which is exactly the
window this split exists to remove.

Both steps report the number of affected rows so the operator can compare the
expected impact with the actual one.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0022b_subtitle_surface_backfill"
down_revision = "0022a_subtitle_surface_expand"
branch_labels = None
depends_on = None


def _count(where: str) -> int:
    return int(
        op.get_bind()
        .execute(sa.text(f"SELECT count(*) FROM core.viewer_states WHERE {where}"))
        .scalar_one()
    )


def upgrade() -> None:
    before = _count("subtitle_mode = 'app'")
    print(f"0022b: viewer_states rows with subtitle_mode='app' before: {before}")
    op.execute("UPDATE core.viewer_states SET subtitle_mode = 'flow' WHERE subtitle_mode = 'app'")
    after = _count("subtitle_mode = 'app'")
    print(f"0022b: viewer_states rows with subtitle_mode='app' after: {after}")
    if after != 0:
        raise RuntimeError("0022b: legacy 'app' rows survived the backfill")
    op.execute("ALTER TABLE core.viewer_states ALTER COLUMN subtitle_mode SET DEFAULT 'flow'")


def downgrade() -> None:
    caption_rows = _count("subtitle_mode = 'caption'")
    if caption_rows:
        raise RuntimeError(
            "0022b downgrade blocked: core.viewer_states still holds "
            f"{caption_rows} 'caption' rows, which the pre-0022 contract cannot "
            "represent. Migrate them to 'flow' or 'app' first."
        )
    op.execute("ALTER TABLE core.viewer_states ALTER COLUMN subtitle_mode SET DEFAULT 'app'")
    before = _count("subtitle_mode = 'flow'")
    print(f"0022b: viewer_states rows with subtitle_mode='flow' before downgrade: {before}")
    op.execute("UPDATE core.viewer_states SET subtitle_mode = 'app' WHERE subtitle_mode = 'flow'")
    after = _count("subtitle_mode = 'app'")
    print(f"0022b: viewer_states rows with subtitle_mode='app' after downgrade: {after}")
