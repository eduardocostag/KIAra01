BEGIN;
-- Health of each client's official WhatsApp connection (kiara_api/whatsapp_health.py), checked about once an hour:
-- token still accepted by Meta, webhook still subscribed (re-subscribed by Kiara when it fell off), number quality.
-- It is also the worker's cross-tenant index of connected workspaces (like attendance_watch).
--   state: ok | token (Meta refuses the token) | quality (number rated low) | webhook (subscription could not be restored)
--          | unreachable (Meta did not answer; never notified)
--   notified_state: last bad state the client was warned about, so each problem is warned once.
CREATE TABLE IF NOT EXISTS whatsapp_health (
  organization_id uuid NOT NULL PRIMARY KEY REFERENCES organizations(id) ON DELETE CASCADE,
  state text NOT NULL DEFAULT 'ok' CHECK (state IN ('ok', 'token', 'quality', 'webhook', 'unreachable')),
  detail text NOT NULL DEFAULT '',
  quality_rating text NOT NULL DEFAULT '',
  notified_state text,
  checked_at timestamptz NOT NULL DEFAULT '-infinity',
  updated_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE whatsapp_health ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON whatsapp_health FROM PUBLIC;

DO $browser$
DECLARE browser_role text;
BEGIN
  FOREACH browser_role IN ARRAY ARRAY['anon', 'authenticated'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = browser_role) THEN
      EXECUTE format('REVOKE ALL ON whatsapp_health FROM %I', browser_role);
    END IF;
  END LOOP;
END
$browser$;

DO $worker_access$
DECLARE worker_role text;
BEGIN
  FOREACH worker_role IN ARRAY ARRAY['kiara_app', 'kiara_runtime'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = worker_role) THEN
      EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON whatsapp_health TO %I', worker_role);
      IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'whatsapp_health' AND policyname = 'whatsapp_health_' || worker_role) THEN
        EXECUTE format('CREATE POLICY %I ON whatsapp_health FOR ALL TO %I USING (true) WITH CHECK (true)', 'whatsapp_health_' || worker_role, worker_role);
      END IF;
    END IF;
  END LOOP;
END
$worker_access$;

-- Workspaces already connected start in the index (first check on the next tick).
INSERT INTO whatsapp_health(organization_id)
SELECT organization_id FROM integration_credentials WHERE provider = 'whatsapp_cloud' AND is_global = false
ON CONFLICT DO NOTHING;
COMMIT;
