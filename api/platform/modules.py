"""Module registry and dependency validation.

Modules are still ordinary Python packages: they expose a ``ModuleSpec`` with a
router factory and declare the ports they consume. The registry only makes the
composition explicit so a module can be disabled, degraded or replaced without
editing ``api/main.py``.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Callable, Mapping

from fastapi import APIRouter


class ModuleKind(StrEnum):
    LEARNING = "learning"
    SUPPORT = "support"


class ModuleStatus(StrEnum):
    MVP = "mvp"
    SKELETON = "skeleton"
    PLACEHOLDER = "placeholder"


@dataclass(frozen=True)
class ModuleSpec:
    id: str
    version: str
    kind: ModuleKind
    status: ModuleStatus
    api_prefix: str
    schema: str | None = None
    router_factory: Callable[[ModuleContext], APIRouter] | None = None
    requires: frozenset[str] = field(default_factory=frozenset)
    optional: frozenset[str] = field(default_factory=frozenset)
    requires_ports: frozenset[str] = field(default_factory=frozenset)
    provides: frozenset[str] = field(default_factory=frozenset)
    enabled_by_default: bool = True
    contract_version: str = "1.0"


@dataclass(frozen=True)
class ModuleContext:
    """Ports and shared services available to module router factories."""

    ports: Mapping[str, Any]

    def port(self, name: str) -> Any:
        try:
            return self.ports[name]
        except KeyError as exc:
            raise LookupError(f"port not registered: {name}") from exc


class ModuleRegistry:
    def __init__(self, specs: list[ModuleSpec], *, disabled: set[str] | None = None) -> None:
        self._specs: dict[str, ModuleSpec] = {}
        for spec in specs:
            if spec.id in self._specs:
                raise ValueError(f"duplicate module id: {spec.id}")
            self._specs[spec.id] = spec
        self._disabled = set(disabled or ())
        unknown = self._disabled - set(self._specs)
        if unknown:
            raise ValueError(f"unknown disabled modules: {sorted(unknown)}")
        self._degraded: dict[str, list[str]] = {}

    @property
    def specs(self) -> list[ModuleSpec]:
        return list(self._specs.values())

    def get(self, module_id: str) -> ModuleSpec | None:
        return self._specs.get(module_id)

    def is_enabled(self, module_id: str) -> bool:
        spec = self._specs.get(module_id)
        return bool(spec and spec.id not in self._disabled and spec.enabled_by_default)

    def missing_modules(self, spec: ModuleSpec) -> list[str]:
        return sorted(module for module in spec.requires if not self.is_enabled(module))

    def missing_ports(self, spec: ModuleSpec, context: ModuleContext) -> list[str]:
        return sorted(port for port in spec.requires_ports if port not in context.ports)

    def degraded(self) -> dict[str, list[str]]:
        return {key: list(value) for key, value in self._degraded.items()}

    def compose(self, app: Any, context: ModuleContext) -> list[ModuleSpec]:
        """Mount enabled module routers in declaration order.

        A module missing a module or port dependency is skipped and recorded as
        degraded; the rest of the application keeps running.
        """

        mounted: list[ModuleSpec] = []
        for spec in self._specs.values():
            if not self.is_enabled(spec.id):
                continue
            missing = self.missing_modules(spec)
            missing.extend(self.missing_ports(spec, context))
            if missing:
                self._degraded[spec.id] = missing
                continue
            if spec.router_factory is None:
                continue
            app.include_router(spec.router_factory(context))
            mounted.append(spec)
        return mounted

    def manifest(self, context: ModuleContext | None = None) -> dict[str, Any]:
        items = []
        for spec in self._specs.values():
            missing = self.missing_modules(spec)
            if context is not None:
                missing.extend(self.missing_ports(spec, context))
            missing = sorted(set(missing) | set(self._degraded.get(spec.id, [])))
            enabled = self.is_enabled(spec.id)
            items.append(
                {
                    "id": spec.id,
                    "version": spec.version,
                    "kind": spec.kind.value,
                    "status": spec.status.value,
                    "api_prefix": spec.api_prefix,
                    "schema": spec.schema,
                    "requires": sorted(spec.requires),
                    "optional": sorted(spec.optional),
                    "requires_ports": sorted(spec.requires_ports),
                    "provides": sorted(spec.provides),
                    "enabled": enabled,
                    "degraded": enabled and bool(missing),
                    "missing": missing,
                    "contract_version": spec.contract_version,
                    "capabilities_url": f"{spec.api_prefix}/capabilities"
                    if enabled and spec.router_factory is not None
                    else None,
                }
            )
        return {"contract_version": "1.0", "modules": items}


def disabled_from_env() -> set[str]:
    raw = os.environ.get("LANGLAB_DISABLED_MODULES", "")
    return {item.strip() for item in raw.split(",") if item.strip()}
