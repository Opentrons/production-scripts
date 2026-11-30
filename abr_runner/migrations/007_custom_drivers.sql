-- A driver a person built in the UI (kind=spec) or the custom-driver agent wrote (kind=code).
-- spec/code: the draft being edited. live_spec/live_code: what the runner runs, copied from the
-- draft on approval; NULL until the first approval. script_id: the runner script, set on approval.
CREATE TABLE custom_drivers (
  driver_id    TEXT PRIMARY KEY,
  name         TEXT NOT NULL,
  robot        TEXT NOT NULL,
  robot_ip     TEXT NOT NULL,
  kind         TEXT NOT NULL CHECK (kind IN ('spec', 'code')),
  spec         TEXT,
  code         TEXT,
  live_spec    TEXT,
  live_code    TEXT,
  script_id    TEXT,
  prompt       TEXT,
  brief        TEXT,
  owner_id     TEXT,
  created_by   TEXT NOT NULL,
  created_at   TEXT NOT NULL,
  updated_at   TEXT NOT NULL,
  approved_by  TEXT,
  approved_at  TEXT
);
CREATE INDEX idx_custom_drivers_owner ON custom_drivers(owner_id);
INSERT INTO schema_version (version) VALUES (7);
