BEGIN;
-- Tráfego pago pelo Chrome (kiara_api/ads_browser.py + extensions/kiara-ads): Kiara's agents fill the Google Ads form in
-- the owner's own Chrome, one action per call, and learn where each field is.
--   ads_browser_runs     tenant data (RLS): one run per approved campaign, its checklist and what each agent did.
--   ads_browser_recipes  global, no client data: page + task + Google's own label of the element that worked.

CREATE TABLE IF NOT EXISTS ads_browser_runs (
  organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  id uuid NOT NULL DEFAULT gen_random_uuid(),
  client_id uuid NOT NULL,
  marketing_campaign_id uuid,
  launch_id uuid,
  platform text NOT NULL DEFAULT 'google' CHECK (platform IN ('google')),
  status text NOT NULL DEFAULT 'waiting' CHECK (status IN ('waiting', 'running', 'review', 'done', 'cancelled', 'failed')),
  brief jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(brief) = 'object' AND pg_column_size(brief) <= 16384),
  tasks jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(tasks) = 'array' AND pg_column_size(tasks) <= 32768),
  log jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(log) = 'array' AND pg_column_size(log) <= 65536),
  steps integer NOT NULL DEFAULT 0 CHECK (steps >= 0),
  learned_steps integer NOT NULL DEFAULT 0 CHECK (learned_steps >= 0),
  ai_steps integer NOT NULL DEFAULT 0 CHECK (ai_steps >= 0),
  note text NOT NULL DEFAULT '' CHECK (length(note) <= 300),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (organization_id, id),
  FOREIGN KEY (organization_id, client_id) REFERENCES marketing_clients (organization_id, id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ads_browser_runs_open_idx ON ads_browser_runs (organization_id, created_at DESC)
  WHERE status IN ('waiting', 'running');
CREATE INDEX IF NOT EXISTS ads_browser_runs_campaign_idx ON ads_browser_runs (organization_id, marketing_campaign_id);

CREATE TABLE IF NOT EXISTS ads_browser_recipes (
  platform text NOT NULL CHECK (platform IN ('google')),
  page text NOT NULL CHECK (length(page) BETWEEN 1 AND 160),
  task text NOT NULL CHECK (task ~ '^[a-z_]{1,40}$'),
  action text NOT NULL CHECK (action IN ('click', 'type', 'select', 'press')),
  role text NOT NULL DEFAULT '' CHECK (length(role) <= 30),
  tag text NOT NULL DEFAULT '' CHECK (length(tag) <= 20),
  label text NOT NULL CHECK (length(label) BETWEEN 1 AND 120),
  completes boolean NOT NULL DEFAULT true,
  ok integer NOT NULL DEFAULT 0 CHECK (ok >= 0),
  fail integer NOT NULL DEFAULT 0 CHECK (fail >= 0),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (platform, page, task, action, label)
);

DO $rls$
BEGIN
  ALTER TABLE ads_browser_runs ENABLE ROW LEVEL SECURITY;
  ALTER TABLE ads_browser_runs FORCE ROW LEVEL SECURITY;
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'ads_browser_runs' AND policyname = 'ads_browser_runs_tenant_policy') THEN
    CREATE POLICY ads_browser_runs_tenant_policy ON ads_browser_runs FOR ALL
      USING (organization_id = kiara.current_organization_id()) WITH CHECK (organization_id = kiara.current_organization_id());
  END IF;
  ALTER TABLE ads_browser_recipes ENABLE ROW LEVEL SECURITY;
  ALTER TABLE ads_browser_recipes FORCE ROW LEVEL SECURITY;
  REVOKE ALL ON ads_browser_runs, ads_browser_recipes FROM PUBLIC;
END
$rls$;

DO $access$
DECLARE role_name text;
BEGIN
  FOREACH role_name IN ARRAY ARRAY['anon', 'authenticated'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = role_name) THEN
      EXECUTE format('REVOKE ALL ON ads_browser_runs, ads_browser_recipes FROM %I', role_name);
    END IF;
  END LOOP;
  FOREACH role_name IN ARRAY ARRAY['kiara_app', 'kiara_runtime'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = role_name) THEN
      EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON ads_browser_runs TO %I', role_name);
      EXECUTE format('GRANT SELECT, INSERT, UPDATE ON ads_browser_recipes TO %I', role_name);
      EXECUTE format('DROP POLICY IF EXISTS %I ON ads_browser_recipes', 'ads_browser_recipes_' || role_name);
      EXECUTE format('CREATE POLICY %I ON ads_browser_recipes FOR ALL TO %I USING (true) WITH CHECK (true)',
                     'ads_browser_recipes_' || role_name, role_name);
    END IF;
  END LOOP;
END
$access$;

COMMIT;
