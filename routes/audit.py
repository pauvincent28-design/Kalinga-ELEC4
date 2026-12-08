from flask import Blueprint, render_template, request

import audit
from utils import admin_required

bp = Blueprint("audit", __name__, url_prefix="/audit")

ENTITIES = (("", "All activity"), ("beneficiary", "Beneficiaries"),
            ("payout_schedule", "Payout schedules"), ("claim", "Claims"),
            ("user", "Accounts"), ("barangay", "Barangays"), ("login", "Sign-ins"))


@bp.route("/")
@admin_required
def index():
    entity = request.args.get("entity", "")
    if entity not in dict(ENTITIES):
        entity = ""
    result = audit.page(entity, request.args.get("page", 1, type=int))
    return render_template("audit/list.html", result=result, entity=entity,
                           entities=ENTITIES,
                           query_args={"entity": entity} if entity else {})
