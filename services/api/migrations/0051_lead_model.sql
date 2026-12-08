BEGIN;
-- Kiara's own lead model (kiara_api/lead_model.py): weights learned from which approached leads replied.
-- Only weights over business traits and counts are stored; no lead, workspace or person is identifiable here.

CREATE TABLE IF NOT EXISTS kiara_models (
  name text PRIMARY KEY CHECK (length(name) BETWEEN 1 AND 60),
  status text NOT NULL CHECK (status IN ('collecting', 'shadow', 'active')),
  weights jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(weights) = 'object'),
  metrics jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(metrics) = 'object'),
  samples integer NOT NULL DEFAULT 0 CHECK (samples >= 0),
  positives integer NOT NULL DEFAULT 0 CHECK (positives >= 0),
  workspaces integer NOT NULL DEFAULT 0 CHECK (workspaces >= 0),
  trained_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE kiara_models ENABLE ROW LEVEL SECURITY;
ALTER TABLE kiara_models FORCE ROW LEVEL SECURITY;
REVOKE ALL ON kiara_models FROM PUBLIC;

DO $browser_access$
DECLARE browser_role text;
BEGIN
  FOREACH browser_role IN ARRAY ARRAY['anon', 'authenticated'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = browser_role) THEN
      EXECUTE format('REVOKE ALL ON kiara_models FROM %I', browser_role);
    END IF;
  END LOOP;
END
$browser_access$;

DO $server_access$
DECLARE server_role text;
BEGIN
  FOREACH server_role IN ARRAY ARRAY['kiara_app', 'kiara_runtime'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = server_role) THEN
      EXECUTE format('GRANT SELECT, INSERT, UPDATE ON kiara_models TO %I', server_role);
      EXECUTE format('DROP POLICY IF EXISTS %I ON kiara_models', 'kiara_models_' || server_role);
      EXECUTE format('CREATE POLICY %I ON kiara_models FOR ALL TO %I USING (true) WITH CHECK (true)', 'kiara_models_' || server_role, server_role);
    END IF;
  END LOOP;
END
$server_access$;
COMMIT;
