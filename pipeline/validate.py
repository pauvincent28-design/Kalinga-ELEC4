import re

from pipeline.base import PipelineStage
from pipeline.dates import parse_any_date
from pipeline.errors import InvalidValueError, MissingFieldError, PipelineError
from validators import age_on, today

REQUIRED = ("beneficiary_no", "first_name", "last_name", "birth_date", "address", "barangay")
CHECK_FIELDS = ("is_indigent", "is_frail", "has_no_pension")
YES = {"yes", "y", "1", "true"}
NO = {"no", "n", "0", "false", ""}
NUMBER_RE = re.compile(r"^[A-Za-z0-9-]{3,20}$")


class ValidateStage(PipelineStage):
    """Stage 2. Reject rows with missing, wrongly typed or out-of-range values."""
    name = "Validate"
    MAX_REJECTS = 200          # stop checking a clearly broken file

    def __init__(self, min_age=60):
        super().__init__()
        self._min_age = min_age

    def _check_row(self, row):
        for field in REQUIRED:
            if not str(row.get(field) or "").strip():
                raise MissingFieldError(f"{field} is missing")
        if not NUMBER_RE.match(str(row["beneficiary_no"]).strip()):
            raise InvalidValueError("beneficiary_no must be 3 to 20 letters, digits or dashes")
        birth = parse_any_date(row["birth_date"])
        if birth is None:
            raise InvalidValueError(f"birth_date '{row['birth_date']}' is not a valid date")
        age = age_on(birth, today())
        if age < self._min_age:
            raise InvalidValueError(f"age {age} is below the minimum of {self._min_age}")
        if age > 120:
            raise InvalidValueError(f"age {age} is not realistic")
        for field in CHECK_FIELDS:
            if str(row.get(field) or "").strip().lower() not in YES | NO:
                raise InvalidValueError(f"{field} must be yes or no")
        validated = str(row.get("validated_on") or "").strip()
        if validated and parse_any_date(validated) is None:
            raise InvalidValueError(f"validated_on '{validated}' is not a valid date")

    def run(self, records, context):
        valid = []
        for row in records:
            try:
                self._check_row(row)
            except PipelineError as error:
                context["rejected"].append(
                    {"row": row["_row"], "stage": self.name, "error": str(error)})
                if len(context["rejected"]) >= self.MAX_REJECTS:
                    context["warnings"].append(
                        f"Stopped checking after {self.MAX_REJECTS} errors.")
                    break              # the file is too broken to keep checking
                continue
            else:
                valid.append(row)
        return valid
