"""Pure content-version resolution for the workbench slice.

The resolver is deliberately side-effect free so the same rules can be reused
by the API read path, personal overlays and (later) attempts.  It never rebinds
a caller that expected an older version onto the current pointer: the old id is
returned with ``stale=True`` and the caller decides whether to keep it or drop
the payload.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class VersionResolution:
    content_version_id: str | None
    stale: bool
    missing: bool = False
    reason: str = "current"


def resolve_version(
    current_version_id: str,
    *,
    requested_version_id: str | None = None,
    expected_version_id: str | None = None,
    available_version_ids: set[str] | None = None,
) -> VersionResolution:
    """Resolve which immutable content version a read should use.

    ``requested_version_id`` explicitly opens a historical version.  An
    unavailable requested version is a hard miss (HTTP 410 upstream).
    ``expected_version_id`` is what the client believes is current; a mismatch
    returns the expected version with ``stale=True`` when it still exists, and
    the current pointer with ``missing=True`` when it does not.  In neither case
    is the caller silently rebound to the new pointer.
    """

    available = set(available_version_ids or ())
    available.add(current_version_id)

    if requested_version_id is not None:
        if requested_version_id not in available:
            return VersionResolution(None, stale=True, missing=True, reason="missing")
        return VersionResolution(requested_version_id, stale=False, reason="requested")

    if expected_version_id is not None and expected_version_id != current_version_id:
        if expected_version_id in available:
            return VersionResolution(expected_version_id, stale=True, reason="version_moved")
        return VersionResolution(current_version_id, stale=True, missing=True, reason="version_missing")

    return VersionResolution(current_version_id, stale=False, reason="current")
