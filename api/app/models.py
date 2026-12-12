"""Response shapes for the public API."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator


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
    can_edit: bool = False
    suspended: bool = False


class StoryItem(BaseModel):
    text: str
    pin: int | None = None


class StoryRow(BaseModel):
    format: str
    markdown: str | None = None
    text: str | None = None
    src: str | None = None
    alt: str | None = None
    layout: str | None = None
    width: int | None = None
    # The version-2 shapes are still accepted so an old client or a stored
    # envelope can be read without a conversion step of its own.
    label: str | None = None
    value: str | None = None
    url: str | None = None
    items: list[StoryItem] | None = None


class PinDetail(PinSummary):
    story: str = ""
    story_html: str = ""
    rows: list[StoryRow] = Field(default_factory=list)


class PublicPinRef(BaseModel):
    """One row of the public pin list: id, name, and distance when searched."""

    id: int
    title: str
    distance_m: float | None = None


class PublicPinList(BaseModel):
    """A page of the public pin list, with the size of the whole match."""

    pins: list[PublicPinRef]
    total: int
    offset: int = 0
    limit: int = 1000


class PublicPinDetail(BaseModel):
    """The textual content of one public pin and the facts around it.

    `story` is the rows joined as one Markdown document; `rows` is the same
    content as the typed blocks the editor uses. Images appear in `rows` by
    URL and alt text; no binary data is returned.
    """

    id: int
    title: str
    author: str = ""
    lang: str = "en"
    zoom: int
    latitude: float
    longitude: float
    tags: list[str] = Field(default_factory=list)
    created_at: str = ""
    updated_at: str = ""
    story: str = ""
    rows: list[StoryRow] = Field(default_factory=list)


class TagCount(BaseModel):
    name: str
    count: int


class MediaOut(BaseModel):
    id: int
    url: str
    width: int | None = None
    height: int | None = None


class Health(BaseModel):
    ok: bool
    pins: int
    database: str


class ImageUsage(BaseModel):
    bytes: int
    limit_bytes: int
    photos: int
    photo_limit: int = 0


class UserOut(BaseModel):
    id: int
    email: str
    name: str
    email_verified: bool
    username: str = ""
    lang: str = "en"
    is_admin: bool = False


class RegisterIn(BaseModel):
    email: str
    name: str
    username: str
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


class NameChangeIn(BaseModel):
    name: str


class UsernameChangeIn(BaseModel):
    username: str


class PasswordChangeIn(BaseModel):
    current_password: str
    new_password: str


class EmailChangeIn(BaseModel):
    email: str
    password: str


class ResetIn(BaseModel):
    token: str
    password: str


class PinCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lang: str = "en"
    latitude: float
    longitude: float
    zoom: int
    title: str
    story: str = ""
    story_format: str = "markdown"
    rows: list[StoryRow] | None = None
    private: bool = False
    tags: list[str] = Field(default_factory=list)

    @field_validator("tags", mode="before")
    @classmethod
    def _tags_from_text(cls, value):
        if isinstance(value, str):
            return [part.strip() for part in value.split(",") if part.strip()]
        return value


class PinPreview(BaseModel):
    """A dry-run create: no pin is written, but the form is validated."""

    dry_run: bool = True
    valid: bool = True
    duplicate: bool = False
    existing_pin_id: int | None = None
    pin: PinCreate


class PinUpdate(BaseModel):
    latitude: float | None = None
    longitude: float | None = None
    zoom: int | None = None
    title: str | None = None
    story: str | None = None
    story_format: str | None = None
    rows: list[StoryRow] | None = None
    private: bool | None = None
    tags: list[str] | None = None

    @field_validator("tags", mode="before")
    @classmethod
    def _tags_from_text(cls, value):
        if isinstance(value, str):
            return [part.strip() for part in value.split(",") if part.strip()]
        return value


class ApiTokenCreateIn(BaseModel):
    name: str
    expires_in_days: int | None = None


class ApiTokenOut(BaseModel):
    id: int
    name: str
    prefix: str
    scopes: list[str] = Field(default_factory=list)
    created_at: str = ""
    last_used_at: str | None = None
    expires_at: str | None = None
    revoked: bool = False


class ApiTokenCreatedOut(ApiTokenOut):
    token: str


class MessageIn(BaseModel):
    message: str
    pin_id: int | None = None


class ReplyIn(BaseModel):
    message: str


class ThreadMessage(BaseModel):
    id: int
    meta_html: str
    body_html: str
    created_at: str
    timestamp: int = 0
    mine: bool = False
    read: bool = False


class ThreadSummary(BaseModel):
    thread_id: int
    pin_id: int | None = None
    pin_title: str = ""
    other_name: str = ""
    meta_html: str = ""
    preview_html: str = ""
    messages: list[ThreadMessage]
    total: int
    has_more: bool = False
    unread: int = 0


class InboxPage(BaseModel):
    threads: list[ThreadSummary]
    unread: int


class ReportIn(BaseModel):
    pin_id: int
    reason: str


class ReportActionIn(BaseModel):
    action: str


class ReportOut(BaseModel):
    id: int
    pin_id: int | None = None
    pin_title: str = ""
    owner_id: int | None = None
    owner_name: str = ""
    reporter_id: int
    reporter_name: str = ""
    reason_html: str = ""
    meta_html: str = ""
    status: str = "open"
    pin_private: bool = False
    pin_suspended: bool = False
    pin_was_suspended: bool = False
    created_at: str = ""
    resolved_at: str | None = None


class MessageOut(BaseModel):
    id: int
    pin_id: int | None = None
    to_email: str = ""
    body: str
    emailed: bool = False
    sender_id: int | None = None
    sender_name: str = ""
    sender_email: str = ""
    created_at: str


class Ok(BaseModel):
    ok: bool = True
    message: str | None = None


class PinPage(BaseModel):
    pins: list[PinSummary]
    has_more: bool
    total: int
    limit: int
    seed: str
