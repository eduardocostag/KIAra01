BEGIN;
-- One inbox for every channel: Instagram Direct and Messenger arrive through the same Meta connection used by
-- Marketing. Meta's webhook names a Page or an Instagram account; this index says which workspace owns it.
CREATE TABLE IF NOT EXISTS meta_channel_links (
  account_id text PRIMARY KEY CHECK (account_id ~ '^[0-9]{1,30}$'),
  kind text NOT NULL CHECK (kind IN ('page', 'instagram')),
  organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  page_id text NOT NULL CHECK (page_id ~ '^[0-9]{1,30}$'),
  name text NOT NULL DEFAULT '',
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS meta_channel_links_org_idx ON meta_channel_links (organization_id);

ALTER TABLE meta_channel_links ENABLE ROW LEVEL SECURITY;
ALTER TABLE meta_channel_links FORCE ROW LEVEL SECURITY;
DO $rls$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'meta_channel_links' AND policyname = 'meta_channel_links_tenant_policy') THEN
    CREATE POLICY meta_channel_links_tenant_policy ON meta_channel_links FOR ALL
      USING (organization_id = kiara.current_organization_id()) WITH CHECK (organization_id = kiara.current_organization_id());
  END IF;
END
$rls$;
REVOKE ALL ON meta_channel_links FROM PUBLIC;

DO $access$
DECLARE role_name text;
BEGIN
  FOREACH role_name IN ARRAY ARRAY['anon', 'authenticated'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = role_name) THEN
      EXECUTE format('REVOKE ALL ON meta_channel_links FROM %I', role_name);
    END IF;
  END LOOP;
  FOREACH role_name IN ARRAY ARRAY['kiara_app', 'kiara_runtime'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = role_name) THEN
      EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON meta_channel_links TO %I', role_name);
      IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'meta_channel_links' AND policyname = 'meta_channel_links_lookup_' || role_name) THEN
        EXECUTE format('CREATE POLICY %I ON meta_channel_links FOR SELECT TO %I USING (true)', 'meta_channel_links_lookup_' || role_name, role_name);
      END IF;
    END IF;
  END LOOP;
END
$access$;
COMMIT;
