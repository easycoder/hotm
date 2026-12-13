"""Configuration, read once from the environment.

Everything the deployment needs to vary lives here: the database file, the
media directory, the public URL of this API (used to make legacy image links
absolute), the UI origin allowed by CORS, and the session secret.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

API_DIR = Path(__file__).resolve().parent.parent


def _split_origins(value: str) -> list[str]:
    return [origin.strip() for origin in value.split(",") if origin.strip()]


@dataclass(frozen=True)
class Settings:
    db_path: Path = field(
        default_factory=lambda: Path(os.environ.get("HOTM_DB", API_DIR / "hotm.db"))
    )
    media_dir: Path = field(
        default_factory=lambda: Path(os.environ.get("HOTM_MEDIA_DIR", API_DIR / "seed" / "media"))
    )
    seed_path: Path = field(
        default_factory=lambda: Path(os.environ.get("HOTM_SEED", API_DIR / "seed" / "legacy.json"))
    )
    public_api_url: str = field(
        default_factory=lambda: os.environ.get(
            "HOTM_PUBLIC_API_URL", "http://localhost:8000"
        ).rstrip("/")
    )
    ui_origins: list[str] = field(
        default_factory=lambda: _split_origins(
            os.environ.get(
                "HOTM_UI_ORIGIN",
                "http://localhost:8080,http://127.0.0.1:8080",
            )
        )
    )
    secret: str = field(
        default_factory=lambda: os.environ.get("HOTM_SECRET", "dev-secret-change-me")
    )
    https_only: bool = field(
        default_factory=lambda: os.environ.get("HOTM_HTTPS_ONLY", "0") == "1"
    )
    pin_limit: int = field(
        default_factory=lambda: int(os.environ.get("HOTM_PIN_LIMIT", "40"))
    )
    # How many zoom levels below the current one still count as candidates.
    # Zero means a pin vanishes as soon as the reader zooms past its level.
    zoom_window: int = field(
        default_factory=lambda: int(os.environ.get("HOTM_ZOOM_WINDOW", "0"))
    )
    # A pin with no story is deleted once it is this old, checked whenever pins
    # are read. Set to 0 to switch the sweep off.
    empty_pin_days: int = field(
        default_factory=lambda: int(os.environ.get("HOTM_EMPTY_PIN_DAYS", "30"))
    )
    # Machine-to-machine write API. Tokens are personal to one account; the
    # lifetime is a ceiling, and a token can be revoked at any time.
    api_token_days: int = field(
        default_factory=lambda: int(os.environ.get("HOTM_API_TOKEN_DAYS", "365"))
    )
    api_write_per_minute: int = field(
        default_factory=lambda: int(os.environ.get("HOTM_API_WRITE_PER_MINUTE", "120"))
    )
    # A drop within this distance of an existing pin is treated as the same
    # place for duplicate detection. Display overlap is a separate, wider
    # concern and is not a reason to refuse a pin.
    pin_collision_m: float = field(
        default_factory=lambda: float(os.environ.get("HOTM_PIN_COLLISION_M", "5.0"))
    )

    # Uploaded image storage per account. Remote image links are not counted.
    free_image_bytes: int = field(
        default_factory=lambda: int(
            os.environ.get("HOTM_FREE_IMAGE_BYTES", str(20 * 1024 * 1024))
        )
    )
    # The website editor may upload photographs; the API is URL-only. This
    # caps how many files one account may add. Set it to 0 to remove the count
    # cap (the byte allowance above still applies).
    upload_photo_limit: int = field(
        default_factory=lambda: int(os.environ.get("HOTM_UPLOAD_PHOTO_LIMIT", "50"))
    )

    # The public page, used in verification and reset links.
    ui_url: str = field(
        default_factory=lambda: os.environ.get(
            "HOTM_UI_URL", "https://hotm.eclecity.net"
        ).rstrip("/")
    )

    # Outgoing mail. With no SMTP host, messages are appended to mail_log so a
    # development machine can click the link; production sets the four SMTP
    # values in .env.
    smtp_host: str = field(default_factory=lambda: os.environ.get("HOTM_SMTP_HOST", ""))
    smtp_port: int = field(
        default_factory=lambda: int(os.environ.get("HOTM_SMTP_PORT", "587"))
    )
    smtp_user: str = field(default_factory=lambda: os.environ.get("HOTM_SMTP_USER", ""))
    smtp_password: str = field(
        default_factory=lambda: os.environ.get("HOTM_SMTP_PASSWORD", "")
    )
    smtp_security: str = field(
        default_factory=lambda: os.environ.get("HOTM_SMTP_SECURITY", "starttls").lower()
    )
    mail_from: str = field(
        default_factory=lambda: os.environ.get(
            "HOTM_MAIL_FROM", "no-reply@hotm.eclecity.net"
        )
    )
    mail_log: Path = field(
        default_factory=lambda: Path(os.environ.get("HOTM_MAIL_LOG", API_DIR / "mail.log"))
    )
    # Optional mail relay, used when the API host has no MTA and no SMTP
    # account has been set up. The secret is shared with the relay only.
    mail_url: str = field(default_factory=lambda: os.environ.get("HOTM_MAIL_URL", ""))
    mail_secret: str = field(
        default_factory=lambda: os.environ.get("HOTM_MAIL_SECRET", "")
    )

    # Translation metering. The counter is compared with the free-tier
    # allowance and the admin is emailed as it fills up.
    translate_free_chars: int = field(
        default_factory=lambda: int(os.environ.get("HOTM_TRANSLATE_FREE_CHARS", "500000"))
    )
    admin_alert_email: str = field(
        default_factory=lambda: os.environ.get("HOTM_ADMIN_ALERT_EMAIL", "")
    )

    # The archive's one private pin is kept out of the public seed. When this
    # local-only file exists it is imported once, and the meta table records
    # that so deleting the pin does not bring it back on the next restart.
    private_seed_path: Path = field(
        default_factory=lambda: Path(
            os.environ.get("HOTM_PRIVATE_SEED", API_DIR / "seed" / "legacy-private.json")
        )
    )


settings = Settings()
