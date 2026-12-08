"""Philippine public holidays from Nager.Date, used to check payout dates.

API: https://date.nager.at/API  (no key needed)
Nager.Date announced that its v3 endpoints end on 31 January 2027, so the base
URL can be changed with NAGER_API_BASE without touching the code.
"""
import os
from datetime import date, timedelta

import requests

from services.cache import TTLCache

_cache = TTLCache(ttl_seconds=24 * 3600)    # holidays rarely change


class HolidayServiceError(Exception):
    """The holiday service could not be reached or sent an unusable answer."""


def _base_url():
    return os.environ.get("NAGER_API_BASE", "https://date.nager.at/api/v3").rstrip("/")


def get_ph_holidays(year):
    """Return a list of {'date': 'YYYY-MM-DD', 'name': str} for one year."""
    cached = _cache.get(year)
    if cached is not None:
        return cached
    url = f"{_base_url()}/PublicHolidays/{year}/PH"
    try:
        response = requests.get(url, timeout=5)
        response.raise_for_status()
        payload = response.json()
        holidays = [{"date": h["date"], "name": h.get("localName") or h["name"]}
                    for h in payload]
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        raise HolidayServiceError("The holiday service is not available right now.") from exc
    return _cache.set(year, holidays)


def check_payout_date(payout_date):
    """Say whether a payout date is a weekend or a public holiday.

    Returns a dictionary with the problem (if any) and the next working day.
    Uses a set of holiday dates for fast membership checks.
    """
    holidays = get_ph_holidays(payout_date.year)
    names = {h["date"]: h["name"] for h in holidays}
    blocked = set(names)                      # a set of 'YYYY-MM-DD' strings

    def is_working(day):
        return day.weekday() < 5 and day.isoformat() not in blocked

    problem = None
    if payout_date.isoformat() in blocked:
        problem = f"a public holiday ({names[payout_date.isoformat()]})"
    elif payout_date.weekday() >= 5:
        problem = "a " + payout_date.strftime("%A")

    suggestion = payout_date
    while not is_working(suggestion):         # loop until a working day is found
        suggestion += timedelta(days=1)
    return {"ok": problem is None, "problem": problem,
            "next_working_day": suggestion.isoformat()}
