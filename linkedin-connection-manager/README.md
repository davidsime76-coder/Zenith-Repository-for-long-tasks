# LinkedIn Connection Manager

A local, private CRM built from your own LinkedIn data export. It:

- Scores every connection for staleness and tags it against relevance
  categories you define (potential partners, funders/investors, industry
  fit, custom keyword sets, and post-tagging topics).
- Generates a prioritized "prune candidate" checklist — stale connections
  that don't match anything you care about — so you can remove them
  quickly by hand.
- Lets you query the database for any given task ("find fintech investors",
  "who should I tag in a post about climate fundraising").
- Re-syncs from a fresh export in one step, so keeping it current is a
  30-second chore instead of a rebuild.

## What this deliberately does NOT do

It does not log into LinkedIn, scrape pages, or automate any action on
LinkedIn (viewing profiles, sending requests, removing connections).
LinkedIn's User Agreement prohibits scraping and automated/bot use of the
platform, and there's no compliant API for pulling your connections list
on an ongoing basis. Everything here works from **your own official data
export**, and every LinkedIn-side action (removing a connection) is
something you click yourself. The tool just tells you who and gives you a
one-click link to their profile, and lets you check items off.

## Setup

```bash
cd linkedin-connection-manager
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp config/relevance_rules.example.yaml config/relevance_rules.yaml
# edit relevance_rules.yaml with your real target keywords — see below
```

## Getting your data from LinkedIn

1. linkedin.com &rarr; Settings &rarr; **Data privacy** &rarr; "Get a copy of
   your data".
2. Select at least **Connections**. Also select **Messages** if you want —
   it's used to measure real engagement (last time you actually messaged
   someone) instead of just how long ago you connected, which makes the
   staleness scoring much more accurate.
3. LinkedIn emails a download link — in the team's experience this can take
   anywhere from a few minutes up to 24 hours.
4. Unzip and locate `Connections.csv` (and `Messages.csv` if requested).

## Editing your relevance rules

Open `config/relevance_rules.yaml`. It's keyword-matching against each
contact's Company + Position fields (LinkedIn's export doesn't include a
headline/bio, so that's all there is to match against). Categories:

- `partner` / `funder` — flat keyword lists.
- `industry` / `custom` — named sub-groups, add as many as you want.
- `reach_topics` — topic groups for the post-tagging helper (also used
  live against whatever text you type in, so pre-defining these is
  optional).
- `prune.protect_categories` — any contact matching one of these
  categories is never flagged for pruning, however stale.
- `prune.stale_after_days` — days with no signal before a contact counts
  as stale (default 730 = 2 years).

Re-run `sync` (see below) any time you edit the rules to re-tag everyone
without needing a fresh CSV.

## Usage — CLI

```bash
# Import a fresh export and rescore everything
python -m lcm.cli sync --connections /path/to/Connections.csv --messages /path/to/Messages.csv

# Summary counts
python -m lcm.cli stats

# Search
python -m lcm.cli query --category funder
python -m lcm.cli query --text fintech

# Generate the prune checklist (writes CSV + HTML into data/)
python -m lcm.cli prune-list

# Who should I tag in a post about X?
python -m lcm.cli tag-for-post "AI fundraising fintech"

# After you've manually removed someone on LinkedIn, record it locally
python -m lcm.cli mark --id 42 --status removed
```

Run everything with `PYTHONPATH=src` if you're not using an installed
package, e.g. `PYTHONPATH=src python -m lcm.cli stats`.

## Usage — web UI

```bash
PYTHONPATH=src python -m lcm.webapp
```

Open http://127.0.0.1:5050. Pages: Dashboard, Search, Prune list (check
items off as you remove them on LinkedIn, then "Mark checked as
removed"), Post tagging helper, Sync data (upload a fresh CSV export
straight from the browser).

The server binds to localhost only. Don't change that — the database
holds your contacts' names and email addresses.

## Keeping it up to date

There's no way to auto-pull your connections list from LinkedIn without
scraping or bot automation, both of which risk your account being
restricted. The realistic middle ground: re-run the official export
periodically and drop it in — `sync` diffs it against what's already in
the database (new / updated / disappeared) and rescoring is instant. A
monthly reminder is set up separately (see the session that built this)
to nag you to do the 30-second re-export + upload.

## Data & privacy

Everything lives in `data/connections.db` (SQLite) plus whatever CSVs you
upload into `data/uploads/`. Both are gitignored — this is your personal
data, it should never be committed. Back the `data/` directory up
yourself if you want to preserve history (e.g. `notes` you add over time).

## Project layout

```
config/relevance_rules.example.yaml   template — copy to relevance_rules.yaml
src/lcm/db.py         SQLite schema + connection helper
src/lcm/config.py     loads relevance_rules.yaml
src/lcm/importer.py   parses LinkedIn CSVs, diff/upsert sync
src/lcm/scoring.py    staleness + keyword tagging engine
src/lcm/query.py      shared search/stats/tag-for-post functions
src/lcm/prune.py      prune candidate list + CSV/HTML export
src/lcm/cli.py        command-line interface
src/lcm/webapp.py     Flask web UI
templates/            Jinja2 templates for the web UI
data/                 gitignored — database, uploads, exports live here
```
