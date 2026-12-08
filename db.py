"""SQLite connection handling."""
import sqlite3
from pathlib import Path

from flask import current_app, g

SCHEMA_PATH = Path(__file__).resolve().parent / "database" / "schema.sql"


def get_db():
    """One connection per request, with foreign keys enforced."""
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


# Columns added after the first version. Older database files get them automatically.
_ADDED_COLUMNS = {
    "beneficiaries": {
        "is_indigent": "INTEGER NOT NULL DEFAULT 1",
        "is_frail": "INTEGER NOT NULL DEFAULT 1",
        "has_no_pension": "INTEGER NOT NULL DEFAULT 1",
        "validated_on": "TEXT NOT NULL DEFAULT ''",
        "removal_reason": "TEXT NOT NULL DEFAULT ''",
        "removal_date": "TEXT NOT NULL DEFAULT ''",
    },
    "users": {
        "email": "TEXT NOT NULL DEFAULT ''",
        "beneficiary_id": "INTEGER",
    },
    "payout_schedules": {
        "monthly_rate_centavos": "INTEGER NOT NULL DEFAULT 0",
        "months_covered": "INTEGER NOT NULL DEFAULT 3",
    },
    "payout_claims": {
        "claimed_by": "TEXT NOT NULL DEFAULT 'self'",
        "representative_name": "TEXT NOT NULL DEFAULT ''",
        "representative_relationship": "TEXT NOT NULL DEFAULT ''",
        "id_presented": "TEXT NOT NULL DEFAULT ''",
        "documents_seen": "INTEGER NOT NULL DEFAULT 0",
    },
}


def _migrate(conn):
    for table, columns in _ADDED_COLUMNS.items():
        existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
        for name, definition in columns.items():
            if name not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")
    # Old schedules stored only a total. Work back to a monthly rate.
    conn.execute("UPDATE payout_schedules SET monthly_rate_centavos = "
                 "amount_centavos / months_covered WHERE monthly_rate_centavos = 0")


def init_schema(db_path):
    """Create all tables (does nothing for tables that already exist)."""
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        _migrate(conn)
        conn.commit()
    finally:
        conn.close()


def drop_all(db_path):
    """Delete every table. Used by `init_db.py --reset`."""
    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(
            "PRAGMA foreign_keys = OFF;"
            "DROP TABLE IF EXISTS pipeline_runs;"
            "DROP TABLE IF EXISTS audit_log;"
            "DROP TABLE IF EXISTS claim_carryovers;"
            "DROP TABLE IF EXISTS payout_claims;"
            "DROP TABLE IF EXISTS payout_schedules;"
            "DROP TABLE IF EXISTS beneficiaries;"
            "DROP TABLE IF EXISTS users;"
            "DROP TABLE IF EXISTS barangays;"
        )
        conn.commit()
    finally:
        conn.close()


def init_app(app):
    app.teardown_appcontext(close_db)
    init_schema(app.config["DATABASE"])
