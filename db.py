"""Database helpers: open a SQLite connection per request, create tables from schema.sql."""
import sqlite3

from flask import current_app, g


def get_db():
    """Return this request's database connection (opened on first use)."""
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row            # lets us write row["username"]
        # SQLite ignores foreign keys unless this is switched on for EVERY connection.
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(error=None):
    """Close the connection when the request ends (registered in init_app)."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    """Create the tables if they don't exist yet (safe to run on every start)."""
    with current_app.open_resource("schema.sql") as f:
        schema = f.read().decode("utf-8")
    get_db().executescript(schema)


def init_app(app):
    app.teardown_appcontext(close_db)
    with app.app_context():
        init_db()
