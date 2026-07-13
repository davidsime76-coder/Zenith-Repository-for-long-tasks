"""Smoke test for the import -> score -> prune pipeline, using a synthetic
LinkedIn-shaped export. Run with: PYTHONPATH=src python -m pytest tests/
"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from lcm import db, importer, prune, query, scoring  # noqa: E402

SAMPLE_CONNECTIONS_CSV = """Notes:
"Some preamble LinkedIn adds before the real header."

First Name,Last Name,URL,Email Address,Company,Position,Connected On
Alice,Anderson,https://www.linkedin.com/in/alice-anderson,a@example.com,Acme Ventures,Venture Capital Partner,15 Jan 2019
Bob,Baker,https://www.linkedin.com/in/bob-baker,b@example.com,Random Corp,Sales Associate,03 Mar 2015
Carol,Chen,https://www.linkedin.com/in/carol-chen,,Fintech Labs,Payments Product Lead,20 Jun 2023
"""

SAMPLE_RULES = {
    "categories": {
        "funder": {"keywords": ["venture capital", "investor"], "weight": 1.0},
        "industry": {"fintech": {"keywords": ["fintech", "payments"], "weight": 1.0}},
        "custom": {},
        "reach_topics": {},
    },
    "prune": {"protect_categories": ["funder", "industry"], "stale_after_days": 730},
    "staleness": {"very_stale_after_days": 1460},
}


class PipelineTest(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        db_path = Path(self.tmpdir.name) / "test.db"
        self.conn = db.get_connection(db_path)
        db.init_db(self.conn)

        csv_path = Path(self.tmpdir.name) / "Connections.csv"
        csv_path.write_text(SAMPLE_CONNECTIONS_CSV)
        self.csv_path = csv_path

    def tearDown(self):
        self.conn.close()
        self.tmpdir.cleanup()

    def test_sync_imports_all_rows(self):
        result = importer.sync(self.conn, self.csv_path)
        self.assertEqual(result["new"], 3)
        self.assertEqual(result["total_active"], 3)

    def test_scoring_protects_tagged_contacts(self):
        importer.sync(self.conn, self.csv_path)
        scoring.rescan_all(self.conn, SAMPLE_RULES)

        candidates = {c["full_name"] for c in prune.generate(self.conn)}
        self.assertIn("Bob Baker", candidates)
        self.assertNotIn("Alice Anderson", candidates)  # funder tag protects
        self.assertNotIn("Carol Chen", candidates)  # industry tag protects

    def test_resync_flags_disappeared_contacts(self):
        importer.sync(self.conn, self.csv_path)
        smaller_csv = Path(self.tmpdir.name) / "Connections2.csv"
        smaller_csv.write_text(
            SAMPLE_CONNECTIONS_CSV.replace(
                "Bob,Baker,https://www.linkedin.com/in/bob-baker,b@example.com,Random Corp,Sales Associate,03 Mar 2015\n",
                "",
            )
        )
        result = importer.sync(self.conn, smaller_csv)
        self.assertEqual(result["disappeared"], 1)
        row = self.conn.execute(
            "SELECT status FROM contacts WHERE full_name='Bob Baker'"
        ).fetchone()
        self.assertEqual(row["status"], "disappeared")

    def test_query_and_tag_for_post(self):
        importer.sync(self.conn, self.csv_path)
        scoring.rescan_all(self.conn, SAMPLE_RULES)

        funders = query.search_contacts(self.conn, category="funder")
        self.assertEqual(len(funders), 1)
        self.assertEqual(funders[0]["full_name"], "Alice Anderson")

        suggestions = query.tag_for_post(self.conn, "fintech payments")
        self.assertEqual(len(suggestions), 1)
        self.assertEqual(suggestions[0]["full_name"], "Carol Chen")


if __name__ == "__main__":
    unittest.main()
