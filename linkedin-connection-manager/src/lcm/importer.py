"""Parse LinkedIn's official data-export CSVs and sync them into the database.

LinkedIn export format notes (as of the "Get a copy of your data" tool):
- Connections.csv starts with a few "Notes:" preamble lines before the real
  header row (First Name,Last Name,URL,Email Address,Company,Position,
  Connected On). We scan for the header instead of assuming a fixed offset.
- Messages.csv columns vary by export vintage; we match case-insensitively
  and prefer joining on a profile-URL column when present, falling back to
  full-name matching (less reliable — names collide).
"""
import csv
import io
from datetime import datetime, timezone
from pathlib import Path

CONNECTIONS_HEADER_MARKERS = {"first name", "last name"}


def _sniff_header_row(lines: list[str]) -> int:
    for i, line in enumerate(lines[:20]):
        cells = {c.strip().lower() for c in line.split(",")}
        if CONNECTIONS_HEADER_MARKERS <= cells:
            return i
    raise ValueError(
        "Could not find the Connections.csv header row (First Name, Last Name, ...). "
        "Is this really a LinkedIn connections export?"
    )


def _parse_date(value: str):
    value = (value or "").strip()
    if not value:
        return None
    for fmt in ("%d %b %Y", "%Y-%m-%d", "%m/%d/%y", "%m/%d/%Y"):
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def parse_connections_csv(path: Path) -> list[dict]:
    raw = Path(path).read_text(encoding="utf-8-sig", errors="replace")
    lines = raw.splitlines()
    header_idx = _sniff_header_row(lines)
    reader = csv.DictReader(io.StringIO("\n".join(lines[header_idx:])))

    rows = []
    for r in reader:
        r = {(k or "").strip().lower(): (v or "").strip() for k, v in r.items()}
        url = r.get("url") or r.get("profile url") or ""
        if not url:
            continue
        first = r.get("first name", "")
        last = r.get("last name", "")
        rows.append(
            {
                "profile_url": url.rstrip("/"),
                "first_name": first,
                "last_name": last,
                "full_name": f"{first} {last}".strip(),
                "email": r.get("email address", ""),
                "company": r.get("company", ""),
                "position": r.get("position", ""),
                "connected_on": _parse_date(r.get("connected on", "")),
            }
        )
    return rows


def _parse_message_date(value: str):
    """Messages.csv timestamps look like '2025-12-04 21:56:07 UTC' — take
    just the date portion and reuse the same date formats as Connections.csv."""
    value = (value or "").strip()
    if not value:
        return None
    return _parse_date(value.split(" ")[0])


def parse_messages_csv(path: Path) -> dict:
    """Return {profile_url_or_lower_name: {last_message_at, message_count, last_message_direction}}."""
    raw = Path(path).read_text(encoding="utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(raw))
    if not reader.fieldnames:
        return {}
    cols = {c.lower(): c for c in reader.fieldnames}

    from_col = cols.get("from") or cols.get("sender")
    to_col = cols.get("to") or cols.get("recipient")
    date_col = cols.get("date") or cols.get("sent at") or cols.get("timestamp")
    from_url_col = cols.get("sender profile url") or cols.get("from profile url")
    to_url_col = cols.get("recipient profile urls") or cols.get("to profile url")

    if not date_col:
        return {}

    engagement: dict = {}

    def _touch(key: str, when: str, direction: str):
        if not key:
            return
        key = key.strip().lower()
        if not key:
            return
        existing = engagement.get(key)
        if existing is None or (when and when > existing["last_message_at"]):
            engagement[key] = {
                "last_message_at": when,
                "message_count": (existing["message_count"] + 1) if existing else 1,
                "last_message_direction": direction,
            }
        elif existing is not None:
            existing["message_count"] += 1

    for r in reader:
        when = _parse_message_date(r.get(date_col, "")) or ""
        if from_url_col and r.get(from_url_col):
            _touch(r[from_url_col].rstrip("/"), when, "received")
        elif from_col and r.get(from_col):
            _touch(r[from_col], when, "received")

        if to_url_col and r.get(to_url_col):
            for u in r[to_url_col].split(","):
                _touch(u.rstrip("/"), when, "sent")
        elif to_col and r.get(to_col):
            _touch(r[to_col], when, "sent")

    return engagement


def sync(conn, connections_path: Path, messages_path: Path | None = None) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    rows = parse_connections_csv(connections_path)
    engagement = parse_messages_csv(messages_path) if messages_path else {}

    seen_urls = set()
    new_count = updated_count = 0

    for row in rows:
        url = row["profile_url"]
        seen_urls.add(url)

        eng = engagement.get(url.lower()) or engagement.get(row["full_name"].lower()) or {}

        existing = conn.execute(
            "SELECT id FROM contacts WHERE profile_url = ?", (url,)
        ).fetchone()

        if existing is None:
            conn.execute(
                """INSERT INTO contacts
                   (profile_url, first_name, last_name, full_name, email, company,
                    position, connected_on, status, last_message_at, message_count,
                    last_message_direction, first_seen_at, last_seen_at, last_synced_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?, ?, ?)""",
                (
                    url, row["first_name"], row["last_name"], row["full_name"],
                    row["email"], row["company"], row["position"], row["connected_on"],
                    eng.get("last_message_at"), eng.get("message_count", 0),
                    eng.get("last_message_direction"), now, now, now,
                ),
            )
            new_count += 1
        else:
            conn.execute(
                """UPDATE contacts SET
                     first_name=?, last_name=?, full_name=?, email=?, company=?,
                     position=?, connected_on=?, status='active',
                     last_message_at=COALESCE(?, last_message_at),
                     message_count=CASE WHEN ? > 0 THEN ? ELSE message_count END,
                     last_message_direction=COALESCE(?, last_message_direction),
                     last_seen_at=?, last_synced_at=?
                   WHERE profile_url=?""",
                (
                    row["first_name"], row["last_name"], row["full_name"], row["email"],
                    row["company"], row["position"], row["connected_on"],
                    eng.get("last_message_at"),
                    eng.get("message_count", 0), eng.get("message_count", 0),
                    eng.get("last_message_direction"),
                    now, now, url,
                ),
            )
            updated_count += 1

    disappeared_count = 0
    for existing_row in conn.execute(
        "SELECT id, profile_url FROM contacts WHERE status = 'active'"
    ).fetchall():
        if existing_row["profile_url"] not in seen_urls:
            conn.execute(
                "UPDATE contacts SET status='disappeared', last_synced_at=? WHERE id=?",
                (now, existing_row["id"]),
            )
            disappeared_count += 1

    total_active = conn.execute(
        "SELECT COUNT(*) FROM contacts WHERE status='active'"
    ).fetchone()[0]

    conn.execute(
        """INSERT INTO sync_log
           (synced_at, connections_file, messages_file, new_count, updated_count,
            disappeared_count, total_active)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (
            now, str(connections_path), str(messages_path) if messages_path else None,
            new_count, updated_count, disappeared_count, total_active,
        ),
    )
    conn.commit()

    return {
        "new": new_count,
        "updated": updated_count,
        "disappeared": disappeared_count,
        "total_active": total_active,
        "messages_matched": len(engagement),
    }
