"""Platform runtime: build the registry and its shared ports."""

from __future__ import annotations

from .events import ActivityEventSink
from .languages import language_packs
from .modules import ModuleContext, ModuleRegistry


def build_context(registry: ModuleRegistry | None = None) -> ModuleContext:
    # Imported lazily so module specs can reference the platform package while
    # the runtime is still being assembled.
    from ..domains.listening.module import ListeningTranscriptSource

    return ModuleContext(
        ports={
            "language.pack": language_packs,
            "transcript.source": ListeningTranscriptSource(),
            "event.sink": ActivityEventSink(),
        }
    )
