BEGIN;
-- KIARA Marketing: approval link. The agency sends each client one link (no login) where the client sees what is
-- waiting for approval and approves it or asks for changes. kiara_api/marketing.py.
--   marketing_deliverables.preview_url/caption: what the client reviews (link to the art and the text).
--   marketing_clients.approval_token: the link's secret, tenant data, so the agency can copy the link again.
--   marketing_feedback: every answer the client gave (tenant data).
--   marketing_approval_links: cross-tenant index from the token's SHA-256 to the workspace and client, read by the
--   API before it knows the workspace (like attendance_watch); it holds no secret, only the hash.

ALTER TABLE marketing_deliverables
  ADD COLUMN IF NOT EXISTS preview_url text NOT NULL DEFAULT ''
    CHECK (length(preview_url) <= 1000 AND (preview_url = '' OR preview_url ~ '^https?://')),
  ADD COLUMN IF NOT EXISTS caption text NOT NULL DEFAULT '' CHECK (length(caption) <= 4000);

ALTER TABLE marketing_clients
  ADD COLUMN IF NOT EXISTS approval_token text CHECK (approval_token IS NULL OR approval_token ~ '^[A-Za-z0-9_-]{32,64}$');

CREATE TABLE IF NOT EXISTS marketing_feedback (
  organization_id uuid NOT NULL,
  id uuid NOT NULL DEFAULT gen_random_uuid(),
  deliverable_id uuid NOT NULL,
  decision text NOT NULL CHECK (decision IN ('approved', 'changes')),
  comment text NOT NULL DEFAULT '' CHECK (length(comment) <= 2000),
  author text NOT NULL DEFAULT '' CHECK (length(author) <= 80),
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (organization_id, id),
  FOREIGN KEY (organization_id, deliverable_id) REFERENCES marketing_deliverables (organization_id, id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS marketing_feedback_recent_idx ON marketing_feedback (organization_id, created_at DESC);
CREATE INDEX IF NOT EXISTS marketing_feedback_deliverable_idx ON marketing_feedback (organization_id, deliverable_id, created_at DESC);

CREATE TABLE IF NOT EXISTS marketing_approval_links (
  token_hash text PRIMARY KEY CHECK (token_hash ~ '^[0-9a-f]{64}$'),
  organization_id uuid NOT NULL,
  client_id uuid NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (organization_id, client_id),
  FOREIGN KEY (organization_id, client_id) REFERENCES marketing_clients (organization_id, id) ON DELETE CASCADE
);

DO $rls$
DECLARE table_name text;
BEGIN
  FOREACH table_name IN ARRAY ARRAY['marketing_feedback', 'marketing_approval_links'] LOOP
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
       AND NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'marketing_approval_links' AND policyname = 'marketing_approval_links_lookup_' || role_name) THEN
      EXECUTE format('CREATE POLICY %I ON marketing_approval_links FOR SELECT TO %I USING (true)', 'marketing_approval_links_lookup_' || role_name, role_name);
    END IF;
  END LOOP;
END
$lookup$;

DO $access$
DECLARE table_name text; role_name text;
BEGIN
  FOREACH table_name IN ARRAY ARRAY['marketing_feedback', 'marketing_approval_links'] LOOP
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
