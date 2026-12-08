import sqlite3

from db import get_db
from models import Record, ValidationError
from validators import clean


class Barangay(Record):
    @classmethod
    def all(cls):
        rows = get_db().execute(
            """SELECT br.*,
                      (SELECT COUNT(*) FROM beneficiaries b
                        WHERE b.barangay_id = br.id) AS beneficiary_count
                 FROM barangays br ORDER BY br.name"""
        ).fetchall()
        return [cls(r) for r in rows]

    @classmethod
    def get(cls, barangay_id):
        row = get_db().execute(
            "SELECT * FROM barangays WHERE id = ?", (barangay_id,)
        ).fetchone()
        return cls(row) if row else None

    @staticmethod
    def delete(barangay_id):
        """Delete a barangay that nothing refers to. Raises ValidationError otherwise."""
        db = get_db()
        in_use = db.execute(
            """SELECT (SELECT COUNT(*) FROM beneficiaries WHERE barangay_id = :b)
                    + (SELECT COUNT(*) FROM payout_schedules WHERE barangay_id = :b)
                    + (SELECT COUNT(*) FROM users WHERE barangay_id = :b)""",
            {"b": barangay_id}).fetchone()[0]
        if in_use:
            raise ValidationError({"form": "This barangay still has beneficiaries, "
                                   "payout schedules or accounts, so it cannot be deleted."})
        db.execute("DELETE FROM barangays WHERE id = ?", (barangay_id,))
        db.commit()

    @staticmethod
    def validate(form):
        data = {
            "name": clean(form.get("name")),
            "municipality": clean(form.get("municipality")),
            "province": clean(form.get("province")),
        }
        errors = {}
        if not data["name"]:
            errors["name"] = "Enter the barangay name."
        elif len(data["name"]) > 80:
            errors["name"] = "Use 80 characters or fewer."
        return data, errors

    @classmethod
    def save(cls, form, barangay_id=None):
        data, errors = cls.validate(form)
        if errors:
            raise ValidationError(errors)
        db = get_db()
        try:
            if barangay_id is None:
                cur = db.execute(
                    "INSERT INTO barangays (name, municipality, province)"
                    " VALUES (:name, :municipality, :province)", data)
                barangay_id = cur.lastrowid
            else:
                data["id"] = barangay_id
                db.execute(
                    "UPDATE barangays SET name = :name, municipality = :municipality,"
                    " province = :province WHERE id = :id", data)
            db.commit()
        except sqlite3.IntegrityError:
            db.rollback()
            raise ValidationError(
                {"name": "A barangay with this name already exists."}) from None
        return barangay_id
