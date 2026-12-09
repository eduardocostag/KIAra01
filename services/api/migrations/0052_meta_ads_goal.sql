-- KIARA Marketing ads go beyond WhatsApp (kiara_api/marketing_meta_ads.py, GOALS): each ad has a goal.
--   whatsapp         conversations on the company's WhatsApp (the original kind)
--   instagram_direct conversations on the Instagram Direct
--   website          visits to the company's site
--   reach            show the post to as many people nearby as possible
ALTER TABLE marketing_meta_ads
  ADD COLUMN IF NOT EXISTS goal text NOT NULL DEFAULT 'whatsapp'
    CHECK (goal IN ('whatsapp', 'instagram_direct', 'website', 'reach'));
