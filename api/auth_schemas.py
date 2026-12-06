"""Request/response models for authentication and identity management."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from .auth_utils import normalize_email


class MagicLinkRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)

    @field_validator("email")
    @classmethod
    def valid_email(cls, value: str) -> str:
        return normalize_email(value)


class MagicLinkAccepted(BaseModel):
    status: Literal["accepted"] = "accepted"
    message: str


class AuthUserOut(BaseModel):
    id: UUID
    email: str | None
    display_name: str
    role: str
    created_at: datetime


class IdentityOut(BaseModel):
    id: UUID
    identity_type: str
    identifier: str
    display_name: str | None
    is_primary: bool
    verified_at: datetime | None
    last_used_at: datetime | None
    created_at: datetime


class MeOut(BaseModel):
    user: AuthUserOut
    identities: list[IdentityOut]
    session_expires_at: datetime


class ProfileUpdate(BaseModel):
    display_name: str = Field(min_length=1, max_length=80)

    @field_validator("display_name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("display_name must not be blank")
        return cleaned


class MessageOut(BaseModel):
    status: str
    message: str
