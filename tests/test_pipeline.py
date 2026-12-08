import csv
import json
import unittest
from datetime import date, timedelta
from pathlib import Path

from db import get_db
from pipeline.acquire import AcquireStage
from pipeline.base import PipelineStage, StageResult
from pipeline.clean import CleanStage
from pipeline.dates import parse_any_date
from pipeline.errors import (PipelineError, SourceFormatError, SourceNotFoundError,
                             StageFailed)
from pipeline.process import ProcessStage
from pipeline.report import ReportStage
from pipeline.run import last_runs, run_pipeline
from pipeline.store import StoreStage
from pipeline.validate import ValidateStage
from scripts.seed import BARANGAY_NAMES
from tests.base import AppTestCase, add_beneficiary

FIELDS = ["beneficiary_no", "first_name", "middle_name", "last_name", "birth_date",
          "address", "barangay", "contact_number", "is_indigent", "is_frail",
          "has_no_pension", "validated_on"]


def row(**overrides):
    data = {"beneficiary_no": "IMP-001", "first_name": "lola", "middle_name": "m",
            "last_name": "BASA", "birth_date": "1950-05-05", "address": "Purok 1",
            "barangay": "Alpha", "contact_number": "0917 123 4567", "is_indigent": "yes",
            "is_frail": "yes", "has_no_pension": "yes", "validated_on": "2026-01-10",
            "_row": 2}
    data.update(overrides)
    return data


def fresh_context():
    return {"rejected": [], "warnings": [], "summary": {}}


class TestDates(unittest.TestCase):
    def test_formats(self):
        self.assertEqual(parse_any_date("2026-03-04"), date(2026, 3, 4))
        self.assertEqual(parse_any_date("03/04/2026"), date(2026, 3, 4))
        self.assertEqual(parse_any_date("04-03-2026"), date(2026, 3, 4))
        self.assertEqual(parse_any_date("March 4, 2026"), date(2026, 3, 4))

    def test_bad_values(self):
        for bad in ("", None, "31/02/2026", "yesterday"):
            self.assertIsNone(parse_any_date(bad))


class TestAcquire(AppTestCase):
    def write_csv(self, rows, name="in.csv"):
        path = self.data_dir / "raw" / name
        with open(path, "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        return path

    def test_reads_csv_and_numbers_rows(self):
        path = self.write_csv([{k: v for k, v in row().items() if k != "_row"}])
        context = fresh_context()
        records, result = AcquireStage(path).execute(None, context)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["_row"], 2)
        self.assertEqual(result.status, "done")

    def test_reads_json(self):
        path = self.data_dir / "raw" / "in.json"
        path.write_text(json.dumps([{"beneficiary_no": "X-1"}]), encoding="utf-8")
        records, _ = AcquireStage(path).execute(None, fresh_context())
        self.assertEqual(records[0]["beneficiary_no"], "X-1")

    def test_failures_raise_custom_errors(self):
        with self.assertRaises(StageFailed) as info:
            AcquireStage(self.data_dir / "raw" / "missing.csv").execute(None, fresh_context())
        self.assertEqual(info.exception.result.status, "failed")
        bad = self.data_dir / "raw" / "notes.txt"
        bad.write_text("x", encoding="utf-8")
        with self.assertRaises(SourceFormatError):
            AcquireStage(bad).run(None, fresh_context())
        not_a_list = self.data_dir / "raw" / "obj.json"
        not_a_list.write_text('{"a": 1}', encoding="utf-8")
        with self.assertRaises(SourceFormatError):
            AcquireStage(not_a_list).run(None, fresh_context())
        broken = self.data_dir / "raw" / "broken.json"
        broken.write_text("{not json", encoding="utf-8")
        with self.assertRaises(SourceNotFoundError):
            AcquireStage(broken).run(None, fresh_context())


class TestValidate(unittest.TestCase):
    def run_stage(self, rows, stage=None):
        context = fresh_context()
        return (stage or ValidateStage(60)).run(rows, context), context

    def test_positive(self):
        out, context = self.run_stage([row()])
        self.assertEqual(len(out), 1)
        self.assertEqual(context["rejected"], [])

    def test_negative_cases(self):
        today = date.today()
        young = date(today.year - 40, 1, 1).isoformat()
        bad_rows = [row(last_name=""), row(beneficiary_no="a!"), row(birth_date="31/02/1950"),
                    row(birth_date=young), row(is_indigent="maybe"), row(validated_on="soon")]
        out, context = self.run_stage(bad_rows)
        self.assertEqual(out, [])
        self.assertEqual(len(context["rejected"]), len(bad_rows))
        self.assertTrue(all(r["stage"] == "Validate" for r in context["rejected"]))

    def test_age_boundary(self):
        today = date.today()
        try:
            sixty_date = today.replace(year=today.year - 60)          # turned 60 today
        except ValueError:                                            # 29 February
            sixty_date = today.replace(year=today.year - 60, day=28)
        exactly_60 = sixty_date.isoformat()
        almost_60 = (sixty_date + timedelta(days=1)).isoformat()      # turns 60 tomorrow
        out, _ = self.run_stage([row(birth_date=exactly_60)])
        self.assertEqual(len(out), 1)
        out, _ = self.run_stage([row(birth_date=almost_60)])
        self.assertEqual(out, [])

    def test_stops_after_too_many_errors(self):
        stage = ValidateStage(60)
        stage.MAX_REJECTS = 2
        out, context = self.run_stage([row(last_name="") for _ in range(5)], stage)
        self.assertEqual(len(context["rejected"]), 2)
        self.assertTrue(context["warnings"])


class TestClean(unittest.TestCase):
    def test_cleans_and_removes_duplicates(self):
        rows = [row(), row(beneficiary_no=" imp-001 ", _row=3),
                row(beneficiary_no="IMP-002", birth_date="05/05/1950", _row=4)]
        context = fresh_context()
        out = CleanStage().run(rows, context)
        self.assertEqual([r["beneficiary_no"] for r in out], ["IMP-001", "IMP-002"])
        self.assertEqual(out[0]["first_name"], "Lola")
        self.assertEqual(out[0]["last_name"], "Basa")
        self.assertEqual(out[1]["birth_date"], "1950-05-05")
        self.assertEqual(out[0]["is_indigent"], 1)
        self.assertEqual(len(context["rejected"]), 1)
        self.assertIn("more than once", context["rejected"][0]["error"])

    def test_empty_input(self):
        self.assertEqual(CleanStage().run([], fresh_context()), [])


class TestProcessStoreReport(AppTestCase):
    def cleaned(self, **overrides):
        return CleanStage().run([row(**overrides)], fresh_context())

    def test_process_sets_age_eligibility_and_entitlement(self):
        stage = ProcessStage({"Alpha": self.ids["a"]})
        out = stage.run(self.cleaned(), fresh_context())
        self.assertEqual(out[0]["barangay_id"], self.ids["a"])
        self.assertEqual(out[0]["is_eligible"], 1)
        self.assertEqual(out[0]["entitlement_centavos"], 300000)
        out = stage.run(self.cleaned(is_frail="no", beneficiary_no="IMP-9"), fresh_context())
        self.assertEqual((out[0]["is_eligible"], out[0]["entitlement_centavos"]), (0, 0))

    def test_unknown_barangay_is_rejected(self):
        context = fresh_context()
        out = ProcessStage({"Alpha": 1}).run(self.cleaned(barangay="Nowhere"), context)
        self.assertEqual(out, [])
        self.assertIn("not in the system", context["rejected"][0]["error"])

    def test_store_saves_and_rejects_existing_numbers(self):
        processed = ProcessStage({"Alpha": self.ids["a"]}).run(self.cleaned(), fresh_context())
        context = fresh_context()
        stored = StoreStage(60).run(processed, context)
        self.assertEqual(len(stored), 1)
        self.assertIn("id", stored[0])
        again = StoreStage(60).run(
            ProcessStage({"Alpha": self.ids["a"]}).run(self.cleaned(), fresh_context()), context)
        self.assertEqual(again, [])
        self.assertIn("already registered", context["rejected"][0]["error"])

    def test_report_writes_files(self):
        context = fresh_context()
        context["rejected"].append({"row": 5, "stage": "Validate", "error": "x"})
        records = [{"barangay": "Alpha", "is_eligible": 1}]
        out_dir = self.data_dir / "processed"
        ReportStage(out_dir).run(records, context)
        summary = json.loads((out_dir / "last_run_summary.json").read_text())
        self.assertEqual(summary["stored"], 1)
        self.assertEqual(summary["by_barangay"], {"Alpha": 1})
        self.assertTrue((out_dir / "rejected_rows.csv").is_file())


class TestStageClasses(unittest.TestCase):
    def test_every_stage_overrides_run(self):
        for stage in (AcquireStage("x.csv"), ValidateStage(), CleanStage(),
                      ProcessStage({}), StoreStage(), ReportStage("out")):
            self.assertIsInstance(stage, PipelineStage)
            self.assertIsNot(type(stage).run, PipelineStage.run)

    def test_base_run_must_be_overridden(self):
        with self.assertRaises(NotImplementedError):
            PipelineStage().run([], fresh_context())

    def test_execute_counts_runs_and_returns_result(self):
        stage = CleanStage()
        out, result = stage.execute([row()], fresh_context())
        self.assertIsInstance(result, StageResult)
        self.assertEqual((result.records_in, result.records_out), (1, 1))
        self.assertEqual(stage.runs, 1)

    def test_pipeline_error_hierarchy(self):
        self.assertTrue(issubclass(StageFailed, PipelineError))
        self.assertTrue(issubclass(SourceNotFoundError, PipelineError))


class TestRunPipeline(AppTestCase):
    def setUp(self):
        super().setUp()
        db = get_db()
        for name in BARANGAY_NAMES:
            db.execute("INSERT INTO barangays (name) VALUES (?)", (name,))
        db.commit()
        # The sample file has one row whose number is already registered.
        add_beneficiary(f"SC-{date.today().year}-0001", self.ids["a"])
        self.sample = Path(__file__).resolve().parent.parent / "data" / "raw" \
            / "beneficiaries_import_sample.csv"

    def test_sample_file_end_to_end(self):
        run = run_pipeline(self.sample, triggered_by="test")
        self.assertEqual(run["status"], "done")
        self.assertEqual((run["records_in"], run["records_out"], run["rejected"]), (32, 25, 7))
        self.assertEqual([s["name"] for s in run["stages"]],
                         ["Acquire", "Validate", "Clean", "Process", "Store", "Report"])
        stored = get_db().execute(
            "SELECT COUNT(*) FROM beneficiaries WHERE beneficiary_no LIKE 'IMP-%'").fetchone()[0]
        self.assertEqual(stored, 25)
        saved = last_runs(1)[0]
        self.assertEqual(saved["status"], "done")
        self.assertEqual(len(saved["stages"]), 6)

    def test_second_run_rejects_everything_as_registered(self):
        run_pipeline(self.sample)
        second = run_pipeline(self.sample)
        self.assertEqual(second["records_out"], 0)

    def test_missing_file_marks_run_failed(self):
        run = run_pipeline(self.data_dir / "raw" / "nothing.csv")
        self.assertEqual(run["status"], "failed")
        self.assertEqual(run["stages"][0]["status"], "failed")
        self.assertEqual(len(run["stages"]), 1)


if __name__ == "__main__":
    unittest.main()
