BEGIN;
-- Anúncios as one place for paid traffic (kiara_api/marketing_meta_ads.py, ads_playbook.py).
--   marketing_meta_ads.frequency: how many times, on average, the same person saw the ad (creative fatigue).
--   marketing_meta_ads.month_spend_cents / month_key: what the ad spent in the current calendar month (the monthly budget).
--   marketing_ads_events: what Kiara did with the ads and why (created, paused, leads that arrived), shown to the owner.

ALTER TABLE marketing_meta_ads
  ADD COLUMN IF NOT EXISTS frequency numeric(6, 2) NOT NULL DEFAULT 0 CHECK (frequency >= 0),
  ADD COLUMN IF NOT EXISTS month_spend_cents bigint NOT NULL DEFAULT 0 CHECK (month_spend_cents >= 0),
  ADD COLUMN IF NOT EXISTS month_key text NOT NULL DEFAULT '' CHECK (month_key ~ '^([0-9]{4}-[0-9]{2})?$');

CREATE TABLE IF NOT EXISTS marketing_ads_events (
  organization_id uuid NOT NULL,
  id uuid NOT NULL DEFAULT gen_random_uuid(),
  client_id uuid NOT NULL,
  ad_id uuid,
  kind text NOT NULL CHECK (kind IN ('created', 'live', 'paused', 'resumed', 'failed', 'leads', 'suggested', 'finished')),
  title text NOT NULL CHECK (length(title) <= 300),
  detail text NOT NULL DEFAULT '' CHECK (length(detail) <= 500),
  by_kiara boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (organization_id, id),
  FOREIGN KEY (organization_id, client_id) REFERENCES marketing_clients (organization_id, id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS marketing_ads_events_recent_idx ON marketing_ads_events (organization_id, client_id, created_at DESC);

ALTER TABLE marketing_ads_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE marketing_ads_events FORCE ROW LEVEL SECURITY;
DO $rls$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'marketing_ads_events' AND policyname = 'marketing_ads_events_tenant_policy') THEN
    CREATE POLICY marketing_ads_events_tenant_policy ON marketing_ads_events FOR ALL
      USING (organization_id = kiara.current_organization_id()) WITH CHECK (organization_id = kiara.current_organization_id());
  END IF;
END
$rls$;

REVOKE ALL ON marketing_ads_events FROM PUBLIC;
DO $access$
DECLARE role_name text;
BEGIN
  FOREACH role_name IN ARRAY ARRAY['anon', 'authenticated'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = role_name) THEN
      EXECUTE format('REVOKE ALL ON marketing_ads_events FROM %I', role_name);
    END IF;
  END LOOP;
  FOREACH role_name IN ARRAY ARRAY['kiara_app', 'kiara_runtime'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = role_name) THEN
      EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON marketing_ads_events TO %I', role_name);
    END IF;
  END LOOP;
END
$access$;

COMMIT;
