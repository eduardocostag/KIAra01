BEGIN;
-- KIARA Marketing: automatic publishing and autopilot. kiara_api/marketing_publishing.py, marketing_autopilot.py.
--   integration_credentials: the agency's own Meta (Facebook + Instagram), Google Ads and Meta AI (Muse) access,
--     encrypted like the rest.
--   marketing_clients: which Facebook Page / Instagram account / Google Ads account is the client's, whether posts wait
--     for the client's approval, the autopilot choices and the AI marketing plan.
--   marketing_deliverables: the files to post (public links in Storage), when, where and how it went.
--   marketing_jobs: cross-tenant queue the worker reads before entering a workspace (like automation_triggers): only
--     ids and times, no tenant content.
--   marketing_ads_campaigns: the last Google Ads numbers per client (tenant data).

ALTER TABLE integration_credentials DROP CONSTRAINT IF EXISTS integration_credentials_provider_check;
ALTER TABLE integration_credentials
  ADD CONSTRAINT integration_credentials_provider_check
  CHECK (provider IN ('google', 'instagram', 'instagram_session', 'hermes', 'mailerfind', 'postiz', 'chatwoot', 'whatsapp_cloud',
                      'meta_publishing', 'google_ads', 'meta_ai')) NOT VALID;
ALTER TABLE integration_credentials VALIDATE CONSTRAINT integration_credentials_provider_check;

ALTER TABLE marketing_clients
  ADD COLUMN IF NOT EXISTS fb_page_id text NOT NULL DEFAULT '' CHECK (fb_page_id ~ '^[0-9]{0,30}$'),
  ADD COLUMN IF NOT EXISTS fb_page_name text NOT NULL DEFAULT '' CHECK (length(fb_page_name) <= 200),
  ADD COLUMN IF NOT EXISTS ig_user_id text NOT NULL DEFAULT '' CHECK (ig_user_id ~ '^[0-9]{0,30}$'),
  ADD COLUMN IF NOT EXISTS ig_username text NOT NULL DEFAULT '' CHECK (length(ig_username) <= 100),
  ADD COLUMN IF NOT EXISTS google_ads_customer_id text NOT NULL DEFAULT '' CHECK (google_ads_customer_id ~ '^[0-9]{0,12}$'),
  ADD COLUMN IF NOT EXISTS google_ads_name text NOT NULL DEFAULT '' CHECK (length(google_ads_name) <= 200),
  ADD COLUMN IF NOT EXISTS require_approval boolean NOT NULL DEFAULT true,
  ADD COLUMN IF NOT EXISTS autopilot jsonb NOT NULL DEFAULT '{}'::jsonb
    CHECK (jsonb_typeof(autopilot) = 'object' AND pg_column_size(autopilot) <= 8192),
  ADD COLUMN IF NOT EXISTS plan jsonb NOT NULL DEFAULT '{}'::jsonb
    CHECK (jsonb_typeof(plan) = 'object' AND pg_column_size(plan) <= 65536);

ALTER TABLE marketing_deliverables
  ADD COLUMN IF NOT EXISTS media jsonb NOT NULL DEFAULT '[]'::jsonb
    CHECK (jsonb_typeof(media) = 'array' AND jsonb_array_length(media) <= 10 AND pg_column_size(media) <= 16384),
  ADD COLUMN IF NOT EXISTS publish_at timestamptz,
  ADD COLUMN IF NOT EXISTS publish_targets text[] NOT NULL DEFAULT '{}'
    CHECK (publish_targets <@ ARRAY['instagram', 'facebook']::text[]),
  ADD COLUMN IF NOT EXISTS publish_status text NOT NULL DEFAULT 'none'
    CHECK (publish_status IN ('none', 'scheduled', 'waiting_approval', 'publishing', 'published', 'failed')),
  ADD COLUMN IF NOT EXISTS publish_error text NOT NULL DEFAULT '' CHECK (length(publish_error) <= 1000),
  ADD COLUMN IF NOT EXISTS publish_result jsonb NOT NULL DEFAULT '{}'::jsonb
    CHECK (jsonb_typeof(publish_result) = 'object' AND pg_column_size(publish_result) <= 16384),
  ADD COLUMN IF NOT EXISTS published_at timestamptz;

CREATE TABLE IF NOT EXISTS marketing_jobs (
  organization_id uuid NOT NULL,
  kind text NOT NULL CHECK (kind IN ('publish', 'autopilot', 'ads_sync')),
  ref_id uuid NOT NULL,
  due_at timestamptz NOT NULL,
  attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
  lease_owner text,
  lease_expires_at timestamptz,
  PRIMARY KEY (organization_id, kind, ref_id)
);
CREATE INDEX IF NOT EXISTS marketing_jobs_due_idx ON marketing_jobs (due_at);

CREATE TABLE IF NOT EXISTS marketing_ads_campaigns (
  organization_id uuid NOT NULL,
  client_id uuid NOT NULL,
  campaign_id text NOT NULL CHECK (campaign_id ~ '^[0-9]{1,20}$'),
  name text NOT NULL DEFAULT '' CHECK (length(name) <= 300),
  status text NOT NULL DEFAULT '' CHECK (length(status) <= 40),
  channel text NOT NULL DEFAULT '' CHECK (length(channel) <= 60),
  budget_id text NOT NULL DEFAULT '' CHECK (budget_id ~ '^[0-9]{0,20}$'),
  daily_budget_micros bigint NOT NULL DEFAULT 0,
  month date NOT NULL,
  cost_micros bigint NOT NULL DEFAULT 0,
  impressions bigint NOT NULL DEFAULT 0,
  clicks bigint NOT NULL DEFAULT 0,
  conversions double precision NOT NULL DEFAULT 0,
  synced_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (organization_id, client_id, campaign_id),
  FOREIGN KEY (organization_id, client_id) REFERENCES marketing_clients (organization_id, id) ON DELETE CASCADE
);

ALTER TABLE marketing_ads_campaigns ENABLE ROW LEVEL SECURITY;
ALTER TABLE marketing_ads_campaigns FORCE ROW LEVEL SECURITY;
ALTER TABLE marketing_jobs ENABLE ROW LEVEL SECURITY;
DO $rls$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'marketing_ads_campaigns' AND policyname = 'marketing_ads_campaigns_tenant_policy') THEN
    CREATE POLICY marketing_ads_campaigns_tenant_policy ON marketing_ads_campaigns FOR ALL
      USING (organization_id = kiara.current_organization_id()) WITH CHECK (organization_id = kiara.current_organization_id());
  END IF;
END
$rls$;

REVOKE ALL ON marketing_ads_campaigns, marketing_jobs FROM PUBLIC;
DO $access$
DECLARE role_name text;
BEGIN
  FOREACH role_name IN ARRAY ARRAY['anon', 'authenticated'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = role_name) THEN
      EXECUTE format('REVOKE ALL ON marketing_ads_campaigns, marketing_jobs FROM %I', role_name);
    END IF;
  END LOOP;
  FOREACH role_name IN ARRAY ARRAY['kiara_app', 'kiara_runtime'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = role_name) THEN
      EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON marketing_ads_campaigns, marketing_jobs TO %I', role_name);
      IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'marketing_jobs' AND policyname = 'marketing_jobs_' || role_name) THEN
        EXECUTE format('CREATE POLICY %I ON marketing_jobs FOR ALL TO %I USING (true) WITH CHECK (true)', 'marketing_jobs_' || role_name, role_name);
      END IF;
    END IF;
  END LOOP;
END
$access$;

COMMIT;
