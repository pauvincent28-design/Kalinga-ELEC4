"""Senior Citizen Pension Payout Tracker.

Run with:  python app.py
"""
from flask import Flask, jsonify, render_template, request

import os

from werkzeug.middleware.proxy_fix import ProxyFix

import db
import utils
from bootstrap import bootstrap
from config import DEFAULT_SECRET, Config


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)

    if os.environ.get("TRUST_PROXY") == "1":     # running behind Render's proxy
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    db.init_app(app)
    bootstrap(app)
    utils.init_app(app)

    from routes import (api, audit, auth, barangays, beneficiaries, dashboard, lookup,
                        my, pages, payouts, reports, users)
    for module in (auth, dashboard, beneficiaries, payouts, reports, barangays, users,
                   lookup, audit, my, pages, api):
        app.register_blueprint(module.bp)

    @app.get("/healthz")
    def healthz():
        db.get_db().execute("SELECT 1")
        return "ok"

    errors = {
        400: ("Request could not be verified",
              "Your session may have expired. Go back, reload the page and try again."),
        403: ("You do not have access to this page",
              "Your account cannot open this record or action. Ask an administrator "
              "if you need access."),
        404: ("Page not found", "The page or record you asked for does not exist."),
        405: ("Method not allowed", "That action is not allowed on this page."),
        413: ("File too large", "The file is larger than 2 MB."),
        500: ("Something went wrong",
              "The system could not finish this request. Try again, and tell an "
              "administrator if the problem continues."),
    }

    def make_handler(code):
        title, message = errors[code]

        def handler(_error):
            if request.path.startswith("/api/"):
                return jsonify({"error": title}), code
            return render_template("error.html", code=code, title=title,
                                   message=message), code
        return handler

    for code in errors:
        app.register_error_handler(code, make_handler(code))
    return app


if __name__ == "__main__":
    application = create_app()
    if not application.config["DEBUG"] and application.config["SECRET_KEY"] == DEFAULT_SECRET:
        print("Warning: using the default SECRET_KEY. Set SECRET_KEY in .env before deployment.")
    application.run(host="127.0.0.1", port=5000, debug=application.config["DEBUG"])
