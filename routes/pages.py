"""Pipeline, architecture and AI-slop comparison pages."""
import secrets
from pathlib import Path

from flask import (Blueprint, current_app, flash, g, redirect, render_template, request,
                   url_for)
from werkzeug.utils import secure_filename

import audit
from pipeline.run import last_runs, run_pipeline
from utils import admin_required, staff_required

bp = Blueprint("pages", __name__)

STAGE_DESCRIPTIONS = (
    ("Acquire", "Read the uploaded CSV or JSON file.", "A file", "Raw rows"),
    ("Validate", "Reject missing, wrong-type or out-of-range values.", "Raw rows", "Valid rows"),
    ("Clean", "Trim text, unify dates, drop duplicates with a set.", "Valid rows", "Clean rows"),
    ("Process", "Look up the barangay, work out age, eligibility and entitlement.", "Clean rows", "Processed rows"),
    ("Store", "Save new beneficiaries to the database.", "Processed rows", "Saved records"),
    ("Report", "Write the summary and the rejected-rows file.", "Saved records", "JSON and CSV reports"),
)


def _raw_dir():
    return Path(current_app.config["DATA_DIR"]) / "raw"


@bp.route("/pipeline", methods=["GET", "POST"])
@staff_required
def pipeline_page():
    raw = _raw_dir()
    if request.method == "POST":
        if not g.user.is_admin:
            return redirect(url_for("pages.pipeline_page"))
        upload = request.files.get("file")
        if upload and upload.filename:
            clean_name = secure_filename(upload.filename)
            if not clean_name.lower().endswith((".csv", ".json")):
                flash("Upload a .csv or .json file.", "error")
                return redirect(url_for("pages.pipeline_page"))
            raw.mkdir(parents=True, exist_ok=True)
            source = raw / f"upload_{secrets.token_hex(3)}_{clean_name}"
            upload.save(source)
        else:
            source = raw / secure_filename(request.form.get("source", ""))
            if not source.is_file():
                flash("Choose a file from the list or upload one.", "error")
                return redirect(url_for("pages.pipeline_page"))
        run = run_pipeline(source, triggered_by=g.user.username)
        audit.record("pipeline_run", "pipeline", None, f"{run['source']}: {run['status']}, "
                     f"{run['records_out']} stored, {run['rejected']} rejected")
        flash(f"Pipeline {run['status']}: {run['records_out']} record(s) stored, "
              f"{run['rejected']} rejected.", "success" if run["status"] == "done" else "error")
        return redirect(url_for("pages.pipeline_page"))
    files = sorted(p.name for p in raw.glob("*") if p.suffix.lower() in (".csv", ".json"))
    runs = last_runs(5)
    return render_template("pipeline.html", runs=runs, last=runs[0] if runs else None,
                           files=files, stage_info=STAGE_DESCRIPTIONS)


@bp.route("/architecture")
def architecture():
    return render_template("architecture.html", in_app=True)


@bp.route("/compare")
def compare():
    return render_template("compare.html")
