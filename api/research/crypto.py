"""Pseudonymous identifiers and the encrypted PII vault.

The vault is deliberately tiny: research exports, metric SQL and the admin
dashboard never touch it. A single symmetric key comes from ``RESEARCH_PII_KEY``
and is stretched with SHA-256 so operators can rotate by supplying a new
passphrase. Ciphertext is bound to ``subject_id`` and ``field`` to prevent
copying a value between subjects.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
from uuid import UUID

from cryptography.fernet import Fernet, InvalidToken

from ..settings import settings


def new_research_id() -> str:
    return f"rs_{secrets.token_hex(16)}"


def _fernet() -> Fernet:
    digest = hashlib.sha256(settings.research_pii_key.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_pii(subject_id: UUID, field: str, value: str) -> bytes:
    payload = f"{subject_id}|{field}|{value}".encode()
    return _fernet().encrypt(payload)


def decrypt_pii(subject_id: UUID, field: str, ciphertext: bytes) -> str:
    try:
        payload = _fernet().decrypt(ciphertext).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("PII ciphertext cannot be decrypted with the current key") from exc
    prefix = f"{subject_id}|{field}|"
    if not payload.startswith(prefix):
        raise ValueError("PII ciphertext is bound to a different subject or field")
    return payload[len(prefix) :]


def valid_contact_email(value: str) -> bool:
    candidate = value.strip()
    if len(candidate) > 320 or candidate.count("@") != 1:
        return False
    local, domain = candidate.split("@", 1)
    return bool(local and domain and "." in domain and " " not in candidate)
