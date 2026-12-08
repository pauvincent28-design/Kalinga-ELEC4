from flask import (Blueprint, g, redirect, render_template, request, session,
                   url_for)

import audit
from models.user import User
from utils import login_required, safe_next

bp = Blueprint("auth", __name__)


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.user is not None:
        return redirect(url_for("dashboard.index" if g.user.is_staff else "my.index"))
    error, username = None, ""
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        user = User.authenticate(username, request.form.get("password", ""))
        if user is not None:
            session.clear()                 # start a fresh session after login
            session.permanent = True
            session["user_id"] = user.id
            g.user = user
            audit.record("login", "login", user.id, "signed in")
            home = "dashboard.index" if user.is_staff else "my.index"
            return redirect(safe_next(request.args.get("next")) or url_for(home))
        audit.record("login_failed", "login", None, "wrong password or switched-off account",
                     username=username[:40])
        error = "The username or password is wrong, or the account is switched off."
    return render_template("login.html", error=error, username=username)


@bp.post("/logout")
@login_required
def logout():
    session.clear()
    return redirect(url_for("auth.login"))
