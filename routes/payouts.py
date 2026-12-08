from flask import (Blueprint, abort, flash, g, redirect, render_template, request,
                   url_for)

import audit
from models import ValidationError
from models.barangay import Barangay
from models.beneficiary import Beneficiary
from models.payout import (CLAIMANTS, ID_TYPES, MONTH_OPTIONS, STATUSES, PayoutClaim,
                           PayoutSchedule)
from utils import (admin_required, staff_required, require_barangay_access,
                   safe_next, scope_barangay_id)
from services.email import EmailServiceError, notify_schedule
from services.holidays import HolidayServiceError, check_payout_date
from models.user import User
from utils import fdate, peso
from validators import parse_date, today

bp = Blueprint("payouts", __name__, url_prefix="/payouts")


def _check_payout_date(date_text):
    """Warn when the payout date is a weekend or a public holiday (Nager.Date)."""
    parsed = parse_date(date_text)
    if parsed is None:
        return
    try:
        result = check_payout_date(parsed)
    except HolidayServiceError:
        flash("The holiday check is not available right now, so the payout date was "
              "not checked.", "info")
        return
    if not result["ok"]:
        flash(f"The payout date falls on {result['problem']}. The next working day is "
              f"{fdate(result['next_working_day'])}.", "info")


def _notify_officials(schedule):
    """Email the barangay's officials about the schedule, if email is switched on."""
    try:
        outcome = notify_schedule(schedule, User.emails_for_barangay(schedule.barangay_id))
    except EmailServiceError as error:
        flash(str(error), "error")
        return
    if outcome["status"] == "sent":
        flash(f"Notice emailed to {outcome['count']} official(s).", "info")


def _schedule_or_404(schedule_id):
    schedule = PayoutSchedule.get(schedule_id)
    if schedule is None:
        abort(404)
    require_barangay_access(schedule.barangay_id)
    return schedule


@bp.route("/")
@staff_required
def index():
    scope = scope_barangay_id()
    barangay_id = scope or request.args.get("barangay", type=int)
    status = request.args.get("status", "")
    schedules = PayoutSchedule.list(barangay_id=barangay_id, status=status)
    return render_template("payouts/list.html", schedules=schedules, status=status,
                           barangay_id=barangay_id, statuses=STATUSES,
                           barangays=Barangay.all() if scope is None else [])


@bp.route("/new", methods=["GET", "POST"])
@admin_required
def new():
    errors, form = {}, {"status": "Scheduled", "monthly_rate": "1000.00",
                        "months_covered": "3"}
    if request.method == "POST":
        form = request.form
        try:
            schedule_id = PayoutSchedule.save(form, created_by=g.user.id)
            created = PayoutSchedule.get(schedule_id)
            audit.record("created", "payout_schedule", schedule_id,
                         f"{created.period_label}, {created.barangay_name}, "
                         f"{peso(created.amount_centavos)} each")
            flash("Payout schedule created.", "success")
            _check_payout_date(created.payout_date)
            _notify_officials(created)
            return redirect(url_for("payouts.detail", schedule_id=schedule_id))
        except ValidationError as error:
            errors = error.errors
    return render_template("payouts/form.html", form=form, errors=errors,
                           barangays=Barangay.all(), statuses=STATUSES, editing=False,
                           month_options=MONTH_OPTIONS)


@bp.route("/<int:schedule_id>/edit", methods=["GET", "POST"])
@admin_required
def edit(schedule_id):
    schedule = _schedule_or_404(schedule_id)
    errors = {}
    form = {"barangay_id": schedule.barangay_id, "period_label": schedule.period_label,
            "payout_date": schedule.payout_date, "status": schedule.status,
            "monthly_rate": f"{schedule.monthly_rate_centavos / 100:.2f}",
            "months_covered": str(schedule.months_covered)}
    if request.method == "POST":
        form = request.form
        try:
            PayoutSchedule.save(form, schedule_id=schedule_id)
            updated = PayoutSchedule.get(schedule_id)
            audit.record("updated", "payout_schedule", schedule_id, audit.changes(
                schedule, updated, ("barangay_id", "period_label", "payout_date",
                                    "monthly_rate_centavos", "months_covered", "status")))
            flash("Changes saved.", "success")
            _check_payout_date(updated.payout_date)
            return redirect(url_for("payouts.detail", schedule_id=schedule_id))
        except ValidationError as error:
            errors = error.errors
    return render_template("payouts/form.html", form=form, errors=errors,
                           barangays=Barangay.all(), statuses=STATUSES, editing=True,
                           s=schedule, month_options=MONTH_OPTIONS)


@bp.route("/<int:schedule_id>")
@staff_required
def detail(schedule_id):
    schedule = _schedule_or_404(schedule_id)
    view = request.args.get("view", "all")
    if view not in ("all", "claimed", "unclaimed"):
        view = "all"
    q = request.args.get("q", "").strip()
    roster = PayoutClaim.roster(schedule, view, q)
    return render_template("payouts/detail.html", s=schedule, roster=roster,
                           view=view, q=q)


@bp.route("/<int:schedule_id>/delete", methods=["GET", "POST"])
@admin_required
def delete(schedule_id):
    schedule = _schedule_or_404(schedule_id)
    errors = {}
    if request.method == "POST":
        try:
            PayoutSchedule.delete(schedule_id)
            audit.record("deleted", "payout_schedule", schedule_id,
                         f"{schedule.period_label}, {schedule.barangay_name}")
            flash("Payout schedule deleted.", "success")
            return redirect(url_for("payouts.index"))
        except ValidationError as error:
            errors = error.errors
    return render_template(
        "confirm_delete.html", what="payout schedule", errors=errors,
        summary=f"{schedule.period_label}, {schedule.barangay_name}.",
        back=url_for("payouts.detail", schedule_id=schedule_id))


@bp.post("/<int:schedule_id>/status")
@admin_required
def set_status(schedule_id):
    schedule = _schedule_or_404(schedule_id)
    status = request.form.get("status", "")
    if status not in STATUSES:
        abort(400)
    PayoutSchedule.set_status(schedule.id, status)
    audit.record("status_changed", "payout_schedule", schedule.id,
                 f"{schedule.period_label}, {schedule.barangay_name}: "
                 f"{schedule.status} -> {status}")
    flash(f"Schedule status changed to {status}.", "success")
    return redirect(url_for("payouts.detail", schedule_id=schedule.id))


@bp.route("/<int:schedule_id>/claim/<int:beneficiary_id>", methods=["GET", "POST"])
@admin_required
def claim(schedule_id, beneficiary_id):
    schedule = _schedule_or_404(schedule_id)
    beneficiary = Beneficiary.get(beneficiary_id)
    if beneficiary is None or beneficiary.barangay_id != schedule.barangay_id:
        abort(404)
    back = safe_next(request.values.get("next")) or url_for(
        "payouts.detail", schedule_id=schedule.id)
    errors = {}
    form = {"claim_date": today().isoformat(),
            "claimed_by": "next_of_kin" if beneficiary.is_deceased else "self"}
    if request.method == "POST":
        form = request.form
        try:
            claim_id = PayoutClaim.record(schedule.id, beneficiary.id, form, g.user.id)
            saved = PayoutClaim.get(claim_id)
            audit.record("claim_recorded", "claim", claim_id, (
                f"{saved.beneficiary_no}, {saved.period_label}, {peso(saved.amount_centavos)}"
                + (f" plus {peso(saved.carried_centavos)} carried over from "
                   f"{saved.carried_periods}" if saved.carried_centavos else "")
                + f", claimed by {saved.claimed_by}, ID shown: {saved.id_presented}"))
            flash(f"Claim recorded for {beneficiary.first_name} "
                  f"{beneficiary.last_name}. Hand over "
                  f"{peso(saved.total_centavos)}.", "success")
            return redirect(back)
        except ValidationError as error:
            errors = error.errors
    arrears = PayoutClaim.arrears(schedule, beneficiary.id)
    return render_template(
        "payouts/claim.html", s=schedule, b=beneficiary, form=form, errors=errors,
        back=back, existing=PayoutClaim.find(schedule.id, beneficiary.id),
        carried=PayoutClaim.find_carryover(schedule.id, beneficiary.id),
        arrears=arrears, total=schedule.amount_centavos + sum(a.amount_centavos for a in arrears),
        claimants=CLAIMANTS, id_types=ID_TYPES)


@bp.route("/claims/<int:claim_id>/void", methods=["GET", "POST"])
@admin_required
def void(claim_id):
    claim_row = PayoutClaim.get(claim_id)
    if claim_row is None:
        abort(404)
    if request.method == "POST":
        PayoutClaim.void(claim_id)
        audit.record("claim_removed", "claim", claim_id, (
            f"{claim_row.beneficiary_no}, {claim_row.period_label}, "
            f"{peso(claim_row.amount_centavos)}"
            + (f" plus {peso(claim_row.carried_centavos)} carried over from "
               f"{claim_row.carried_periods}" if claim_row.carried_centavos else "")
            + f", recorded {claim_row.claim_date}"))
        flash(f"The claim for {claim_row.beneficiary_name} was removed.", "success")
        return redirect(url_for("payouts.detail",
                                schedule_id=claim_row.payout_schedule_id))
    return render_template("payouts/void.html", c=claim_row)
