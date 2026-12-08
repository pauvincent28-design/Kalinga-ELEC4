from flask import (Blueprint, abort, flash, g, redirect, render_template, request,
                   url_for)

import audit
from models import ValidationError
from models.barangay import Barangay
from models.user import User
from utils import admin_required

bp = Blueprint("users", __name__, url_prefix="/users")


@bp.route("/")
@admin_required
def index():
    return render_template("users/list.html", users=User.all())


@bp.route("/new", methods=["GET", "POST"])
@admin_required
def new():
    errors, form = {}, {"role": "barangay"}
    if request.method == "POST":
        form = request.form
        try:
            new_id = User.create(form)
            audit.record("created", "user", new_id,
                         f"{form.get('username', '').lower()}, role {form.get('role')}")
            flash("Account created.", "success")
            return redirect(url_for("users.index"))
        except ValidationError as error:
            errors = error.errors
    return render_template("users/form.html", form=form, errors=errors,
                           barangays=Barangay.all())


@bp.post("/<int:user_id>/active")
@admin_required
def set_active(user_id):
    user = User.get(user_id)
    if user is None:
        abort(404)
    if user.id == g.user.id:
        flash("You cannot switch off your own account.", "error")
        return redirect(url_for("users.index"))
    make_active = request.form.get("active") == "1"
    User.set_active(user.id, make_active)
    audit.record("switched_on" if make_active else "switched_off", "user", user.id,
                 user.username)
    flash(f"{user.full_name}'s account was switched {'on' if make_active else 'off'}.",
          "success")
    return redirect(url_for("users.index"))


@bp.route("/<int:user_id>/password", methods=["GET", "POST"])
@admin_required
def reset_password(user_id):
    user = User.get(user_id)
    if user is None:
        abort(404)
    errors = {}
    if request.method == "POST":
        try:
            User.set_password(user.id, request.form.get("password"),
                              request.form.get("confirm_password"))
            audit.record("password_reset", "user", user.id, user.username)
            flash(f"Password updated for {user.full_name}.", "success")
            return redirect(url_for("users.index"))
        except ValidationError as error:
            errors = error.errors
    return render_template("users/password.html", u=user, errors=errors)
