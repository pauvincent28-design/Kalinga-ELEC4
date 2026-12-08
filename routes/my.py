"""Page for a signed-in senior citizen: their own record and payouts only."""
from flask import Blueprint, abort, current_app, g, render_template

from models.beneficiary import Beneficiary
from models.payout import PayoutClaim, PayoutSchedule
from utils import login_required

bp = Blueprint("my", __name__, url_prefix="/my")


@bp.route("/")
@login_required
def index():
    if g.user.role != "beneficiary":
        abort(403)
    beneficiary = Beneficiary.get(g.user.beneficiary_id)
    if beneficiary is None:
        abort(404)
    return render_template(
        "my.html", b=beneficiary, min_age=current_app.config["MIN_SENIOR_AGE"],
        rows=PayoutSchedule.for_beneficiary(beneficiary.id, beneficiary.barangay_id),
        claims=PayoutClaim.for_beneficiary(beneficiary.id))
