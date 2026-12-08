from pipeline.base import PipelineStage
from pipeline.dates import parse_any_date
from pipeline.validate import YES


def _flag(value):
    return 1 if str(value or "").strip().lower() in YES else 0


class CleanStage(PipelineStage):
    """Stage 3. Trim text, unify dates and remove duplicates (using a set)."""
    name = "Clean"

    def run(self, records, context):
        seen = set()                     # beneficiary numbers already kept
        cleaned = []
        for row in records:
            number = " ".join(str(row["beneficiary_no"]).split()).upper()
            if number in seen:
                context["rejected"].append({
                    "row": row["_row"], "stage": self.name,
                    "error": f"{number} appears more than once in the file"})
                continue
            seen.add(number)
            validated = parse_any_date(row.get("validated_on"))
            cleaned.append({
                "_row": row["_row"],
                "beneficiary_no": number,
                "first_name": " ".join(str(row["first_name"]).split()).title(),
                "middle_name": " ".join(str(row.get("middle_name") or "").split()).title(),
                "last_name": " ".join(str(row["last_name"]).split()).title(),
                "birth_date": parse_any_date(row["birth_date"]).isoformat(),
                "address": " ".join(str(row["address"]).split()),
                "barangay": " ".join(str(row["barangay"]).split()),
                "contact_number": "".join(
                    ch for ch in str(row.get("contact_number") or "") if ch.isdigit() or ch in "+-() "),
                "is_indigent": _flag(row.get("is_indigent")),
                "is_frail": _flag(row.get("is_frail")),
                "has_no_pension": _flag(row.get("has_no_pension")),
                "validated_on": validated.isoformat() if validated else "",
            })
        return cleaned
