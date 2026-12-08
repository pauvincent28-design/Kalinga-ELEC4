import csv
import json
from pathlib import Path

from pipeline.base import PipelineStage


class ReportStage(PipelineStage):
    """Stage 7. Summarize the run and write the report files (file output)."""
    name = "Report"

    def __init__(self, output_dir):
        super().__init__()
        self._output_dir = Path(output_dir)

    def run(self, records, context):
        by_barangay, reasons = {}, {}
        for item in records:
            by_barangay[item["barangay"]] = by_barangay.get(item["barangay"], 0) + 1
        for entry in context["rejected"]:
            key = entry["error"].split("'")[0].split(" appears")[0].strip()
            reasons[key] = reasons.get(key, 0) + 1
        eligible = sum(item["is_eligible"] for item in records)
        context["summary"] = {
            "stored": len(records), "eligible": eligible,
            "ineligible": len(records) - eligible,
            "by_barangay": by_barangay, "rejected_reasons": reasons,
        }
        self._output_dir.mkdir(parents=True, exist_ok=True)
        try:
            (self._output_dir / "last_run_summary.json").write_text(
                json.dumps(context["summary"], indent=2), encoding="utf-8")
            with open(self._output_dir / "rejected_rows.csv", "w", newline="",
                      encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=["row", "stage", "error"])
                writer.writeheader()
                writer.writerows(context["rejected"])
        except OSError as error:
            context["warnings"].append(f"Report files could not be written: {error}")
        return records
