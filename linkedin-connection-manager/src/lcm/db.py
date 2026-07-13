"""SQLite schema and connection helpers for the connection database."""
import sqlite3
from pathlib import Path

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS contacts (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_url             TEXT UNIQUE NOT NULL,
    first_name              TEXT,
    last_name               TEXT,
    full_name               TEXT,
    email                   TEXT,
    company                 TEXT,
    position                TEXT,
    connected_on            DATE,
    status                  TEXT NOT NULL DEFAULT 'active',
    last_message_at         DATE,
    message_count           INTEGER NOT NULL DEFAULT 0,
    last_message_direction  TEXT,
    staleness_days          INTEGER,
    staleness_confidence    TEXT,
    prune_candidate         INTEGER NOT NULL DEFAULT 0,
    prune_reason            TEXT,
    notes                   TEXT,
    first_seen_at           TEXT NOT NULL,
    last_seen_at            TEXT NOT NULL,
    last_synced_at          TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tags (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    name     TEXT NOT NULL,
    category TEXT NOT NULL,
    UNIQUE(name, category)
);

CREATE TABLE IF NOT EXISTS contact_tags (
    contact_id       INTEGER NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,
    tag_id           INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    matched_keywords TEXT,
    weight           REAL NOT NULL DEFAULT 1.0,
    PRIMARY KEY (contact_id, tag_id)
);

CREATE TABLE IF NOT EXISTS sync_log (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    synced_at        TEXT NOT NULL,
    connections_file TEXT,
    messages_file    TEXT,
    new_count        INTEGER,
    updated_count    INTEGER,
    disappeared_count INTEGER,
    total_active     INTEGER
);

CREATE INDEX IF NOT EXISTS idx_contacts_status ON contacts(status);
CREATE INDEX IF NOT EXISTS idx_contacts_prune ON contacts(prune_candidate);
CREATE INDEX IF NOT EXISTS idx_contact_tags_tag ON contact_tags(tag_id);
"""

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "connections.db"


def get_connection(db_path: Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_SQL)
    conn.commit()
