import re
import unittest
from datetime import date
from unittest import mock

from app import create_app
from db import get_db
from models.beneficiary import Beneficiary
from models.payout import PayoutClaim, PayoutSchedule
from models.user import User
from services.holidays import HolidayServiceError
from tests.base import BIRTH, AppTestCase, H_ADMIN, H_SENIOR, claim_form


def beneficiary_form(ids, **overrides):
    data = {"beneficiary_no": "sc-9001", "first_name": "Lola", "last_name": "Basa",
            "birth_date": BIRTH, "address": "Purok 3", "barangay_id": ids["a"],
            "is_indigent": "1", "is_frail": "1", "has_no_pension": "1",
            "validated_on": "2026-01-10", "is_active": "1"}
    data.update(overrides)
    return data


class TestAuth(AppTestCase):
    def test_login_branding_and_split_carousel(self):
        response = self.app.test_client().get("/login")
        page = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("<title>Sign in | KALINGA</title>", page)
        self.assertIn('class="login-layout"', page)
        self.assertIn('class="plain login-page"', page)
        self.assertIn('class="login-brand"><img src="/static/images/kalinga-logo.png"', page)
        self.assertLess(page.index('class="login-carousel"'), page.index('class="login-brand"'))
        self.assertLess(page.index('class="login-brand"'), page.index('class="login-panel"'))
        self.assertIn("Welcome Back!", page)
        self.assertNotIn('class="auth-card login-card"', page)
        self.assertEqual(page.count("data-carousel-index="), 3)
        self.assertIn('class="carousel-slide is-active"', page)
        self.assertNotIn('aria-hidden="true" hidden', page)
        self.assertIn("<em>Dangal at Kalinga para sa Nakatatanda.</em>", page)
        self.assertIn('class="login-footer-links"', page)
        self.assertIn('href="/architecture">Architecture</a>', page)
        self.assertIn('href="/compare">AI slop vs engineered</a>', page)
        self.assertNotIn("Staff and senior citizen sign-in", page)
        self.assertNotIn("Sign in to manage beneficiary records and pension payouts", page)
        self.assertNotIn("data-carousel-prev", page)
        self.assertNotIn("data-carousel-next", page)
        self.assertIn("/static/images/shutterstock_2313618561.jpg", page)
        self.assertIn("/static/images/100yearsoldget100thousand.jpg", page)
        self.assertIn("/static/images/senior-citizen-benefits-1200x800-1.jpg", page)
        self.assertIn("Together, supporting every generation", page)
        self.assertIn("Support that reaches our seniors", page)
        self.assertIn("Dignity in every detail", page)
        self.assertIn("/static/images/kalinga-logo.png", page)
        self.assertNotIn("Academic project, not an official government system", page)
        self.assertNotIn("CS-28 academic project.", page)
        self.assertNotIn("<footer", page)
        dashboard = self.admin_client().get("/").get_data(as_text=True)
        self.assertIn('/static/images/kalinga-logo.png', dashboard)
        self.assertIn("Senior Citizen Pension Payout Tracker", dashboard)
        self.assertIn('class="sidebar-nav"', dashboard)
        self.assertIn('class="side-footer"', dashboard)
        self.assertIn('id="nav-toggle" aria-label="Open navigation menu"', dashboard)
        self.assertNotIn('<span>Menu</span></button>', dashboard)
        self.assertNotIn('class="site-header', dashboard)
        self.assertNotIn(">Architecture</a>", dashboard)
        self.assertNotIn(">AI slop vs engineered</a>", dashboard)
        self.assertIn("KALINGA", dashboard)
        self.assertNotIn("<footer", dashboard)
        self.assertNotIn("Academic project, not an official government system", dashboard)
        architecture = self.admin_client().get("/architecture").get_data(as_text=True)
        self.assertIn("<title>System Architecture | KALINGA</title>", architecture)
        self.assertNotIn("MSWDO</strong>", architecture)

    def test_login_logout_and_protection(self):
        client = self.app.test_client()
        self.assertEqual(client.get("/login").status_code, 200)
        response = client.get("/beneficiaries/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.headers["Location"])
        self.assertIn(b"wrong", self.login(client, "admin", "nope").data)
        self.assertEqual(self.login(client, "ADMIN", "Admin@12345").status_code, 302)
        self.assertEqual(client.get("/").status_code, 200)
        client.post("/logout")
        self.assertEqual(client.get("/").status_code, 302)

    def test_inactive_account_and_next_redirect(self):
        User.set_active(self.ids["official"], False)
        self.assertIn(b"switched off", self.login(self.app.test_client(), "official",
                                                  "Official@123").data)
        response = self.app.test_client().post("/login?next=//evil.example", data={
            "username": "admin", "password": "Admin@12345"})
        self.assertEqual(response.headers["Location"], "/")

    def test_failed_login_is_audited(self):
        self.login(self.app.test_client(), "admin", "bad")
        row = get_db().execute("SELECT * FROM audit_log WHERE action = 'login_failed'").fetchone()
        self.assertEqual(row["username"], "admin")

    def test_official_cannot_use_admin_pages(self):
        client = self.official_client()
        for url in ("/beneficiaries/new", "/payouts/new", "/barangays/", "/users/", "/audit/"):
            self.assertEqual(client.get(url).status_code, 403, url)

    def test_passwords_are_hashed(self):
        row = get_db().execute("SELECT password_hash FROM users WHERE username='admin'").fetchone()
        self.assertNotIn("Admin@12345", row["password_hash"])


class TestCsrf(unittest.TestCase):
    def test_token_required_for_forms(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app({"TESTING": True, "DATABASE": tmp + "/c.db", "DATA_DIR": tmp,
                              "SECRET_KEY": "k"})
            with app.app_context():
                User.insert({"username": "admin", "full_name": "A", "role": "admin"},
                            password_hash=H_ADMIN)
            client = app.test_client()
            self.assertEqual(client.post("/login", data={"username": "admin",
                                                         "password": "Admin@12345"}).status_code, 400)
            page = client.get("/login").get_data(as_text=True)
            token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
            response = client.post("/login", data={"username": "admin", "password": "Admin@12345",
                                                   "csrf_token": token})
            self.assertEqual(response.status_code, 302)


class TestBeneficiaryPages(AppTestCase):
    def test_register_edit_deactivate_delete(self):
        client = self.admin_client()
        self.assertEqual(client.post("/beneficiaries/new",
                                     data=beneficiary_form(self.ids)).status_code, 302)
        record = Beneficiary.search(q="SC-9001")["items"][0]
        self.assertEqual(record.is_eligible, 1)
        dup = client.post("/beneficiaries/new", data=beneficiary_form(self.ids, beneficiary_no="SC-0001"))
        self.assertIn(b"already registered", dup.data)
        client.post(f"/beneficiaries/{record.id}/edit", data=beneficiary_form(
            self.ids, is_active="0", removal_reason="Address not found", removal_date="2026-10-01"))
        self.assertEqual(Beneficiary.get(record.id).is_active, 0)
        client.post(f"/beneficiaries/{record.id}/reactivate")
        self.assertEqual(Beneficiary.get(record.id).is_active, 1)
        self.assertEqual(client.get(f"/beneficiaries/{record.id}/delete").status_code, 200)
        client.post(f"/beneficiaries/{record.id}/delete")
        self.assertIsNone(Beneficiary.get(record.id))

    def test_cannot_delete_paid_beneficiary(self):
        PayoutClaim.record(self.ids["schedule"], self.ids["payable"], claim_form(),
                           self.ids["admin"])
        page = self.admin_client().post(f"/beneficiaries/{self.ids['payable']}/delete")
        self.assertIn(b"cannot be deleted", page.data)

    def test_official_scope(self):
        client = self.official_client()
        listing = client.get("/beneficiaries/").get_data(as_text=True)
        self.assertIn("SC-0001", listing)
        self.assertNotIn("SC-0005", listing)
        self.assertEqual(client.get(f"/beneficiaries/{self.ids['other']}").status_code, 403)
        wide = client.get(f"/beneficiaries/?barangay={self.ids['b']}").get_data(as_text=True)
        self.assertNotIn("SC-0005", wide)

    def test_eligibility_is_not_a_manual_toggle(self):
        client = self.admin_client()
        response = client.post(f"/beneficiaries/{self.ids['payable']}/reactivate")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(client.post(f"/beneficiaries/{self.ids['payable']}/flag").status_code, 404)


class TestPayoutPages(AppTestCase):
    def data(self, **overrides):
        base = {"barangay_id": self.ids["b"], "period_label": "2027 Q1",
                "payout_date": "2027-03-01", "monthly_rate": "1000.00",
                "months_covered": "3", "status": "Scheduled"}
        base.update(overrides)
        return base

    @mock.patch("routes.payouts.check_payout_date")
    def test_create_edit_delete_and_holiday_warning(self, check):
        check.return_value = {"ok": False, "problem": "a Sunday",
                              "next_working_day": "2027-03-02"}
        client = self.admin_client()
        response = client.post("/payouts/new", data=self.data(), follow_redirects=True)
        self.assertIn(b"falls on a Sunday", response.data)
        schedule = PayoutSchedule.list(barangay_id=self.ids["b"])[0]
        self.assertEqual(schedule.amount_centavos, 300000)
        self.assertEqual(client.post(f"/payouts/{schedule.id}/edit",
                                     data=self.data(months_covered="6")).status_code, 302)
        self.assertEqual(PayoutSchedule.get(schedule.id).amount_centavos, 600000)
        client.post(f"/payouts/{schedule.id}/delete")
        self.assertIsNone(PayoutSchedule.get(schedule.id))

    @mock.patch("routes.payouts.check_payout_date", side_effect=HolidayServiceError("down"))
    def test_holiday_service_down_does_not_break_saving(self, _check):
        response = self.admin_client().post("/payouts/new", data=self.data(),
                                            follow_redirects=True)
        self.assertIn(b"not available", response.data)
        self.assertEqual(len(PayoutSchedule.list(barangay_id=self.ids["b"])), 1)

    @mock.patch("routes.payouts.check_payout_date", return_value={"ok": True})
    @mock.patch("services.email.requests.post")
    def test_email_notice_when_enabled(self, post, _check):
        post.return_value = mock.Mock()
        with mock.patch.dict("os.environ", {"RESEND_API_KEY": "key"}):
            response = self.admin_client().post("/payouts/new", data=self.data(
                barangay_id=self.ids["a"], period_label="2027 Q2"), follow_redirects=True)
        self.assertIn(b"emailed to 1", response.data)

    def test_claim_form_flow_and_amount_breakdown(self):
        client = self.admin_client()
        from tests.base import add_schedule
        add_schedule(self.ids["a"], "2026 Q3", "2026-08-01", "Completed")
        url = f"/payouts/{self.ids['schedule']}/claim/{self.ids['payable']}"
        page = client.get(url).get_data(as_text=True)
        self.assertIn("Carried over from 2026 Q3", page)
        self.assertIn("6,000.00", page)
        bad = client.post(url, data=claim_form(claimed_by="representative"))
        self.assertIn(b"Fix these", bad.data)
        good = client.post(url, data=claim_form(), follow_redirects=True)
        self.assertIn(b"Hand over", good.data)
        self.assertIn(b"already", client.get(url).data)

    def test_official_cannot_record_or_see_other_barangay(self):
        client = self.official_client()
        url = f"/payouts/{self.ids['schedule']}/claim/{self.ids['payable']}"
        self.assertEqual(client.post(url, data=claim_form()).status_code, 403)
        from tests.base import add_schedule
        other = add_schedule(self.ids["b"], "Other")
        self.assertEqual(client.get(f"/payouts/{other}").status_code, 403)
        self.assertEqual(client.get(f"/reports/payout/{other}").status_code, 403)

    def test_void_and_status_pages(self):
        client = self.admin_client()
        client.post(f"/payouts/{self.ids['schedule']}/claim/{self.ids['payable']}",
                    data=claim_form())
        claim_id = get_db().execute("SELECT id FROM payout_claims").fetchone()[0]
        self.assertEqual(client.get(f"/payouts/claims/{claim_id}/void").status_code, 200)
        client.post(f"/payouts/claims/{claim_id}/void")
        self.assertEqual(PayoutSchedule.get(self.ids["schedule"]).claimed_count, 0)
        self.assertEqual(client.post(f"/payouts/{self.ids['schedule']}/status",
                                     data={"status": "Nope"}).status_code, 400)

    def test_reports(self):
        client = self.admin_client()
        client.post(f"/payouts/{self.ids['schedule']}/claim/{self.ids['payable']}",
                    data=claim_form())
        self.assertIn("By barangay", client.get("/reports/").get_data(as_text=True))
        self.assertIn(b"Signature", client.get(f"/reports/payout/{self.ids['schedule']}").data)
        self.assertNotIn(b"By barangay", self.official_client().get("/reports/").data)


class TestOtherPages(AppTestCase):
    def test_audit_log_records_changes(self):
        client = self.admin_client()
        client.post("/beneficiaries/new", data=beneficiary_form(self.ids))
        client.post(f"/beneficiaries/{self.ids['payable']}/edit", data=beneficiary_form(
            self.ids, beneficiary_no="SC-0001", first_name="Changed", is_indigent=""))
        rows = get_db().execute("SELECT action, details FROM audit_log").fetchall()
        self.assertIn("registered", [r["action"] for r in rows])
        joined = " ".join(r["details"] for r in rows)
        self.assertIn("is_indigent: 1 -> empty", joined)
        self.assertIn("first_name changed", joined)      # personal values stay out of the log
        self.assertNotIn("Changed", joined)
        self.assertEqual(client.get("/audit/").status_code, 200)
        self.assertEqual(client.get("/audit/?entity=claim&page=9").status_code, 200)

    def test_barangay_and_user_admin_pages(self):
        client = self.admin_client()
        client.post("/barangays/new", data={"name": "Charlie"})
        self.assertIn(b"Charlie", client.get("/barangays/").data)
        bad = client.post("/users/new", data={"full_name": "N", "username": "np",
                                              "role": "barangay", "password": "short",
                                              "confirm_password": "short"})
        self.assertIn(b"Fix these", bad.data)
        good = client.post("/users/new", data={
            "full_name": "Senior One", "username": "senior1", "role": "beneficiary",
            "beneficiary_no": "SC-0001", "password": "LongEnough1",
            "confirm_password": "LongEnough1"})
        self.assertEqual(good.status_code, 302)

    @mock.patch("routes.barangays.get_provinces", return_value=[{"code": "1", "name": "Prov"}])
    @mock.patch("routes.barangays.get_municipalities", return_value=[{"code": "2", "name": "Town"}])
    @mock.patch("routes.barangays.get_barangays", return_value=["Uno", "Dos"])
    def test_psgc_import(self, *_):
        client = self.admin_client()
        page = client.get("/barangays/import?province=1&municipality=2")
        self.assertIn(b"2 barangays found", page.data)
        client.post("/barangays/import?province=1&municipality=2",
                    data={"name": ["Uno", "Hacker Name"]})
        names = {b["name"] for b in get_db().execute("SELECT name FROM barangays")}
        self.assertIn("Uno", names)
        self.assertNotIn("Hacker Name", names)          # only PSGC-listed names are accepted

    def test_psgc_down_shows_message(self):
        from services.psgc import PsgcServiceError
        with mock.patch("routes.barangays.get_provinces",
                        side_effect=PsgcServiceError("PSGC is down")):
            response = self.admin_client().get("/barangays/import")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"PSGC is down", response.data)

    def test_senior_account_sees_only_own_page(self):
        User.insert({"username": "sc-0001", "full_name": "Ana Santos", "role": "beneficiary",
                     "beneficiary_id": self.ids["payable"]}, password_hash=H_SENIOR)
        client = self.app.test_client()
        response = self.login(client, "sc-0001", "Senior@12345")
        self.assertEqual(response.headers["Location"], "/my/")
        page = client.get("/my/").get_data(as_text=True)
        self.assertIn("SC-0001", page)
        self.assertNotIn("SC-0002", page)
        for url in ("/beneficiaries/", "/payouts/", "/reports/", "/users/"):
            self.assertIn(client.get(url).status_code, (302, 403), url)
        self.assertEqual(client.get("/").headers["Location"], "/my/")
        self.assertEqual(self.admin_client().get("/my/").status_code, 403)

    def test_public_lookup(self):
        client = self.app.test_client()
        def look(number="SC-0001", birth=BIRTH):
            return client.post("/check", data={"beneficiary_no": number, "birth_date": birth})
        page = look().get_data(as_text=True)
        self.assertIn("Ana S.", page)
        self.assertNotIn("Santos", page)
        self.assertIn("2026 Q4", page)
        self.assertIn("could not find", look(birth="1951-01-01").get_data(as_text=True))
        self.assertIn("could not find", look(number="NOPE").get_data(as_text=True))
        self.assertIn("Not on payout list", look("SC-0003").get_data(as_text=True))
        self.assertNotIn("2026 Q4", look("SC-0005").get_data(as_text=True))

    def test_public_lookup_rate_limit(self):
        self.app.config["LOOKUP_MAX_ATTEMPTS"] = 3
        client = self.app.test_client()
        client.environ_base["REMOTE_ADDR"] = "10.9.9.9"
        codes = [client.post("/check", data={"beneficiary_no": "X", "birth_date": "1951-01-01"}
                             ).status_code for _ in range(5)]
        self.assertEqual(codes, [200, 200, 200, 429, 429])

    def test_architecture_pipeline_compare_pages(self):
        self.assertEqual(self.app.test_client().get("/architecture").status_code, 200)
        client = self.admin_client()
        self.assertIn(b"Pipeline diagram", client.get("/pipeline").data)
        self.assertEqual(client.get("/compare").status_code, 200)
        public_compare = self.app.test_client().get("/compare")
        self.assertEqual(public_compare.status_code, 200)
        self.assertIn(b"AI slop vs engineered", public_compare.data)
        self.assertIn(b"Back to sign in", public_compare.data)
        self.assertEqual(self.app.test_client().get("/nope").status_code, 404)
        self.assertEqual(self.app.test_client().get("/healthz").data, b"ok")

    def test_pipeline_page_run_and_upload(self):
        client = self.admin_client()
        sample = self.data_dir / "raw" / "tiny.csv"
        sample.write_text("beneficiary_no,first_name,last_name,birth_date,address,barangay\n"
                          "T-1,a,b,1950-01-01,x,Alpha\n", encoding="utf-8")
        response = client.post("/pipeline", data={"source": "tiny.csv"}, follow_redirects=True)
        self.assertIn(b"Last run", response.data)
        self.assertEqual(len(__import__("pipeline.run", fromlist=["x"]).last_runs()), 1)
        bad = client.post("/pipeline", data={"file": (__import__("io").BytesIO(b"x"), "a.txt")},
                          content_type="multipart/form-data", follow_redirects=True)
        self.assertIn(b"Upload a .csv or .json file", bad.data)
        self.assertEqual(self.official_client().post("/pipeline").status_code, 302)


if __name__ == "__main__":
    unittest.main()
