"""Generate the prioritized removal list — a checklist you action manually
on LinkedIn (this tool never touches LinkedIn itself)."""
import csv
from datetime import datetime, timezone
from pathlib import Path

from . import query as q


def generate(conn, limit: int = 500, confidence: str | None = None) -> list[dict]:
    candidates = q.search_contacts(
        conn, status="active", prune_only=True, confidence=confidence, limit=limit
    )
    for c in candidates:
        c["tags"] = ", ".join(t["name"] for t in q.contact_tags(conn, c["id"]))
    return candidates


def write_csv(candidates: list[dict], out_path: Path) -> Path:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            ["Name", "Company", "Position", "Connected On", "Last Message",
             "Staleness (days)", "Confidence", "Reason", "Tags", "Profile URL"]
        )
        for c in candidates:
            writer.writerow(
                [
                    c["full_name"], c["company"], c["position"], c["connected_on"],
                    c["last_message_at"], c["staleness_days"], c["staleness_confidence"],
                    c["prune_reason"], c["tags"], c["profile_url"],
                ]
            )
    return out_path


def write_html_checklist(candidates: list[dict], out_path: Path) -> Path:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    rows_html = []
    for c in candidates:
        rows_html.append(
            f"""<tr>
  <td><input type="checkbox"></td>
  <td>{c['full_name']}</td>
  <td>{c['company'] or ''}</td>
  <td>{c['position'] or ''}</td>
  <td>{c['connected_on'] or ''}</td>
  <td>{c['staleness_days'] if c['staleness_days'] is not None else ''} ({c['staleness_confidence']})</td>
  <td>{c['prune_reason'] or ''}</td>
  <td><a href="{c['profile_url']}" target="_blank" rel="noopener">Open profile</a></td>
</tr>"""
        )

    html = f"""<!doctype html>
<html><head><meta charset="utf-8"><title>Prune candidates</title>
<style>
body {{ font-family: system-ui, sans-serif; margin: 2rem; color: #222; }}
table {{ border-collapse: collapse; width: 100%; }}
th, td {{ border: 1px solid #ddd; padding: 6px 10px; text-align: left; font-size: 14px; }}
th {{ background: #f4f4f4; position: sticky; top: 0; }}
tr:hover {{ background: #fafafa; }}
.note {{ color: #555; margin-bottom: 1rem; }}
</style></head>
<body>
<h1>LinkedIn prune candidates</h1>
<p class="note">Generated {generated_at} &middot; {len(candidates)} candidates.
Check items off as you manually remove them on LinkedIn (Profile &rarr; More &rarr; Remove Connection).
This file does not talk to LinkedIn — it's just a tracking checklist.</p>
<table>
<thead><tr><th>Done</th><th>Name</th><th>Company</th><th>Position</th><th>Connected On</th>
<th>Stale (days)</th><th>Reason</th><th>Profile</th></tr></thead>
<tbody>
{''.join(rows_html)}
</tbody>
</table>
</body></html>"""

    out_path.write_text(html, encoding="utf-8")
    return out_path
