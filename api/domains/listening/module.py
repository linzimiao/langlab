"""Listening module spec and its transcript port implementation."""

from __future__ import annotations

from uuid import UUID

from ...platform.modules import ModuleKind, ModuleSpec, ModuleStatus
from . import service
from .router import router


class ListeningTranscriptSource:
    """Expose the listening player payload through the transcript.source port."""

    def get(self, conn, source_id: UUID):
        return service.get_player(conn, source_id)


MODULE = ModuleSpec(
    id="listening",
    version="0.3.0",
    kind=ModuleKind.LEARNING,
    status=ModuleStatus.MVP,
    api_prefix="/api/v1/listening",
    schema="listening",
    router_factory=lambda _context: router,
    provides=frozenset({"transcript.source", "alignment.anchor", "media.playback"}),
    contract_version="1.0",
)
