"""Shared test case: a fresh temporary database and app for every test."""
import tempfile
import unittest
from datetime import date
from pathlib import Path

from app import create_app
from db import get_db
from models.user import User, hash_password

# Hashing is slow on purpose, so each password is hashed once for the whole test run.
H_ADMIN = hash_password("Admin@12345")
H_OFFICIAL = hash_password("Official@123")
H_SENIOR = hash_password("Senior@12345")
BIRTH = "1950-05-05"
EARLY = "2025-01-01 00:00:00"     # registration time, before any test payout date


def add_beneficiary(number, barangay_id, first="Ana", last="Santos", eligible=1, active=1,
                    reason="", removed_on="", created=EARLY):
    db = get_db()
    ident = db.execute(
        """INSERT INTO beneficiaries (beneficiary_no, first_name, last_name, birth_date,
           address, barangay_id, is_indigent, is_frail, has_no_pension, validated_on,
           is_eligible, is_active, removal_reason, removal_date, created_at)
           VALUES (?, ?, ?, ?, 'Purok 1', ?, ?, ?, ?, '2026-01-10', ?, ?, ?, ?, ?)""",
        (number, first, last, BIRTH, barangay_id, eligible, eligible, eligible, eligible,
         active, reason, removed_on, created)).lastrowid
    db.commit()
    return ident


def add_schedule(barangay_id, label="2026 Q4", payout_date="2026-12-01", status="Ongoing",
                 rate=100000, months=3, created_by=None):
    db = get_db()
    ident = db.execute(
        """INSERT INTO payout_schedules (barangay_id, period_label, payout_date,
           monthly_rate_centavos, months_covered, amount_centavos, status, created_by)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (barangay_id, label, payout_date, rate, months, rate * months, status,
         created_by)).lastrowid
    db.commit()
    return ident


def claim_form(**overrides):
    data = {"claim_date": date.today().isoformat(), "claimed_by": "self",
            "id_presented": "PhilSys ID", "confirm": "1"}
    data.update(overrides)
    return data


class AppTestCase(unittest.TestCase):
    csrf = False

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data_dir = Path(tmp.name) / "data"
        (self.data_dir / "raw").mkdir(parents=True)
        self.app = create_app({
            "TESTING": True, "DATABASE": str(Path(tmp.name) / "test.db"),
            "DATA_DIR": str(self.data_dir), "CSRF_ENABLED": self.csrf, "SECRET_KEY": "test"})
        context = self.app.app_context()
        context.push()
        self.addCleanup(context.pop)
        self.ids = self.make_data()

    def make_data(self):
        db = get_db()
        a = db.execute("INSERT INTO barangays (name) VALUES ('Alpha')").lastrowid
        b = db.execute("INSERT INTO barangays (name) VALUES ('Bravo')").lastrowid
        db.commit()
        admin = User.insert({"username": "admin", "full_name": "Admin One", "role": "admin"},
                            password_hash=H_ADMIN)
        official = User.insert({"username": "official", "full_name": "Official A",
                                "role": "barangay", "barangay_id": a,
                                "email": "official@example.test"}, password_hash=H_OFFICIAL)
        ids = {"a": a, "b": b, "admin": admin, "official": official}
        ids["payable"] = add_beneficiary("SC-0001", a, "Ana", "Santos")
        ids["payable2"] = add_beneficiary("SC-0002", a, "Ben", "Reyes")
        ids["ineligible"] = add_beneficiary("SC-0003", a, "Cora", "Lim", eligible=0)
        ids["inactive"] = add_beneficiary("SC-0004", a, "Dan", "Cruz", active=0,
                                          reason="Transferred residence",
                                          removed_on="2026-05-01")
        ids["other"] = add_beneficiary("SC-0005", b, "Eva", "Tan")
        ids["schedule"] = add_schedule(a, created_by=admin)
        return ids

    # ---- helpers
    def login(self, client, username, password):
        return client.post("/login", data={"username": username, "password": password})

    def admin_client(self):
        client = self.app.test_client()
        self.login(client, "admin", "Admin@12345")
        return client

    def official_client(self):
        client = self.app.test_client()
        self.login(client, "official", "Official@123")
        return client

    def api_client(self, username="admin", password="Admin@12345"):
        client = self.app.test_client()
        response = client.post("/api/auth/login", json={"username": username,
                                                         "password": password})
        self.assertEqual(response.status_code, 200)
        return client
