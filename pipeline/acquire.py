import csv
import json
from pathlib import Path

from pipeline.base import PipelineStage
from pipeline.errors import SourceFormatError, SourceNotFoundError


class AcquireStage(PipelineStage):
    """Stage 1. Read rows from a CSV or JSON file (file input/output)."""
    name = "Acquire"

    def __init__(self, source):
        super().__init__()
        self._source = Path(source)

    def run(self, records, context):
        path = self._source
        if not path.is_file():
            raise SourceNotFoundError(f"File not found: {path.name}")
        suffix = path.suffix.lower()
        if suffix not in (".csv", ".json"):
            raise SourceFormatError("Only .csv and .json files can be imported.")
        try:
            with open(path, newline="", encoding="utf-8-sig") as handle:
                if suffix == ".csv":
                    rows = list(csv.DictReader(handle))
                else:
                    rows = json.load(handle)
        except (OSError, UnicodeDecodeError, csv.Error, json.JSONDecodeError) as error:
            raise SourceNotFoundError(f"{path.name} could not be read: {error}") from error
        if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
            raise SourceFormatError("The file must hold a list of records.")
        for number, row in enumerate(rows, start=2):     # line 1 is the CSV header
            row["_row"] = number
        context["source"] = path.name
        return rows
