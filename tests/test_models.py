import unittest
from datetime import date, timedelta

from db import get_db
from models import ValidationError
from models.barangay import Barangay
from models.beneficiary import Beneficiary
from models.calculator import PensionCalculator
from models.payout import PayoutSchedule
from models.user import User
from tests.base import BIRTH, AppTestCase, add_schedule
from validators import age_on, clean, parse_centavos, parse_date, to_int


def form(ids, **overrides):
    data = {"beneficiary_no": "sc-9001", "first_name": "Lola", "middle_name": "M",
            "last_name": "Basa", "birth_date": BIRTH, "address": "Purok 3",
            "barangay_id": ids["a"], "contact_number": "09171234567",
            "is_indigent": "1", "is_frail": "1", "has_no_pension": "1",
            "validated_on": "2026-01-10", "is_active": "1"}
    data.update(overrides)
    return data


class TestValidators(unittest.TestCase):
    def test_clean_and_to_int(self):
        self.assertEqual(clean("  a   b "), "a b")
        self.assertEqual(to_int("12"), 12)
        self.assertIsNone(to_int("x"))

    def test_dates_and_age_boundary(self):
        self.assertIsNone(parse_date("2026-02-30"))
        self.assertEqual(age_on(date(1950, 6, 1), date(2026, 5, 31)), 75)
        self.assertEqual(age_on(date(1950, 6, 1), date(2026, 6, 1)), 76)   # birthday itself

    def test_money_parsing(self):
        self.assertEqual(parse_centavos("3,000.50"), 300050)
        for bad in ("0", "-5", "abc", "10.999", "NaN", "99999999"):
            self.assertIsNone(parse_centavos(bad), bad)


class TestCalculator(unittest.TestCase):
    def test_total_is_rate_times_months(self):
        self.assertEqual(PensionCalculator(100000, 3).payout_total(), 300000)
        self.assertEqual(PensionCalculator(100000, 6).payout_total(), 600000)

    def test_arrears_and_arithmetic_helpers(self):
        calc = PensionCalculator(100000, 3)
        self.assertEqual(calc.total_with_arrears(2), 900000)
        self.assertEqual(calc.yearly_total(), 1200000)
        self.assertEqual(PensionCalculator.quarter_of(1), 1)
        self.assertEqual(PensionCalculator.quarter_of(12), 4)
        self.assertEqual(PensionCalculator.months_until_next_quarter(3), 0)
        self.assertEqual(PensionCalculator.months_until_next_quarter(4), 2)
        self.assertEqual(PensionCalculator.average_per_person(900, 3), 300)
        self.assertIsNone(PensionCalculator.average_per_person(900, 0))
        self.assertEqual(calc.pesos(100000), 1000)

    def test_bad_inputs_raise(self):
        for rate, months in ((0, 3), (-1, 3), (100000, 0), (100000, 13), (1.5, 3)):
            with self.assertRaises(ValueError):
                PensionCalculator(rate, months)


class TestBeneficiary(AppTestCase):
    def test_create_computes_eligibility(self):
        new_id = Beneficiary.create(form(self.ids))
        record = Beneficiary.get(new_id)
        self.assertEqual(record.beneficiary_no, "SC-9001")      # upper-cased
        self.assertEqual(record.is_eligible, 1)

    def test_missing_checklist_item_means_ineligible(self):
        for change in ({"is_indigent": ""}, {"is_frail": ""}, {"has_no_pension": ""},
                       {"validated_on": ""}):
            number = f"SC-{abs(hash(str(change))) % 9000 + 1000}"
            new_id = Beneficiary.create(form(self.ids, beneficiary_no=number, **change))
            self.assertEqual(Beneficiary.get(new_id).is_eligible, 0, change)

    def test_age_boundary(self):
        today = date.today()
        try:
            sixty_date = today.replace(year=today.year - 60)          # turned 60 today
        except ValueError:                                            # 29 February
            sixty_date = today.replace(year=today.year - 60, day=28)
        sixty = sixty_date.isoformat()
        fifty_nine = (sixty_date + timedelta(days=1)).isoformat()     # turns 60 tomorrow
        Beneficiary.create(form(self.ids, birth_date=sixty))          # exactly old enough
        with self.assertRaises(ValidationError) as info:
            Beneficiary.create(form(self.ids, beneficiary_no="SC-9002", birth_date=fifty_nine))
        self.assertIn("birth_date", info.exception.errors)

    def test_rejects_bad_input(self):
        for overrides, field in (({"beneficiary_no": "SC-0001"}, "beneficiary_no"),
                                 ({"birth_date": "2020-13-40"}, "birth_date"),
                                 ({"last_name": " "}, "last_name"),
                                 ({"contact_number": "abc"}, "contact_number"),
                                 ({"barangay_id": 9999}, "barangay_id"),
                                 ({"validated_on": str(date.today() + timedelta(days=3))},
                                  "validated_on")):
            with self.assertRaises(ValidationError) as info:
                Beneficiary.create(form(self.ids, **overrides))
            self.assertIn(field, info.exception.errors)

    def test_inactive_needs_reason_and_date(self):
        with self.assertRaises(ValidationError) as info:
            Beneficiary.create(form(self.ids, is_active="0"))
        self.assertIn("removal_reason", info.exception.errors)
        self.assertIn("removal_date", info.exception.errors)
        new_id = Beneficiary.create(form(self.ids, is_active="0", removal_reason="Deceased",
                                         removal_date="2026-10-01"))
        self.assertTrue(Beneficiary.get(new_id).is_deceased)
        Beneficiary.reactivate(new_id)
        record = Beneficiary.get(new_id)
        self.assertEqual((record.is_active, record.removal_reason), (1, ""))

    def test_search_and_escaping(self):
        self.assertEqual(Beneficiary.search(q="reyes")["total"], 1)
        self.assertEqual(Beneficiary.search(q="%")["total"], 0)       # not a wildcard
        self.assertEqual(Beneficiary.search(eligibility="ineligible")["total"], 1)
        self.assertEqual(Beneficiary.search(page=999, per_page=2)["page"], 3)

    def test_stats_returns_dictionary(self):
        stats = Beneficiary.stats()
        self.assertEqual(stats["total"], 5)
        self.assertEqual(stats["payable"], 3)

    def test_delete_rules(self):
        Beneficiary.delete(self.ids["other"])
        self.assertIsNone(Beneficiary.get(self.ids["other"]))
        from models.payout import PayoutClaim
        PayoutClaim.record(self.ids["schedule"], self.ids["payable"],
                           {"claim_date": date.today().isoformat(), "claimed_by": "self",
                            "id_presented": "PhilSys ID", "confirm": "1"}, self.ids["admin"])
        with self.assertRaises(ValidationError):
            Beneficiary.delete(self.ids["payable"])


class TestScheduleAndBarangay(AppTestCase):
    def data(self, **overrides):
        base = {"barangay_id": self.ids["b"], "period_label": "2027 Q1",
                "payout_date": "2027-03-01", "monthly_rate": "1000.00",
                "months_covered": "3", "status": "Scheduled"}
        base.update(overrides)
        return base

    def test_amount_is_computed(self):
        new_id = PayoutSchedule.save(self.data(), created_by=self.ids["admin"])
        schedule = PayoutSchedule.get(new_id)
        self.assertEqual(schedule.amount_centavos, 300000)
        new_id = PayoutSchedule.save(self.data(period_label="2027 Q2", months_covered="6"))
        self.assertEqual(PayoutSchedule.get(new_id).amount_centavos, 600000)

    def test_bad_schedule_input(self):
        for overrides, field in (({"monthly_rate": "10.005"}, "monthly_rate"),
                                 ({"months_covered": "5"}, "months_covered"),
                                 ({"payout_date": "soon"}, "payout_date"),
                                 ({"status": "Nope"}, "status"),
                                 ({"period_label": ""}, "period_label")):
            with self.assertRaises(ValidationError) as info:
                PayoutSchedule.save(self.data(**overrides))
            self.assertIn(field, info.exception.errors)

    def test_duplicate_period_blocked(self):
        PayoutSchedule.save(self.data())
        with self.assertRaises(ValidationError):
            PayoutSchedule.save(self.data())

    def test_delete_blocked_when_claimed(self):
        from models.payout import PayoutClaim
        PayoutClaim.record(self.ids["schedule"], self.ids["payable"],
                           {"claim_date": date.today().isoformat(), "claimed_by": "self",
                            "id_presented": "PhilSys ID", "confirm": "1"}, self.ids["admin"])
        with self.assertRaises(ValidationError):
            PayoutSchedule.delete(self.ids["schedule"])
        empty = add_schedule(self.ids["b"], label="Empty")
        PayoutSchedule.delete(empty)
        self.assertIsNone(PayoutSchedule.get(empty))

    def test_summaries_are_dictionaries(self):
        totals = PayoutSchedule.summarize(PayoutSchedule.list())
        self.assertEqual(totals["unclaimed_count"], 2)
        groups = PayoutSchedule.summary_by_barangay(PayoutSchedule.list())
        self.assertEqual(groups[0]["barangay"], "Alpha")

    def test_barangay_rules(self):
        with self.assertRaises(ValidationError):
            Barangay.save({"name": "alpha"})              # same name, any case
        with self.assertRaises(ValidationError):
            Barangay.delete(self.ids["a"])                # still in use
        new_id = Barangay.save({"name": "Charlie"})
        Barangay.delete(new_id)
        self.assertIsNone(Barangay.get(new_id))


class TestUsers(AppTestCase):
    def test_roles_and_password_rules(self):
        self.assertIsNone(User.authenticate("admin", "wrong"))
        self.assertIsNotNone(User.authenticate("ADMIN", "Admin@12345"))
        with self.assertRaises(ValidationError):
            User.create({"username": "x", "full_name": "", "role": "barangay",
                         "password": "short", "confirm_password": "short"})
        new_id = User.create({"username": "senior1", "full_name": "Ana Santos",
                              "role": "beneficiary", "beneficiary_no": "sc-0001",
                              "password": "LongEnough1", "confirm_password": "LongEnough1"})
        self.assertEqual(User.get(new_id).beneficiary_id, self.ids["payable"])
        with self.assertRaises(ValidationError):
            User.create({"username": "senior2", "full_name": "No One", "role": "beneficiary",
                         "beneficiary_no": "NOPE", "password": "LongEnough1",
                         "confirm_password": "LongEnough1"})

    def test_inactive_account_cannot_sign_in(self):
        User.set_active(self.ids["official"], False)
        self.assertIsNone(User.authenticate("official", "Official@123"))

    def test_officials_emails(self):
        self.assertEqual(User.emails_for_barangay(self.ids["a"]), ["official@example.test"])
        self.assertEqual(User.emails_for_barangay(self.ids["b"]), [])


if __name__ == "__main__":
    unittest.main()
