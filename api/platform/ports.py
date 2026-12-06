"""Port contracts shared by modules.

Ports are intentionally small ``Protocol`` definitions. Implementations live in
the platform runtime or in a module package; consumers never import another
module's service layer directly.
"""

from __future__ import annotations

from typing import Any, Mapping, Protocol, Sequence
from uuid import UUID


class LanguagePackPort(Protocol):
    def list_languages(self) -> list[dict[str, Any]]: ...

    def resolve(self, tag: str, capability: str) -> dict[str, Any]: ...

    def messages(self, tag: str) -> Mapping[str, str]: ...


class TranscriptSourcePort(Protocol):
    """Return a listening player payload for one segment."""

    def get(self, conn: Any, source_id: UUID) -> Any: ...


class EventSinkPort(Protocol):
    def append(self, conn: Any, module_id: str, events: Sequence[Any]) -> dict[str, Any]: ...


class RendererPort(Protocol):
    def render(self, document: Mapping[str, Any], options: Mapping[str, Any]) -> Mapping[str, Any]: ...
