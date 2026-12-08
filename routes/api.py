"""RESTful JSON API under /api.

Sign in with POST /api/auth/login (a session cookie is returned), then call the other
endpoints. Every error uses the same shape: {"error": "message"}, with an optional
"fields" object that names each invalid field. See the endpoint table in README.md.
"""
from functools import wraps

from flask import Blueprint, current_app, g, jsonify, request, session

import audit
from models import DuplicateClaimError, ValidationError
from models.barangay import Barangay
from models.beneficiary import Beneficiary
from models.payout import PayoutClaim, PayoutSchedule
from models.user import User
from pipeline.run import last_runs, run_pipeline
from services.holidays import HolidayServiceError, get_ph_holidays
from utils import peso
from validators import to_int

bp = Blueprint("api", __name__, url_prefix="/api")


# ---------------------------------------------------------------- helpers
def error(message, status, fields=None):
    body = {"error": message}
    if fields:
        body["fields"] = fields
    return jsonify(body), status


def validation_error(exc):
    """400 for bad input, 409 when the input clashes with an existing record."""
    first = next(iter(exc.errors.values()))
    clash = isinstance(exc, DuplicateClaimError) or "already" in first.lower() \
        or "cannot be deleted" in first.lower() or "cannot be changed" in first.lower()
    return error(first, 409 if clash else 400, exc.errors)


def json_body():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else None


def as_form(data):
    """Turn JSON values into the text a web form would send (true becomes "1")."""
    form = {}
    for key, value in data.items():
        if value is True:
            form[key] = "1"
        elif value is False or value is None:
            form[key] = ""
        else:
            form[key] = str(value)
    return form


def api_login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            return error("Sign in first with POST /api/auth/login.", 401)
        return view(*args, **kwargs)
    return wrapped


def staff_only(view):
    @wraps(view)
    @api_login_required
    def wrapped(*args, **kwargs):
        if not g.user.is_staff:
            return error("This endpoint is for staff accounts.", 403)
        return view(*args, **kwargs)
    return wrapped


def admin_only(view):
    @wraps(view)
    @api_login_required
    def wrapped(*args, **kwargs):
        if not g.user.is_admin:
            return error("Only MSWDO staff (admin) can do this.", 403)
        return view(*args, **kwargs)
    return wrapped


def scope():
    return None if g.user.is_admin else g.user.barangay_id


def allowed(barangay_id):
    return scope() is None or scope() == barangay_id


def user_json(user):
    return {"id": user.id, "username": user.username, "full_name": user.full_name,
            "role": user.role, "barangay_id": user.barangay_id}


def beneficiary_json(b):
    return {"id": b.id, "beneficiary_no": b.beneficiary_no, "first_name": b.first_name,
            "middle_name": b.middle_name, "last_name": b.last_name,
            "birth_date": b.birth_date, "age": b.age, "address": b.address,
            "barangay_id": b.barangay_id, "barangay": b.field("barangay_name"),
            "contact_number": b.contact_number, "is_indigent": bool(b.is_indigent),
            "is_frail": bool(b.is_frail), "has_no_pension": bool(b.has_no_pension),
            "validated_on": b.validated_on, "is_eligible": bool(b.is_eligible),
            "is_active": bool(b.is_active), "removal_reason": b.removal_reason,
            "removal_date": b.removal_date}


def schedule_json(s):
    return {"id": s.id, "barangay_id": s.barangay_id, "barangay": s.barangay_name,
            "period_label": s.period_label, "payout_date": s.payout_date,
            "monthly_rate_centavos": s.monthly_rate_centavos,
            "months_covered": s.months_covered, "amount_centavos": s.amount_centavos,
            "status": s.status, "claimed_count": s.claimed_count,
            "carried_count": s.carried_count, "unclaimed_count": s.unclaimed_count,
            "outstanding_centavos": s.outstanding_centavos,
            "progress_percent": s.progress_pct}


def claim_json(c):
    return {"id": c.id, "beneficiary_id": c.beneficiary_id,
            "payout_schedule_id": c.payout_schedule_id, "claim_date": c.claim_date,
            "amount_centavos": c.amount_centavos,
            "carried_over_centavos": c.field("carried_centavos") or 0,
            "total_centavos": c.total_centavos, "claimed_by": c.claimed_by,
            "representative_name": c.representative_name,
            "id_presented": c.id_presented}


# ---------------------------------------------------------------- auth
@bp.post("/auth/login")
def login():
    data = json_body()
    if data is None:
        return error("Send a JSON body with username and password.", 400)
    user = User.authenticate(str(data.get("username", "")), str(data.get("password", "")))
    if user is None:
        audit.record("login_failed", "login", None, "API: wrong password or switched-off "
                     "account", username=str(data.get("username", ""))[:40])
        return error("The username or password is wrong, or the account is switched off.", 401)
    session.clear()
    session.permanent = True
    session["user_id"] = user.id
    g.user = user
    audit.record("login", "login", user.id, "API sign-in")
    return jsonify(user_json(user))


@bp.post("/auth/logout")
@api_login_required
def logout():
    session.clear()
    return "", 204


@bp.get("/me")
@api_login_required
def me():
    return jsonify(user_json(g.user))


# ---------------------------------------------------------------- beneficiaries
@bp.get("/beneficiaries")
@staff_only
def list_beneficiaries():
    result = Beneficiary.search(
        q=request.args.get("q", "").strip(),
        barangay_id=scope() or request.args.get("barangay", type=int),
        eligibility=request.args.get("eligibility", ""),
        status=request.args.get("status", ""),
        page=request.args.get("page", 1, type=int),
        per_page=min(request.args.get("per_page", 15, type=int), 100))
    return jsonify({"items": [beneficiary_json(b) for b in result["items"]],
                    "total": result["total"], "page": result["page"],
                    "pages": result["pages"]})


@bp.get("/beneficiaries/<int:beneficiary_id>")
@staff_only
def get_beneficiary(beneficiary_id):
    b = Beneficiary.get(beneficiary_id)
    if b is None:
        return error("Beneficiary not found.", 404)
    if not allowed(b.barangay_id):
        return error("This record belongs to another barangay.", 403)
    return jsonify(beneficiary_json(b))


@bp.post("/beneficiaries")
@admin_only
def create_beneficiary():
    data = json_body()
    if data is None:
        return error("Send a JSON object.", 400)
    try:
        new_id = Beneficiary.create(as_form(data), current_app.config["MIN_SENIOR_AGE"])
    except ValidationError as exc:
        return validation_error(exc)
    created = Beneficiary.get(new_id)
    audit.record("registered", "beneficiary", new_id, f"API: {created.beneficiary_no}")
    return jsonify(beneficiary_json(created)), 201


@bp.put("/beneficiaries/<int:beneficiary_id>")
@admin_only
def update_beneficiary(beneficiary_id):
    old = Beneficiary.get(beneficiary_id)
    if old is None:
        return error("Beneficiary not found.", 404)
    data = json_body()
    if data is None:
        return error("Send a JSON object.", 400)
    merged = {**{k: ("" if v is None else v) for k, v in old._data.items()}, **data}
    try:
        Beneficiary.update(beneficiary_id, as_form(merged), current_app.config["MIN_SENIOR_AGE"])
    except ValidationError as exc:
        return validation_error(exc)
    audit.record("updated", "beneficiary", beneficiary_id, f"API: {old.beneficiary_no}")
    return jsonify(beneficiary_json(Beneficiary.get(beneficiary_id)))


@bp.delete("/beneficiaries/<int:beneficiary_id>")
@admin_only
def delete_beneficiary(beneficiary_id):
    old = Beneficiary.get(beneficiary_id)
    if old is None:
        return error("Beneficiary not found.", 404)
    try:
        Beneficiary.delete(beneficiary_id)
    except ValidationError as exc:
        return validation_error(exc)
    audit.record("deleted", "beneficiary", beneficiary_id, f"API: {old.beneficiary_no}")
    return "", 204


# ---------------------------------------------------------------- barangays
@bp.get("/barangays")
@staff_only
def list_barangays():
    items = [b for b in Barangay.all() if allowed(b.id)]
    return jsonify({"items": [{"id": b.id, "name": b.name, "municipality": b.municipality,
                               "province": b.province,
                               "beneficiary_count": b.beneficiary_count} for b in items]})


@bp.post("/barangays")
@admin_only
def create_barangay():
    data = json_body()
    if data is None:
        return error("Send a JSON object.", 400)
    try:
        new_id = Barangay.save(as_form(data))
    except ValidationError as exc:
        return validation_error(exc)
    audit.record("created", "barangay", new_id, f"API: {data.get('name', '')}")
    return jsonify(_barangay_json(Barangay.get(new_id))), 201


def _barangay_json(b):
    return {"id": b.id, "name": b.name, "municipality": b.municipality,
            "province": b.province}


@bp.put("/barangays/<int:barangay_id>")
@admin_only
def update_barangay(barangay_id):
    if Barangay.get(barangay_id) is None:
        return error("Barangay not found.", 404)
    data = json_body()
    if data is None:
        return error("Send a JSON object.", 400)
    try:
        Barangay.save(as_form(data), barangay_id)
    except ValidationError as exc:
        return validation_error(exc)
    audit.record("updated", "barangay", barangay_id, "API")
    return jsonify(_barangay_json(Barangay.get(barangay_id)))


@bp.delete("/barangays/<int:barangay_id>")
@admin_only
def delete_barangay(barangay_id):
    old = Barangay.get(barangay_id)
    if old is None:
        return error("Barangay not found.", 404)
    try:
        Barangay.delete(barangay_id)
    except ValidationError as exc:
        return validation_error(exc)
    audit.record("deleted", "barangay", barangay_id, f"API: {old.name}")
    return "", 204


# ---------------------------------------------------------------- payout schedules
@bp.get("/payouts")
@staff_only
def list_payouts():
    schedules = PayoutSchedule.list(barangay_id=scope() or request.args.get("barangay", type=int),
                                    status=request.args.get("status", ""))
    return jsonify({"items": [schedule_json(s) for s in schedules]})


def _schedule_or_error(schedule_id):
    s = PayoutSchedule.get(schedule_id)
    if s is None:
        return None, error("Payout schedule not found.", 404)
    if not allowed(s.barangay_id):
        return None, error("This schedule belongs to another barangay.", 403)
    return s, None


@bp.get("/payouts/<int:schedule_id>")
@staff_only
def get_payout(schedule_id):
    s, problem = _schedule_or_error(schedule_id)
    return problem or jsonify(schedule_json(s))


@bp.get("/payouts/<int:schedule_id>/roster")
@staff_only
def payout_roster(schedule_id):
    s, problem = _schedule_or_error(schedule_id)
    if problem:
        return problem
    rows = PayoutClaim.roster(s, request.args.get("view", "all"), request.args.get("q", "").strip())
    items = []
    for b in rows:
        item = beneficiary_json(b)
        item.update({"claimed": bool(b.claim_id), "paid_later": bool(b.carried_id),
                     "claim_id": b.claim_id,
                     "amount_due_centavos": s.amount_centavos + (b.arrears_centavos or 0)})
        items.append(item)
    return jsonify({"schedule": schedule_json(s), "items": items})


@bp.post("/payouts")
@admin_only
def create_payout():
    data = json_body()
    if data is None:
        return error("Send a JSON object.", 400)
    try:
        new_id = PayoutSchedule.save(as_form(data), created_by=g.user.id)
    except ValidationError as exc:
        return validation_error(exc)
    created = PayoutSchedule.get(new_id)
    audit.record("created", "payout_schedule", new_id,
                 f"API: {created.period_label}, {created.barangay_name}, {peso(created.amount_centavos)}")
    return jsonify(schedule_json(created)), 201


@bp.put("/payouts/<int:schedule_id>")
@admin_only
def update_payout(schedule_id):
    old, problem = _schedule_or_error(schedule_id)
    if problem:
        return problem
    data = json_body()
    if data is None:
        return error("Send a JSON object.", 400)
    current = {"barangay_id": old.barangay_id, "period_label": old.period_label,
               "payout_date": old.payout_date, "status": old.status,
               "monthly_rate": f"{old.monthly_rate_centavos / 100:.2f}",
               "months_covered": old.months_covered}
    try:
        PayoutSchedule.save(as_form({**current, **data}), schedule_id=schedule_id)
    except ValidationError as exc:
        return validation_error(exc)
    audit.record("updated", "payout_schedule", schedule_id, "API")
    return jsonify(schedule_json(PayoutSchedule.get(schedule_id)))


@bp.delete("/payouts/<int:schedule_id>")
@admin_only
def delete_payout(schedule_id):
    old, problem = _schedule_or_error(schedule_id)
    if problem:
        return problem
    try:
        PayoutSchedule.delete(schedule_id)
    except ValidationError as exc:
        return validation_error(exc)
    audit.record("deleted", "payout_schedule", schedule_id,
                 f"API: {old.period_label}, {old.barangay_name}")
    return "", 204


# ---------------------------------------------------------------- claims
@bp.post("/payouts/<int:schedule_id>/claims")
@admin_only
def create_claim(schedule_id):
    s, problem = _schedule_or_error(schedule_id)
    if problem:
        return problem
    data = json_body()
    if data is None:
        return error("Send a JSON object.", 400)
    beneficiary_id = to_int(data.get("beneficiary_id"))
    if beneficiary_id is None or Beneficiary.get(beneficiary_id) is None:
        return error("beneficiary_id must be the id of an existing beneficiary.", 400,
                     {"beneficiary_id": "Unknown beneficiary."})
    try:
        claim_id = PayoutClaim.record(schedule_id, beneficiary_id, as_form(data), g.user.id)
    except ValidationError as exc:
        return validation_error(exc)
    saved = PayoutClaim.get(claim_id)
    audit.record("claim_recorded", "claim", claim_id,
                 f"API: {saved.beneficiary_no}, {saved.period_label}, "
                 f"{peso(saved.total_centavos)} in total")
    return jsonify(claim_json(saved)), 201


@bp.delete("/claims/<int:claim_id>")
@admin_only
def delete_claim(claim_id):
    claim = PayoutClaim.get(claim_id)
    if claim is None:
        return error("Claim not found.", 404)
    PayoutClaim.void(claim_id)
    audit.record("claim_removed", "claim", claim_id,
                 f"API: {claim.beneficiary_no}, {claim.period_label}")
    return "", 204


# ---------------------------------------------------------------- reports and services
@bp.get("/reports/summary")
@staff_only
def report_summary():
    schedules = PayoutSchedule.list(barangay_id=scope() or request.args.get("barangay", type=int),
                                    exclude_cancelled=True)
    return jsonify({"totals": PayoutSchedule.summarize(schedules),
                    "by_barangay": PayoutSchedule.summary_by_barangay(schedules)})


@bp.get("/holidays/<int:year>")
@staff_only
def holidays(year):
    if not 2000 <= year <= 2100:
        return error("Year must be between 2000 and 2100.", 400)
    try:
        return jsonify({"year": year, "items": get_ph_holidays(year)})
    except HolidayServiceError as exc:
        return error(str(exc), 502)


@bp.get("/pipeline/runs")
@admin_only
def pipeline_runs():
    return jsonify({"items": [{k: run[k] for k in (
        "id", "started_at", "source", "status", "records_in", "records_out", "rejected",
        "seconds", "stages", "warnings")} for run in last_runs(10)]})


@bp.post("/pipeline/run")
@admin_only
def pipeline_run():
    from pathlib import Path
    data = json_body() or {}
    name = Path(str(data.get("source", ""))).name        # file name only, never a path
    raw = Path(current_app.config["DATA_DIR"]) / "raw"
    source = raw / name if name else None
    if name and not source.is_file():
        return error(f"No file named {name} in data/raw.", 404)
    run = run_pipeline(source, triggered_by=f"api:{g.user.username}")
    audit.record("pipeline_run", "pipeline", None, f"API: {run['source']}, {run['status']}")
    return jsonify({k: run[k] for k in ("source", "status", "records_in", "records_out",
                                        "rejected", "seconds", "stages", "warnings",
                                        "summary")}), 201


@bp.get("/my")
@api_login_required
def my_record():
    if g.user.role != "beneficiary":
        return error("This endpoint is for senior citizen accounts.", 403)
    b = Beneficiary.get(g.user.beneficiary_id)
    rows = PayoutSchedule.for_beneficiary(b.id, b.barangay_id)
    return jsonify({"beneficiary": beneficiary_json(b), "payouts": [
        {"period": r.period_label, "payout_date": r.payout_date,
         "amount_centavos": r.amount_centavos, "claim_date": r.claim_date,
         "paid_later": bool(r.carried)} for r in rows]})
