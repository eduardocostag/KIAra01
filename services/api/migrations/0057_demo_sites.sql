BEGIN;
-- Site demonstração (kiara_api/demo_site.py): a one-page preview of what the lead's own site could look like,
-- written by Kiara from the lead's public data, opened by the lead through a secret link (/demo/<token>).
--   demo_sites: tenant data (RLS). The token is kept so the seller can copy the link again.
--   demo_site_links: cross-tenant index from the token's SHA-256 to the workspace, read by the API before it knows
--   the workspace (like marketing_approval_links); it holds no secret, only the hash.
CREATE TABLE IF NOT EXISTS demo_sites (
  organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
  id uuid NOT NULL DEFAULT gen_random_uuid(),
  pipeline_entry_id uuid NOT NULL,
  token text NOT NULL CHECK (token ~ '^[A-Za-z0-9_-]{32,64}$'),
  content jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(content) = 'object' AND pg_column_size(content) <= 32768),
  views integer NOT NULL DEFAULT 0 CHECK (views >= 0),
  first_viewed_at timestamptz,
  last_viewed_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (organization_id, id),
  UNIQUE (organization_id, pipeline_entry_id)
);

CREATE TABLE IF NOT EXISTS demo_site_links (
  token_hash text PRIMARY KEY CHECK (token_hash ~ '^[0-9a-f]{64}$'),
  organization_id uuid NOT NULL,
  site_id uuid NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (organization_id, site_id) REFERENCES demo_sites (organization_id, id) ON DELETE CASCADE
);

DO $rls$
DECLARE table_name text;
BEGIN
  FOREACH table_name IN ARRAY ARRAY['demo_sites', 'demo_site_links'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', table_name);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', table_name);
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = table_name AND policyname = table_name || '_tenant_policy') THEN
      EXECUTE format('CREATE POLICY %I ON %I FOR ALL USING (organization_id = kiara.current_organization_id()) WITH CHECK (organization_id = kiara.current_organization_id())', table_name || '_tenant_policy', table_name);
    END IF;
    EXECUTE format('REVOKE ALL ON %I FROM PUBLIC', table_name);
  END LOOP;
END
$rls$;

-- The API finds the workspace of a token before entering it: read-only, and only for the server roles.
DO $lookup$
DECLARE role_name text;
BEGIN
  FOREACH role_name IN ARRAY ARRAY['kiara_app', 'kiara_runtime'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = role_name)
       AND NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'demo_site_links' AND policyname = 'demo_site_links_lookup_' || role_name) THEN
      EXECUTE format('CREATE POLICY %I ON demo_site_links FOR SELECT TO %I USING (true)', 'demo_site_links_lookup_' || role_name, role_name);
    END IF;
  END LOOP;
END
$lookup$;

DO $access$
DECLARE table_name text; role_name text;
BEGIN
  FOREACH table_name IN ARRAY ARRAY['demo_sites', 'demo_site_links'] LOOP
    FOREACH role_name IN ARRAY ARRAY['anon', 'authenticated'] LOOP
      IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = role_name) THEN
        EXECUTE format('REVOKE ALL ON %I FROM %I', table_name, role_name);
      END IF;
    END LOOP;
    FOREACH role_name IN ARRAY ARRAY['kiara_app', 'kiara_runtime'] LOOP
      IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = role_name) THEN
        EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON %I TO %I', table_name, role_name);
      END IF;
    END LOOP;
  END LOOP;
END
$access$;

COMMIT;
