#!/usr/bin/env python3
"""Command-line interface for the LinkedIn connection manager.

    python -m lcm.cli sync --connections Connections.csv [--messages Messages.csv]
    python -m lcm.cli stats
    python -m lcm.cli query --tag funder --text fintech
    python -m lcm.cli prune-list [--limit 500] [--confidence high|low]
    python -m lcm.cli tag-for-post "topic keywords here"
    python -m lcm.cli mark --id 42 --status removed
"""
import argparse
import sys
from pathlib import Path

from . import config as cfg
from . import db, importer, prune, query, scoring

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_PRUNE_CSV = PROJECT_ROOT / "data" / "prune_candidates.csv"
DEFAULT_PRUNE_HTML = PROJECT_ROOT / "data" / "prune_candidates.html"


def cmd_sync(args):
    conn = db.get_connection()
    db.init_db(conn)
    result = importer.sync(conn, Path(args.connections), Path(args.messages) if args.messages else None)
    print(f"Synced: {result['new']} new, {result['updated']} updated, "
          f"{result['disappeared']} disappeared, {result['total_active']} active total.")
    if args.messages:
        print(f"Matched engagement data for {result['messages_matched']} people.")

    rules = cfg.load_rules()
    scan = scoring.rescan_all(conn, rules)
    print(f"Rescored {scan['contacts_scanned']} contacts, "
          f"{scan['prune_candidates']} now flagged as prune candidates.")


def cmd_stats(args):
    conn = db.get_connection()
    s = query.stats(conn)
    print(f"Active connections: {s['total_active']}")
    print(f"Disappeared (no longer in latest export): {s['total_disappeared']}")
    print(f"Marked removed by you: {s['total_removed']}")
    print(f"Prune candidates: {s['prune_candidates']}")
    print("By category:")
    for row in s["by_category"]:
        print(f"  {row['category']}: {row['n']}")
    if s["last_sync"]:
        print(f"Last sync: {s['last_sync']['synced_at']}")


def cmd_query(args):
    conn = db.get_connection()
    results = query.search_contacts(
        conn, text=args.text, tag=args.tag, category=args.category,
        prune_only=args.prune_only, confidence=args.confidence, limit=args.limit,
    )
    for c in results:
        tags = ", ".join(f"{t['category']}:{t['name']}" for t in query.contact_tags(conn, c["id"]))
        print(f"{c['full_name']:30} {c['company'] or '':25} {c['position'] or '':30} "
              f"stale={c['staleness_days']}  tags=[{tags}]  {c['profile_url']}")
    print(f"\n{len(results)} result(s).")


def cmd_prune_list(args):
    conn = db.get_connection()
    candidates = prune.generate(conn, limit=args.limit, confidence=args.confidence)
    csv_path = prune.write_csv(candidates, DEFAULT_PRUNE_CSV)
    html_path = prune.write_html_checklist(candidates, DEFAULT_PRUNE_HTML)
    print(f"{len(candidates)} prune candidates.")
    print(f"CSV:  {csv_path}")
    print(f"HTML checklist: {html_path}")


def cmd_tag_for_post(args):
    conn = db.get_connection()
    results = query.tag_for_post(conn, args.topic, limit=args.limit)
    for c in results:
        print(f"{c['full_name']:30} {c['company'] or '':25} {c['position'] or '':30} "
              f"matched={c['matched_keywords']}  {c['profile_url']}")
    print(f"\n{len(results)} suggestion(s) for topic: {args.topic!r}")


def cmd_mark(args):
    conn = db.get_connection()
    query.mark_status(conn, args.id, args.status)
    print(f"Contact {args.id} marked as '{args.status}'.")


def main():
    parser = argparse.ArgumentParser(prog="lcm", description=__doc__,
                                      formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("sync", help="Import a fresh LinkedIn export and rescore everything")
    p.add_argument("--connections", required=True, help="Path to Connections.csv")
    p.add_argument("--messages", help="Path to Messages.csv (optional, improves staleness accuracy)")
    p.set_defaults(func=cmd_sync)

    p = sub.add_parser("stats", help="Summary counts")
    p.set_defaults(func=cmd_stats)

    p = sub.add_parser("query", help="Search contacts")
    p.add_argument("--text", help="Free-text search across name/company/position")
    p.add_argument("--tag", help="Exact tag name")
    p.add_argument("--category", help="Tag category: partner/funder/industry/custom/reach_topics")
    p.add_argument("--prune-only", action="store_true")
    p.add_argument("--confidence", choices=["high", "low"],
                    help="Filter by staleness confidence: high = based on real message history, "
                         "low = based only on connection date (no message data)")
    p.add_argument("--limit", type=int, default=200)
    p.set_defaults(func=cmd_query)

    p = sub.add_parser("prune-list", help="Generate the prioritized removal checklist")
    p.add_argument("--limit", type=int, default=500)
    p.add_argument("--confidence", choices=["high", "low"],
                    help="Filter by staleness confidence: high = based on real message history, "
                         "low = based only on connection date (no message data)")
    p.set_defaults(func=cmd_prune_list)

    p = sub.add_parser("tag-for-post", help="Find people relevant to tag/mention for a post topic")
    p.add_argument("topic", help="Free-text topic, e.g. 'AI fundraising fintech'")
    p.add_argument("--limit", type=int, default=25)
    p.set_defaults(func=cmd_tag_for_post)

    p = sub.add_parser("mark", help="Record that you manually actioned a contact on LinkedIn")
    p.add_argument("--id", type=int, required=True)
    p.add_argument("--status", required=True, choices=["removed", "active"])
    p.set_defaults(func=cmd_mark)

    args = parser.parse_args()
    try:
        args.func(args)
    except FileNotFoundError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
