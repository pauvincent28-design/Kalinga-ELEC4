import unittest
from datetime import date
from unittest import mock

import requests

from models.payout import PayoutSchedule
from services import holidays, psgc
from services.cache import TTLCache
from services.email import EmailService, EmailServiceError, notify_schedule
from tests.base import AppTestCase


def fake_response(payload, status=200):
    response = mock.Mock()
    response.json.return_value = payload
    if status >= 400:
        response.raise_for_status.side_effect = requests.HTTPError("bad", response=response)
    return response


NAGER = [{"date": "2026-12-25", "localName": "Pasko", "name": "Christmas Day"},
         {"date": "2026-12-30", "localName": "Araw ni Rizal", "name": "Rizal Day"}]


class TestCache(unittest.TestCase):
    def test_get_set_and_expiry(self):
        cache = TTLCache(ttl_seconds=100)
        self.assertIsNone(cache.get("a"))
        cache.set("a", 1)
        self.assertEqual(cache.get("a"), 1)
        with mock.patch("services.cache.time.time", return_value=10 ** 12):
            self.assertIsNone(cache.get("a"))        # expired
        cache.set("b", 2)
        cache.clear()
        self.assertIsNone(cache.get("b"))

    def test_store_is_private(self):
        self.assertFalse(hasattr(TTLCache(), "store"))


class TestHolidays(unittest.TestCase):
    def setUp(self):
        holidays._cache.clear()

    @mock.patch("services.holidays.requests.get")
    def test_returns_names_and_dates(self, get):
        get.return_value = fake_response(NAGER)
        result = holidays.get_ph_holidays(2026)
        self.assertEqual(result[0], {"date": "2026-12-25", "name": "Pasko"})
        holidays.get_ph_holidays(2026)
        self.assertEqual(get.call_count, 1)            # second call came from the cache

    @mock.patch("services.holidays.requests.get")
    def test_failure_paths(self, get):
        get.side_effect = requests.Timeout("slow")
        with self.assertRaises(holidays.HolidayServiceError):
            holidays.get_ph_holidays(2026)
        get.side_effect = None
        get.return_value = fake_response([], status=429)
        with self.assertRaises(holidays.HolidayServiceError):
            holidays.get_ph_holidays(2027)
        get.return_value = fake_response({"unexpected": True})
        with self.assertRaises(holidays.HolidayServiceError):
            holidays.get_ph_holidays(2028)

    @mock.patch("services.holidays.requests.get")
    def test_check_payout_date(self, get):
        get.return_value = fake_response(NAGER)
        holiday = holidays.check_payout_date(date(2026, 12, 25))
        self.assertFalse(holiday["ok"])
        self.assertIn("Pasko", holiday["problem"])
        self.assertEqual(holiday["next_working_day"], "2026-12-28")    # Friday is a holiday
        weekend = holidays.check_payout_date(date(2026, 12, 12))       # a Saturday
        self.assertEqual(weekend["problem"], "a Saturday")
        self.assertEqual(weekend["next_working_day"], "2026-12-14")
        fine = holidays.check_payout_date(date(2026, 12, 15))
        self.assertTrue(fine["ok"])


class TestPsgc(unittest.TestCase):
    def setUp(self):
        psgc._cache.clear()

    def test_recursion_flattens_any_depth(self):
        tree = {"children": [
            {"name": "Barangay 1"},
            {"children": [{"name": "Barangay 2"}, {"children": [{"name": "Barangay 3"}]}]}]}
        self.assertEqual(psgc.flatten_names(tree), ["Barangay 1", "Barangay 2", "Barangay 3"])
        self.assertEqual(psgc.flatten_names({"name": "Leaf"}), ["Leaf"])
        self.assertEqual(psgc.flatten_names({"name": " "}), [])

    @mock.patch("services.psgc.requests.get")
    def test_provinces_and_barangays(self, get):
        get.return_value = fake_response([{"code": "2", "name": "Zed"}, {"code": "1", "name": "Abe"},
                                          {"code": "", "name": "No code"}])
        self.assertEqual([p["name"] for p in psgc.get_provinces()], ["Abe", "Zed"])
        get.return_value = fake_response([{"name": "B"}, {"name": "A"}, {"name": "B"}])
        self.assertEqual(psgc.get_barangays("123"), ["A", "B"])      # sorted, no repeats

    @mock.patch("services.psgc.requests.get")
    def test_failures(self, get):
        get.side_effect = requests.ConnectionError("down")
        with self.assertRaises(psgc.PsgcServiceError):
            psgc.get_provinces()
        get.side_effect = None
        get.return_value = fake_response({"not": "a list"})
        with self.assertRaises(psgc.PsgcServiceError):
            psgc.get_barangays("999")


class TestEmail(AppTestCase):
    @mock.patch("services.email.requests.post")
    def test_inactive_without_key(self, post):
        service = EmailService(api_key="")
        self.assertFalse(service.enabled)
        self.assertEqual(service.send(["a@example.test"], "Hi", "<p>x</p>")["status"], "skipped")
        post.assert_not_called()

    @mock.patch("services.email.requests.post")
    def test_sends_with_key(self, post):
        post.return_value = fake_response({"id": "1"})
        result = EmailService(api_key="k").send(["a@example.test", ""], "Hi", "<p>x</p>")
        self.assertEqual(result, {"status": "sent", "count": 1})
        self.assertEqual(post.call_args.kwargs["headers"]["Authorization"], "Bearer k")

    @mock.patch("services.email.requests.post")
    def test_failure_raises_custom_error(self, post):
        post.side_effect = requests.ConnectionError("down")
        with self.assertRaises(EmailServiceError):
            EmailService(api_key="k").send(["a@example.test"], "Hi", "x")

    @mock.patch("services.email.requests.post")
    def test_notify_schedule_and_no_recipients(self, post):
        post.return_value = fake_response({})
        schedule = PayoutSchedule.get(self.ids["schedule"])
        self.assertEqual(notify_schedule(schedule, ["o@example.test"],
                                         EmailService(api_key="k"))["count"], 1)
        self.assertEqual(notify_schedule(schedule, [], EmailService(api_key="k"))["status"],
                         "skipped")


if __name__ == "__main__":
    unittest.main()
