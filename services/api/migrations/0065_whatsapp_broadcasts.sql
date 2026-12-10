-- KIARA WhatsApp → Campanhas: one Meta-approved template sent to a group of contacts (by funnel stage),
-- with sent / delivered / read / replied per person. Only contacts who already talked to the business on
-- WhatsApp, never opted-out ones, and at most one campaign per contact every 7 days.
CREATE TABLE IF NOT EXISTS whatsapp_broadcasts (
  organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  id uuid NOT NULL DEFAULT gen_random_uuid(),
  name text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 80),
  template jsonb NOT NULL CHECK (jsonb_typeof(template) = 'object'),
  audience jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(audience) = 'object'),
  status text NOT NULL DEFAULT 'sending' CHECK (status IN ('sending', 'paused', 'done', 'cancelled')),
  reason text NOT NULL DEFAULT '' CHECK (length(reason) <= 300),
  created_by uuid,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (organization_id, id)
);
CREATE INDEX IF NOT EXISTS whatsapp_broadcasts_recent_idx ON whatsapp_broadcasts (organization_id, created_at DESC);

CREATE TABLE IF NOT EXISTS whatsapp_broadcast_recipients (
  organization_id uuid NOT NULL,
  broadcast_id uuid NOT NULL,
  consumer_id uuid NOT NULL,
  thread_id uuid NOT NULL,
  phone text NOT NULL CHECK (phone ~ '^[0-9]{8,15}$'),
  name text NOT NULL DEFAULT '' CHECK (length(name) <= 120),
  status text NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending', 'sending', 'sent', 'delivered', 'read', 'failed', 'skipped')),
  message_id text CHECK (message_id IS NULL OR length(message_id) <= 250),
  error text NOT NULL DEFAULT '' CHECK (length(error) <= 300),
  sent_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (organization_id, broadcast_id, consumer_id),
  FOREIGN KEY (organization_id, broadcast_id) REFERENCES whatsapp_broadcasts (organization_id, id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS whatsapp_broadcast_recipients_queue_idx
  ON whatsapp_broadcast_recipients (organization_id, broadcast_id) WHERE status = 'pending';
CREATE INDEX IF NOT EXISTS whatsapp_broadcast_recipients_message_idx
  ON whatsapp_broadcast_recipients (organization_id, message_id) WHERE message_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS whatsapp_broadcast_recipients_recent_idx
  ON whatsapp_broadcast_recipients (organization_id, consumer_id, created_at DESC);

-- Cross-tenant index for the worker: which workspaces still have a campaign sending (no message data).
CREATE TABLE IF NOT EXISTS whatsapp_broadcast_watch (
  organization_id uuid PRIMARY KEY REFERENCES organizations(id) ON DELETE CASCADE,
  updated_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE whatsapp_broadcasts ENABLE ROW LEVEL SECURITY;
ALTER TABLE whatsapp_broadcasts FORCE ROW LEVEL SECURITY;
ALTER TABLE whatsapp_broadcast_recipients ENABLE ROW LEVEL SECURITY;
ALTER TABLE whatsapp_broadcast_recipients FORCE ROW LEVEL SECURITY;
ALTER TABLE whatsapp_broadcast_watch ENABLE ROW LEVEL SECURITY;
ALTER TABLE whatsapp_broadcast_watch FORCE ROW LEVEL SECURITY;

DO $policies$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'whatsapp_broadcasts' AND policyname = 'whatsapp_broadcasts_tenant_policy') THEN
    CREATE POLICY whatsapp_broadcasts_tenant_policy ON whatsapp_broadcasts FOR ALL
      USING (organization_id = kiara.current_organization_id()) WITH CHECK (organization_id = kiara.current_organization_id());
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'whatsapp_broadcast_recipients' AND policyname = 'whatsapp_broadcast_recipients_tenant_policy') THEN
    CREATE POLICY whatsapp_broadcast_recipients_tenant_policy ON whatsapp_broadcast_recipients FOR ALL
      USING (organization_id = kiara.current_organization_id()) WITH CHECK (organization_id = kiara.current_organization_id());
  END IF;
END $policies$;

REVOKE ALL ON whatsapp_broadcasts, whatsapp_broadcast_recipients, whatsapp_broadcast_watch FROM PUBLIC;
DO $grants$
DECLARE worker_role text;
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
    REVOKE ALL ON whatsapp_broadcasts, whatsapp_broadcast_recipients, whatsapp_broadcast_watch FROM anon;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
    REVOKE ALL ON whatsapp_broadcasts, whatsapp_broadcast_recipients, whatsapp_broadcast_watch FROM authenticated;
  END IF;
  FOREACH worker_role IN ARRAY ARRAY['kiara_app', 'kiara_runtime'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = worker_role) THEN
      EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON whatsapp_broadcasts, whatsapp_broadcast_recipients, whatsapp_broadcast_watch TO %I', worker_role);
      IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'whatsapp_broadcast_watch' AND policyname = 'whatsapp_broadcast_watch_' || worker_role) THEN
        EXECUTE format('CREATE POLICY %I ON whatsapp_broadcast_watch FOR ALL TO %I USING (true) WITH CHECK (true)', 'whatsapp_broadcast_watch_' || worker_role, worker_role);
      END IF;
    END IF;
  END LOOP;
END $grants$;
