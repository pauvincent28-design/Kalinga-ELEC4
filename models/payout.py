import sqlite3
from datetime import timedelta

from db import get_db
from models import DuplicateClaimError, Record, ValidationError
from models.barangay import Barangay
from models.beneficiary import Beneficiary
from models.calculator import PensionCalculator
from validators import clean, parse_centavos, parse_date, to_int, today

STATUSES = ("Scheduled", "Ongoing", "Completed", "Cancelled")
CLAIMABLE = ("Scheduled", "Ongoing")   # claims can be recorded only in these states

# Payout lengths allowed by the program: monthly, bimonthly, quarterly, semestral.
MONTH_OPTIONS = ((1, "Monthly (1 month)"), (2, "Every 2 months"),
                 (3, "Quarterly (3 months)"), (6, "Every 6 months"))
MONTHS_ALLOWED = {value for value, _ in MONTH_OPTIONS}

CLAIMANTS = (("self", "Beneficiary in person"),
             ("representative", "Authorized representative"),
             ("next_of_kin", "Next of kin of a deceased beneficiary"))
CLAIMANT_LABELS = dict(CLAIMANTS)
ID_TYPES = ("PhilSys ID", "Senior citizen (OSCA) ID", "Other valid ID")

# Next of kin may claim for a deceased beneficiary when the payout date falls within
# this many days of the date of death. This is our reading of "within the quarter".
KIN_WINDOW_DAYS = 92

# Claimed, carried over and unclaimed counts are worked out in SQL so every page agrees.
#  claimed   = a claim recorded on this schedule
#  carried   = paid later, together with a claim on a later schedule
#  unclaimed = eligible, active, and neither of the above
_SCHEDULE_SELECT = """
SELECT s.*, br.name AS barangay_name,
  (SELECT COUNT(*) FROM payout_claims c
    WHERE c.payout_schedule_id = s.id) AS claimed_count,
  (SELECT COALESCE(SUM(c.amount_centavos), 0) FROM payout_claims c
    WHERE c.payout_schedule_id = s.id) AS claimed_centavos,
  (SELECT COUNT(*) FROM claim_carryovers k
    WHERE k.payout_schedule_id = s.id) AS carried_count,
  (SELECT COALESCE(SUM(k.amount_centavos), 0) FROM claim_carryovers k
    WHERE k.payout_schedule_id = s.id) AS carried_centavos,
  (SELECT COUNT(*) FROM beneficiaries b
    WHERE b.barangay_id = s.barangay_id AND b.is_eligible = 1 AND b.is_active = 1
      AND NOT EXISTS (SELECT 1 FROM payout_claims c
                       WHERE c.beneficiary_id = b.id AND c.payout_schedule_id = s.id)
      AND NOT EXISTS (SELECT 1 FROM claim_carryovers k
                       WHERE k.beneficiary_id = b.id
                         AND k.payout_schedule_id = s.id)) AS unclaimed_count
FROM payout_schedules s JOIN barangays br ON br.id = s.barangay_id
"""

# Earlier COMPLETED schedules of the same barangay that this beneficiary never claimed.
# The beneficiary must have been registered before that payout date. Uses the aliases
# `b` (beneficiary) and `s2` (earlier schedule) and the parameters :pd and :sid.
_ARREARS_CONDITIONS = """
      s2.barangay_id = b.barangay_id AND s2.status = 'Completed'
  AND (s2.payout_date < :pd OR (s2.payout_date = :pd AND s2.id < :sid))
  AND substr(b.created_at, 1, 10) <= s2.payout_date
  AND NOT EXISTS (SELECT 1 FROM payout_claims c2
                   WHERE c2.beneficiary_id = b.id AND c2.payout_schedule_id = s2.id)
  AND NOT EXISTS (SELECT 1 FROM claim_carryovers k2
                   WHERE k2.beneficiary_id = b.id AND k2.payout_schedule_id = s2.id)
"""


class PayoutSchedule(Record):
    @property
    def expected_count(self):
        return self.claimed_count + self.carried_count + self.unclaimed_count

    @property
    def settled_count(self):
        return self.claimed_count + self.carried_count

    @property
    def outstanding_centavos(self):
        return self.unclaimed_count * self.amount_centavos

    @property
    def progress_pct(self):
        total = self.expected_count
        return round(100 * self.settled_count / total) if total else 0

    @property
    def accepts_claims(self):
        return self.status in CLAIMABLE

    @property
    def months_label(self):
        return f"{self.months_covered} month{'' if self.months_covered == 1 else 's'}"

    # ---- queries -------------------------------------------------------
    @classmethod
    def get(cls, schedule_id):
        row = get_db().execute(
            _SCHEDULE_SELECT + " WHERE s.id = ?", (schedule_id,)).fetchone()
        return cls(row) if row else None

    @classmethod
    def list(cls, barangay_id=None, status="", exclude_cancelled=False,
             open_only=False, oldest_first=False, limit=None):
        where, params = [], []
        if barangay_id:
            where.append("s.barangay_id = ?")
            params.append(barangay_id)
        if status in STATUSES:
            where.append("s.status = ?")
            params.append(status)
        if exclude_cancelled:
            where.append("s.status != 'Cancelled'")
        if open_only:
            where.append("s.status IN ('Scheduled', 'Ongoing')")
        sql = _SCHEDULE_SELECT
        if where:
            sql += " WHERE " + " AND ".join(where)
        direction = "ASC" if oldest_first else "DESC"
        sql += f" ORDER BY s.payout_date {direction}, br.name"
        if limit:
            sql += " LIMIT ?"
            params.append(limit)
        return [cls(r) for r in get_db().execute(sql, params).fetchall()]

    @staticmethod
    def for_beneficiary(beneficiary_id, barangay_id):
        """Schedules for a barangay with this person's own claim date, if any.

        Used by the public status page, so it never includes staff names or other
        people's data.
        """
        rows = get_db().execute(
            """SELECT s.period_label, s.payout_date, s.amount_centavos, s.status,
                      COALESCE(c.claim_date, c2.claim_date) AS claim_date,
                      (k.id IS NOT NULL) AS carried
                 FROM payout_schedules s
                 LEFT JOIN payout_claims c
                        ON c.payout_schedule_id = s.id AND c.beneficiary_id = :bid
                 LEFT JOIN claim_carryovers k
                        ON k.payout_schedule_id = s.id AND k.beneficiary_id = :bid
                 LEFT JOIN payout_claims c2 ON c2.id = k.claim_id
                WHERE s.barangay_id = :brgy AND s.status != 'Cancelled'
                ORDER BY s.payout_date DESC""",
            {"bid": beneficiary_id, "brgy": barangay_id}).fetchall()
        return [Record(r) for r in rows]

    @staticmethod
    def summarize(schedules):
        """Add up claimed, carried over and unclaimed figures. Returns a dictionary."""
        totals = {"schedules": 0, "expected": 0, "claimed_count": 0, "claimed_centavos": 0,
                  "carried_count": 0, "carried_centavos": 0, "unclaimed_count": 0,
                  "outstanding_centavos": 0}
        for s in schedules:
            totals["schedules"] += 1
            totals["expected"] += s.expected_count
            totals["claimed_count"] += s.claimed_count
            totals["claimed_centavos"] += s.claimed_centavos
            totals["carried_count"] += s.carried_count
            totals["carried_centavos"] += s.carried_centavos
            totals["unclaimed_count"] += s.unclaimed_count
            totals["outstanding_centavos"] += s.outstanding_centavos
        settled = totals["claimed_count"] + totals["carried_count"]
        totals["rate"] = round(100 * settled / totals["expected"]) if totals["expected"] else 0
        return totals

    @classmethod
    def summary_by_barangay(cls, schedules):
        """Group schedules by barangay and summarize each group."""
        groups = {}
        for s in schedules:
            groups.setdefault(s.barangay_name, []).append(s)
        return [{"barangay": name, **cls.summarize(rows)}
                for name, rows in sorted(groups.items())]

    # ---- writes --------------------------------------------------------
    @staticmethod
    def validate(form):
        months = to_int(form.get("months_covered"))
        rate = parse_centavos(form.get("monthly_rate"))
        data = {
            "barangay_id": to_int(form.get("barangay_id")),
            "period_label": clean(form.get("period_label")),
            "payout_date": (form.get("payout_date") or "").strip(),
            "monthly_rate_centavos": rate,
            "months_covered": months,
            "status": form.get("status", "Scheduled"),
        }
        errors = {}
        if data["barangay_id"] is None or Barangay.get(data["barangay_id"]) is None:
            errors["barangay_id"] = "Choose a barangay."
        if not data["period_label"]:
            errors["period_label"] = "Enter the payout period, for example 2026 Q4."
        elif len(data["period_label"]) > 60:
            errors["period_label"] = "Use 60 characters or fewer."
        if parse_date(data["payout_date"]) is None:
            errors["payout_date"] = "Enter a valid payout date."
        if rate is None:
            errors["monthly_rate"] = ("Enter an amount above zero with at most two decimal "
                                      "places, for example 1000.00.")
        if months not in MONTHS_ALLOWED:
            errors["months_covered"] = "Choose how many months the payout covers."
        if data["status"] not in STATUSES:
            errors["status"] = "Choose a status."
        # Total per beneficiary is always monthly rate x months, never typed by hand.
        data["amount_centavos"] = (PensionCalculator(rate, months).payout_total()
                                   if rate and months in MONTHS_ALLOWED else None)
        return data, errors

    @classmethod
    def save(cls, form, created_by=None, schedule_id=None):
        data, errors = cls.validate(form)
        if schedule_id is not None and not errors:
            existing = cls.get(schedule_id)
            if existing and (existing.claimed_count or existing.carried_count) and (
                    data["barangay_id"] != existing.barangay_id
                    or data["amount_centavos"] != existing.amount_centavos):
                errors["form"] = ("Claims are already recorded, so the barangay, monthly "
                                  "pension and months covered can no longer be changed.")
        if errors:
            raise ValidationError(errors)
        db = get_db()
        try:
            if schedule_id is None:
                data["created_by"] = created_by
                cur = db.execute(
                    """INSERT INTO payout_schedules
                       (barangay_id, period_label, payout_date, monthly_rate_centavos,
                        months_covered, amount_centavos, status, created_by)
                       VALUES (:barangay_id, :period_label, :payout_date,
                               :monthly_rate_centavos, :months_covered,
                               :amount_centavos, :status, :created_by)""", data)
                schedule_id = cur.lastrowid
            else:
                data["id"] = schedule_id
                db.execute(
                    """UPDATE payout_schedules SET barangay_id = :barangay_id,
                       period_label = :period_label, payout_date = :payout_date,
                       monthly_rate_centavos = :monthly_rate_centavos,
                       months_covered = :months_covered,
                       amount_centavos = :amount_centavos, status = :status
                       WHERE id = :id""", data)
            db.commit()
        except sqlite3.IntegrityError:
            db.rollback()
            raise ValidationError({"period_label": "This barangay already has a schedule "
                                   "for that payout period."}) from None
        return schedule_id

    @staticmethod
    def delete(schedule_id):
        """Delete a schedule that has no claims. Raises ValidationError otherwise."""
        db = get_db()
        used = db.execute(
            """SELECT (SELECT COUNT(*) FROM payout_claims WHERE payout_schedule_id = :s)
                    + (SELECT COUNT(*) FROM claim_carryovers WHERE payout_schedule_id = :s)""",
            {"s": schedule_id}).fetchone()[0]
        if used:
            raise ValidationError({"form": "Claims are recorded on this schedule, so it "
                                   "cannot be deleted. Cancel it instead."})
        db.execute("DELETE FROM payout_schedules WHERE id = ?", (schedule_id,))
        db.commit()

    @staticmethod
    def set_status(schedule_id, status):
        if status not in STATUSES:
            raise ValueError("Unknown status")
        db = get_db()
        db.execute("UPDATE payout_schedules SET status = ? WHERE id = ?",
                   (status, schedule_id))
        db.commit()


class PayoutClaim(Record):
    @property
    def total_centavos(self):
        return self.amount_centavos + (self.field("carried_centavos") or 0)

    @classmethod
    def get(cls, claim_id):
        row = get_db().execute(
            """SELECT c.*, b.beneficiary_no,
                      b.last_name || ', ' || b.first_name AS beneficiary_name,
                      b.barangay_id, s.period_label,
                      (SELECT COALESCE(SUM(k.amount_centavos), 0)
                         FROM claim_carryovers k WHERE k.claim_id = c.id) AS carried_centavos,
                      (SELECT group_concat(s3.period_label, ', ')
                         FROM claim_carryovers k
                         JOIN payout_schedules s3 ON s3.id = k.payout_schedule_id
                        WHERE k.claim_id = c.id) AS carried_periods
                 FROM payout_claims c
                 JOIN beneficiaries b ON b.id = c.beneficiary_id
                 JOIN payout_schedules s ON s.id = c.payout_schedule_id
                WHERE c.id = ?""", (claim_id,)).fetchone()
        return cls(row) if row else None

    @classmethod
    def find(cls, schedule_id, beneficiary_id):
        """A claim recorded directly on this schedule."""
        row = get_db().execute(
            """SELECT c.*, u.full_name AS recorded_by_name
                 FROM payout_claims c JOIN users u ON u.id = c.recorded_by
                WHERE c.payout_schedule_id = ? AND c.beneficiary_id = ?""",
            (schedule_id, beneficiary_id)).fetchone()
        return cls(row) if row else None

    @classmethod
    def find_carryover(cls, schedule_id, beneficiary_id):
        """This schedule was paid later, together with a claim on another schedule."""
        row = get_db().execute(
            """SELECT c.claim_date, s.period_label AS paid_with
                 FROM claim_carryovers k
                 JOIN payout_claims c ON c.id = k.claim_id
                 JOIN payout_schedules s ON s.id = c.payout_schedule_id
                WHERE k.payout_schedule_id = ? AND k.beneficiary_id = ?""",
            (schedule_id, beneficiary_id)).fetchone()
        return cls(row) if row else None

    @classmethod
    def for_beneficiary(cls, beneficiary_id):
        rows = get_db().execute(
            """SELECT c.*, s.period_label, s.payout_date, u.full_name AS recorded_by_name,
                      (SELECT COALESCE(SUM(k.amount_centavos), 0)
                         FROM claim_carryovers k WHERE k.claim_id = c.id) AS carried_centavos
                 FROM payout_claims c
                 JOIN payout_schedules s ON s.id = c.payout_schedule_id
                 JOIN users u ON u.id = c.recorded_by
                WHERE c.beneficiary_id = ? ORDER BY c.claim_date DESC, c.id DESC""",
            (beneficiary_id,)).fetchall()
        return [cls(r) for r in rows]

    @staticmethod
    def arrears(schedule, beneficiary_id):
        """Earlier completed schedules this beneficiary never claimed."""
        rows = get_db().execute(
            f"""SELECT s2.id AS schedule_id, s2.period_label, s2.amount_centavos
                  FROM payout_schedules s2, beneficiaries b
                 WHERE b.id = :bid AND {_ARREARS_CONDITIONS}
                 ORDER BY s2.payout_date, s2.id""",
            {"bid": beneficiary_id, "pd": schedule.payout_date, "sid": schedule.id}
        ).fetchall()
        return [Record(r) for r in rows]

    @staticmethod
    def roster(schedule, view="all", q=""):
        """Beneficiaries for one schedule.

        Eligible, active beneficiaries are listed. Anyone who already claimed (or was
        paid later) stays in the list, so paid claims never vanish. A deceased
        beneficiary appears while next of kin may still claim.
        """
        sql = f"""SELECT b.*, c.id AS claim_id,
                        COALESCE(c.claim_date, c3.claim_date) AS claim_date,
                        c.amount_centavos AS claimed_centavos,
                        c.claimed_by, c.representative_name, c.representative_relationship,
                        k.id AS carried_id, c3.claim_date AS carried_on,
                        u.full_name AS recorded_by_name,
                        (SELECT COALESCE(SUM(s2.amount_centavos), 0)
                           FROM payout_schedules s2
                          WHERE {_ARREARS_CONDITIONS}) AS arrears_centavos
                   FROM beneficiaries b
                   LEFT JOIN payout_claims c
                          ON c.beneficiary_id = b.id AND c.payout_schedule_id = :sid
                   LEFT JOIN claim_carryovers k
                          ON k.beneficiary_id = b.id AND k.payout_schedule_id = :sid
                   LEFT JOIN payout_claims c3 ON c3.id = k.claim_id
                   LEFT JOIN users u ON u.id = COALESCE(c.recorded_by, c3.recorded_by)
                  WHERE b.barangay_id = :bid
                    AND ((b.is_eligible = 1 AND b.is_active = 1)
                         OR c.id IS NOT NULL OR k.id IS NOT NULL
                         OR (b.is_active = 0 AND b.removal_reason = 'Deceased'
                             AND b.removal_date != ''
                             AND julianday(:pd) BETWEEN
                                 julianday(b.removal_date) - {KIN_WINDOW_DAYS}
                                 AND julianday(b.removal_date) + {KIN_WINDOW_DAYS}))"""
        params = {"sid": schedule.id, "bid": schedule.barangay_id, "pd": schedule.payout_date}
        if view == "claimed":
            sql += " AND (c.id IS NOT NULL OR k.id IS NOT NULL)"
        elif view == "unclaimed":
            sql += " AND c.id IS NULL AND k.id IS NULL"
        if q:
            escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            params["q"] = f"%{escaped}%"
            sql += (" AND (b.beneficiary_no LIKE :q ESCAPE '\\'"
                    " OR (b.first_name || ' ' || b.last_name) LIKE :q ESCAPE '\\'"
                    " OR (b.last_name || ' ' || b.first_name) LIKE :q ESCAPE '\\')")
        sql += " ORDER BY b.last_name, b.first_name"
        rows = get_db().execute(sql, params).fetchall()
        return [Beneficiary(r) for r in rows]

    @classmethod
    def record(cls, schedule_id, beneficiary_id, form, recorded_by):
        """Record one claim after checking every rule. Raises ValidationError.

        Unclaimed amounts from earlier completed schedules are paid with this claim and
        saved as carry-overs, all in one database transaction.
        """
        schedule = PayoutSchedule.get(schedule_id)
        beneficiary = Beneficiary.get(beneficiary_id)
        if schedule is None or beneficiary is None:
            raise ValidationError("The payout schedule or beneficiary no longer exists.")

        errors = {}
        claimed_by = form.get("claimed_by", "self")
        rep_name = clean(form.get("representative_name"))
        rep_relation = clean(form.get("representative_relationship"))
        documents = form.get("documents_seen") == "1"
        id_presented = form.get("id_presented", "")

        if claimed_by not in CLAIMANT_LABELS:
            errors["claimed_by"] = "Choose who claimed the pension."
        if id_presented not in ID_TYPES:
            errors["id_presented"] = "Choose the ID that was shown."
        if claimed_by in ("representative", "next_of_kin"):
            if not rep_name:
                errors["representative_name"] = "Enter the name of the person who claimed."
            if not rep_relation:
                errors["representative_relationship"] = ("Enter how this person is related "
                                                         "to the beneficiary.")
            if not documents:
                errors["documents_seen"] = (
                    "Confirm that the authorization form was seen."
                    if claimed_by == "representative" else
                    "Confirm that the death certificate or barangay certification was seen.")
        else:
            rep_name = rep_relation = ""
            documents = False

        if not schedule.accepts_claims:
            errors["form"] = (f"This schedule is {schedule.status.lower()}. Change it to "
                              "Scheduled or Ongoing before recording claims.")
        elif beneficiary.barangay_id != schedule.barangay_id:
            errors["form"] = "This beneficiary belongs to a different barangay."
        elif beneficiary.is_deceased:
            died = parse_date(beneficiary.removal_date)
            payout = parse_date(schedule.payout_date)
            if claimed_by != "next_of_kin":
                errors["form"] = ("This beneficiary is deceased. Record the claim as made "
                                  "by next of kin.")
            elif died is None or abs((payout - died).days) > KIN_WINDOW_DAYS:
                errors["form"] = (f"Next of kin can claim only when the payout date is within "
                                  f"{KIN_WINDOW_DAYS} days of the date of death.")
        elif claimed_by == "next_of_kin":
            errors["form"] = "Next of kin can claim only for a deceased beneficiary."
        elif not beneficiary.is_eligible:
            errors["form"] = "This beneficiary is marked ineligible."
        elif not beneficiary.is_active:
            errors["form"] = "This beneficiary's record is inactive."

        parsed = parse_date(form.get("claim_date"))
        if parsed is None:
            errors["claim_date"] = "Enter a valid claim date."
        elif parsed > today():
            errors["claim_date"] = "The claim date cannot be in the future."
        if form.get("confirm") != "1":
            errors["confirm"] = "Confirm that the beneficiary received the pension."
        if errors:
            raise ValidationError(errors)

        db = get_db()
        already_paid = db.execute(
            "SELECT 1 FROM claim_carryovers WHERE beneficiary_id = ? AND payout_schedule_id = ?",
            (beneficiary_id, schedule_id)).fetchone()
        if already_paid:
            raise DuplicateClaimError(
                {"form": f"{beneficiary.full_name} was already paid for this schedule "
                         "together with a later payout."})
        try:
            cur = db.execute(
                """INSERT INTO payout_claims
                   (beneficiary_id, payout_schedule_id, claim_date, amount_centavos,
                    recorded_by, claimed_by, representative_name,
                    representative_relationship, id_presented, documents_seen)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (beneficiary_id, schedule_id, parsed.isoformat(), schedule.amount_centavos,
                 recorded_by, claimed_by, rep_name, rep_relation, id_presented,
                 int(documents)))
            claim_id = cur.lastrowid
            for owed in cls.arrears(schedule, beneficiary_id):
                db.execute(
                    "INSERT INTO claim_carryovers (claim_id, beneficiary_id,"
                    " payout_schedule_id, amount_centavos) VALUES (?, ?, ?, ?)",
                    (claim_id, beneficiary_id, owed.schedule_id, owed.amount_centavos))
            db.commit()
        except sqlite3.IntegrityError:
            db.rollback()
            raise DuplicateClaimError(
                {"form": f"{beneficiary.full_name} already has a claim recorded "
                         "for this schedule."}) from None
        return claim_id

    @staticmethod
    def void(claim_id):
        """Delete a claim. Its carry-over rows are deleted with it (ON DELETE CASCADE)."""
        db = get_db()
        db.execute("DELETE FROM payout_claims WHERE id = ?", (claim_id,))
        db.commit()
