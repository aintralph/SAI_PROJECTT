-- Destructive rebuild target: removes both application schemas.
-- Run only when you have a verified backup.
DROP SCHEMA IF EXISTS user_mgmt CASCADE;
DROP SCHEMA IF EXISTS public CASCADE;
