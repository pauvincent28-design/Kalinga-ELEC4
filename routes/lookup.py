"""Public page where a senior citizen checks their own payout status.

The person must give the beneficiary number AND the birth date. The page shows a
shortened name and claim status only. Attempts are limited per IP address.
"""
import time
from collections import defaultdict, deque

from flask import Blueprint, current_app, render_template, request

from models.beneficiary import Beneficiary
from models.payout import PayoutSchedule
from validators import clean

bp = Blueprint("lookup", __name__)

WINDOW_SECONDS = 600
_attempts = defaultdict(deque)   # kept in memory, so it resets when the app restarts


def _too_many_attempts(key):
    now = time.time()
    if len(_attempts) > 5000:
        _attempts.clear()
    recent = _attempts[key]
    while recent and now - recent[0] > WINDOW_SECONDS:
        recent.popleft()
    if len(recent) >= current_app.config["LOOKUP_MAX_ATTEMPTS"]:
        return True
    recent.append(now)
    return False


@bp.route("/check", methods=["GET", "POST"])
def check():
    number, birth, error, result, status = "", "", None, None, 200
    if request.method == "POST":
        number = clean(request.form.get("beneficiary_no")).upper()
        birth = (request.form.get("birth_date") or "").strip()
        if _too_many_attempts(request.remote_addr or "unknown"):
            error = ("Too many attempts. Wait 10 minutes and try again, "
                     "or ask your barangay office.")
            status = 429
        else:
            beneficiary = Beneficiary.lookup(number, birth)
            if beneficiary is None:
                # Same message for a wrong number and a wrong birth date.
                error = ("We could not find a record with that number and birth date. "
                         "Check both and try again.")
            else:
                result = {
                    "name": beneficiary.masked_name,
                    "barangay": beneficiary.barangay_name,
                    "payable": beneficiary.is_payable,
                    "rows": PayoutSchedule.for_beneficiary(
                        beneficiary.id, beneficiary.barangay_id),
                }
    return render_template("lookup.html", number=number, birth=birth, error=error,
                           result=result), status
