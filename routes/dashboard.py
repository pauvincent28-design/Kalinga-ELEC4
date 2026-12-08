from flask import Blueprint, render_template

from models.beneficiary import Beneficiary
from models.payout import PayoutSchedule
from utils import staff_required, scope_barangay_id

bp = Blueprint("dashboard", __name__)


@bp.route("/")
@staff_required
def index():
    scope = scope_barangay_id()
    all_schedules = PayoutSchedule.list(barangay_id=scope, exclude_cancelled=True)
    stats = {
        "beneficiaries": Beneficiary.stats(scope),
        "claims": PayoutSchedule.summarize(all_schedules),
    }
    open_schedules = PayoutSchedule.list(
        barangay_id=scope, open_only=True, oldest_first=True, limit=6)
    return render_template("dashboard.html", stats=stats, schedules=open_schedules)
