from flask import Blueprint, abort, g, render_template, request

from models.barangay import Barangay
from models.payout import STATUSES, PayoutClaim, PayoutSchedule
from utils import staff_required, require_barangay_access, scope_barangay_id
from validators import today

bp = Blueprint("reports", __name__, url_prefix="/reports")


@bp.route("/")
@staff_required
def index():
    scope = scope_barangay_id()
    barangay_id = scope or request.args.get("barangay", type=int)
    status = request.args.get("status", "")
    schedules = PayoutSchedule.list(
        barangay_id=barangay_id, status=status, exclude_cancelled=(status == ""))
    return render_template(
        "reports/index.html", schedules=schedules, status=status,
        barangay_id=barangay_id, statuses=STATUSES,
        totals=PayoutSchedule.summarize(schedules),
        by_barangay=PayoutSchedule.summary_by_barangay(schedules),
        barangays=Barangay.all() if scope is None else [])


@bp.route("/payout/<int:schedule_id>")
@staff_required
def payout(schedule_id):
    schedule = PayoutSchedule.get(schedule_id)
    if schedule is None:
        abort(404)
    require_barangay_access(schedule.barangay_id)
    roster = PayoutClaim.roster(schedule)
    return render_template(
        "reports/payout_report.html", s=schedule,
        claimed=[b for b in roster if b.claim_id],
        carried=[b for b in roster if b.carried_id],
        unclaimed=[b for b in roster if not b.claim_id and not b.carried_id],
        printed_by=g.user, printed_on=today())
