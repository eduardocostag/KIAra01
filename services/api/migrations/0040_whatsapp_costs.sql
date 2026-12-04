BEGIN;
-- Official WhatsApp costs: what Meta says each message cost (pricing in the webhook status events) and what Kiara
-- did to avoid a charge (merged messages, follow-ups sent while the free window was open). kiara_api/whatsapp_costs.py.
-- Tenant data: RLS forced, no browser access.

CREATE TABLE IF NOT EXISTS whatsapp_cost_events (
  organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  id bigint GENERATED ALWAYS AS IDENTITY,
  kind text NOT NULL CHECK (kind IN ('message', 'merged', 'window_followup', 'template')),
  message_id text CHECK (message_id IS NULL OR length(message_id) <= 250),
  category text NOT NULL DEFAULT '' CHECK (length(category) <= 40),
  pricing_type text NOT NULL DEFAULT '' CHECK (length(pricing_type) <= 40),
  billable boolean NOT NULL DEFAULT false,
  amount integer NOT NULL DEFAULT 1 CHECK (amount BETWEEN 0 AND 1000),
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (organization_id, id)
);
-- One pricing record per Meta message (Meta repeats it on sent/delivered/read).
CREATE UNIQUE INDEX IF NOT EXISTS whatsapp_cost_events_message_idx ON whatsapp_cost_events (organization_id, message_id)
  WHERE kind = 'message' AND message_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS whatsapp_cost_events_month_idx ON whatsapp_cost_events (organization_id, created_at DESC);

ALTER TABLE whatsapp_cost_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE whatsapp_cost_events FORCE ROW LEVEL SECURITY;
DO $rls$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'whatsapp_cost_events' AND policyname = 'whatsapp_cost_events_tenant_policy') THEN
    CREATE POLICY whatsapp_cost_events_tenant_policy ON whatsapp_cost_events FOR ALL
      USING (organization_id = kiara.current_organization_id()) WITH CHECK (organization_id = kiara.current_organization_id());
  END IF;
END
$rls$;

REVOKE ALL ON whatsapp_cost_events FROM PUBLIC;
DO $browser$
DECLARE browser_role text;
BEGIN
  FOREACH browser_role IN ARRAY ARRAY['anon', 'authenticated'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = browser_role) THEN
      EXECUTE format('REVOKE ALL ON whatsapp_cost_events FROM %I', browser_role);
    END IF;
  END LOOP;
END
$browser$;

DO $worker_access$
DECLARE worker_role text;
BEGIN
  FOREACH worker_role IN ARRAY ARRAY['kiara_app', 'kiara_runtime'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = worker_role) THEN
      EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON whatsapp_cost_events TO %I', worker_role);
    END IF;
  END LOOP;
END
$worker_access$;

COMMIT;
