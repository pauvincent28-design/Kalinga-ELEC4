import unittest
from datetime import date
from unittest import mock

from services.holidays import HolidayServiceError
from tests.base import BIRTH, AppTestCase, H_SENIOR, add_schedule
from models.user import User


def person(ids, **overrides):
    data = {"beneficiary_no": "SC-7001", "first_name": "Lola", "last_name": "Basa",
            "birth_date": BIRTH, "address": "Purok 3", "barangay_id": ids["a"],
            "is_indigent": True, "is_frail": True, "has_no_pension": True,
            "validated_on": "2026-01-10"}
    data.update(overrides)
    return data


class TestApiAuth(AppTestCase):
    def test_login_me_logout(self):
        client = self.app.test_client()
        self.assertEqual(client.get("/api/me").status_code, 401)
        self.assertEqual(client.get("/api/me").get_json(), {
            "error": "Sign in first with POST /api/auth/login."})
        bad = client.post("/api/auth/login", json={"username": "admin", "password": "x"})
        self.assertEqual(bad.status_code, 401)
        self.assertIn("error", bad.get_json())
        self.assertEqual(client.post("/api/auth/login", data="not json").status_code, 400)
        client = self.api_client()
        self.assertEqual(client.get("/api/me").get_json()["role"], "admin")
        self.assertEqual(client.post("/api/auth/logout").status_code, 204)
        self.assertEqual(client.get("/api/me").status_code, 401)

    def test_unknown_api_path_uses_json_errors(self):
        response = self.api_client().get("/api/nothing")
        self.assertEqual(response.status_code, 404)
        self.assertIn("error", response.get_json())
        self.assertEqual(self.api_client().patch("/api/barangays").status_code, 405)

    def test_roles(self):
        official = self.api_client("official", "Official@123")
        self.assertEqual(official.get("/api/beneficiaries").status_code, 200)
        self.assertEqual(official.post("/api/beneficiaries", json=person(self.ids)).status_code, 403)
        self.assertEqual(official.get("/api/pipeline/runs").status_code, 403)
        self.assertEqual(official.get("/api/my").status_code, 403)


class TestApiBeneficiaries(AppTestCase):
    def test_crud(self):
        client = self.api_client()
        created = client.post("/api/beneficiaries", json=person(self.ids))
        self.assertEqual(created.status_code, 201)
        body = created.get_json()
        self.assertTrue(body["is_eligible"])
        new_id = body["id"]
        self.assertEqual(client.get(f"/api/beneficiaries/{new_id}").status_code, 200)
        updated = client.put(f"/api/beneficiaries/{new_id}", json={"address": "New street",
                                                                     "is_frail": False})
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.get_json()["address"], "New street")
        self.assertFalse(updated.get_json()["is_eligible"])
        self.assertEqual(client.delete(f"/api/beneficiaries/{new_id}").status_code, 204)
        self.assertEqual(client.get(f"/api/beneficiaries/{new_id}").status_code, 404)

    def test_validation_and_conflicts(self):
        client = self.api_client()
        bad = client.post("/api/beneficiaries", json=person(self.ids, last_name=""))
        self.assertEqual(bad.status_code, 400)
        self.assertIn("last_name", bad.get_json()["fields"])
        dup = client.post("/api/beneficiaries", json=person(self.ids, beneficiary_no="SC-0001"))
        self.assertEqual(dup.status_code, 409)
        self.assertEqual(client.post("/api/beneficiaries", data="x").status_code, 400)
        self.assertEqual(client.put("/api/beneficiaries/99999", json={}).status_code, 404)

    def test_list_filters_pages_and_scope(self):
        client = self.api_client()
        data = client.get("/api/beneficiaries?per_page=2&page=2").get_json()
        self.assertEqual((data["total"], data["page"], len(data["items"])), (5, 2, 2))
        self.assertEqual(client.get("/api/beneficiaries?q=reyes").get_json()["total"], 1)
        official = self.api_client("official", "Official@123")
        self.assertEqual(official.get("/api/beneficiaries").get_json()["total"], 4)
        self.assertEqual(official.get(f"/api/beneficiaries/{self.ids['other']}").status_code, 403)

    def test_cannot_delete_beneficiary_with_claims(self):
        client = self.api_client()
        client.post(f"/api/payouts/{self.ids['schedule']}/claims", json={
            "beneficiary_id": self.ids["payable"], "claim_date": date.today().isoformat(),
            "id_presented": "PhilSys ID", "confirm": True})
        response = client.delete(f"/api/beneficiaries/{self.ids['payable']}")
        self.assertEqual(response.status_code, 409)


class TestApiPayoutsAndClaims(AppTestCase):
    def schedule_json(self, **overrides):
        data = {"barangay_id": self.ids["b"], "period_label": "2027 Q1",
                "payout_date": "2027-03-01", "monthly_rate": "1000.00", "months_covered": 3}
        data.update(overrides)
        return data

    def test_schedule_crud_and_computed_amount(self):
        client = self.api_client()
        created = client.post("/api/payouts", json=self.schedule_json())
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.get_json()["amount_centavos"], 300000)
        schedule_id = created.get_json()["id"]
        changed = client.put(f"/api/payouts/{schedule_id}", json={"months_covered": 6})
        self.assertEqual(changed.get_json()["amount_centavos"], 600000)
        self.assertEqual(client.post("/api/payouts", json=self.schedule_json()).status_code, 409)
        self.assertEqual(client.post("/api/payouts", json=self.schedule_json(
            period_label="x", months_covered=5)).status_code, 400)
        self.assertEqual(client.delete(f"/api/payouts/{schedule_id}").status_code, 204)
        self.assertEqual(client.get(f"/api/payouts/{schedule_id}").status_code, 404)

    def test_roster_claims_and_summary(self):
        client = self.api_client()
        url = f"/api/payouts/{self.ids['schedule']}/claims"
        body = {"beneficiary_id": self.ids["payable"], "claim_date": date.today().isoformat(),
                "id_presented": "PhilSys ID", "confirm": True}
        created = client.post(url, json=body)
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.get_json()["total_centavos"], 300000)
        self.assertEqual(client.post(url, json=body).status_code, 409)
        self.assertEqual(client.post(url, json={**body, "confirm": False}).status_code, 400)
        self.assertEqual(client.post(url, json={**body, "beneficiary_id": 99999}).status_code, 400)
        roster = client.get(f"/api/payouts/{self.ids['schedule']}/roster?view=claimed").get_json()
        self.assertEqual(len(roster["items"]), 1)
        self.assertTrue(roster["items"][0]["claimed"])
        summary = client.get("/api/reports/summary").get_json()
        self.assertEqual(summary["totals"]["claimed_count"], 1)
        self.assertEqual(client.delete(f"/api/claims/{created.get_json()['id']}").status_code, 204)
        self.assertEqual(client.delete("/api/claims/99999").status_code, 404)

    def test_scope_for_officials(self):
        other = add_schedule(self.ids["b"], "Other")
        official = self.api_client("official", "Official@123")
        self.assertEqual(official.get(f"/api/payouts/{other}").status_code, 403)
        items = official.get("/api/payouts").get_json()["items"]
        self.assertTrue(all(i["barangay_id"] == self.ids["a"] for i in items))


class TestApiOther(AppTestCase):
    def test_barangays_crud(self):
        client = self.api_client()
        created = client.post("/api/barangays", json={"name": "Charlie"})
        self.assertEqual(created.status_code, 201)
        new_id = created.get_json()["id"]
        self.assertEqual(client.put(f"/api/barangays/{new_id}", json={"name": "Delta"}).status_code, 200)
        self.assertEqual(client.post("/api/barangays", json={"name": "delta"}).status_code, 409)
        self.assertEqual(client.delete(f"/api/barangays/{self.ids['a']}").status_code, 409)
        self.assertEqual(client.delete(f"/api/barangays/{new_id}").status_code, 204)
        self.assertEqual(len(client.get("/api/barangays").get_json()["items"]), 2)

    @mock.patch("routes.api.get_ph_holidays")
    def test_holidays(self, get):
        get.return_value = [{"date": "2026-12-25", "name": "Pasko"}]
        client = self.api_client()
        self.assertEqual(client.get("/api/holidays/2026").get_json()["items"][0]["name"], "Pasko")
        self.assertEqual(client.get("/api/holidays/1800").status_code, 400)
        get.side_effect = HolidayServiceError("down")
        self.assertEqual(client.get("/api/holidays/2026").status_code, 502)

    def test_pipeline_endpoints(self):
        client = self.api_client()
        (self.data_dir / "raw" / "t.csv").write_text(
            "beneficiary_no,first_name,last_name,birth_date,address,barangay\n"
            "T-1,a,b,1950-01-01,x,Alpha\n", encoding="utf-8")
        run = client.post("/api/pipeline/run", json={"source": "t.csv"})
        self.assertEqual(run.status_code, 201)
        self.assertEqual(run.get_json()["records_out"], 1)
        self.assertEqual(client.post("/api/pipeline/run", json={"source": "../../etc/passwd"}
                                     ).status_code, 404)
        runs = client.get("/api/pipeline/runs").get_json()["items"]
        self.assertEqual(runs[0]["status"], "done")

    def test_my_endpoint(self):
        User.insert({"username": "sc-0001", "full_name": "Ana", "role": "beneficiary",
                     "beneficiary_id": self.ids["payable"]}, password_hash=H_SENIOR)
        client = self.api_client("sc-0001", "Senior@12345")
        data = client.get("/api/my").get_json()
        self.assertEqual(data["beneficiary"]["beneficiary_no"], "SC-0001")
        self.assertEqual(client.get("/api/beneficiaries").status_code, 403)


if __name__ == "__main__":
    unittest.main()
