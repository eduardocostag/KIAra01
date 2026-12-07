BEGIN;
-- KIARA Marketing: the company's own TikTok (kiara_api/marketing_tiktok.py).
--   integration_credentials: provider 'tiktok' (TikTok login tokens + the owner's choices), encrypted like the rest.
--   marketing_deliverables.publish_targets: a post can also go to TikTok (video).

ALTER TABLE integration_credentials DROP CONSTRAINT IF EXISTS integration_credentials_provider_check;
ALTER TABLE integration_credentials
  ADD CONSTRAINT integration_credentials_provider_check
  CHECK (provider IN ('google', 'instagram', 'instagram_session', 'hermes', 'mailerfind', 'postiz', 'chatwoot', 'whatsapp_cloud',
                      'meta_publishing', 'google_ads', 'meta_ai', 'tiktok')) NOT VALID;
ALTER TABLE integration_credentials VALIDATE CONSTRAINT integration_credentials_provider_check;

DO $targets$
DECLARE constraint_name text;
BEGIN
  FOR constraint_name IN
    SELECT conname FROM pg_constraint
    WHERE conrelid = 'marketing_deliverables'::regclass AND contype = 'c' AND pg_get_constraintdef(oid) LIKE '%publish_targets%'
  LOOP
    EXECUTE format('ALTER TABLE marketing_deliverables DROP CONSTRAINT %I', constraint_name);
  END LOOP;
END
$targets$;
ALTER TABLE marketing_deliverables ADD CONSTRAINT marketing_deliverables_publish_targets_check
  CHECK (publish_targets <@ ARRAY['instagram', 'facebook', 'tiktok']::text[]);

COMMIT;
