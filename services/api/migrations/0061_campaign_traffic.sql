BEGIN;
-- Campanha completa with paid traffic (kiara_api/marketing_campaign.py, marketing_traffic.py): the team plans the money
-- between Instagram/Facebook and Google, writes the Google search ads, and one approval launches everything.
--   marketing_meta_ads.marketing_campaign_id / auto_launch: an ad approved inside a campaign. It waits for its post to be
--     published on Instagram and then goes live by itself (no second approval).
--   marketing_google_launches: the Google search campaigns Kiara created, so the monthly budget counts them and the
--     Anúncios panel shows them.

ALTER TABLE marketing_meta_ads
  ADD COLUMN IF NOT EXISTS marketing_campaign_id uuid,
  ADD COLUMN IF NOT EXISTS auto_launch boolean NOT NULL DEFAULT false;
CREATE INDEX IF NOT EXISTS marketing_meta_ads_auto_idx ON marketing_meta_ads (organization_id, client_id)
  WHERE auto_launch AND status = 'suggested';

CREATE TABLE IF NOT EXISTS marketing_google_launches (
  organization_id uuid NOT NULL,
  id uuid NOT NULL DEFAULT gen_random_uuid(),
  client_id uuid NOT NULL,
  marketing_campaign_id uuid,
  google_campaign_id text NOT NULL DEFAULT '' CHECK (google_campaign_id ~ '^[0-9]{0,30}$'),
  name text NOT NULL DEFAULT '' CHECK (length(name) <= 300),
  daily_budget_cents integer NOT NULL CHECK (daily_budget_cents BETWEEN 100 AND 1000000),
  starts_on date NOT NULL,
  ends_on date NOT NULL CHECK (ends_on >= starts_on),
  status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'paused', 'finished', 'failed')),
  error text NOT NULL DEFAULT '' CHECK (length(error) <= 1000),
  keywords integer NOT NULL DEFAULT 0 CHECK (keywords >= 0),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (organization_id, id),
  FOREIGN KEY (organization_id, client_id) REFERENCES marketing_clients (organization_id, id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS marketing_google_launches_client_idx ON marketing_google_launches (organization_id, client_id, created_at DESC);

ALTER TABLE marketing_google_launches ENABLE ROW LEVEL SECURITY;
ALTER TABLE marketing_google_launches FORCE ROW LEVEL SECURITY;
DO $rls$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'marketing_google_launches' AND policyname = 'marketing_google_launches_tenant_policy') THEN
    CREATE POLICY marketing_google_launches_tenant_policy ON marketing_google_launches FOR ALL
      USING (organization_id = kiara.current_organization_id()) WITH CHECK (organization_id = kiara.current_organization_id());
  END IF;
END
$rls$;

REVOKE ALL ON marketing_google_launches FROM PUBLIC;
DO $access$
DECLARE role_name text;
BEGIN
  FOREACH role_name IN ARRAY ARRAY['anon', 'authenticated'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = role_name) THEN
      EXECUTE format('REVOKE ALL ON marketing_google_launches FROM %I', role_name);
    END IF;
  END LOOP;
  FOREACH role_name IN ARRAY ARRAY['kiara_app', 'kiara_runtime'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = role_name) THEN
      EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON marketing_google_launches TO %I', role_name);
    END IF;
  END LOOP;
END
$access$;

COMMIT;
