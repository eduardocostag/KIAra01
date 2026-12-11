BEGIN;
-- Agenda de verdade (kiara_api/google_calendar.py): the company's Google Calendar, connected through Kiara's Google app.
--   integration_credentials: provider 'google_calendar' (refresh token, encrypted like the rest).

ALTER TABLE integration_credentials DROP CONSTRAINT IF EXISTS integration_credentials_provider_check;
ALTER TABLE integration_credentials
  ADD CONSTRAINT integration_credentials_provider_check
  CHECK (provider IN ('google', 'instagram', 'instagram_session', 'hermes', 'mailerfind', 'postiz', 'chatwoot', 'whatsapp_cloud',
                      'meta_publishing', 'google_ads', 'meta_ai', 'tiktok', 'google_calendar')) NOT VALID;
ALTER TABLE integration_credentials VALIDATE CONSTRAINT integration_credentials_provider_check;

COMMIT;
