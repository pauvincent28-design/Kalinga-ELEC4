from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

import audit
from models import ValidationError
from models.barangay import Barangay
from services.psgc import PsgcServiceError, get_barangays, get_municipalities, get_provinces
from utils import admin_required

bp = Blueprint("barangays", __name__, url_prefix="/barangays")


@bp.route("/")
@admin_required
def index():
    return render_template("barangays/list.html", barangays=Barangay.all())


@bp.route("/import", methods=["GET", "POST"])
@admin_required
def import_psgc():
    """Pick a province, then a city or municipality, then import its barangays."""
    province = request.values.get("province", "")
    municipality = request.values.get("municipality", "")
    data = {"provinces": [], "municipalities": [], "barangays": [], "error": None}
    try:
        data["provinces"] = get_provinces()
        if province:
            data["municipalities"] = get_municipalities(province)
        if municipality:
            data["barangays"] = get_barangays(municipality)
    except PsgcServiceError as error:
        data["error"] = str(error)
    province_name = next((p["name"] for p in data["provinces"] if p["code"] == province), "")
    municipality_name = next((m["name"] for m in data["municipalities"]
                              if m["code"] == municipality), "")
    if request.method == "POST" and not data["error"]:
        added = 0
        known = set(data["barangays"])                 # only accept names PSGC listed
        for name in request.form.getlist("name"):
            if name not in known:
                continue
            try:
                Barangay.save({"name": name, "municipality": municipality_name,
                               "province": province_name})
                added += 1
            except ValidationError:
                continue                               # already in the system
        audit.record("imported", "barangay", None,
                     f"{added} barangays from PSGC: {municipality_name}, {province_name}")
        flash(f"{added} barangay(s) added.", "success")
        return redirect(url_for("barangays.index"))
    return render_template("barangays/import.html", province=province,
                           municipality=municipality, **data)


@bp.route("/new", methods=["GET", "POST"])
@admin_required
def new():
    errors, form = {}, {}
    if request.method == "POST":
        form = request.form
        try:
            new_id = Barangay.save(form)
            audit.record("created", "barangay", new_id, form.get("name", ""))
            flash("Barangay added.", "success")
            return redirect(url_for("barangays.index"))
        except ValidationError as error:
            errors = error.errors
    return render_template("barangays/form.html", form=form, errors=errors, editing=False)


@bp.route("/<int:barangay_id>/delete", methods=["GET", "POST"])
@admin_required
def delete(barangay_id):
    barangay = Barangay.get(barangay_id)
    if barangay is None:
        abort(404)
    errors = {}
    if request.method == "POST":
        try:
            Barangay.delete(barangay_id)
            audit.record("deleted", "barangay", barangay_id, barangay.name)
            flash("Barangay deleted.", "success")
            return redirect(url_for("barangays.index"))
        except ValidationError as error:
            errors = error.errors
    return render_template("confirm_delete.html", what="barangay", errors=errors,
                           summary=barangay.name, back=url_for("barangays.index"))


@bp.route("/<int:barangay_id>/edit", methods=["GET", "POST"])
@admin_required
def edit(barangay_id):
    barangay = Barangay.get(barangay_id)
    if barangay is None:
        abort(404)
    errors, form = {}, barangay._data
    if request.method == "POST":
        form = request.form
        try:
            Barangay.save(form, barangay_id)
            audit.record("updated", "barangay", barangay_id,
                         audit.changes(barangay, Barangay.get(barangay_id),
                                       ("name", "municipality", "province")))
            flash("Changes saved.", "success")
            return redirect(url_for("barangays.index"))
        except ValidationError as error:
            errors = error.errors
    return render_template("barangays/form.html", form=form, errors=errors, editing=True)
