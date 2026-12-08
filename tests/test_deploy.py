import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import create_app
from db import get_db, init_schema
from tests.base import AppTestCase


def make_app(tmp, name="x.db"):
    return create_app({"TESTING": True, "DATABASE": str(Path(tmp) / name),
                       "DATA_DIR": str(Path(tmp) / "data"), "CSRF_ENABLED": False,
                       "SECRET_KEY": "k"})


class TestBootstrap(unittest.TestCase):
    def login(self, app, username, password):
        return app.test_client().post("/login", data={"username": username,
                                                       "password": password}).status_code

    def test_admin_only_and_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict("os.environ", {"BOOTSTRAP_ADMIN_PASSWORD": "LongAdminPass1"}):
            app = make_app(tmp)
            self.assertEqual(self.login(app, "admin01", "LongAdminPass1"), 302)
            make_app(tmp)                      # second start must change nothing
            with app.app_context():
                self.assertEqual(get_db().execute("SELECT COUNT(*) FROM users").fetchone()[0], 1)
                self.assertEqual(get_db().execute(
                    "SELECT COUNT(*) FROM beneficiaries").fetchone()[0], 0)

    def test_demo_mode_meets_course_minimums(self):
        env = {"BOOTSTRAP_ADMIN_PASSWORD": "LongAdminPass1", "LOAD_DEMO_DATA": "1",
               "BOOTSTRAP_BARANGAY_PASSWORD": "LongBrgyPass1"}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict("os.environ", env):
            app = make_app(tmp)
            with app.app_context():
                db = get_db()
                roles = {r["role"]: r["n"] for r in db.execute(
                    "SELECT role, COUNT(*) AS n FROM users GROUP BY role")}
                self.assertEqual(roles, {"admin": 20, "barangay": 20, "beneficiary": 20})
                for table in ("barangays", "beneficiaries", "payout_schedules", "payout_claims"):
                    count = db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                    self.assertGreaterEqual(count, 20, table)
                self.assertGreaterEqual(db.execute(
                    "SELECT COUNT(*) FROM claim_carryovers").fetchone()[0], 1)
                self.assertEqual(db.execute(
                    "SELECT COUNT(*) FROM pipeline_runs").fetchone()[0], 1)
            self.assertEqual(self.login(app, "barangay01", "LongBrgyPass1"), 302)
            self.assertEqual(self.login(app, "admin20", "LongAdminPass1"), 302)

    def test_weak_password_creates_nothing(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict("os.environ", {"BOOTSTRAP_ADMIN_PASSWORD": "short"}):
            app = make_app(tmp)
            with app.app_context():
                self.assertEqual(get_db().execute("SELECT COUNT(*) FROM users").fetchone()[0], 0)

    def test_no_variable_means_no_accounts(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict("os.environ", clear=False):
            import os
            os.environ.pop("BOOTSTRAP_ADMIN_PASSWORD", None)
            app = make_app(tmp)
            with app.app_context():
                self.assertEqual(get_db().execute("SELECT COUNT(*) FROM users").fetchone()[0], 0)


class TestSchemaAndHealth(AppTestCase):
    def test_health_check(self):
        self.assertEqual(self.app.test_client().get("/healthz").data, b"ok")

    def test_old_database_gets_new_columns(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "old.db")
            conn = sqlite3.connect(path)
            conn.execute("""CREATE TABLE beneficiaries (id INTEGER PRIMARY KEY,
                beneficiary_no TEXT, first_name TEXT, middle_name TEXT, last_name TEXT,
                birth_date TEXT, address TEXT, barangay_id INTEGER, contact_number TEXT,
                is_eligible INTEGER DEFAULT 1, is_active INTEGER DEFAULT 1,
                created_at TEXT, updated_at TEXT)""")
            conn.execute("""CREATE TABLE payout_schedules (id INTEGER PRIMARY KEY,
                barangay_id INTEGER, period_label TEXT, payout_date TEXT,
                amount_centavos INTEGER, status TEXT, created_by INTEGER, created_at TEXT)""")
            conn.execute("INSERT INTO payout_schedules (barangay_id, period_label, payout_date,"
                         " amount_centavos, status) VALUES (1, 'Q', '2026-01-01', 300000, 'Completed')")
            conn.commit()
            conn.close()
            init_schema(path)
            check = sqlite3.connect(path)
            columns = {r[1] for r in check.execute("PRAGMA table_info(beneficiaries)")}
            self.assertTrue({"is_indigent", "validated_on", "removal_reason"} <= columns)
            rate = check.execute("SELECT monthly_rate_centavos FROM payout_schedules").fetchone()[0]
            self.assertEqual(rate, 100000)           # worked back from the old total


if __name__ == "__main__":
    unittest.main()


class TestDemoPagesRender(unittest.TestCase):
    """Every main page must load for every role when the sample data is present."""

    def test_pages_for_each_role(self):
        env = {"BOOTSTRAP_ADMIN_PASSWORD": "LongAdminPass1", "LOAD_DEMO_DATA": "1",
               "BOOTSTRAP_BARANGAY_PASSWORD": "LongBrgyPass1",
               "BOOTSTRAP_SENIOR_PASSWORD": "LongSeniorPass1"}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict("os.environ", env):
            app = make_app(tmp)
            admin = app.test_client()
            admin.post("/login", data={"username": "admin01", "password": "LongAdminPass1"})
            for url in ("/", "/beneficiaries/", "/beneficiaries/?page=3", "/beneficiaries/new",
                        "/beneficiaries/1", "/beneficiaries/1/edit", "/beneficiaries/1/delete",
                        "/payouts/", "/payouts/new", "/payouts/1", "/payouts/2",
                        "/payouts/1/edit", "/payouts/1/delete", "/reports/", "/reports/payout/2",
                        "/barangays/", "/barangays/new", "/barangays/1/edit",
                        "/barangays/1/delete", "/users/", "/users/new", "/users/1/password",
                        "/audit/", "/pipeline", "/compare", "/architecture", "/check",
                        "/api/beneficiaries", "/api/payouts", "/api/reports/summary",
                        "/api/pipeline/runs"):
                self.assertEqual(admin.get(url).status_code, 200, url)
            self.assertEqual(admin.get("/payouts/2/claim/1").status_code, 200)
            official = app.test_client()
            official.post("/login", data={"username": "barangay01", "password": "LongBrgyPass1"})
            for url in ("/", "/beneficiaries/", "/payouts/", "/payouts/2", "/reports/",
                        "/pipeline", "/api/payouts"):
                self.assertEqual(official.get(url).status_code, 200, url)
            senior = app.test_client()
            senior.post("/login", data={"username": f"sc-{__import__('datetime').date.today().year}-0001",
                                        "password": "LongSeniorPass1"})
            self.assertEqual(senior.get("/my/").status_code, 200)
