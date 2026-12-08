# Senior Citizen Pension Payout Tracker

A Flask and SQLite web system that helps MSWDO staff and barangay officials track senior citizen pension beneficiaries, schedule payouts, record claims without duplicates, and find unclaimed pensions. CS-28, ELEC4 (Python), SY 2026-2027.

**Live URL:** not deployed yet. Add your Render address here after deployment (see [Deployment](#deployment)).

## Problem statement, objectives and intended users

**Problem.** Social welfare offices list pension beneficiaries on paper, so missed payouts and duplicate claims are hard to catch.

**Objectives**

- Keep one record per beneficiary, with an eligibility checklist and a validation date.
- Schedule payouts per barangay and compute each amount from a monthly rate and the months covered.
- Record each claim once, with who received it, and block duplicate claims in the code and the database.
- Show who has not claimed, carry unclaimed amounts into the next payout, and print payout reports.
- Process beneficiary files through a validated pipeline, and expose the data through a REST API.

**Intended users**

| User | What they do |
| --- | --- |
| MSWDO staff (admin) | Manage beneficiaries, schedules, claims, barangays, accounts and the pipeline |
| Barangay official | View beneficiaries, schedules, claim status and reports for one barangay (read-only) |
| Senior citizen | Sign in to see their own record and payouts, or use the public status page `/check` |

The system records claims only. It does not transfer money and it is not an official government platform.

## Features

Screenshots go in `docs/screenshots/` (add your own after running the system).

- **Beneficiary records.** Register, edit, search, filter, deactivate with a reason, and delete records that were never paid. Duplicate numbers are blocked.
- **Eligibility checklist.** Indigent, frail or sickly or with a disability, no pension, and a validation date. Eligibility is worked out automatically with the age rule (60 or older).
- **Payout schedules.** Monthly rate times months covered (monthly, every 2 months, quarterly, every 6 months). Warns when the payout date is a weekend or a Philippine holiday (Nager.Date).
- **Claims.** Recorded by the beneficiary, an authorized representative, or next of kin of a deceased beneficiary, with the ID type shown. One claim per beneficiary per schedule.
- **Carry-over.** Amounts left unclaimed on a completed payout are added to the beneficiary's next claim.
- **Reports and dashboard.** Claimed, paid later and unclaimed counts and amounts, by barangay and by payout period. Printable payout sheet with a signature column.
- **Pipeline.** Six-stage import of beneficiary CSV or JSON files, with a Pipeline page showing every stage and every rejected row.
- **REST API** under `/api`, an **audit log**, a **senior citizen status page**, barangay import from PSGC, and optional email notices to officials.
- Interface uses the KALINGA logo's navy and gold with black text on light surfaces, and is fully responsive from small phones to desktop (see [Design](#design)), with print styles.

## Design

- **Palette.** Navy `#003B7A` and gold `#FFB900` from the KALINGA logo, black text, and light surfaces. Red remains reserved for errors and destructive actions. Status badges always pair a color with an icon and a word.
- **Layout.** The KALINGA logo and product name sit at the top of a navy sidebar with gold active-page accents, grouped into Records and System. Sign-out stays fixed below the scrollable navigation. Architecture and AI comparison links sit at the bottom right of the sign-in page. Main pages use neutral cards, and sign-in has a split-screen automatically rotating photo carousel. The provided KALINGA logo is a project identity and is not an official government seal.
- **Responsive behavior.** Desktop (1100 px and wider) shows the sidebar. Tablets and phones use a slide-in menu with a close button, a dimmed backdrop, the Escape key and focus trapping. At 900 px and below, tables turn into cards (two per row on tablets, one on phones). Forms and filters stack, buttons grow to full width on phones, and tap targets are at least 44 px.
- **Appearance.** All roles use light page backgrounds and black text; the layout does not switch to a dark theme based on device settings.
- **Checked in a real browser.** Every main page was tested at 12 widths from 320 px to 1440 px for the admin, barangay official and senior citizen roles, with no sideways scrolling and no tap target below 44 px.

## Tech stack

| Part | Choice |
| --- | --- |
| Language and runtime | Python 3.11 or newer (developed and tested on 3.12) |
| Framework | Flask 3.1 |
| Database | SQLite (built into Python) |
| Frontend | Jinja2 templates, hand-written CSS and JavaScript, Lucide icons (inline SVG), Mermaid from a CDN on the Pipeline page |
| Testing | `unittest` (Python standard library), external APIs mocked |
| Hosting | Render (see Deployment) |

**Installed Python modules** (from `pip freeze`, the same as `requirements.txt`):

| Module | Version | Why |
| --- | --- | --- |
| Flask | 3.1.3 | Web framework |
| Werkzeug, Jinja2, click, itsdangerous, blinker, MarkupSafe | 3.1.9, 3.1.6, 8.5.1, 2.2.0, 1.9.0, 3.0.4 | Installed with Flask |
| requests | 2.34.2 | Calls to the external APIs |
| certifi, charset-normalizer, idna, urllib3 | 2026.11.20, 3.5.3, 3.20, 2.8.0 | Installed with requests |
| gunicorn | 27.0.1 | Production server on Render |

## System architecture

Open the architecture page at `/architecture` in the running system, or open [`docs/architecture.html`](docs/architecture.html) in a browser.

```mermaid
flowchart TB
  U["Users: admin, barangay official, senior citizen"] -->|HTTPS| W["Flask app: web routes and REST API"]
  W --> M["Models and calculator"]
  W --> S["Services: holidays, PSGC, email"]
  W --> P["Pipeline: six stages"]
  M --> D[("SQLite")]
  P --> D
  P --> F["data/raw and data/processed files"]
  S -->|HTTPS| X1["Nager.Date"]
  S -->|HTTPS| X2["PSGC API"]
  S -->|HTTPS| X3["Resend email"]
```

## Pipeline

Full description: [`docs/pipeline.md`](docs/pipeline.md). The Pipeline page in the system shows the last run for every stage.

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

| Stage | Input | Output |
| --- | --- | --- |
| 1. Acquire (`pipeline/acquire.py`) | A `.csv` or `.json` file | Raw rows |
| 2. Validate (`validate.py`) | Raw rows | Valid rows. Rejects missing fields, bad dates, age below 60, bad yes/no values |
| 3. Clean (`clean.py`) | Valid rows | Trimmed, title-cased rows with ISO dates and no duplicates |
| 4. Process (`process.py`) | Clean rows | Rows with barangay id, age, eligibility and entitlement |
| 5. Store (`store.py`) | Processed rows | New beneficiaries in SQLite |
| 6. Report (`report.py`) | Saved records | `data/processed/last_run_summary.json` and `rejected_rows.csv` |

Run it: `python -m pipeline.run` (uses `data/raw/beneficiaries_import_sample.csv`) or `python -m pipeline.run path/to/file.csv`.

## Course topics map

| Topic | Where it is used |
| --- | --- |
| Basic elements, input and output | Form and CSV input in `routes/*.py` and `pipeline/acquire.py`; command-line input in `pipeline/run.py: main` |
| Arithmetic operators (`+ - * / // % **`) | `models/calculator.py: PensionCalculator` (`quarter_of` uses `//`, `months_until_next_quarter` uses `%`, `CENTAVOS_PER_PESO = 10 ** 2`, `average_per_person` uses `/`), `validators.py: age_on` |
| Strings and string methods | `validators.py: clean`, `pipeline/clean.py: CleanStage.run` (`title`, `upper`, `split`, `join`) |
| Selection (`if`, `elif`, `else`) | `models/payout.py: PayoutClaim.record` (claim rules) |
| Loops, `break`, `continue` | `pipeline/validate.py: ValidateStage.run`, `pipeline/dates.py: parse_any_date`, `services/holidays.py: check_payout_date` (`while`) |
| Lists | Roster and search results in `models/payout.py: PayoutClaim.roster`, `models/beneficiary.py: search` |
| Tuples | `pipeline/process.py: ProcessStage.run` (`checks`), `models/payout.py: MONTH_OPTIONS`, `CLAIMANTS` |
| Dictionaries | `models/beneficiary.py: stats`, `models/payout.py: PayoutSchedule.summarize`, `pipeline/process.py` (barangay name to id) |
| Sets | `pipeline/clean.py: CleanStage.run` (`seen`), `services/holidays.py: check_payout_date` (`blocked`), `services/psgc.py: get_barangays` |
| Functions and modules | Packages `models/`, `routes/`, `services/`, `pipeline/`, `scripts/`; helpers in `validators.py`, `utils.py` |
| Recursion (one justified use) | `services/psgc.py: flatten_names`. The PSGC place tree has no fixed depth, so the function calls itself for each child level |
| Exception handling | Custom errors in `pipeline/errors.py`, `models/__init__.py` (`ValidationError`), `services/*.py` (`*ServiceError`); `try / except / else / finally` in `pipeline/base.py: PipelineStage.execute` and `pipeline/store.py` |
| File input and output | Read CSV and JSON in `pipeline/acquire.py`; write JSON and CSV in `pipeline/report.py`; `.env` reader in `config.py: load_env_file`; log file in `pipeline/run.py` |
| Classes and objects | `models/*.py` (`Record`, `Beneficiary`, `PayoutSchedule`, `PayoutClaim`, `User`, `Barangay`), `models/calculator.py`, `services/cache.py`, `services/email.py` |
| Access modifiers | `services/cache.py: TTLCache` (`_ttl`, `__store`), `pipeline/base.py: PipelineStage` (`_logger`, `__runs`), `models/calculator.py` (`_monthly`, `__check_inputs`), `services/email.py: EmailService` (`__api_key`, `_sender`) |
| Inheritance and polymorphism | `pipeline/base.py: PipelineStage` is extended by six stage classes that each override `run()`; `models/__init__.py: Record` is extended by every model |
| Git and GitHub | Your group's repository (branches, pull requests, commits per member) |

## RESTful API

Base path `/api`. Sign in first with `POST /api/auth/login`; the response sets a session cookie that the REST client keeps. Bodies and responses are JSON. Money is in whole centavos. Every error has the same shape: `{"error": "message"}`, plus `"fields": {...}` for invalid input. Status codes: 200 OK, 201 created, 204 deleted, 400 invalid input, 401 not signed in, 403 wrong role or barangay, 404 not found, 409 conflict (duplicate or in use), 502 external service down.

Roles: **any** = any signed-in account, **staff** = admin or barangay official (officials only see their own barangay), **admin** = MSWDO staff only.

| Method | Path | Description | Request body | Sample response | Role |
| --- | --- | --- | --- | --- | --- |
| POST | `/api/auth/login` | Sign in | `{"username":"admin01","password":"..."}` | `200 {"id":1,"username":"admin01","role":"admin"}` | public |
| POST | `/api/auth/logout` | Sign out | none | `204` | any |
| GET | `/api/me` | Current account | none | `200 {"id":1,"role":"admin",...}` | any |
| GET | `/api/beneficiaries` | List, with `q`, `barangay`, `eligibility`, `status`, `page`, `per_page` | none | `200 {"items":[...],"total":265,"page":1,"pages":18}` | staff |
| GET | `/api/beneficiaries/<id>` | One beneficiary | none | `200 {"id":1,"beneficiary_no":"SC-2026-0001",...}` | staff |
| POST | `/api/beneficiaries` | Register | `{"beneficiary_no":"SC-7001","first_name":"Lola","last_name":"Basa","birth_date":"1950-05-05","address":"Purok 3","barangay_id":1,"is_indigent":true,"is_frail":true,"has_no_pension":true,"validated_on":"2026-01-10"}` | `201 {"id":266,"is_eligible":true,...}` or `400`/`409` | admin |
| PUT | `/api/beneficiaries/<id>` | Update (send only changed fields) | `{"address":"New street"}` | `200 {...}` | admin |
| DELETE | `/api/beneficiaries/<id>` | Delete if never paid | none | `204`, or `409 {"error":"This beneficiary has payout claims on record..."}` | admin |
| GET | `/api/barangays` | List barangays | none | `200 {"items":[{"id":1,"name":"Poblacion Uno",...}]}` | staff |
| POST | `/api/barangays` | Add | `{"name":"Charlie","municipality":"","province":""}` | `201 {"id":21,"name":"Charlie",...}` | admin |
| PUT | `/api/barangays/<id>` | Update | `{"name":"Delta"}` | `200 {...}` | admin |
| DELETE | `/api/barangays/<id>` | Delete if unused | none | `204` or `409` | admin |
| GET | `/api/payouts` | List schedules (`barangay`, `status`) | none | `200 {"items":[{"id":1,"amount_centavos":300000,...}]}` | staff |
| GET | `/api/payouts/<id>` | One schedule with counts | none | `200 {"claimed_count":9,"unclaimed_count":1,...}` | staff |
| GET | `/api/payouts/<id>/roster` | Beneficiaries for a schedule (`view`, `q`) | none | `200 {"schedule":{...},"items":[{"claimed":false,"amount_due_centavos":600000,...}]}` | staff |
| POST | `/api/payouts` | Create schedule | `{"barangay_id":1,"period_label":"2027 Q1","payout_date":"2027-03-01","monthly_rate":"1000.00","months_covered":3}` | `201 {"amount_centavos":300000,...}` | admin |
| PUT | `/api/payouts/<id>` | Update schedule | `{"months_covered":6}` | `200 {"amount_centavos":600000,...}` | admin |
| DELETE | `/api/payouts/<id>` | Delete if no claims | none | `204` or `409` | admin |
| POST | `/api/payouts/<id>/claims` | Record a claim | `{"beneficiary_id":3,"claim_date":"2026-11-20","claimed_by":"self","id_presented":"PhilSys ID","confirm":true}` | `201 {"id":178,"total_centavos":600000,"carried_over_centavos":300000,...}` or `409` | admin |
| DELETE | `/api/claims/<id>` | Remove a claim | none | `204` | admin |
| GET | `/api/reports/summary` | Totals and totals by barangay | none | `200 {"totals":{"claimed_count":...},"by_barangay":[...]}` | staff |
| GET | `/api/holidays/<year>` | Philippine holidays (Nager.Date) | none | `200 {"year":2026,"items":[{"date":"2026-12-25","name":"Pasko"}]}` or `502` | staff |
| GET | `/api/pipeline/runs` | Last 10 pipeline runs | none | `200 {"items":[{"status":"done","stages":[...]}]}` | admin |
| POST | `/api/pipeline/run` | Run the pipeline on a file in `data/raw` | `{"source":"beneficiaries_import_sample.csv"}` | `201 {"status":"done","records_out":25,"rejected":7,...}` | admin |
| GET | `/api/my` | Own record and payouts | none | `200 {"beneficiary":{...},"payouts":[...]}` | senior citizen |

The JSON API relies on `SameSite=Lax` session cookies instead of form tokens, so a page on another site cannot make a signed-in browser change data.

## External APIs

| API | Link | Purpose | Key |
| --- | --- | --- | --- |
| Nager.Date | https://date.nager.at/API | Warn when a payout date is a weekend or a Philippine public holiday (`services/holidays.py`) | No. The v3 endpoints are announced to end on 31 January 2027, so change `NAGER_API_BASE` if needed |
| PSGC (Philippine Statistics Authority data) | https://psgc.gitlab.io/api | Import barangay names by province and municipality (`services/psgc.py`) | No. Confirm the endpoint paths on the live site and change `PSGC_API_BASE` if the address moves |
| Resend email | https://resend.com/docs | Email payout notices to barangay officials (`services/email.py`) | Yes (`RESEND_API_KEY`, free tier). Inactive until a key is set |

No payment provider is used because the system never handles money. The external APIs were tested with mocked responses. Call each one once on the live site before the presentation.

## Installation and run

```bash
# 1. Virtual environment
py -m venv .venv                 # Windows
.venv\Scripts\activate           # Windows
python3 -m venv .venv            # macOS or Linux
source .venv/bin/activate        # macOS or Linux

# 2. Install and confirm the modules
pip install -r requirements.txt
pip list

# 3. Run the unit tests (all must pass)
python -m unittest discover -s tests -v

# 4. Load sample data (creates database/pension_tracker.db)
python -m scripts.seed

# 5. Start the server
python app.py                    # or: flask --app app run --debug
```

Open http://127.0.0.1:5000. This system needs the Flask server, so `python -m http.server` is not used. Run the pipeline from the command line with `python -m pipeline.run`. Generate the architecture file with `python -m scripts.build_docs`.

Python 3.11 or newer is required. `gunicorn` installs on Windows but only runs on Linux or macOS, so use `python app.py` locally.

## Environment variables

Copy `.env.example` to `.env`. Never commit `.env`.

| Variable | Purpose |
| --- | --- |
| `SECRET_KEY` | Signs session cookies. Use a long random value |
| `DATABASE_PATH` | SQLite file, default `database/pension_tracker.db` |
| `FLASK_DEBUG` | `1` only on your own computer |
| `SESSION_COOKIE_SECURE` | `1` when served over HTTPS |
| `BOOTSTRAP_ADMIN_PASSWORD` | Creates account `admin01` on first start when the database is empty (hosted sites) |
| `LOAD_DEMO_DATA` | `1` also loads the sample data on first start |
| `BOOTSTRAP_BARANGAY_PASSWORD`, `BOOTSTRAP_SENIOR_PASSWORD` | Passwords for the sample officials and senior citizens |
| `TRUST_PROXY` | `1` behind Render's proxy, so the real IP is used for rate limits |
| `SEED_ADMIN_PASSWORD`, `SEED_BARANGAY_PASSWORD`, `SEED_SENIOR_PASSWORD` | Passwords used by `python -m scripts.seed` |
| `NAGER_API_BASE`, `PSGC_API_BASE` | Base URLs of the external APIs |
| `RESEND_API_KEY`, `EMAIL_FROM` | Email notices (optional) |

## Database setup and sample data

Tables are created from `database/schema.sql` when the app starts. If you used an earlier database file, run `python -m scripts.seed --reset` to rebuild it.

```mermaid
erDiagram
  barangays ||--o{ beneficiaries : has
  barangays ||--o{ payout_schedules : has
  barangays ||--o{ users : "assigned to"
  beneficiaries ||--o{ payout_claims : receives
  beneficiaries ||--o| users : "own account"
  payout_schedules ||--o{ payout_claims : "paid on"
  payout_claims ||--o{ claim_carryovers : includes
  payout_schedules ||--o{ claim_carryovers : "settled by"
  users ||--o{ payout_claims : records
```

Other tables: `audit_log` (append-only change history) and `pipeline_runs` (one row per pipeline run).

Load the sample data with `python -m scripts.seed` (add `--reset` to start over, `--empty` for one admin account only). All names, numbers and emails are made up, and every password is stored as a hash.

| User role | Sample accounts | Test login (test accounts only) |
| --- | --- | --- |
| Admin / MSWDO staff | 20 | `admin01` to `admin20`, password `Admin@12345` |
| Barangay official | 20 | `barangay01` to `barangay20`, password `Barangay@12345` |
| Senior citizen | 20 | `sc-2026-0001`, `sc-2026-0013` and so on (beneficiary number in lower case), password `Senior@12345` |

| Table | Sample records |
| --- | --- |
| barangays | 20 |
| beneficiaries | 265 (240 seeded plus 25 imported by the pipeline) |
| payout_schedules | 40 |
| payout_claims | 177 (including a representative claim and a claim with carry-over) |
| claim_carryovers | 1 |
| pipeline_runs | 1 |

The sample CSV with 32 rows is `data/raw/beneficiaries_import_sample.csv`. Change the passwords before using the system for anything real.

## Testing

```bash
python -m unittest discover -s tests -v
```

120 tests cover validators, the calculator, models, claim rules, carry-over, representative and next-of-kin claims, every pipeline stage (including negative and boundary cases), the full pipeline run, web pages and roles, the REST API (status codes and error format), the mocked external APIs (success, failure and cache), bootstrap and the sample-data minimums. The latest output is saved in [`docs/test-results.txt`](docs/test-results.txt). Add a screenshot of your own test run to `docs/screenshots/`.

## Deployment

Platform: Render (free web service). Steps and free-tier limits are in [`DEPLOY_RENDER.md`](DEPLOY_RENDER.md).

- Build command `pip install -r requirements.txt`. Start command `gunicorn --workers 1 --threads 4 --bind 0.0.0.0:$PORT "app:create_app()"`. The app uses a factory, so the command is not `gunicorn app:app`.
- Add the variables from `.env.example`. The `render.yaml` Blueprint lists them.
- Free-tier limits to check: the free plan has no persistent disk, so the SQLite file is erased on every restart (the sample data is rebuilt from `LOAD_DEMO_DATA=1`), and the service sleeps when idle. Use `render.paid.yaml` for a persistent disk.
- After deploying, test a claim, the pipeline upload and one external API call on the live URL, then write the results here.

## AI Slop vs. engineered comparison

The before-and-after screenshots are in `static/compare/` and appear on the `/compare` page. The page compares the first-draft screenshots with the engineered version across the dashboard and sign-in page. See [`docs/ai-slop-comparison.md`](docs/ai-slop-comparison.md) for the comparison process.

## AI usage disclosure

The code, tests and documents in this version were drafted with Claude (Anthropic), then run and tested. The unit tests were executed, and the external APIs were tested only with mocks. Replace this paragraph with the tools your group actually used, what each was used for, and what your members reviewed or changed. Every member must be able to explain any part of the code without AI help.

## Image references

The login carousel images are stored in `static/images/`. Source references:

- [shutterstock_2313618561.jpg](https://share.google/ILTx5nWTm4RopFPhA)
- [100yearsoldget100thousand.jpg](https://share.google/RQ7MGEeqhg6Sg6YSK)
- [senior-citizen-benefits-1200x800-1.jpg](https://share.google/5njveTbtCHVCx9Gal)

The KALINGA logo image is `static/images/kalinga-logo.png` (provided by the project team).

## Contributors

| Name | GitHub username | Role |
| --- | --- | --- |
| Paul Vincent Pavo | | Leader |
| Marie Anthonette Rodrigueza | | Member |
| Mariel Viray | | Member |
