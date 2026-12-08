from flask import (Blueprint, abort, current_app, flash, redirect, render_template,
                   request, url_for)

import audit
from models import ValidationError
from models.barangay import Barangay
from models.beneficiary import REMOVAL_REASONS, Beneficiary
from models.payout import PayoutClaim
from utils import (admin_required, staff_required, require_barangay_access,
                   scope_barangay_id)

bp = Blueprint("beneficiaries", __name__, url_prefix="/beneficiaries")

# Fields compared when a record is edited. Personal details are logged as "changed" only.
TRACKED = ("beneficiary_no", "first_name", "middle_name", "last_name", "birth_date",
           "address", "contact_number", "barangay_id", "is_indigent", "is_frail",
           "has_no_pension", "validated_on", "is_eligible", "is_active",
           "removal_reason", "removal_date")


def _get_or_404(beneficiary_id):
    beneficiary = Beneficiary.get(beneficiary_id)
    if beneficiary is None:
        abort(404)
    require_barangay_access(beneficiary.barangay_id)
    return beneficiary


@bp.route("/")
@staff_required
def index():
    scope = scope_barangay_id()
    filters = {
        "q": request.args.get("q", "").strip(),
        "barangay_id": scope or request.args.get("barangay", type=int),
        "eligibility": request.args.get("eligibility", ""),
        "status": request.args.get("status", ""),
    }
    result = Beneficiary.search(
        page=request.args.get("page", 1, type=int),
        per_page=current_app.config["PER_PAGE"], **filters)
    query_args = {k: v for k, v in request.args.items() if k != "page" and v}
    return render_template(
        "beneficiaries/list.html", result=result, filters=filters,
        query_args=query_args, barangays=Barangay.all() if scope is None else [])


@bp.route("/new", methods=["GET", "POST"])
@admin_required
def new():
    errors = {}
    form = {"beneficiary_no": Beneficiary.next_number(), "is_active": "1"}
    if request.method == "POST":
        form = request.form
        try:
            beneficiary_id = Beneficiary.create(
                form, current_app.config["MIN_SENIOR_AGE"])
            created = Beneficiary.get(beneficiary_id)
            audit.record("registered", "beneficiary", beneficiary_id,
                         f"{created.beneficiary_no}, eligible: {'yes' if created.is_eligible else 'no'}")
            flash("Beneficiary registered.", "success")
            return redirect(url_for("beneficiaries.detail",
                                    beneficiary_id=beneficiary_id))
        except ValidationError as error:
            errors = error.errors
    return render_template("beneficiaries/form.html", form=form, errors=errors,
                           barangays=Barangay.all(), editing=False,
                           removal_reasons=REMOVAL_REASONS)


@bp.route("/<int:beneficiary_id>")
@staff_required
def detail(beneficiary_id):
    beneficiary = _get_or_404(beneficiary_id)
    return render_template("beneficiaries/detail.html", b=beneficiary,
                           min_age=current_app.config["MIN_SENIOR_AGE"],
                           claims=PayoutClaim.for_beneficiary(beneficiary_id))


@bp.route("/<int:beneficiary_id>/edit", methods=["GET", "POST"])
@admin_required
def edit(beneficiary_id):
    beneficiary = _get_or_404(beneficiary_id)
    errors = {}
    form = {k: v for k, v in beneficiary._data.items()}
    for key in ("is_indigent", "is_frail", "has_no_pension", "is_active"):
        form[key] = str(form[key])
    if request.method == "POST":
        form = request.form
        try:
            Beneficiary.update(beneficiary_id, form, current_app.config["MIN_SENIOR_AGE"])
            audit.record("updated", "beneficiary", beneficiary_id,
                         f"{beneficiary.beneficiary_no}: " + audit.changes(
                             beneficiary, Beneficiary.get(beneficiary_id), TRACKED))
            flash("Changes saved.", "success")
            return redirect(url_for("beneficiaries.detail", beneficiary_id=beneficiary_id))
        except ValidationError as error:
            errors = error.errors
    return render_template("beneficiaries/form.html", form=form, errors=errors,
                           barangays=Barangay.all(), editing=True, b=beneficiary,
                           removal_reasons=REMOVAL_REASONS)


@bp.route("/<int:beneficiary_id>/delete", methods=["GET", "POST"])
@admin_required
def delete(beneficiary_id):
    beneficiary = _get_or_404(beneficiary_id)
    errors = {}
    if request.method == "POST":
        try:
            Beneficiary.delete(beneficiary_id)
            audit.record("deleted", "beneficiary", beneficiary_id, beneficiary.beneficiary_no)
            flash("Beneficiary deleted.", "success")
            return redirect(url_for("beneficiaries.index"))
        except ValidationError as error:
            errors = error.errors
    return render_template(
        "confirm_delete.html", what="beneficiary", errors=errors,
        summary=f"{beneficiary.full_name}, {beneficiary.beneficiary_no}.",
        back=url_for("beneficiaries.detail", beneficiary_id=beneficiary_id))


@bp.post("/<int:beneficiary_id>/reactivate")
@admin_required
def reactivate(beneficiary_id):
    beneficiary = _get_or_404(beneficiary_id)
    Beneficiary.reactivate(beneficiary_id)
    audit.record("reactivated", "beneficiary", beneficiary_id,
                 f"{beneficiary.beneficiary_no} was {beneficiary.removal_reason or 'inactive'}")
    flash(f"{beneficiary.first_name} {beneficiary.last_name} is active again.", "success")
    return redirect(url_for("beneficiaries.detail", beneficiary_id=beneficiary_id))
