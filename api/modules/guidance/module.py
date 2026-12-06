"""Guidance module placeholder.

Stage 1 registers guidance so the shell can compose it, but deliberately does
not mount a router: the guidance service, LLM adapter and persistence are v0.4.
"""

from __future__ import annotations

from ...platform.modules import ModuleKind, ModuleSpec, ModuleStatus

MODULE = ModuleSpec(
    id="guidance",
    version="0.3.0",
    kind=ModuleKind.SUPPORT,
    status=ModuleStatus.PLACEHOLDER,
    api_prefix="/api/v1/guidance",
    schema="guidance",
    router_factory=None,
    requires_ports=frozenset({"language.pack"}),
    contract_version="1.0",
)
