BEGIN;
 
CREATE TABLE IF NOT EXISTS habit (
    habit_id    INTEGER PRIMARY KEY,
    parent_id   INTEGER REFERENCES habit (habit_id),
    name        TEXT NOT NULL COLLATE NOCASE -- 'fitness' = 'Fitness'
    -- description TEXT,
    -- archived_at TEXT                     -- NULL = active
) STRICT;
 
-- One name per parent. COALESCE works around NULLs counting as distinct,
-- so two top-level habits can't share a name either (ids start at 1).
CREATE UNIQUE INDEX IF NOT EXISTS ux_habit_parent_name
    ON habit (COALESCE(parent_id, 0), name);
-- coalesce returns first argument that isn't NULL
-- so it turns the NULL into 0; if two 'fitness' -> duplicate gets rejected
 
CREATE TABLE IF NOT EXISTS metric (
    metric_id   INTEGER PRIMARY KEY,
    habit_id    INTEGER NOT NULL REFERENCES habit (habit_id),
    name        TEXT NOT NULL COLLATE NOCASE,
    -- description TEXT,
    type        TEXT NOT NULL CHECK (type IN ('number', 'text', 'bool')),
    unit        TEXT,                    -- e.g. 'kg', 'min'; NULL for text
    -- archived_at TEXT,                    -- "removed" metrics keep their history
    UNIQUE (habit_id, name)
) STRICT;
 
-- UTC, ISO 8601: 2026-11-07T21:51:00Z
-- IS, not =: an invalid date makes strftime return NULL, and
-- "x = NULL" is NULL, which a CHECK treats as passing.
-- occured_at is user-set (e.g., logging something you did earlier that day)
-- logged_at is automatic logging for bookkeeping
CREATE TABLE IF NOT EXISTS instance (
    instance_id INTEGER PRIMARY KEY,
    habit_id    INTEGER NOT NULL REFERENCES habit (habit_id),
    logged_at TEXT NOT NULL 
        DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
        CHECK (logged_at IS strftime('%Y-%m-%dT%H:%M:%SZ', logged_at)),
    occurred_at TEXT NOT NULL 
        CHECK (occurred_at IS strftime('%Y-%m-%dT%H:%M:%SZ', occurred_at)),
    note        TEXT
) STRICT;

CREATE TABLE IF NOT EXISTS instance_value (
    instance_id INTEGER NOT NULL REFERENCES instance (instance_id) ON DELETE CASCADE,
    metric_id   INTEGER NOT NULL REFERENCES metric (metric_id),
    value_num   REAL,                    -- 'number' metrics; 'bool' as 0/1
    value_text  TEXT,                    -- 'text' metrics e.g. book title
    PRIMARY KEY (instance_id, metric_id),
    CHECK ((value_num IS NULL) != (value_text IS NULL))   -- exactly one is set
) STRICT;
 

-- Indexes: hidden sorted copies of these columns, so lookups binary-search instead of scanning every row.
-- Foreign key columns aren't indexed automatically (primary keys and UNIQUE are); walking UP the tree
-- uses the primary key, walking DOWN uses ix_habit_parent. Check usage with EXPLAIN QUERY PLAN.
CREATE INDEX IF NOT EXISTS ix_habit_parent        ON habit (parent_id);
CREATE INDEX IF NOT EXISTS ix_instance_habit_time ON instance (habit_id, occurred_at);
CREATE INDEX IF NOT EXISTS ix_value_metric        ON instance_value (metric_id);
 
COMMIT;