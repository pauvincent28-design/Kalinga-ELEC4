import re
import sqlite3

from werkzeug.security import check_password_hash, generate_password_hash

from db import get_db
from models import Record, ValidationError
from models.barangay import Barangay
from validators import clean, to_int

ROLES = ("admin", "barangay", "beneficiary")
ROLE_LABELS = {"admin": "MSWDO staff", "barangay": "Barangay official",
               "beneficiary": "Senior citizen"}
USERNAME_RE = re.compile(r"^[a-z0-9_.-]{3,30}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_PASSWORD = 8
# Used to keep login timing similar when the username does not exist.
_DUMMY_HASH = generate_password_hash("not-a-real-password")

_SELECT = """SELECT u.*, br.name AS barangay_name, be.beneficiary_no AS beneficiary_no
               FROM users u
               LEFT JOIN barangays br ON br.id = u.barangay_id
               LEFT JOIN beneficiaries be ON be.id = u.beneficiary_id"""


def hash_password(password):
    return generate_password_hash(password)


class User(Record):
    @property
    def is_admin(self):
        return self.role == "admin"

    @property
    def is_staff(self):
        return self.role in ("admin", "barangay")

    @property
    def role_label(self):
        return ROLE_LABELS.get(self.role, self.role)

    @classmethod
    def get(cls, user_id):
        row = get_db().execute(_SELECT + " WHERE u.id = ?", (user_id,)).fetchone()
        return cls(row) if row else None

    @classmethod
    def all(cls, role=""):
        sql, params = _SELECT, []
        if role in ROLES:
            sql += " WHERE u.role = ?"
            params.append(role)
        rows = get_db().execute(sql + " ORDER BY u.role, u.full_name", params).fetchall()
        return [cls(r) for r in rows]

    @classmethod
    def authenticate(cls, username, password):
        row = get_db().execute(
            _SELECT + " WHERE u.username = ?", (clean(username),)).fetchone()
        if row is None:
            check_password_hash(_DUMMY_HASH, password or "")
            return None
        if not check_password_hash(row["password_hash"], password or ""):
            return None
        return cls(row) if row["is_active"] else None

    @staticmethod
    def check_password(password, confirm, username=""):
        if len(password or "") < MIN_PASSWORD:
            return f"Use at least {MIN_PASSWORD} characters."
        if username and password.lower() == username.lower():
            return "The password cannot be the same as the username."
        if password != confirm:
            return "The two passwords do not match."
        return None

    @classmethod
    def create(cls, form):
        data = {
            "username": clean(form.get("username")).lower(),
            "full_name": clean(form.get("full_name")),
            "role": form.get("role", ""),
            "barangay_id": to_int(form.get("barangay_id")),
            "beneficiary_id": None,
            "email": clean(form.get("email")).lower(),
        }
        errors = {}
        if not USERNAME_RE.match(data["username"]):
            errors["username"] = ("Use 3 to 30 letters, numbers, dots, dashes "
                                  "or underscores.")
        if not data["full_name"]:
            errors["full_name"] = "Enter the person's full name."
        if data["email"] and not EMAIL_RE.match(data["email"]):
            errors["email"] = "Enter a valid email address."
        if data["role"] not in ROLES:
            errors["role"] = "Choose a role."
        if data["role"] == "barangay":
            if data["barangay_id"] is None or Barangay.get(data["barangay_id"]) is None:
                errors["barangay_id"] = "Choose the barangay this official is assigned to."
        else:
            data["barangay_id"] = None
        if data["role"] == "beneficiary":
            row = get_db().execute(
                "SELECT id FROM beneficiaries WHERE beneficiary_no = ?",
                (clean(form.get("beneficiary_no")).upper(),)).fetchone()
            if row is None:
                errors["beneficiary_no"] = "No beneficiary has this number."
            else:
                data["beneficiary_id"] = row["id"]
        password_error = cls.check_password(
            form.get("password"), form.get("confirm_password"), data["username"])
        if password_error:
            errors["password"] = password_error
        if errors:
            raise ValidationError(errors)
        return cls.insert(data, form["password"])

    @staticmethod
    def insert(data, password=None, password_hash=None):
        """Low-level insert. The seed script passes a ready-made hash to save time."""
        db = get_db()
        try:
            cur = db.execute(
                "INSERT INTO users (username, full_name, password_hash, role, barangay_id,"
                " beneficiary_id, email) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (data["username"], data["full_name"],
                 password_hash or generate_password_hash(password), data["role"],
                 data.get("barangay_id"), data.get("beneficiary_id"),
                 data.get("email", "")))
            db.commit()
        except sqlite3.IntegrityError:
            db.rollback()
            raise ValidationError(
                {"username": "This username is already taken."}) from None
        return cur.lastrowid

    @staticmethod
    def set_active(user_id, active):
        db = get_db()
        db.execute("UPDATE users SET is_active = ? WHERE id = ?", (int(active), user_id))
        db.commit()

    @classmethod
    def set_password(cls, user_id, password, confirm):
        user = cls.get(user_id)
        error = cls.check_password(password, confirm, user.username if user else "")
        if error:
            raise ValidationError({"password": error})
        db = get_db()
        db.execute("UPDATE users SET password_hash = ? WHERE id = ?",
                   (generate_password_hash(password), user_id))
        db.commit()

    @staticmethod
    def emails_for_barangay(barangay_id):
        """Email addresses of active officials of one barangay (for notices)."""
        rows = get_db().execute(
            "SELECT email FROM users WHERE role = 'barangay' AND barangay_id = ?"
            " AND is_active = 1 AND email != ''", (barangay_id,)).fetchall()
        return [r["email"] for r in rows]
