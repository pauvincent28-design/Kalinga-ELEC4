from models import ValidationError
from models.beneficiary import Beneficiary
from pipeline.base import PipelineStage


class StoreStage(PipelineStage):
    """Stage 6. Save the processed beneficiaries to the database."""
    name = "Store"

    def __init__(self, min_age=60):
        super().__init__()
        self._min_age = min_age

    def run(self, records, context):
        stored = []
        for item in records:
            form = {key: (str(value) if not isinstance(value, str) else value)
                    for key, value in item.items() if not key.startswith("_")}
            form["barangay_id"] = str(item["barangay_id"])
            form["is_active"] = "1"
            try:
                new_id = Beneficiary.create(form, self._min_age)
            except ValidationError as error:
                context["rejected"].append({
                    "row": item["_row"], "stage": self.name,
                    "error": "; ".join(error.errors.values())})
            else:
                item["id"] = new_id
                stored.append(item)
        return stored
