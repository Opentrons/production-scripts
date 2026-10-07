PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE schema_version (version INTEGER PRIMARY KEY);

CREATE TABLE scripts (
  script_id        TEXT PRIMARY KEY,
  display_name     TEXT NOT NULL,
  command          TEXT NOT NULL,
  workdir          TEXT NOT NULL,
  params_schema    TEXT NOT NULL,
  default_params   TEXT NOT NULL DEFAULT '{}',
  timeout_s        INTEGER NOT NULL,
  metrics_adapter  TEXT,
  tags             TEXT NOT NULL DEFAULT '[]',
  enabled          INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE schedules (
  schedule_id      TEXT PRIMARY KEY,
  script_id        TEXT NOT NULL REFERENCES scripts(script_id),
  params           TEXT NOT NULL DEFAULT '{}',
  cron             TEXT,
  interval_s       INTEGER,
  enabled          INTEGER NOT NULL DEFAULT 1,
  last_enqueued_at TEXT
);

CREATE TABLE runs (
  run_id           TEXT PRIMARY KEY,
  script_id        TEXT NOT NULL REFERENCES scripts(script_id),
  params           TEXT NOT NULL,
  status           TEXT NOT NULL CHECK (status IN
                     ('queued','running','succeeded','failed','timed_out','cancelled','crashed')),
  priority         INTEGER NOT NULL DEFAULT 100,
  requested_by     TEXT NOT NULL,
  request_reason   TEXT,
  schedule_id      TEXT REFERENCES schedules(schedule_id),
  attempt          INTEGER NOT NULL DEFAULT 1,
  parent_run_id    TEXT REFERENCES runs(run_id),
  cancel_requested INTEGER NOT NULL DEFAULT 0,
  created_at       TEXT NOT NULL,
  started_at       TEXT,
  finished_at      TEXT,
  pid              INTEGER,
  exit_code        INTEGER,
  run_dir          TEXT,
  log_paths        TEXT NOT NULL DEFAULT '[]',
  summary_path     TEXT,
  error_signature  TEXT,
  error_excerpt    TEXT
);
CREATE INDEX runs_status_idx ON runs(status, priority, created_at);
CREATE INDEX runs_script_idx ON runs(script_id, created_at);
CREATE INDEX runs_errsig_idx ON runs(error_signature);

CREATE TABLE run_metrics (
  run_id  TEXT NOT NULL REFERENCES runs(run_id),
  name    TEXT NOT NULL,
  value   REAL NOT NULL,
  unit    TEXT,
  PRIMARY KEY (run_id, name)
);

CREATE TABLE run_events (
  id       INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id   TEXT NOT NULL REFERENCES runs(run_id),
  ts       TEXT NOT NULL,
  type     TEXT NOT NULL,
  payload  TEXT
);

CREATE TABLE agent_invocations (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id     TEXT REFERENCES runs(run_id),
  agent      TEXT NOT NULL,
  trigger    TEXT NOT NULL,
  status     TEXT NOT NULL,
  started_at TEXT NOT NULL,
  finished_at TEXT,
  output_ref TEXT
);

CREATE TABLE tickets (
  jira_key         TEXT PRIMARY KEY,
  error_signature  TEXT NOT NULL,
  first_run_id     TEXT NOT NULL REFERENCES runs(run_id),
  last_seen_run_id TEXT NOT NULL REFERENCES runs(run_id),
  occurrences      INTEGER NOT NULL DEFAULT 1,
  created_at       TEXT NOT NULL
);
CREATE INDEX tickets_sig_idx ON tickets(error_signature);
