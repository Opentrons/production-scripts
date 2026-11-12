-- owner_id: the users.id (orchestrator.db) that sees and edits the automation. NULL until the
-- first account registers and claims it. The scheduler fires every enabled automation regardless.
ALTER TABLE automations ADD COLUMN owner_id TEXT;
CREATE INDEX idx_automations_owner ON automations(owner_id);
INSERT INTO schema_version (version) VALUES (6);
