"""Widen ``viewer_states.subtitle_mode`` to the new subtitle surfaces.

Revision ID: 0022a_subtitle_surface_expand
Revises: 0021_subtitle_provenance
Create Date: 2026-12-14

The workbench replaces the legacy ``app`` reading surface with two mutually
exclusive surfaces, ``flow`` (default) and ``caption``.  This migration is
**DDL only**: it swaps the CHECK constraint so both the legacy value and the new
values are accepted.  It deliberately does not rewrite rows and does not touch
the column default, so it is safe to apply while the previous frontend is still
the one being served.

Row normalisation (``app`` -> ``flow``) and the new ``DEFAULT 'flow'`` live in
``0022b_subtitle_surface_backfill`` and must run **after** the frontend that
understands ``flow`` is deployed.  Readers never depend on that backfill: the
API normalises ``app``/NULL to ``flow`` on read and write
(``api/workbench.py::_subtitle_surface``).
"""

from __future__ import annotations

from alembic import op

revision = "0022a_subtitle_surface_expand"
down_revision = "0021_subtitle_provenance"
branch_labels = None
depends_on = None

NEW_MODES = ("flow", "caption", "original", "off", "app")
LEGACY_MODES = ("app", "original", "off")


def _check(modes: tuple[str, ...]) -> str:
    listed = ", ".join(f"'{mode}'" for mode in modes)
    return f"CHECK (subtitle_mode IN ({listed}))"


def upgrade() -> None:
    op.execute(
        "ALTER TABLE core.viewer_states "
        "DROP CONSTRAINT IF EXISTS viewer_states_subtitle_mode_check"
    )
    op.execute(
        "ALTER TABLE core.viewer_states ADD CONSTRAINT viewer_states_subtitle_mode_check "
        + _check(NEW_MODES)
    )


def downgrade() -> None:
    # Fails loudly when rows already hold 'flow'/'caption': the pre-0022
    # contract cannot represent them, so rollback requires an explicit data
    # decision in 0022b's downgrade rather than a silent coercion here.
    op.execute(
        "ALTER TABLE core.viewer_states "
        "DROP CONSTRAINT IF EXISTS viewer_states_subtitle_mode_check"
    )
    op.execute(
        "ALTER TABLE core.viewer_states ADD CONSTRAINT viewer_states_subtitle_mode_check "
        + _check(LEGACY_MODES)
    )
