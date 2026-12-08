"""First-start setup for hosted deployments with no terminal (for example Render).

Reads environment variables:
  BOOTSTRAP_ADMIN_PASSWORD     creates the admin account when no accounts exist
  LOAD_DEMO_DATA=1             also loads fictional sample data (demo sites only)
  BOOTSTRAP_BARANGAY_PASSWORD  password for the sample barangay official

Nothing happens when BOOTSTRAP_ADMIN_PASSWORD is missing, so a normal local run is
unchanged and no default password is ever created on a public site.
"""
import os
import secrets
import sqlite3

from scripts import seed
from db import get_db
from models import ValidationError


def bootstrap(app):
    admin_password = os.environ.get("BOOTSTRAP_ADMIN_PASSWORD", "")
    if not admin_password:
        return
    if len(admin_password) < 8:
        print("BOOTSTRAP_ADMIN_PASSWORD must have at least 8 characters. Skipping setup.")
        return
    with app.app_context():
        db = get_db()
        if db.execute("SELECT COUNT(*) FROM users").fetchone()[0]:
            return
        try:
            if os.environ.get("LOAD_DEMO_DATA") == "1":
                barangay_password = (os.environ.get("BOOTSTRAP_BARANGAY_PASSWORD")
                                     or secrets.token_urlsafe(16))
                seed.seed_demo(admin_password, barangay_password,
                               os.environ.get("BOOTSTRAP_SENIOR_PASSWORD") or barangay_password)
            else:
                seed.seed_admin(admin_password)
        except (ValidationError, sqlite3.IntegrityError):
            db.rollback()     # another process finished the setup first
