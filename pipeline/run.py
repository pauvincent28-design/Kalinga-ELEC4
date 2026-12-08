"""Run the processing pipeline from the command line or from the web app.

    python -m pipeline.run                         uses the sample file in data/raw/
    python -m pipeline.run data/raw/my_file.csv
"""
import json
import logging
import sys
import time
from pathlib import Path

from flask import current_app

from db import get_db
from pipeline.acquire import AcquireStage
from pipeline.clean import CleanStage
from pipeline.errors import StageFailed
from pipeline.process import ProcessStage
from pipeline.report import ReportStage
from pipeline.store import StoreStage
from pipeline.validate import ValidateStage

SAMPLE_FILE = "beneficiaries_import_sample.csv"


def _configure_logging(data_dir):
    logger = logging.getLogger("pipeline")
    logger.setLevel(logging.INFO)
    log_file = Path(data_dir) / "processed" / "pipeline.log"
    if not any(isinstance(h, logging.FileHandler) and h.baseFilename == str(log_file.resolve())
               for h in logger.handlers):
        try:
            log_file.parent.mkdir(parents=True, exist_ok=True)
            handler = logging.FileHandler(log_file, encoding="utf-8")
            handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
            logger.addHandler(handler)
        except OSError:
            pass                      # logging to a file is optional
    return logger


def run_pipeline(source=None, triggered_by="cli"):
    """Run all stages in order. Must be called inside a Flask app context."""
    config = current_app.config
    data_dir = Path(config["DATA_DIR"])
    source = Path(source) if source else data_dir / "raw" / SAMPLE_FILE
    _configure_logging(data_dir)

    db = get_db()
    barangay_ids = {row["name"]: row["id"] for row in
                    db.execute("SELECT id, name FROM barangays").fetchall()}
    stages = [
        AcquireStage(source),
        ValidateStage(config["MIN_SENIOR_AGE"]),
        CleanStage(),
        ProcessStage(barangay_ids),
        StoreStage(config["MIN_SENIOR_AGE"]),
        ReportStage(data_dir / "processed"),
    ]
    context = {"rejected": [], "warnings": [], "summary": {}}
    results, records, status = [], None, "done"
    started = time.perf_counter()
    for stage in stages:
        try:
            records, result = stage.execute(records, context)
        except StageFailed as failure:          # stop at the first stage that fails
            results.append(failure.result)
            status = "failed"
            break
        results.append(result)

    run = {
        "source": source.name, "status": status, "triggered_by": triggered_by,
        "records_in": results[0].records_out,        # rows read from the file
        "records_out": results[-1].records_out if status == "done" else 0,
        "rejected": len(context["rejected"]),
        "seconds": round(time.perf_counter() - started, 3),
        "stages": [r.as_dict() for r in results],
        "warnings": context["warnings"], "summary": context["summary"],
        "rejected_rows": context["rejected"][:50],
    }
    db.execute(
        "INSERT INTO pipeline_runs (source, triggered_by, status, records_in, records_out,"
        " rejected, seconds, stages_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (run["source"], triggered_by, status, run["records_in"], run["records_out"],
         run["rejected"], run["seconds"], json.dumps(
             {"stages": run["stages"], "warnings": run["warnings"],
              "summary": run["summary"], "rejected_rows": run["rejected_rows"]})))
    db.commit()
    return run


def last_runs(limit=10):
    rows = get_db().execute(
        "SELECT * FROM pipeline_runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    runs = []
    for row in rows:
        detail = json.loads(row["stages_json"])
        runs.append({**dict(row), **detail})
    return runs


def main(argv=None):
    from app import create_app
    argv = sys.argv[1:] if argv is None else argv
    app = create_app()
    with app.app_context():
        run = run_pipeline(argv[0] if argv else None, triggered_by="cli")
    print(f"Pipeline {run['status']} for {run['source']} in {run['seconds']} s")
    print(f"{'Stage':<10} {'Status':<7} {'In':>5} {'Out':>5} {'Rejected':>9}  Message")
    for stage in run["stages"]:
        print(f"{stage['name']:<10} {stage['status']:<7} {stage['records_in']:>5} "
              f"{stage['records_out']:>5} {stage['rejected']:>9}  {stage['message']}")
    return 0 if run["status"] == "done" else 1


if __name__ == "__main__":
    sys.exit(main())
