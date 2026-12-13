"""Response shapes for the public API."""
from __future__ import annotations

from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator

SOURCE_MAX = 500
SOURCE_COUNT_MAX = 8
SOURCE_NAME_MAX = 120


def _source_name(url: str) -> str:
    """A readable label for a bare source URL."""
    host = (urlparse(url).hostname or "").lower()
    if host.endswith("wikipedia.org"):
        return "Wikipedia"
    if host.endswith("worldbank.org"):
        return "World Bank"
    if host == "github.com":
        return "GitHub"
    return host or "Source"


class PinSource(BaseModel):
    """One named link in a pin's source list."""

    model_config = ConfigDict(extra="forbid")

    name: str
    url: str

    @field_validator("name")
    @classmethod
    def _name(cls, value):
        text = str(value or "").strip()
        if not text:
            raise ValueError("a source needs a name")
        if len(text) > SOURCE_NAME_MAX:
            raise ValueError(f"a source name must be {SOURCE_NAME_MAX} characters or fewer")
        return text

    @field_validator("url")
    @classmethod
    def _url(cls, value):
        text = str(value or "").strip()
        if not (text.startswith("http://") or text.startswith("https://")):
            raise ValueError("a source URL must start with http:// or https://")
        if len(text) > SOURCE_MAX:
            raise ValueError(f"a source URL must be {SOURCE_MAX} characters or fewer")
        return text


def _normalise_sources(value):
    """Accept an array of objects, an array of URLs, or a comma-separated string."""
    if value is None:
        return []
    if isinstance(value, str):
        value = [part.strip() for part in value.split(",") if part.strip()]
    if not isinstance(value, list):
        return value
    sources: list[dict] = []
    seen: set[str] = set()
    for item in value:
        if isinstance(item, str):
            url = item.strip()
            item = {"name": _source_name(url), "url": url}
        elif isinstance(item, dict):
            item = dict(item)
        else:
            sources.append(item)  # let Pydantic report the shape error
            continue
        url = str(item.get("url") or "").strip()
        if url and url in seen:
            continue
        if url:
            seen.add(url)
        sources.append(item)
    if len(sources) > SOURCE_COUNT_MAX:
        raise ValueError(f"at most {SOURCE_COUNT_MAX} sources are allowed")
    return sources


def _clean_source(value) -> str:
    """Trim a source attribution and keep it within the stored limit."""
    if value is None:
        return ""
    text = str(value).strip()
    if len(text) > SOURCE_MAX:
        raise ValueError(f"source must be {SOURCE_MAX} characters or fewer")
    return text


class PinSummary(BaseModel):
    id: int
    lang: str = "en"
    latitude: float
    longitude: float
    zoom: int
    title: str
    source: str = ""
    sources: list[PinSource] = Field(default_factory=list)
    author: str
    tags: list[str] = Field(default_factory=list)
    private: bool = False
    origin: str = "ui"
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
    source: str = ""
    sources: list[PinSource] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    origin: str = "ui"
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
    source: str = ""
    sources: list[PinSource] = Field(default_factory=list)
    story: str = ""
    story_format: str = "markdown"
    rows: list[StoryRow] | None = None
    private: bool = False
    allow_near_duplicate: bool = False
    tags: list[str] = Field(default_factory=list)

    @field_validator("sources", mode="before")
    @classmethod
    def _sources(cls, value):
        return _normalise_sources(value)

    @field_validator("source")
    @classmethod
    def _source(cls, value):
        return _clean_source(value)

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
    near_duplicate: bool = False
    existing_pin_id: int | None = None
    existing_title: str | None = None
    distance_m: float | None = None
    pin: PinCreate


class PinUpdate(BaseModel):
    latitude: float | None = None
    longitude: float | None = None
    zoom: int | None = None
    title: str | None = None
    source: str | None = None
    sources: list[PinSource] | None = None
    story: str | None = None
    story_format: str | None = None
    rows: list[StoryRow] | None = None
    private: bool | None = None
    tags: list[str] | None = None

    @field_validator("sources", mode="before")
    @classmethod
    def _sources(cls, value):
        return _normalise_sources(value)

    @field_validator("source")
    @classmethod
    def _source(cls, value):
        return _clean_source(value)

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
