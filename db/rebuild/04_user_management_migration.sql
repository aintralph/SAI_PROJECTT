-- LEGACY ONLY: Populate user_mgmt from existing public Django users.
-- Do not run this for the clean workspace seed. Use:
--   manage.py seed_new_users
--   06_new_user_metadata.sql
--
-- This assumes:
--   public.auth_user, auth_group, auth_user_groups, identity_userprofile
--   are present in the same database.
--
-- Run after 03_user_management_ddl.sql.

BEGIN;

SET search_path TO user_mgmt, public, extensions;

-- ---------------------------------------------------------------------------
-- Lookup data
-- ---------------------------------------------------------------------------
INSERT INTO auth_providers (code, name) VALUES
    ('local', 'Local password'),
    ('microsoft', 'Microsoft Entra ID'),
    ('google', 'Google Workspace'),
    ('okta', 'Okta'),
    ('saml', 'Generic SAML')
ON CONFLICT (code) DO NOTHING;

INSERT INTO notification_types (code, name) VALUES
    ('security_alert', 'Security alert'),
    ('approval_request', 'Approval request'),
    ('weekly_digest', 'Weekly digest'),
    ('system_maintenance', 'System maintenance'),
    ('role_change', 'Role change')
ON CONFLICT (code) DO NOTHING;

INSERT INTO notification_channels (code, name) VALUES
    ('email', 'Email'),
    ('sms', 'SMS'),
    ('push', 'Push notification'),
    ('in_app', 'In-app')
ON CONFLICT (code) DO NOTHING;

-- One role per Django auth group, preserving the application's role names.
INSERT INTO roles (code, name, description, is_system)
SELECT
    g.name,
    initcap(replace(g.name, '-', ' ')),
    'Migrated from public.auth_group',
    true
FROM public.auth_group g
ON CONFLICT (code) DO NOTHING;

-- Curated application capabilities for the new metadata layer.
INSERT INTO permissions (code, name, description) VALUES
    ('users.read', 'Read users', 'View user directory and profiles.'),
    ('users.write', 'Write users', 'Create and update user records.'),
    ('users.roles.manage', 'Manage roles', 'Assign and revoke roles.'),
    ('audit.read', 'Read audit log', 'View immutable audit events.'),
    ('requisitions.create', 'Create requisitions', 'Create material and non-standard requisitions.'),
    ('requisitions.approve', 'Approve requisitions', 'Perform ODM review decisions.'),
    ('sourcing.manage', 'Manage sourcing', 'Create RFQs and record quotations.'),
    ('purchasing.approve', 'Approve purchase orders', 'Perform Site Lead and Strategic Lead approvals.'),
    ('receiving.manage', 'Manage receiving', 'Record deliveries and perform inspection.'),
    ('inventory.manage', 'Manage inventory', 'Manage stock balances and movements.'),
    ('finance.manage', 'Manage finance', 'Manage invoices, matches, and payments.')
ON CONFLICT (code) DO NOTHING;

INSERT INTO role_permissions (role_id, permission_id)
SELECT r.id, p.id
FROM roles r
CROSS JOIN permissions p
WHERE
    r.code = 'system-administrator'
    OR (r.code = 'requestor' AND p.code IN ('users.read', 'requisitions.create'))
    OR (r.code = 'enduser-maintenance-lead' AND p.code IN ('users.read', 'requisitions.create'))
    OR (r.code = 'pr-creator' AND p.code IN ('users.read', 'requisitions.create'))
    OR (r.code = 'procurement-odm' AND p.code IN ('users.read', 'requisitions.approve'))
    OR (r.code = 'procurement-specialist' AND p.code IN ('users.read', 'sourcing.manage', 'receiving.manage'))
    OR (r.code = 'procurement-site-lead' AND p.code IN ('users.read', 'sourcing.manage', 'purchasing.approve'))
    OR (r.code = 'procurement-strategic-lead' AND p.code IN ('users.read', 'purchasing.approve'))
    OR (r.code = 'finance' AND p.code IN ('users.read', 'finance.manage'))
    OR (r.code = 'accounting-finance' AND p.code IN ('users.read', 'finance.manage'))
    OR (r.code = 'storekeeper' AND p.code IN ('users.read', 'receiving.manage', 'inventory.manage'))
    OR (r.code = 'stockroom-lead' AND p.code IN ('users.read', 'receiving.manage', 'inventory.manage'))
ON CONFLICT DO NOTHING;

-- Departments are preserved from the legacy free-text department labels.
INSERT INTO departments (code, name)
SELECT
    lower(regexp_replace(btrim(department), '[^a-zA-Z0-9]+', '-', 'g')),
    btrim(department)
FROM (
    SELECT DISTINCT department
    FROM public.identity_userprofile
    WHERE btrim(department) <> ''
) legacy_departments
ON CONFLICT (code) DO NOTHING;

-- ---------------------------------------------------------------------------
-- Identity and profile
-- ---------------------------------------------------------------------------
INSERT INTO users (id, username, status, created_at)
OVERRIDING SYSTEM VALUE
SELECT
    au.id,
    au.username,
    CASE WHEN au.is_active THEN 'active' ELSE 'inactive' END,
    au.date_joined
FROM public.auth_user au
ON CONFLICT (id) DO NOTHING;

SELECT setval(
    pg_get_serial_sequence('user_mgmt.users', 'id'),
    COALESCE((SELECT max(id) FROM user_mgmt.users), 1),
    true
);

INSERT INTO user_profiles
    (user_id, first_name, last_name, display_name, job_title,
     department_id, employee_number, created_at, updated_at)
SELECT
    u.id,
    COALESCE(NULLIF(btrim(au.first_name), ''), 'User'),
    COALESCE(NULLIF(btrim(au.last_name), ''), au.username),
    COALESCE(
        NULLIF(btrim(au.first_name || ' ' || au.last_name), ''),
        au.username
    ),
    NULL,
    d.id,
    NULLIF(btrim(p.employee_id), ''),
    au.date_joined,
    au.date_joined
FROM public.auth_user au
JOIN user_mgmt.users u ON u.id = au.id
LEFT JOIN public.identity_userprofile p ON p.user_id = au.id
LEFT JOIN user_mgmt.departments d ON d.name = btrim(p.department)
ON CONFLICT (user_id) DO NOTHING;

-- Primary emails; duplicate legacy addresses only get one owner.
WITH email_candidates AS (
    SELECT
        au.id AS user_id,
        lower(btrim(au.email)) AS email,
        row_number() OVER (
            PARTITION BY lower(btrim(au.email))
            ORDER BY au.id
        ) AS rank
    FROM public.auth_user au
    WHERE btrim(au.email) <> ''
)
INSERT INTO user_emails
    (user_id, email, is_primary, is_verified, verified_at)
SELECT user_id, email, true, true, now()
FROM email_candidates
WHERE rank = 1
ON CONFLICT (email) DO NOTHING;

INSERT INTO user_phones
    (user_id, phone_e164, country_code, is_primary, is_verified, verified_at)
SELECT
    u.id,
    btrim(p.phone),
    NULL,
    true,
    true,
    now()
FROM public.identity_userprofile p
JOIN user_mgmt.users u ON u.id = p.user_id
WHERE p.phone ~ '^\+[1-9][0-9]{6,14}$'
ON CONFLICT (user_id, phone_e164) DO NOTHING;

-- Authentication metadata; Django password hashes are preserved.
INSERT INTO user_auth
    (user_id, password_hash, password_algo, password_updated_at,
     must_change_password, failed_login_attempts, last_login_at,
     last_login_ip, last_login_user_agent, mfa_required,
     email_verified_at, created_at, updated_at)
SELECT
    u.id,
    au.password,
    CASE
        WHEN au.password LIKE 'pbkdf2_sha256$%' THEN 'django_pbkdf2_sha256'
        WHEN au.password LIKE 'argon2$%' THEN 'django_argon2'
        WHEN au.password LIKE 'bcrypt%' THEN 'django_bcrypt'
        ELSE 'django_pbkdf2_sha256'
    END,
    COALESCE(au.last_login, au.date_joined),
    false,
    0,
    au.last_login,
    NULL,
    NULL,
    EXISTS (
        SELECT 1
        FROM public.auth_user_groups aug
        JOIN public.auth_group g ON g.id = aug.group_id
        WHERE aug.user_id = au.id
          AND g.name = 'system-administrator'
    ),
    (SELECT verified_at FROM user_mgmt.user_emails e
     WHERE e.user_id = u.id AND e.is_primary LIMIT 1),
    au.date_joined,
    au.date_joined
FROM public.auth_user au
JOIN user_mgmt.users u ON u.id = au.id
ON CONFLICT (user_id) DO NOTHING;

INSERT INTO user_password_history
    (user_id, password_hash, password_algo, changed_at,
     changed_by_user_id, reason)
SELECT
    ua.user_id,
    ua.password_hash,
    ua.password_algo,
    ua.password_updated_at,
    (SELECT id FROM user_mgmt.users WHERE username = 'admin'),
    'legacy_import'
FROM user_mgmt.user_auth ua;

-- ---------------------------------------------------------------------------
-- Roles, identities, preferences, and notifications
-- ---------------------------------------------------------------------------
INSERT INTO user_roles
    (user_id, role_id, granted_by_user_id, granted_at)
SELECT
    u.id,
    r.id,
    (SELECT id FROM user_mgmt.users WHERE username = 'admin'),
    au.date_joined
FROM public.auth_user_groups aug
JOIN public.auth_user au ON au.id = aug.user_id
JOIN public.auth_group g ON g.id = aug.group_id
JOIN user_mgmt.users u ON u.id = au.id
JOIN user_mgmt.roles r ON r.code = g.name
ON CONFLICT DO NOTHING;

INSERT INTO user_identities
    (user_id, provider_id, subject, email, last_used_at)
SELECT
    u.id,
    p.id,
    u.username::text,
    e.email,
    au.last_login
FROM user_mgmt.users u
JOIN public.auth_user au ON au.id = u.id
JOIN auth_providers p ON p.code = 'local'
LEFT JOIN user_mgmt.user_emails e ON e.user_id = u.id AND e.is_primary
ON CONFLICT DO NOTHING;

INSERT INTO user_preferences
    (user_id, locale, timezone, theme, date_format, time_format,
     week_starts_on, currency)
SELECT
    u.id,
    'en_US',
    COALESCE(
        (SELECT timezone FROM public.identity_tenant ORDER BY id LIMIT 1),
        'UTC'
    ),
    'system',
    'YYYY-MM-DD',
    '24h',
    1,
    COALESCE(
        (SELECT default_currency FROM public.identity_tenant ORDER BY id LIMIT 1),
        'USD'
    )
FROM user_mgmt.users u
ON CONFLICT (user_id) DO NOTHING;

INSERT INTO user_settings (user_id, setting_key, setting_value, value_type)
SELECT u.id, 'dashboard.default_view', '{"value": "my_work"}'::jsonb, 'string'
FROM user_mgmt.users u
ON CONFLICT DO NOTHING;

INSERT INTO user_settings (user_id, setting_key, setting_value, value_type)
SELECT u.id, 'profile.show_email', '{"value": true}'::jsonb, 'boolean'
FROM user_mgmt.users u
ON CONFLICT DO NOTHING;

INSERT INTO user_settings (user_id, setting_key, setting_value, value_type)
SELECT
    u.id,
    'security.mfa_enrollment_required',
    jsonb_build_object(
        'value',
        EXISTS (
            SELECT 1
            FROM public.auth_user_groups aug
            JOIN public.auth_group g ON g.id = aug.group_id
            WHERE aug.user_id = u.id
              AND g.name = 'system-administrator'
        )
    ),
    'boolean'
FROM user_mgmt.users u
ON CONFLICT DO NOTHING;

INSERT INTO user_settings (user_id, setting_key, setting_value, value_type)
SELECT u.id, 'legacy.source', '{"value": "django_auth_user"}'::jsonb, 'string'
FROM user_mgmt.users u
ON CONFLICT DO NOTHING;

INSERT INTO user_notification_preferences
    (user_id, notification_type_id, channel_id, enabled)
SELECT
    u.id,
    nt.id,
    nc.id,
    CASE
        WHEN nc.code IN ('email', 'in_app') THEN true
        WHEN nc.code = 'sms'
             AND u.username = 'admin'
             AND nt.code = 'security_alert' THEN true
        WHEN nc.code = 'push'
             AND u.username IN ('admin', 'sitelead', 'strategiclead')
             AND nt.code IN ('security_alert', 'approval_request') THEN true
        ELSE false
    END
FROM user_mgmt.users u
CROSS JOIN notification_types nt
CROSS JOIN notification_channels nc
ON CONFLICT DO NOTHING;

-- ---------------------------------------------------------------------------
-- Login history, audit, and migration traceability
-- ---------------------------------------------------------------------------
INSERT INTO user_login_history
    (user_id, login_at, success, failure_reason, ip, user_agent, mfa_used)
SELECT
    u.id,
    au.last_login,
    true,
    NULL,
    NULL,
    NULL,
    false
FROM public.auth_user au
JOIN user_mgmt.users u ON u.id = au.id
WHERE au.last_login IS NOT NULL;

INSERT INTO user_audit_log
    (actor_user_id, target_user_id, action, before_data, after_data, created_at)
SELECT
    (SELECT id FROM user_mgmt.users WHERE username = 'admin'),
    u.id,
    'user.imported',
    '{}'::jsonb,
    jsonb_build_object('source', 'django_auth_user', 'username', u.username),
    now()
FROM user_mgmt.users u;

INSERT INTO user_migration_map
    (legacy_system, legacy_user_id, user_id, notes)
SELECT
    'django_auth_user',
    au.id::text,
    u.id,
    'Imported from public.auth_user'
FROM public.auth_user au
JOIN user_mgmt.users u ON u.id = au.id
ON CONFLICT DO NOTHING;

COMMIT;
