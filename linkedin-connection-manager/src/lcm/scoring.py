"""Staleness scoring and keyword-based relevance tagging."""
from datetime import date, datetime

from . import config as cfg


def _days_since(iso_date: str | None, today: date) -> int | None:
    if not iso_date:
        return None
    try:
        d = datetime.strptime(iso_date, "%Y-%m-%d").date()
    except ValueError:
        return None
    return (today - d).days


def compute_staleness(contact: dict, today: date) -> tuple[int | None, str]:
    """Return (staleness_days, confidence). Prefers last_message_at (real
    engagement signal) over connected_on (just proves you once connected)."""
    msg_days = _days_since(contact.get("last_message_at"), today)
    if msg_days is not None:
        return msg_days, "high"

    conn_days = _days_since(contact.get("connected_on"), today)
    if conn_days is not None:
        return conn_days, "low"

    return None, "none"


def _matches(text: str, keywords: list[str]) -> list[str]:
    text_lower = text.lower()
    return [kw for kw in keywords if kw.lower().strip() and kw.lower() in text_lower]


def _get_or_create_tag(conn, name: str, category: str) -> int:
    row = conn.execute(
        "SELECT id FROM tags WHERE name=? AND category=?", (name, category)
    ).fetchone()
    if row:
        return row["id"]
    cur = conn.execute("INSERT INTO tags (name, category) VALUES (?, ?)", (name, category))
    return cur.lastrowid


def rescan_all(conn, rules: dict | None = None) -> dict:
    """Recompute staleness + tags for every contact. Idempotent — safe to
    call after every sync."""
    rules = rules or cfg.load_rules()
    today = date.today()
    keyword_groups = list(cfg.iter_keyword_groups(rules))
    protect_categories = set(rules["prune"]["protect_categories"])
    stale_after_days = rules["prune"]["stale_after_days"]

    contacts = conn.execute(
        "SELECT * FROM contacts WHERE status='active'"
    ).fetchall()

    tagged = 0
    pruned = 0

    for c in contacts:
        text = f"{c['company'] or ''} {c['position'] or ''}"
        staleness_days, confidence = compute_staleness(dict(c), today)

        conn.execute("DELETE FROM contact_tags WHERE contact_id=?", (c["id"],))
        matched_categories = set()

        for cat_name, sub_name, keywords, weight in keyword_groups:
            hits = _matches(text, keywords)
            if not hits:
                continue
            tag_name = sub_name or cat_name
            tag_id = _get_or_create_tag(conn, tag_name, cat_name)
            conn.execute(
                """INSERT OR REPLACE INTO contact_tags (contact_id, tag_id, matched_keywords, weight)
                   VALUES (?, ?, ?, ?)""",
                (c["id"], tag_id, ",".join(hits), weight),
            )
            matched_categories.add(cat_name)
            tagged += 1

        is_stale = staleness_days is not None and staleness_days >= stale_after_days
        is_protected = bool(matched_categories & protect_categories)
        has_any_relevance_tag = bool(matched_categories)

        is_prune_candidate = is_stale and not is_protected
        reason_bits = []
        if is_stale:
            reason_bits.append(f"no engagement signal in {staleness_days}d (confidence: {confidence})")
        if not has_any_relevance_tag:
            reason_bits.append("no keyword match in any relevance category")
        elif is_protected:
            reason_bits = []  # protected overrides everything
        prune_reason = "; ".join(reason_bits) if is_prune_candidate else None

        conn.execute(
            """UPDATE contacts SET staleness_days=?, staleness_confidence=?,
               prune_candidate=?, prune_reason=? WHERE id=?""",
            (staleness_days, confidence, int(is_prune_candidate), prune_reason, c["id"]),
        )
        if is_prune_candidate:
            pruned += 1

    conn.commit()
    return {"contacts_scanned": len(contacts), "tags_applied": tagged, "prune_candidates": pruned}
