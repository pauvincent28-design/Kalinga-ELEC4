from models.calculator import PensionCalculator
from pipeline.base import PipelineStage
from validators import age_on, parse_date, today


class ProcessStage(PipelineStage):
    """Stage 4. Apply the pension rules: barangay lookup, age, eligibility, entitlement."""
    name = "Process"

    def __init__(self, barangay_ids, monthly_rate_centavos=100000, months=3):
        super().__init__()
        # dictionary: lower-case barangay name -> database id
        self._barangay_ids = {name.lower(): ident for name, ident in barangay_ids.items()}
        self._calculator = PensionCalculator(monthly_rate_centavos, months)

    def run(self, records, context):
        processed = []
        for item in records:
            barangay_id = self._barangay_ids.get(item["barangay"].lower())
            if barangay_id is None:
                context["rejected"].append({
                    "row": item["_row"], "stage": self.name,
                    "error": f"barangay '{item['barangay']}' is not in the system"})
                continue
            birth = parse_date(item["birth_date"])
            checks = (item["is_indigent"], item["is_frail"], item["has_no_pension"])  # tuple
            item["barangay_id"] = barangay_id
            item["age"] = age_on(birth, today())
            item["is_eligible"] = int(all(checks) and bool(item["validated_on"]))
            item["entitlement_centavos"] = self._calculator.payout_total() if item["is_eligible"] else 0
            processed.append(item)
        return processed
