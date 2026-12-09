BEGIN;
-- What Kiara registered for the business during a WhatsApp conversation (kiara_api/service_actions.py):
-- a booking request, an order or a support ticket, each with a short protocol the customer receives.
-- Which of these Kiara may register is the client's choice in Configurações (sales_profiles.service.actions,
-- niche default when not set). Tenant data (RLS).
CREATE TABLE IF NOT EXISTS service_requests (
  organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
  id uuid NOT NULL DEFAULT gen_random_uuid(),
  protocol text NOT NULL CHECK (protocol ~ '^[A-Z]-[0-9]{4,8}$'),
  kind text NOT NULL CHECK (kind IN ('schedule', 'order', 'ticket')),
  status text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'done', 'cancelled')),
  thread_id uuid,
  consumer_id uuid,
  customer_name text NOT NULL DEFAULT '' CHECK (length(customer_name) <= 160),
  data jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(data) = 'object' AND pg_column_size(data) <= 16384),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (organization_id, id),
  UNIQUE (organization_id, protocol)
);
CREATE INDEX IF NOT EXISTS service_requests_open_idx ON service_requests (organization_id, status, created_at DESC);
CREATE INDEX IF NOT EXISTS service_requests_thread_idx ON service_requests (organization_id, thread_id, created_at DESC);

ALTER TABLE service_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE service_requests FORCE ROW LEVEL SECURITY;
DO $rls$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'service_requests' AND policyname = 'service_requests_tenant_policy') THEN
    CREATE POLICY service_requests_tenant_policy ON service_requests FOR ALL
      USING (organization_id = kiara.current_organization_id()) WITH CHECK (organization_id = kiara.current_organization_id());
  END IF;
END
$rls$;

REVOKE ALL ON service_requests FROM PUBLIC;
DO $browser$
DECLARE browser_role text;
BEGIN
  FOREACH browser_role IN ARRAY ARRAY['anon', 'authenticated'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = browser_role) THEN
      EXECUTE format('REVOKE ALL ON service_requests FROM %I', browser_role);
    END IF;
  END LOOP;
END
$browser$;

DO $worker_access$
DECLARE worker_role text;
BEGIN
  FOREACH worker_role IN ARRAY ARRAY['kiara_app', 'kiara_runtime'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = worker_role) THEN
      EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON service_requests TO %I', worker_role);
    END IF;
  END LOOP;
END
$worker_access$;
COMMIT;
