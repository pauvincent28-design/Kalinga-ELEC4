import sqlite3
import unittest
from datetime import date, timedelta

from db import get_db
from models import DuplicateClaimError, ValidationError
from models.payout import PayoutClaim, PayoutSchedule
from tests.base import AppTestCase, add_beneficiary, add_schedule, claim_form


class TestClaims(AppTestCase):
    def record(self, who="payable", **overrides):
        return PayoutClaim.record(self.ids["schedule"], self.ids[who], claim_form(**overrides),
                                  self.ids["admin"])

    def errors_for(self, who="payable", **overrides):
        with self.assertRaises(ValidationError) as info:
            self.record(who, **overrides)
        return info.exception.errors

    def test_record_updates_counts(self):
        self.record()
        schedule = PayoutSchedule.get(self.ids["schedule"])
        self.assertEqual((schedule.claimed_count, schedule.unclaimed_count), (1, 1))
        self.assertEqual(schedule.claimed_centavos, 300000)
        self.assertEqual(schedule.outstanding_centavos, 300000)
        self.assertEqual(schedule.progress_pct, 50)

    def test_roster_lists_only_eligible_active(self):
        schedule = PayoutSchedule.get(self.ids["schedule"])
        numbers = {b.beneficiary_no for b in PayoutClaim.roster(schedule)}
        self.assertEqual(numbers, {"SC-0001", "SC-0002"})
        self.record()
        self.assertEqual(len(PayoutClaim.roster(schedule, "claimed")), 1)
        self.assertEqual(len(PayoutClaim.roster(schedule, "unclaimed", "reyes")), 1)

    def test_no_second_claim(self):
        self.record()
        with self.assertRaises(DuplicateClaimError):
            self.record()
        count = get_db().execute("SELECT COUNT(*) FROM payout_claims").fetchone()[0]
        self.assertEqual(count, 1)

    def test_database_blocks_duplicate_rows(self):
        sql = ("INSERT INTO payout_claims (beneficiary_id, payout_schedule_id, claim_date,"
               " amount_centavos, recorded_by) VALUES (?, ?, '2026-11-01', 300000, ?)")
        args = (self.ids["payable"], self.ids["schedule"], self.ids["admin"])
        db = get_db()
        db.execute(sql, args)
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute(sql, args)

    def test_basic_rules(self):
        self.assertIn("ineligible", self.errors_for("ineligible")["form"])
        self.assertIn("inactive", self.errors_for("inactive")["form"])
        self.assertIn("different barangay", self.errors_for("other")["form"])
        future = (date.today() + timedelta(days=1)).isoformat()
        self.assertIn("claim_date", self.errors_for(claim_date=future))
        self.assertIn("confirm", self.errors_for(confirm=""))
        self.assertIn("id_presented", self.errors_for(id_presented="Library card"))
        PayoutSchedule.set_status(self.ids["schedule"], "Cancelled")
        self.assertIn("cancelled", self.errors_for()["form"])

    def test_representative_needs_details(self):
        errors = self.errors_for(claimed_by="representative")
        for field in ("representative_name", "representative_relationship", "documents_seen"):
            self.assertIn(field, errors)
        claim_id = self.record(claimed_by="representative", representative_name="Lita Santos",
                               representative_relationship="daughter", documents_seen="1")
        saved = PayoutClaim.get(claim_id)
        self.assertEqual(saved.claimed_by, "representative")
        self.assertEqual(saved.id_presented, "PhilSys ID")

    def test_next_of_kin_rules(self):
        deceased = add_beneficiary("SC-0010", self.ids["a"], "Old", "Man", active=0,
                                   reason="Deceased", removed_on="2026-11-01")
        kin = dict(claimed_by="next_of_kin", representative_name="Son", documents_seen="1",
                   representative_relationship="son")
        self.assertIn("deceased", self.errors_for_id(deceased, claimed_by="self")["form"])
        PayoutClaim.record(self.ids["schedule"], deceased, claim_form(**kin), self.ids["admin"])
        # Next of kin cannot claim for someone who is alive.
        self.assertIn("deceased", self.errors_for("payable", **kin)["form"])
        # A death far from the payout date is outside the window.
        long_ago = add_beneficiary("SC-0011", self.ids["a"], "Far", "Away", active=0,
                                   reason="Deceased", removed_on="2026-01-01")
        self.assertIn("within", self.errors_for_id(long_ago, **kin)["form"])

    def errors_for_id(self, beneficiary_id, **overrides):
        with self.assertRaises(ValidationError) as info:
            PayoutClaim.record(self.ids["schedule"], beneficiary_id, claim_form(**overrides),
                               self.ids["admin"])
        return info.exception.errors

    def test_deceased_shows_on_roster_while_kin_may_claim(self):
        deceased = add_beneficiary("SC-0010", self.ids["a"], "Old", "Man", active=0,
                                   reason="Deceased", removed_on="2026-11-01")
        schedule = PayoutSchedule.get(self.ids["schedule"])
        numbers = {b.beneficiary_no for b in PayoutClaim.roster(schedule)}
        self.assertIn("SC-0010", numbers)
        self.assertNotIn("SC-0004", numbers)       # transferred, not deceased

    def test_void_removes_claim(self):
        claim_id = self.record()
        PayoutClaim.void(claim_id)
        self.assertEqual(PayoutSchedule.get(self.ids["schedule"]).claimed_count, 0)


class TestCarryOver(AppTestCase):
    def setUp(self):
        super().setUp()
        self.q3 = add_schedule(self.ids["a"], "2026 Q3", "2026-08-01", "Completed",
                               created_by=self.ids["admin"])
        self.q4 = self.ids["schedule"]

    def claim(self, who="payable"):
        return PayoutClaim.record(self.q4, self.ids[who], claim_form(), self.ids["admin"])

    def test_arrears_are_listed_and_paid_with_next_claim(self):
        schedule = PayoutSchedule.get(self.q4)
        arrears = PayoutClaim.arrears(schedule, self.ids["payable"])
        self.assertEqual([a.period_label for a in arrears], ["2026 Q3"])
        claim_id = self.claim()
        saved = PayoutClaim.get(claim_id)
        self.assertEqual(saved.carried_centavos, 300000)
        self.assertEqual(saved.total_centavos, 600000)
        self.assertEqual(saved.carried_periods, "2026 Q3")
        q3 = PayoutSchedule.get(self.q3)
        self.assertEqual((q3.carried_count, q3.unclaimed_count), (1, 1))
        self.assertEqual(PayoutClaim.find_carryover(self.q3, self.ids["payable"]).paid_with,
                         "2026 Q4")

    def test_carried_period_cannot_be_claimed_again(self):
        self.claim()
        self.assertEqual(PayoutClaim.arrears(PayoutSchedule.get(self.q4),
                                             self.ids["payable"]), [])
        PayoutSchedule.set_status(self.q3, "Ongoing")
        with self.assertRaises(DuplicateClaimError):
            PayoutClaim.record(self.q3, self.ids["payable"], claim_form(), self.ids["admin"])

    def test_no_arrears_when_registered_after_the_payout(self):
        late = add_beneficiary("SC-0020", self.ids["a"], "New", "Comer",
                               created="2026-10-01 00:00:00")
        self.assertEqual(PayoutClaim.arrears(PayoutSchedule.get(self.q4), late), [])

    def test_no_arrears_from_open_schedules(self):
        PayoutSchedule.set_status(self.q3, "Ongoing")
        self.assertEqual(PayoutClaim.arrears(PayoutSchedule.get(self.q4),
                                             self.ids["payable"]), [])

    def test_roster_shows_amount_due_with_arrears(self):
        schedule = PayoutSchedule.get(self.q4)
        row = next(b for b in PayoutClaim.roster(schedule) if b.beneficiary_no == "SC-0001")
        self.assertEqual(row.arrears_centavos, 300000)

    def test_voiding_restores_the_earlier_period(self):
        claim_id = self.claim()
        PayoutClaim.void(claim_id)
        self.assertEqual(PayoutSchedule.get(self.q3).carried_count, 0)
        self.assertEqual(len(PayoutClaim.arrears(PayoutSchedule.get(self.q4),
                                                 self.ids["payable"])), 1)

    def test_amount_locked_after_carryover(self):
        self.claim()
        with self.assertRaises(ValidationError):
            PayoutSchedule.save({"barangay_id": self.ids["a"], "period_label": "2026 Q3",
                                 "payout_date": "2026-08-01", "monthly_rate": "2000.00",
                                 "months_covered": "3", "status": "Completed"},
                                schedule_id=self.q3)


if __name__ == "__main__":
    unittest.main()
