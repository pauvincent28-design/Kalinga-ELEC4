# Processing pipeline

Beneficiary files (CSV or JSON) go through six stages. Each stage is a class in `pipeline/` that
extends `PipelineStage` and overrides `run()`. Rows that fail a stage are set aside with the
reason and the rest move on. Run it with `python -m pipeline.run` or from the **Pipeline** page.

```mermaid
flowchart LR
  A["Acquire<br>CSV or JSON file"] --> B["Validate"]
  B -->|valid| C["Clean"]
  B -->|invalid| X["Rejected rows log"]
  C -->|duplicate| X
  C --> D["Process<br>barangay, age, eligibility"]
  D -->|unknown barangay| X
  D --> E[("Store<br>SQLite")]
  E -->|already registered| X
  E --> F["Report<br>JSON and CSV files"]
  F --> G["REST API and Pipeline page"]
```

| Stage | File | Input | What it does | Output |
| --- | --- | --- | --- | --- |
| 1. Acquire | `pipeline/acquire.py` | A `.csv` or `.json` path | Reads the file, numbers each row by file line | List of raw rows |
| 2. Validate | `pipeline/validate.py` | Raw rows | Rejects missing fields, bad number format, bad dates, age below 60 or above 120, yes/no fields that are not yes or no | Valid rows |
| 3. Clean | `pipeline/clean.py` | Valid rows | Trims spaces, title-cases names, converts dates to YYYY-MM-DD, turns yes/no into 1/0, removes duplicate beneficiary numbers with a set | Clean rows |
| 4. Process | `pipeline/process.py` | Clean rows | Looks up the barangay id, works out age, sets eligibility from the checklist, computes the entitlement with `PensionCalculator` | Processed rows |
| 5. Store | `pipeline/store.py` | Processed rows | Saves new beneficiaries; numbers that already exist are rejected | Saved records |
| 6. Report | `pipeline/report.py` | Saved records | Writes `data/processed/last_run_summary.json` and `rejected_rows.csv` | Same records |

Each run is logged to `data/processed/pipeline.log` and saved in the `pipeline_runs` table with the records in and out,
rejected rows, run time and a status for every stage. The machine-learning stage is not used in this case study.

## Input columns

`beneficiary_no, first_name, middle_name, last_name, birth_date, address, barangay, contact_number,
is_indigent, is_frail, has_no_pension, validated_on`

Dates may be `YYYY-MM-DD`, `MM/DD/YYYY`, `DD-MM-YYYY` or `March 4, 2026`. The three checklist columns take yes or no.
The sample file `data/raw/beneficiaries_import_sample.csv` has 32 rows. Eight are deliberately wrong so the rejections can be shown.
