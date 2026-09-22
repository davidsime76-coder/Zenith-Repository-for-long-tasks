"""Shared query functions used by both the CLI and the web UI."""


def search_contacts(
    conn,
    text: str | None = None,
    tag: str | None = None,
    category: str | None = None,
    status: str = "active",
    prune_only: bool = False,
    confidence: str | None = None,
    limit: int = 200,
) -> list[dict]:
    sql = [
        """SELECT DISTINCT c.* FROM contacts c
           LEFT JOIN contact_tags ct ON ct.contact_id = c.id
           LEFT JOIN tags t ON t.id = ct.tag_id
           WHERE c.status = ?"""
    ]
    params: list = [status]

    if text:
        sql.append(
            "AND (LOWER(c.full_name) LIKE ? OR LOWER(c.company) LIKE ? OR LOWER(c.position) LIKE ?)"
        )
        like = f"%{text.lower()}%"
        params += [like, like, like]

    if tag:
        sql.append("AND LOWER(t.name) = ?")
        params.append(tag.lower())

    if category:
        sql.append("AND LOWER(t.category) = ?")
        params.append(category.lower())

    if prune_only:
        sql.append("AND c.prune_candidate = 1")

    if confidence:
        sql.append("AND c.staleness_confidence = ?")
        params.append(confidence.lower())

    sql.append("ORDER BY (c.staleness_days IS NULL), c.staleness_days DESC LIMIT ?")
    params.append(limit)

    rows = conn.execute(" ".join(sql), params).fetchall()
    return [dict(r) for r in rows]


def contact_tags(conn, contact_id: int) -> list[dict]:
    rows = conn.execute(
        """SELECT t.name, t.category, ct.matched_keywords
           FROM contact_tags ct JOIN tags t ON t.id = ct.tag_id
           WHERE ct.contact_id = ?""",
        (contact_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def stats(conn) -> dict:
    total_active = conn.execute("SELECT COUNT(*) FROM contacts WHERE status='active'").fetchone()[0]
    total_disappeared = conn.execute("SELECT COUNT(*) FROM contacts WHERE status='disappeared'").fetchone()[0]
    total_removed = conn.execute("SELECT COUNT(*) FROM contacts WHERE status='removed'").fetchone()[0]
    prune_candidates = conn.execute("SELECT COUNT(*) FROM contacts WHERE prune_candidate=1 AND status='active'").fetchone()[0]
    by_category = conn.execute(
        """SELECT t.category, COUNT(DISTINCT ct.contact_id) as n
           FROM contact_tags ct JOIN tags t ON t.id = ct.tag_id
           JOIN contacts c ON c.id = ct.contact_id AND c.status='active'
           GROUP BY t.category ORDER BY n DESC"""
    ).fetchall()
    last_sync = conn.execute("SELECT * FROM sync_log ORDER BY id DESC LIMIT 1").fetchone()

    return {
        "total_active": total_active,
        "total_disappeared": total_disappeared,
        "total_removed": total_removed,
        "prune_candidates": prune_candidates,
        "by_category": [dict(r) for r in by_category],
        "last_sync": dict(last_sync) if last_sync else None,
    }


def mark_status(conn, contact_id: int, status: str) -> None:
    """Manually record that you've actioned a contact on LinkedIn yourself
    (e.g. status='removed' after you clicked Remove Connection there).
    Never calls LinkedIn — purely a local tracking update."""
    conn.execute("UPDATE contacts SET status=? WHERE id=?", (status, contact_id))
    conn.commit()


def tag_for_post(conn, topic_text: str, limit: int = 25) -> list[dict]:
    """Rank active contacts by keyword overlap with a free-text post topic —
    for 'who should I tag/mention in this post' style queries."""
    keywords = [w.strip().lower() for w in topic_text.replace(",", " ").split() if len(w.strip()) > 2]
    if not keywords:
        return []

    rows = conn.execute("SELECT * FROM contacts WHERE status='active'").fetchall()
    scored = []
    for r in rows:
        text = f"{r['company'] or ''} {r['position'] or ''}".lower()
        hits = [kw for kw in keywords if kw in text]
        if hits:
            scored.append((len(hits), hits, dict(r)))

    scored.sort(key=lambda x: x[0], reverse=True)
    results = []
    for n_hits, hits, contact in scored[:limit]:
        contact["matched_keywords"] = hits
        results.append(contact)
    return results
