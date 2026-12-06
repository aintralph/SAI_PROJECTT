-- Restore Supabase client-role grants for the application schema.
-- user_mgmt is intentionally server-side only; it is not granted to
-- anon/authenticated because it contains PII and authentication metadata.
BEGIN;

GRANT USAGE ON SCHEMA public TO anon, authenticated, service_role;
GRANT USAGE ON SCHEMA extensions TO anon, authenticated, service_role;
GRANT ALL ON ALL TABLES IN SCHEMA public TO anon, authenticated, service_role;
GRANT ALL ON ALL SEQUENCES IN SCHEMA public TO anon, authenticated, service_role;

ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT ALL ON TABLES TO anon, authenticated, service_role;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT ALL ON SEQUENCES TO anon, authenticated, service_role;

GRANT USAGE ON SCHEMA user_mgmt TO service_role;
GRANT ALL ON ALL TABLES IN SCHEMA user_mgmt TO service_role;
GRANT ALL ON ALL SEQUENCES IN SCHEMA user_mgmt TO service_role;
GRANT ALL ON ALL FUNCTIONS IN SCHEMA user_mgmt TO service_role;

COMMIT;
