"""Response shapes for the public API."""
from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


class PinSummary(BaseModel):
    id: int
    lang: str = "en"
    latitude: float
    longitude: float
    zoom: int
    title: str
    author: str
    tags: list[str] = Field(default_factory=list)
    private: bool = False
    story_format: str = "markdown"
    mine: bool = False


class StoryItem(BaseModel):
    text: str
    pin: int | None = None


class StoryRow(BaseModel):
    format: str
    markdown: str | None = None
    label: str | None = None
    value: str | None = None
    text: str | None = None
    url: str | None = None
    items: list[StoryItem] | None = None


class PinDetail(PinSummary):
    story: str = ""
    story_html: str = ""
    rows: list[StoryRow] = Field(default_factory=list)


class TagCount(BaseModel):
    name: str
    count: int


class Health(BaseModel):
    ok: bool
    pins: int
    database: str


class UserOut(BaseModel):
    id: int
    email: str
    name: str
    email_verified: bool
    lang: str = "en"


class RegisterIn(BaseModel):
    email: str
    name: str
    password: str
    lang: str = "en"


class LangIn(BaseModel):
    lang: str


class LoginIn(BaseModel):
    email: str
    password: str


class EmailIn(BaseModel):
    email: str


class TokenIn(BaseModel):
    token: str


class ResetIn(BaseModel):
    token: str
    password: str


class PinCreate(BaseModel):
    lang: str = "en"
    latitude: float
    longitude: float
    zoom: int
    title: str
    story: str = ""
    story_format: str = "markdown"
    private: bool = False
    tags: list[str] = Field(default_factory=list)

    @field_validator("tags", mode="before")
    @classmethod
    def _tags_from_text(cls, value):
        if isinstance(value, str):
            return [part.strip() for part in value.split(",") if part.strip()]
        return value


class PinUpdate(BaseModel):
    latitude: float | None = None
    longitude: float | None = None
    zoom: int | None = None
    title: str | None = None
    story: str | None = None
    story_format: str | None = None
    private: bool | None = None
    tags: list[str] | None = None

    @field_validator("tags", mode="before")
    @classmethod
    def _tags_from_text(cls, value):
        if isinstance(value, str):
            return [part.strip() for part in value.split(",") if part.strip()]
        return value


class Ok(BaseModel):
    ok: bool = True
    message: str | None = None


class PinPage(BaseModel):
    pins: list[PinSummary]
    has_more: bool
    total: int
    limit: int
    seed: str
