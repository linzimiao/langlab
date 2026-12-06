"""Domain packages for the modular monolith.

Each domain owns its router, service and Pydantic contract. Domains may import
``api.core``-level helpers and the shared ``api.auth`` dependency, but must not
import another domain's service module. Shared data is reached through the
``core`` schema/view contract, not by joining another domain's tables.
"""
