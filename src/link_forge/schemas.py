"""Request and response shapes."""

from __future__ import annotations

from pydantic import BaseModel, Field


class PersonIn(BaseModel):
    email: str
    first_name: str | None = None
    last_name: str | None = None
    role: str | None = None


class LinkOut(BaseModel):
    kind: str
    label: str
    url: str
    sensitivity: str
    param_style: str
    warning: str | None = None


class LinkKind(BaseModel):
    kind: str
    label: str
    sensitivity: str
    param_style: str
    roles: list[str] = []


class PasteIn(BaseModel):
    csv: str = Field(min_length=1)


class RosterOut(BaseModel):
    """Name and email only. Nothing else is needed to build a link."""

    email: str
    first_name: str | None = None
    last_name: str | None = None
    role: str | None = None
