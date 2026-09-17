"""Local-only Flask web UI. Binds to 127.0.0.1 by default — this database
contains personal contact data (names, emails), so don't expose it publicly.

Run with:  python -m lcm.webapp
"""
from pathlib import Path

from flask import Flask, redirect, render_template, request, url_for
from werkzeug.utils import secure_filename

from . import config as cfg
from . import db, importer, prune, query, scoring

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
UPLOAD_DIR = PROJECT_ROOT / "data" / "uploads"
TEMPLATES_DIR = PROJECT_ROOT / "templates"


def create_app():
    app = Flask(__name__, template_folder=str(TEMPLATES_DIR))
    app.secret_key = "local-only-tool-no-real-sessions"

    def get_conn():
        conn = db.get_connection()
        db.init_db(conn)
        return conn

    @app.route("/")
    def index():
        conn = get_conn()
        s = query.stats(conn)
        return render_template("index.html", stats=s)

    @app.route("/sync", methods=["GET", "POST"])
    def sync():
        result = None
        error = None
        if request.method == "POST":
            conn_file = request.files.get("connections")
            msg_file = request.files.get("messages")
            if not conn_file or not conn_file.filename:
                error = "Please choose your Connections.csv file."
            else:
                UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
                conn_path = UPLOAD_DIR / secure_filename(conn_file.filename)
                conn_file.save(conn_path)

                msg_path = None
                if msg_file and msg_file.filename:
                    msg_path = UPLOAD_DIR / secure_filename(msg_file.filename)
                    msg_file.save(msg_path)

                conn = get_conn()
                try:
                    result = importer.sync(conn, conn_path, msg_path)
                    rules = cfg.load_rules()
                    scan = scoring.rescan_all(conn, rules)
                    result.update(scan)
                except FileNotFoundError as e:
                    error = str(e)

        return render_template("sync.html", result=result, error=error)

    @app.route("/search")
    def search():
        conn = get_conn()
        text = request.args.get("text") or None
        tag = request.args.get("tag") or None
        category = request.args.get("category") or None
        results = query.search_contacts(conn, text=text, tag=tag, category=category, limit=300)
        for c in results:
            c["tags"] = query.contact_tags(conn, c["id"])
        return render_template("search.html", results=results, text=text or "", tag=tag or "", category=category or "")

    @app.route("/prune")
    def prune_view():
        conn = get_conn()
        confidence = request.args.get("confidence") or None
        candidates = prune.generate(conn, limit=1000, confidence=confidence)
        return render_template("prune.html", candidates=candidates, confidence=confidence or "")

    @app.route("/prune/mark-removed", methods=["POST"])
    def prune_mark_removed():
        conn = get_conn()
        ids = request.form.getlist("contact_id")
        for cid in ids:
            query.mark_status(conn, int(cid), "removed")
        return redirect(url_for("prune_view"))

    @app.route("/prune/export")
    def prune_export():
        conn = get_conn()
        confidence = request.args.get("confidence") or None
        candidates = prune.generate(conn, limit=30000, confidence=confidence)
        csv_path = prune.write_csv(candidates, PROJECT_ROOT / "data" / "prune_candidates.csv")
        html_path = prune.write_html_checklist(candidates, PROJECT_ROOT / "data" / "prune_candidates.html")
        return render_template("prune_export.html", csv_path=csv_path, html_path=html_path, count=len(candidates))

    @app.route("/post-helper", methods=["GET", "POST"])
    def post_helper():
        results = []
        topic = ""
        if request.method == "POST":
            topic = request.form.get("topic", "")
            conn = get_conn()
            results = query.tag_for_post(conn, topic, limit=30)
        return render_template("post_helper.html", results=results, topic=topic)

    return app


if __name__ == "__main__":
    app = create_app()
    app.run(host="127.0.0.1", port=5050, debug=True)
