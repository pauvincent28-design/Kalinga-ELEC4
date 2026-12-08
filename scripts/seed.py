"""Load fictional sample data.

    python -m scripts.seed            tables, sample accounts and sample records
    python -m scripts.seed --empty    tables and one admin account only
    python -m scripts.seed --reset    delete everything first, then start again

Sample data meets the course minimum: 20 accounts per role (admin, barangay official,
senior citizen), 20 barangays, and well over 20 beneficiaries, schedules and claims.
Every name and number is made up. Passwords are stored as hashes.
Set SEED_ADMIN_PASSWORD, SEED_BARANGAY_PASSWORD and SEED_SENIOR_PASSWORD to change them.
"""
import argparse
import os
import random
from datetime import timedelta

import db as database
from db import get_db
from models.payout import PayoutClaim
from models.user import User, hash_password
from validators import today

BARANGAY_NAMES = [
    "Poblacion Uno", "Poblacion Dos", "San Isidro", "Santa Maria", "Maligaya",
    "Bagong Silang", "Mabini", "Rizal", "Del Pilar", "Sampaguita", "Dalisay",
    "Tabing Ilog", "Bayanihan", "Pag-asa", "Malinis", "Masagana", "Silangan",
    "Kanluran", "Hilaga", "Timog"]
FIRST = ["Maria", "Jose", "Juan", "Ana", "Pedro", "Rosario", "Antonio", "Elena", "Ramon",
         "Luz", "Carlos", "Teresita", "Eduardo", "Corazon", "Fernando", "Lourdes",
         "Ricardo", "Remedios", "Alfredo", "Imelda"]
LAST = ["Dela Cruz", "Santos", "Reyes", "Garcia", "Mendoza", "Bautista", "Aquino",
        "Villanueva", "Castillo", "Navarro", "Ramos", "Pascual", "Soriano", "Domingo"]
MONTHLY_RATE_CENTAVOS = 100000       # 1,000.00 per month (sample value)
PER_BARANGAY = 12                    # beneficiaries per barangay


def seed_admin(password, username="admin01"):
    return User.insert({"username": username, "full_name": "MSWDO Administrator",
                        "role": "admin"}, password)


def seed_demo(admin_password, barangay_password, senior_password=None, rng_seed=28):
    """Create sample barangays, accounts, beneficiaries, schedules and claims."""
    senior_password = senior_password or barangay_password
    rng = random.Random(rng_seed)
    db = get_db()
    # One hash per password keeps seeding fast. Each account still stores only a hash.
    admin_hash = hash_password(admin_password)
    brgy_hash = hash_password(barangay_password)
    senior_hash = hash_password(senior_password)

    barangay_ids = []
    for name in BARANGAY_NAMES:
        cur = db.execute("INSERT INTO barangays (name, municipality, province)"
                         " VALUES (?, 'Sample Municipality', 'Sample Province')", (name,))
        barangay_ids.append(cur.lastrowid)
    db.commit()

    admin_ids = []
    for i in range(1, 21):
        admin_ids.append(User.insert(
            {"username": f"admin{i:02d}", "full_name": f"Sample Admin {i:02d}",
             "role": "admin", "email": f"admin{i:02d}@example.test"},
            password_hash=admin_hash))
    for i, barangay_id in enumerate(barangay_ids, start=1):
        User.insert({"username": f"barangay{i:02d}", "full_name": f"Sample Official {i:02d}",
                     "role": "barangay", "barangay_id": barangay_id,
                     "email": f"barangay{i:02d}@example.test"}, password_hash=brgy_hash)
    admin_id = admin_ids[0]

    # ---- beneficiaries (registered a year ago, so earlier payouts count for them)
    registered = (today() - timedelta(days=400)).isoformat() + " 08:00:00"
    validated = (today() - timedelta(days=380)).isoformat()
    by_barangay = {}
    number = 0
    for index, barangay_id in enumerate(barangay_ids):
        by_barangay[barangay_id] = []
        for i in range(PER_BARANGAY):
            number += 1
            birth = today() - timedelta(days=365 * rng.randint(61, 92) + rng.randint(0, 300))
            ineligible = i == 10
            inactive = i == 11
            reason = ""
            when = ""
            if inactive:
                # one deceased example in barangay 2 so next-of-kin claims can be shown
                reason = "Deceased" if index == 1 else "Transferred residence"
                when = (today() - timedelta(days=30)).isoformat()
            cur = db.execute(
                """INSERT INTO beneficiaries
                   (beneficiary_no, first_name, middle_name, last_name, birth_date, address,
                    barangay_id, contact_number, is_indigent, is_frail, has_no_pension,
                    validated_on, is_eligible, is_active, removal_reason, removal_date,
                    created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 1, ?, ?, ?, ?, ?, ?)""",
                (f"SC-{today().year}-{number:04d}", rng.choice(FIRST), rng.choice(LAST)[0],
                 rng.choice(LAST), birth.isoformat(),
                 f"Purok {rng.randint(1, 7)}, {BARANGAY_NAMES[index]}", barangay_id,
                 f"0917{rng.randint(1000000, 9999999)}", 0 if ineligible else 1, validated,
                 0 if ineligible else 1, 0 if inactive else 1, reason, when, registered))
            by_barangay[barangay_id].append(cur.lastrowid)
    db.commit()

    # ---- one senior citizen account per barangay (20 accounts)
    for barangay_id in barangay_ids:
        ident = by_barangay[barangay_id][0]
        row = db.execute("SELECT beneficiary_no, first_name, last_name FROM beneficiaries"
                         " WHERE id = ?", (ident,)).fetchone()
        User.insert({"username": row["beneficiary_no"].lower(),
                     "full_name": f"{row['first_name']} {row['last_name']}",
                     "role": "beneficiary", "beneficiary_id": ident},
                    password_hash=senior_hash)

    # ---- payout schedules and claims
    q3_date = today() - timedelta(days=60)
    q4_ids = {}
    for index, barangay_id in enumerate(barangay_ids):
        total = MONTHLY_RATE_CENTAVOS * 3
        q3 = db.execute(
            """INSERT INTO payout_schedules (barangay_id, period_label, payout_date,
               monthly_rate_centavos, months_covered, amount_centavos, status, created_by)
               VALUES (?, '2026 Q3', ?, ?, 3, ?, 'Completed', ?)""",
            (barangay_id, q3_date.isoformat(), MONTHLY_RATE_CENTAVOS, total,
             admin_id)).lastrowid
        if index < 5:
            status, q4_date = "Ongoing", today() - timedelta(days=3)
        else:
            status, q4_date = "Scheduled", today() + timedelta(days=14)
        q4 = db.execute(
            """INSERT INTO payout_schedules (barangay_id, period_label, payout_date,
               monthly_rate_centavos, months_covered, amount_centavos, status, created_by)
               VALUES (?, '2026 Q4', ?, ?, 3, ?, ?, ?)""",
            (barangay_id, q4_date.isoformat(), MONTHLY_RATE_CENTAVOS, total, status,
             admin_id)).lastrowid
        q4_ids[barangay_id] = (q4, q4_date)

        payable = by_barangay[barangay_id][:10]
        for position, ident in enumerate(payable):
            if position % 5 != 4:                      # most people claimed Q3
                db.execute(
                    "INSERT INTO payout_claims (beneficiary_id, payout_schedule_id,"
                    " claim_date, amount_centavos, recorded_by, id_presented)"
                    " VALUES (?, ?, ?, ?, ?, 'PhilSys ID')",
                    (ident, q3, q3_date.isoformat(), total, admin_id))
            if index < 5 and position < 3:             # Q4 is partly claimed
                db.execute(
                    "INSERT INTO payout_claims (beneficiary_id, payout_schedule_id,"
                    " claim_date, amount_centavos, recorded_by, id_presented)"
                    " VALUES (?, ?, ?, ?, ?, 'PhilSys ID')",
                    (ident, q4, q4_date.isoformat(), total, admin_id))
    db.commit()

    # ---- two claims recorded the normal way, so one shows a carry-over from Q3
    # and one is made by a representative.
    first = barangay_ids[0]
    q4, _ = q4_ids[first]
    form = {"claim_date": today().isoformat(), "claimed_by": "self",
            "id_presented": "Senior citizen (OSCA) ID", "confirm": "1"}
    PayoutClaim.record(q4, by_barangay[first][4], form, admin_id)      # missed Q3
    PayoutClaim.record(q4, by_barangay[first][3], {
        **form, "claimed_by": "representative", "representative_name": "Lita Santos",
        "representative_relationship": "daughter", "documents_seen": "1"}, admin_id)

    # ---- run the processing pipeline once so the Pipeline page has a last run
    from pipeline.run import run_pipeline
    run_pipeline(triggered_by="seed")


def main(argv=None):
    from app import create_app
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reset", action="store_true", help="delete all data first")
    parser.add_argument("--empty", action="store_true", help="create only the admin account")
    args = parser.parse_args(argv)

    app = create_app()
    path = app.config["DATABASE"]
    if args.reset:
        database.drop_all(path)
        database.init_schema(path)
    admin_pw = os.environ.get("SEED_ADMIN_PASSWORD", "Admin@12345")
    brgy_pw = os.environ.get("SEED_BARANGAY_PASSWORD", "Barangay@12345")
    senior_pw = os.environ.get("SEED_SENIOR_PASSWORD", "Senior@12345")
    with app.app_context():
        if get_db().execute("SELECT COUNT(*) FROM users").fetchone()[0]:
            print("The database already has accounts. Run with --reset to start over.")
            return 1
        if args.empty:
            seed_admin(admin_pw)
            print(f"Created the admin account (admin01 / {admin_pw}).")
        else:
            seed_demo(admin_pw, brgy_pw, senior_pw)
            print("Sample data created.")
            print(f"  admin01 to admin20      / {admin_pw}")
            print(f"  barangay01 to barangay20 / {brgy_pw}")
            print(f"  senior citizens (for example sc-{today().year}-0001) / {senior_pw}")
        print(f"Database file: {path}")
        print("Change these passwords before using the system for anything real.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
