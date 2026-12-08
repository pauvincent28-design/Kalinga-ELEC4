"""Request helpers: login, roles, CSRF protection and template filters."""
import hmac
import secrets
from datetime import datetime
from functools import wraps

from flask import abort, g, redirect, request, session, url_for

from models.payout import CLAIMANT_LABELS
from models.user import User
from validators import parse_date


def csrf_token():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(16)
    return session["csrf_token"]


def safe_next(target):
    """Allow redirects only to paths inside this site."""
    if target and target.startswith("/") and not target.startswith("//") \
            and "\\" not in target:
        return target
    return None


def scope_barangay_id():
    """None means 'all barangays' (admin). Officials are limited to their own."""
    return None if g.user.is_admin else g.user.barangay_id


def require_barangay_access(barangay_id):
    scope = scope_barangay_id()
    if scope is not None and scope != barangay_id:
        abort(403)


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            target = request.full_path.rstrip("?") if request.method == "GET" else None
            return redirect(url_for("auth.login", next=target))
        return view(*args, **kwargs)
    return wrapped


def staff_required(view):
    """Pages for MSWDO staff and barangay officials. Senior citizens go to /my."""
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if not g.user.is_staff:
            return redirect(url_for("my.index"))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if not g.user.is_admin:
            abort(403)
        return view(*args, **kwargs)
    return wrapped


def peso(centavos):
    return "\u20b1{:,.2f}".format((centavos or 0) / 100)


def fdate(value):
    parsed = parse_date(value) if isinstance(value, str) else value
    return f"{parsed:%b} {parsed.day}, {parsed.year}" if parsed else ""


def fdatetime(value):
    try:
        parsed = datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return value or ""
    return f"{parsed:%b} {parsed.day}, {parsed.year}"


def ftime(value):
    """Audit timestamps are stored in UTC."""
    try:
        parsed = datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return value or ""
    return f"{parsed:%b} {parsed.day}, {parsed.year} {parsed:%H:%M} UTC"


def init_app(app):
    @app.before_request
    def load_user():
        g.user = None
        user_id = session.get("user_id")
        if user_id is not None:
            user = User.get(user_id)
            if user is not None and user.is_active:
                g.user = user
            else:
                session.clear()

    @app.before_request
    def protect_forms():
        if not app.config.get("CSRF_ENABLED", True):
            return
        if request.path.startswith("/api/"):
            return     # the JSON API relies on SameSite=Lax cookies instead of form tokens
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            sent = request.form.get("csrf_token", "")
            expected = session.get("csrf_token", "")
            if not expected or not hmac.compare_digest(sent.encode(), expected.encode()):
                abort(400)

    @app.context_processor
    def inject_globals():
        return {"current_user": g.get("user")}

    app.jinja_env.globals["csrf_token"] = csrf_token
    app.jinja_env.filters["peso"] = peso
    app.jinja_env.filters["fdate"] = fdate
    app.jinja_env.filters["fdatetime"] = fdatetime
    app.jinja_env.filters["ftime"] = ftime
    app.jinja_env.globals["CLAIMANT_LABELS"] = CLAIMANT_LABELS
    app.jinja_env.filters["zip"] = lambda first, second: zip(first, second)
