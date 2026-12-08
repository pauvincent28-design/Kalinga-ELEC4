import re
import sqlite3

from db import get_db
from models import Record, ValidationError
from models.barangay import Barangay
from validators import age_on, clean, parse_date, to_int, today

NUMBER_RE = re.compile(r"^[A-Z0-9-]{3,20}$")
PHONE_RE = re.compile(r"^[0-9+()\- ]{7,20}$")
REMOVAL_REASONS = ("Deceased", "Transferred residence", "Address not found",
                   "No longer eligible", "Other")

_SELECT = """SELECT b.*, br.name AS barangay_name
               FROM beneficiaries b JOIN barangays br ON br.id = b.barangay_id"""


def _like(text):
    """Build a LIKE pattern that treats %, _ and \\ as plain characters."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


class Beneficiary(Record):
    @property
    def full_name(self):
        middle = f" {self.middle_name}" if self.middle_name else ""
        return f"{self.last_name}, {self.first_name}{middle}"

    @property
    def age(self):
        birth = parse_date(self.birth_date)
        return age_on(birth, today()) if birth else None

    @property
    def is_deceased(self):
        return self.removal_reason == "Deceased"

    @property
    def is_payable(self):
        """Only eligible and active beneficiaries appear in a payout list."""
        return bool(self.is_eligible and self.is_active)

    @property
    def masked_name(self):
        """First name and last initial, for the public status page."""
        return f"{self.first_name} {self.last_name[:1]}."

    # ---- queries -------------------------------------------------------
    @classmethod
    def lookup(cls, beneficiary_no, birth_date):
        """Find a record by number AND birth date (used by the public status page)."""
        if parse_date(birth_date) is None:
            return None
        row = get_db().execute(
            _SELECT + " WHERE b.beneficiary_no = ? AND b.birth_date = ?",
            (clean(beneficiary_no).upper(), birth_date.strip())).fetchone()
        return cls(row) if row else None

    @classmethod
    def get(cls, beneficiary_id):
        row = get_db().execute(_SELECT + " WHERE b.id = ?", (beneficiary_id,)).fetchone()
        return cls(row) if row else None

    @classmethod
    def search(cls, q="", barangay_id=None, eligibility="", status="",
               page=1, per_page=15):
        """Filtered, paginated list. Every value is passed as a SQL parameter."""
        where, params = [], []
        if q:
            pattern = _like(q)
            where.append(
                "(b.beneficiary_no LIKE ? ESCAPE '\\' OR b.first_name LIKE ? ESCAPE '\\'"
                " OR b.last_name LIKE ? ESCAPE '\\'"
                " OR (b.first_name || ' ' || b.last_name) LIKE ? ESCAPE '\\'"
                " OR (b.last_name || ' ' || b.first_name) LIKE ? ESCAPE '\\')")
            params += [pattern] * 5
        if barangay_id:
            where.append("b.barangay_id = ?")
            params.append(barangay_id)
        if eligibility in ("eligible", "ineligible"):
            where.append("b.is_eligible = ?")
            params.append(1 if eligibility == "eligible" else 0)
        if status in ("active", "inactive"):
            where.append("b.is_active = ?")
            params.append(1 if status == "active" else 0)
        clause = (" WHERE " + " AND ".join(where)) if where else ""

        db = get_db()
        total = db.execute(
            "SELECT COUNT(*) FROM beneficiaries b" + clause, params).fetchone()[0]
        pages = max(1, -(-total // per_page))
        page = min(max(page, 1), pages)
        rows = db.execute(
            _SELECT + clause + " ORDER BY b.last_name, b.first_name LIMIT ? OFFSET ?",
            params + [per_page, (page - 1) * per_page]).fetchall()
        return {"items": [cls(r) for r in rows], "total": total,
                "page": page, "pages": pages}

    @staticmethod
    def stats(barangay_id=None):
        """Counts for the dashboard, returned as a dictionary."""
        sql = """SELECT COUNT(*) AS total,
                        COALESCE(SUM(is_eligible = 1), 0) AS eligible,
                        COALESCE(SUM(is_eligible = 0), 0) AS ineligible,
                        COALESCE(SUM(is_active = 0), 0) AS inactive,
                        COALESCE(SUM(is_eligible = 1 AND is_active = 1), 0) AS payable
                   FROM beneficiaries"""
        params = []
        if barangay_id:
            sql += " WHERE barangay_id = ?"
            params.append(barangay_id)
        return dict(get_db().execute(sql, params).fetchone())

    @staticmethod
    def next_number():
        """Suggested beneficiary number for the registration form."""
        n = get_db().execute(
            "SELECT COALESCE(MAX(id), 0) + 1 FROM beneficiaries").fetchone()[0]
        return f"SC-{today().year}-{n:04d}"

    # ---- validation and writes ----------------------------------------
    @staticmethod
    def validate(form, min_age=60):
        data = {
            "beneficiary_no": clean(form.get("beneficiary_no")).upper(),
            "first_name": clean(form.get("first_name")),
            "middle_name": clean(form.get("middle_name")),
            "last_name": clean(form.get("last_name")),
            "birth_date": (form.get("birth_date") or "").strip(),
            "address": clean(form.get("address")),
            "barangay_id": to_int(form.get("barangay_id")),
            "contact_number": clean(form.get("contact_number")),
            "is_indigent": 1 if form.get("is_indigent") == "1" else 0,
            "is_frail": 1 if form.get("is_frail") == "1" else 0,
            "has_no_pension": 1 if form.get("has_no_pension") == "1" else 0,
            "validated_on": (form.get("validated_on") or "").strip(),
            "is_active": 1 if form.get("is_active", "1") == "1" else 0,
            "removal_reason": form.get("removal_reason", ""),
            "removal_date": (form.get("removal_date") or "").strip(),
        }
        errors = {}
        if not NUMBER_RE.match(data["beneficiary_no"]):
            errors["beneficiary_no"] = ("Use 3 to 20 letters, numbers or dashes, "
                                        "for example SC-2026-0001.")
        for field, label in (("first_name", "first name"), ("last_name", "last name")):
            if not data[field]:
                errors[field] = f"Enter the {label}."
            elif len(data[field]) > 60:
                errors[field] = "Use 60 characters or fewer."
        if len(data["middle_name"]) > 60:
            errors["middle_name"] = "Use 60 characters or fewer."

        birth = parse_date(data["birth_date"])
        if birth is None:
            errors["birth_date"] = "Enter a valid birth date."
        elif birth > today():
            errors["birth_date"] = "The birth date cannot be in the future."
        elif age_on(birth, today()) < min_age:
            errors["birth_date"] = f"The beneficiary must be at least {min_age} years old."
        elif age_on(birth, today()) > 120:
            errors["birth_date"] = "Check the birth date. The age is over 120."

        if not data["address"]:
            errors["address"] = "Enter the home address."
        elif len(data["address"]) > 200:
            errors["address"] = "Use 200 characters or fewer."
        if data["barangay_id"] is None or Barangay.get(data["barangay_id"]) is None:
            errors["barangay_id"] = "Choose a barangay."
        if data["contact_number"] and not PHONE_RE.match(data["contact_number"]):
            errors["contact_number"] = "Use 7 to 20 digits. You can include +, -, ( and )."

        if data["is_active"]:
            data["removal_reason"], data["removal_date"] = "", ""   # active records have none
        else:
            removed = parse_date(data["removal_date"])
            if data["removal_reason"] not in REMOVAL_REASONS:
                errors["removal_reason"] = "Choose why the record is inactive."
            if removed is None:
                errors["removal_date"] = ("Enter the date of removal. Use the date of "
                                          "death if the beneficiary died.")
            elif removed > today():
                errors["removal_date"] = "The date cannot be in the future."

        validated = parse_date(data["validated_on"])
        if data["validated_on"] and validated is None:
            errors["validated_on"] = "Enter a valid validation date."
        elif validated and validated > today():
            errors["validated_on"] = "The validation date cannot be in the future."

        # Eligible only when the age rule holds, every box is ticked and the
        # validation date is recorded. Staff cannot skip a step.
        data["is_eligible"] = int(
            "birth_date" not in errors and "validated_on" not in errors
            and validated is not None
            and data["is_indigent"] and data["is_frail"] and data["has_no_pension"])
        return data, errors

    @classmethod
    def create(cls, form, min_age=60):
        data, errors = cls.validate(form, min_age)
        if errors:
            raise ValidationError(errors)
        db = get_db()
        try:
            cur = db.execute(
                """INSERT INTO beneficiaries
                   (beneficiary_no, first_name, middle_name, last_name, birth_date,
                    address, barangay_id, contact_number, is_indigent, is_frail,
                    has_no_pension, validated_on, is_eligible, is_active,
                    removal_reason, removal_date)
                   VALUES (:beneficiary_no, :first_name, :middle_name, :last_name,
                           :birth_date, :address, :barangay_id, :contact_number,
                           :is_indigent, :is_frail, :has_no_pension, :validated_on,
                           :is_eligible, :is_active, :removal_reason, :removal_date)""",
                data)
            db.commit()
        except sqlite3.IntegrityError:
            db.rollback()
            raise ValidationError({"beneficiary_no":
                                   "This beneficiary number is already registered."}) from None
        return cur.lastrowid

    @classmethod
    def update(cls, beneficiary_id, form, min_age=60):
        data, errors = cls.validate(form, min_age)
        if errors:
            raise ValidationError(errors)
        data["id"] = beneficiary_id
        db = get_db()
        try:
            db.execute(
                """UPDATE beneficiaries SET
                   beneficiary_no = :beneficiary_no, first_name = :first_name,
                   middle_name = :middle_name, last_name = :last_name,
                   birth_date = :birth_date, address = :address,
                   barangay_id = :barangay_id, contact_number = :contact_number,
                   is_indigent = :is_indigent, is_frail = :is_frail,
                   has_no_pension = :has_no_pension, validated_on = :validated_on,
                   is_eligible = :is_eligible, is_active = :is_active,
                   removal_reason = :removal_reason, removal_date = :removal_date,
                   updated_at = datetime('now')
                   WHERE id = :id""", data)
            db.commit()
        except sqlite3.IntegrityError:
            db.rollback()
            raise ValidationError({"beneficiary_no":
                                   "This beneficiary number is already registered."}) from None

    @staticmethod
    def delete(beneficiary_id):
        """Delete a record that has no payout history. Raises ValidationError otherwise.

        A beneficiary who was ever paid must stay on file, so set the record inactive.
        """
        db = get_db()
        history = db.execute(
            """SELECT (SELECT COUNT(*) FROM payout_claims WHERE beneficiary_id = :b)
                    + (SELECT COUNT(*) FROM claim_carryovers WHERE beneficiary_id = :b)""",
            {"b": beneficiary_id}).fetchone()[0]
        if history:
            raise ValidationError({"form": "This beneficiary has payout claims on record, "
                                   "so it cannot be deleted. Set the record inactive instead."})
        db.execute("DELETE FROM users WHERE beneficiary_id = ?", (beneficiary_id,))
        db.execute("DELETE FROM beneficiaries WHERE id = ?", (beneficiary_id,))
        db.commit()

    @staticmethod
    def reactivate(beneficiary_id):
        """Make a record active again and clear its removal details."""
        db = get_db()
        db.execute(
            "UPDATE beneficiaries SET is_active = 1, removal_reason = '', removal_date = '',"
            " updated_at = datetime('now') WHERE id = ?", (beneficiary_id,))
        db.commit()
