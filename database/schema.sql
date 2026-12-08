-- Senior Citizen Pension Payout Tracker: SQLite schema.
-- Safe to run more than once (every statement uses IF NOT EXISTS).
-- Money is stored as whole centavos (integer) to avoid rounding errors.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS barangays (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT NOT NULL UNIQUE COLLATE NOCASE,
    municipality TEXT NOT NULL DEFAULT '',
    province     TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE COLLATE NOCASE,
    full_name     TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('admin', 'barangay', 'beneficiary')),
    barangay_id   INTEGER REFERENCES barangays(id),
    beneficiary_id INTEGER REFERENCES beneficiaries(id),
    email         TEXT NOT NULL DEFAULT '',
    is_active     INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at    TEXT NOT NULL DEFAULT (datetime('now')),
    -- A barangay official needs a barangay. A senior citizen account needs a record.
    CHECK (role != 'barangay' OR barangay_id IS NOT NULL),
    CHECK (role != 'beneficiary' OR beneficiary_id IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS beneficiaries (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    beneficiary_no TEXT NOT NULL UNIQUE,
    first_name     TEXT NOT NULL,
    middle_name    TEXT NOT NULL DEFAULT '',
    last_name      TEXT NOT NULL,
    birth_date     TEXT NOT NULL,             -- ISO date, YYYY-MM-DD
    address        TEXT NOT NULL,
    barangay_id    INTEGER NOT NULL REFERENCES barangays(id),
    contact_number TEXT NOT NULL DEFAULT '',
    -- Eligibility checklist, confirmed by staff during validation or a home visit.
    is_indigent    INTEGER NOT NULL DEFAULT 0 CHECK (is_indigent IN (0, 1)),
    is_frail       INTEGER NOT NULL DEFAULT 0 CHECK (is_frail IN (0, 1)),
    has_no_pension INTEGER NOT NULL DEFAULT 0 CHECK (has_no_pension IN (0, 1)),
    validated_on   TEXT NOT NULL DEFAULT '',  -- ISO date of the validation
    -- Worked out by the app from the checklist and age; do not set by hand.
    is_eligible    INTEGER NOT NULL DEFAULT 1 CHECK (is_eligible IN (0, 1)),
    is_active      INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    -- Required when the record is inactive. 'Deceased' lets next of kin claim.
    removal_reason TEXT NOT NULL DEFAULT '',
    removal_date   TEXT NOT NULL DEFAULT '',  -- ISO date of removal or of death
    created_at     TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at     TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_beneficiaries_barangay ON beneficiaries(barangay_id);
CREATE INDEX IF NOT EXISTS idx_beneficiaries_name ON beneficiaries(last_name, first_name);

CREATE TABLE IF NOT EXISTS payout_schedules (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    barangay_id     INTEGER NOT NULL REFERENCES barangays(id),
    period_label    TEXT NOT NULL,            -- for example "2026 Q4"
    payout_date     TEXT NOT NULL,            -- ISO date
    monthly_rate_centavos INTEGER NOT NULL DEFAULT 0,
    months_covered  INTEGER NOT NULL DEFAULT 3,
    -- amount_centavos = monthly rate x months covered, set by the app.
    amount_centavos INTEGER NOT NULL CHECK (amount_centavos > 0),
    status          TEXT NOT NULL DEFAULT 'Scheduled'
                    CHECK (status IN ('Scheduled', 'Ongoing', 'Completed', 'Cancelled')),
    created_by      INTEGER REFERENCES users(id),
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    -- One schedule per barangay and payout period.
    UNIQUE (barangay_id, period_label)
);

CREATE TABLE IF NOT EXISTS payout_claims (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    beneficiary_id     INTEGER NOT NULL REFERENCES beneficiaries(id),
    payout_schedule_id INTEGER NOT NULL REFERENCES payout_schedules(id),
    claim_date         TEXT NOT NULL,         -- ISO date
    amount_centavos    INTEGER NOT NULL CHECK (amount_centavos > 0),  -- this schedule only
    recorded_by        INTEGER NOT NULL REFERENCES users(id),
    claimed_by         TEXT NOT NULL DEFAULT 'self'
                       CHECK (claimed_by IN ('self', 'representative', 'next_of_kin')),
    representative_name         TEXT NOT NULL DEFAULT '',
    representative_relationship TEXT NOT NULL DEFAULT '',
    id_presented       TEXT NOT NULL DEFAULT '',   -- ID type only, never the number
    documents_seen     INTEGER NOT NULL DEFAULT 0, -- authorization or death certification
    created_at         TEXT NOT NULL DEFAULT (datetime('now')),
    -- A beneficiary can claim a given schedule only once.
    UNIQUE (beneficiary_id, payout_schedule_id)
);
CREATE INDEX IF NOT EXISTS idx_claims_schedule ON payout_claims(payout_schedule_id);

-- Unclaimed amounts from earlier, completed schedules that were paid together with
-- a later claim. One row per beneficiary and earlier schedule.
CREATE TABLE IF NOT EXISTS claim_carryovers (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    claim_id           INTEGER NOT NULL REFERENCES payout_claims(id) ON DELETE CASCADE,
    beneficiary_id     INTEGER NOT NULL REFERENCES beneficiaries(id),
    payout_schedule_id INTEGER NOT NULL REFERENCES payout_schedules(id),
    amount_centavos    INTEGER NOT NULL CHECK (amount_centavos > 0),
    UNIQUE (beneficiary_id, payout_schedule_id)
);
CREATE INDEX IF NOT EXISTS idx_carryovers_schedule ON claim_carryovers(payout_schedule_id);

-- Append-only record of who changed what. The app has no way to edit or delete it.
CREATE TABLE IF NOT EXISTS audit_log (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    at        TEXT NOT NULL DEFAULT (datetime('now')),   -- UTC
    user_id   INTEGER,   -- no foreign key, so the log outlives deleted accounts
    username  TEXT NOT NULL DEFAULT '',
    action    TEXT NOT NULL,
    entity    TEXT NOT NULL,
    entity_id INTEGER,
    details   TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_audit_entity ON audit_log(entity, at);

-- One row per run of the processing pipeline (see pipeline/run.py).
CREATE TABLE IF NOT EXISTS pipeline_runs (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at   TEXT NOT NULL DEFAULT (datetime('now')),
    source       TEXT NOT NULL,
    triggered_by TEXT NOT NULL DEFAULT '',
    status       TEXT NOT NULL CHECK (status IN ('done', 'failed')),
    records_in   INTEGER NOT NULL DEFAULT 0,
    records_out  INTEGER NOT NULL DEFAULT 0,
    rejected     INTEGER NOT NULL DEFAULT 0,
    seconds      REAL NOT NULL DEFAULT 0,
    stages_json  TEXT NOT NULL DEFAULT '[]'
);
