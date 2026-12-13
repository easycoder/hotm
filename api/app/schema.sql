-- Here On The Map — initial schema.
--
-- The 2019 site kept users, pins, tags and the photo tree in MySQL plus the
-- filesystem. This keeps the same shapes in SQLite so the archive imports
-- without translation, and leaves room for PostGIS later.
--
-- `story` holds a JSON envelope of typed rows (see app/story.py): headings,
-- Markdown text and photographs with a layout. The 2019 archive's CKEditor HTML
-- is converted on import, so `story_format` names the language of the text
-- rows and stays 'markdown'.

PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    email         TEXT    NOT NULL UNIQUE COLLATE NOCASE,
    name          TEXT    NOT NULL,
    username      TEXT    NOT NULL DEFAULT '' COLLATE NOCASE,
    password_hash TEXT,
    email_verified INTEGER NOT NULL DEFAULT 0 CHECK (email_verified IN (0, 1)),
    is_admin      INTEGER NOT NULL DEFAULT 0 CHECK (is_admin IN (0, 1)),
    lang          TEXT    NOT NULL DEFAULT 'en',
    created_at    TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS pins (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    lang         TEXT    NOT NULL DEFAULT 'en',
    latitude     REAL    NOT NULL,
    longitude    REAL    NOT NULL,
    zoom         INTEGER NOT NULL,
    title        TEXT    NOT NULL,
    source       TEXT    NOT NULL DEFAULT '',
    sources      TEXT    NOT NULL DEFAULT '[]',
    story        TEXT    NOT NULL DEFAULT '',
    story_format TEXT    NOT NULL DEFAULT 'markdown'
                 CHECK (story_format IN ('markdown', 'html')),
    private      INTEGER NOT NULL DEFAULT 0 CHECK (private IN (0, 1)),
    origin       TEXT    NOT NULL DEFAULT 'ui',
    suspended    INTEGER NOT NULL DEFAULT 0 CHECK (suspended IN (0, 1)),
    legacy_id    INTEGER UNIQUE,
    created_at   TEXT    NOT NULL DEFAULT (datetime('now')),
    updated_at   TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_pins_bbox ON pins (latitude, longitude);
CREATE INDEX IF NOT EXISTS idx_pins_zoom ON pins (zoom);
CREATE INDEX IF NOT EXISTS idx_pins_created ON pins (created_at);
CREATE INDEX IF NOT EXISTS idx_pins_user ON pins (user_id);

CREATE TABLE IF NOT EXISTS tags (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT    NOT NULL UNIQUE COLLATE NOCASE
);

CREATE TABLE IF NOT EXISTS pin_tags (
    pin_id INTEGER NOT NULL REFERENCES pins(id) ON DELETE CASCADE,
    tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (pin_id, tag_id)
);

CREATE INDEX IF NOT EXISTS idx_pin_tags_tag ON pin_tags (tag_id);

CREATE TABLE IF NOT EXISTS media (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER REFERENCES users(id) ON DELETE SET NULL,
    pin_id     INTEGER REFERENCES pins(id) ON DELETE SET NULL,
    path       TEXT    NOT NULL,
    mime       TEXT,
    width      INTEGER,
    height     INTEGER,
    created_at TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_media_pin ON media (pin_id);

-- Single-use email verification and password-reset tokens. Only the SHA-256
-- of the token is stored, so a database copy cannot be used to click a link.
CREATE TABLE IF NOT EXISTS tokens (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind       TEXT    NOT NULL CHECK (kind IN ('verify', 'reset')),
    token_hash TEXT    NOT NULL UNIQUE,
    expires_at TEXT    NOT NULL,
    used_at    TEXT,
    created_at TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_tokens_user ON tokens (user_id, kind);
CREATE INDEX IF NOT EXISTS idx_tokens_hash ON tokens (token_hash);

-- Long-lived personal access tokens for the machine-to-machine write API.
-- Only a hash is stored; the prefix lets the owner recognise a token without
-- revealing the secret, and `scopes` is a comma-separated allowlist.
CREATE TABLE IF NOT EXISTS api_tokens (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name         TEXT    NOT NULL,
    prefix       TEXT    NOT NULL,
    token_hash   TEXT    NOT NULL UNIQUE,
    scopes       TEXT    NOT NULL DEFAULT 'pins:write',
    created_at   TEXT    NOT NULL DEFAULT (datetime('now')),
    last_used_at TEXT,
    expires_at   TEXT,
    revoked_at   TEXT
);

CREATE INDEX IF NOT EXISTS idx_api_tokens_user ON api_tokens (user_id);
CREATE INDEX IF NOT EXISTS idx_api_tokens_prefix ON api_tokens (prefix);

-- A create that found an existing pin at the same drop point. The candidate
-- payload is kept for an administrator to compare; it is never returned to a
-- caller who does not own the existing pin.
CREATE TABLE IF NOT EXISTS pin_conflicts (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_id        INTEGER REFERENCES api_tokens(id) ON DELETE SET NULL,
    latitude        REAL    NOT NULL,
    longitude       REAL    NOT NULL,
    existing_pin_id INTEGER REFERENCES pins(id) ON DELETE SET NULL,
    existing_owner_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    same_owner      INTEGER NOT NULL DEFAULT 0 CHECK (same_owner IN (0, 1)),
    reason          TEXT    NOT NULL DEFAULT 'location_conflict',
    candidate_json  TEXT    NOT NULL DEFAULT '',
    status          TEXT    NOT NULL DEFAULT 'open',
    created_at      TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_pin_conflicts_created ON pin_conflicts (created_at);
CREATE INDEX IF NOT EXISTS idx_pin_conflicts_status ON pin_conflicts (status);

-- One row per machine write. The token id is enough to identify the tool; the
-- secret and the request body are never stored here.
CREATE TABLE IF NOT EXISTS api_audit (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER REFERENCES users(id) ON DELETE SET NULL,
    token_id   INTEGER REFERENCES api_tokens(id) ON DELETE SET NULL,
    action     TEXT    NOT NULL,
    pin_id     INTEGER REFERENCES pins(id) ON DELETE SET NULL,
    outcome    TEXT    NOT NULL,
    created_at TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_api_audit_created ON api_audit (created_at);

-- A pending change of email address. The link goes to the new address; only
-- its hash is stored, and consuming it moves the account to `new_email`.
CREATE TABLE IF NOT EXISTS email_changes (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    new_email  TEXT    NOT NULL COLLATE NOCASE,
    token_hash TEXT    NOT NULL UNIQUE,
    expires_at TEXT    NOT NULL,
    used_at    TEXT,
    created_at TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_email_changes_user ON email_changes (user_id);

-- Messages from the contact form. `pin_id` is optional so the same form can
-- later address a pin's owner rather than the map's owner. A row is kept even
-- when email delivery fails, so nothing is lost to a quiet mail server.
CREATE TABLE IF NOT EXISTS messages (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    pin_id       INTEGER REFERENCES pins(id) ON DELETE SET NULL,
    thread_id    INTEGER,
    to_user_id   INTEGER REFERENCES users(id) ON DELETE CASCADE,
    to_email     TEXT    NOT NULL DEFAULT '',
    body         TEXT    NOT NULL,
    emailed      INTEGER NOT NULL DEFAULT 0 CHECK (emailed IN (0, 1)),
    sender_id    INTEGER,
    sender_name  TEXT    NOT NULL DEFAULT '',
    sender_email TEXT    NOT NULL DEFAULT '',
    read_at      TEXT,
    created_at   TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_messages_created ON messages (created_at);

-- One-off import bookkeeping. The private archive pin is imported once; a
-- later delete must not bring it back when the service restarts.
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- Traffic totals, one row per day, route group and status. No addresses or
-- user agents: enough to watch the site grow without holding personal data.
CREATE TABLE IF NOT EXISTS traffic (
    day    TEXT    NOT NULL,
    route  TEXT    NOT NULL,
    status INTEGER NOT NULL,
    count  INTEGER NOT NULL DEFAULT 0,
    bytes  INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, route, status)
);

-- Billable or quota-limited work, by month. Translation characters are the
-- first kind; the counter is what the free-tier alerts watch.
CREATE TABLE IF NOT EXISTS usage (
    month  TEXT    NOT NULL,
    kind   TEXT    NOT NULL,
    amount INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (month, kind)
);

-- One row per alert already sent, so a threshold is announced once a month.
CREATE TABLE IF NOT EXISTS alerts (
    key     TEXT PRIMARY KEY,
    sent_at TEXT NOT NULL
);
