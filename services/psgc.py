"""Philippine Standard Geographic Code (PSGC) data, used to import barangay names.

Source data: Philippine Statistics Authority. The community-hosted JSON API at
https://psgc.gitlab.io/api is used by default (no key needed). Change it with the
PSGC_API_BASE variable if the address moves.
"""
import os

import requests

from services.cache import TTLCache

_cache = TTLCache(ttl_seconds=24 * 3600)


class PsgcServiceError(Exception):
    """The PSGC service could not be reached or sent an unusable answer."""


def _base_url():
    return os.environ.get("PSGC_API_BASE", "https://psgc.gitlab.io/api").rstrip("/")


def _get_json(path):
    cached = _cache.get(path)
    if cached is not None:
        return cached
    try:
        response = requests.get(f"{_base_url()}/{path.lstrip('/')}", timeout=8,
                                headers={"User-Agent": "pension-payout-tracker/1.0"})
        response.raise_for_status()
        return _cache.set(path, response.json())
    except (requests.RequestException, ValueError) as exc:
        raise PsgcServiceError("The PSGC service is not available right now.") from exc


def _places(items):
    """Keep only a code and a name from each item, sorted by name."""
    places = []
    for item in items:
        code = str(item.get("code", "")).strip()
        name = (item.get("name") or item.get("description") or "").strip()
        if code and name:
            places.append({"code": code, "name": name})
    return sorted(places, key=lambda place: place["name"])


def get_provinces():
    return _places(_get_json("provinces.json"))


def get_municipalities(province_code):
    return _places(_get_json(f"provinces/{province_code}/cities-municipalities.json"))


def flatten_names(node):
    """Collect every barangay name below a place, however deeply it is nested.

    Recursion fits here because the PSGC tree has no fixed depth. A city can hold
    sub-municipalities, which hold barangays, while a municipality holds barangays
    directly. The function calls itself for every child level.
    """
    children = node.get("children") or []
    if not children:                       # base case: a barangay has no children
        name = (node.get("name") or node.get("description") or "").strip()
        return [name] if name else []
    names = []
    for child in children:
        names.extend(flatten_names(child))  # recursive case
    return names


def get_barangays(municipality_code):
    """Return barangay names for one city or municipality, sorted and without repeats."""
    data = _get_json(f"cities-municipalities/{municipality_code}/barangays.json")
    if not isinstance(data, list):
        raise PsgcServiceError("The PSGC service sent an answer we cannot read.")
    names = []
    for item in data:
        names.extend(flatten_names(item) if item.get("children") else
                     [(item.get("name") or item.get("description") or "").strip()])
    return sorted({name for name in names if name})       # a set removes duplicates
