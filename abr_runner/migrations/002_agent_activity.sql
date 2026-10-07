ALTER TABLE agent_invocations ADD COLUMN robot_ip TEXT;
ALTER TABLE agent_invocations ADD COLUMN chat_id TEXT;
ALTER TABLE agent_invocations ADD COLUMN pid INTEGER;
ALTER TABLE agent_invocations ADD COLUMN detail TEXT;
CREATE INDEX agent_inv_status_idx ON agent_invocations(status, started_at);
INSERT INTO schema_version (version) VALUES (2);
