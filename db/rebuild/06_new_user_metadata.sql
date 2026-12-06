-- Seed complete user_mgmt metadata for the clean workspace users.
-- Run after:
--   03_user_management_ddl.sql
--   manage.py seed_new_users
--
-- This file does not read legacy data.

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

INSERT INTO roles (code, name, description, is_system)
SELECT
    g.name,
    initcap(replace(g.name, '-', ' ')),
    'Application role seeded from Django auth_group',
    true
FROM public.auth_group g
ON CONFLICT (code) DO NOTHING;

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
    OR (r.code = 'procurement-odm' AND p.code IN ('users.read', 'requisitions.approve'))
    OR (r.code = 'procurement-specialist' AND p.code IN ('users.read', 'sourcing.manage', 'receiving.manage'))
    OR (r.code = 'procurement-site-lead' AND p.code IN ('users.read', 'sourcing.manage', 'purchasing.approve'))
    OR (r.code = 'procurement-strategic-lead' AND p.code IN ('users.read', 'purchasing.approve'))
    OR (r.code = 'finance' AND p.code IN ('users.read', 'finance.manage'))
    OR (r.code = 'storekeeper' AND p.code IN ('users.read', 'receiving.manage', 'inventory.manage'))
    OR (r.code = 'stockroom-lead' AND p.code IN ('users.read', 'receiving.manage', 'inventory.manage'))
ON CONFLICT DO NOTHING;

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

-- Seed-only profile details.
CREATE TEMP TABLE seed_people (
    username        text PRIMARY KEY,
    job_title       text,
    manager_username text,
    line1           text,
    city            text,
    region          text,
    postal_code     text,
    country_code    char(2),
    mfa_method      varchar(20),
    mfa_primary     boolean
) ON COMMIT DROP;

INSERT INTO seed_people
    (username, job_title, manager_username, line1, city, region, postal_code, country_code, mfa_method, mfa_primary)
VALUES
    ('sysadmin', 'System Administrator', NULL, '1 Admin Plaza', 'Manila', 'Metro Manila', '1000', 'PH', 'totp', true),
    ('jdelacruz', 'Maintenance Planner', 'rgarcia', '12 Sampaguita Street', 'Calamba', 'Laguna', '4027', 'PH', NULL, false),
    ('msantos', 'Procurement Specialist', 'rgarcia', '45 Rizal Avenue', 'Calamba', 'Laguna', '4027', 'PH', NULL, false),
    ('areyes', 'ODM Reviewer', 'sysadmin', '8 Mabini Street', 'Santa Rosa', 'Laguna', '4026', 'PH', 'totp', true),
    ('rgarcia', 'Procurement Site Lead', 'lmendoza', '77 Highway Road', 'Calamba', 'Laguna', '4027', 'PH', 'webauthn', true),
    ('lmendoza', 'Procurement Strategic Lead', 'sysadmin', '9 Ayala Avenue', 'Makati', 'Metro Manila', '1226', 'PH', 'totp', true),
    ('ftorres', 'Finance Analyst', 'sysadmin', '21 Finance Drive', 'Makati', 'Metro Manila', '1226', 'PH', NULL, false),
    ('svillanueva', 'Storekeeper', 'cbautista', '3 Warehouse Lane', 'Santa Rosa', 'Laguna', '4026', 'PH', NULL, false),
    ('cbautista', 'Stockroom Lead', 'rgarcia', '5 Inventory Road', 'Santa Rosa', 'Laguna', '4026', 'PH', NULL, false);

-- ---------------------------------------------------------------------------
-- Users and profiles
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
     department_id, manager_id, employee_number, hire_date, bio,
     created_at, updated_at)
SELECT
    u.id,
    COALESCE(NULLIF(btrim(au.first_name), ''), 'User'),
    COALESCE(NULLIF(btrim(au.last_name), ''), au.username),
    COALESCE(NULLIF(btrim(au.first_name || ' ' || au.last_name), ''), au.username),
    sp.job_title,
    d.id,
    mgr.id,
    NULLIF(btrim(p.employee_id), ''),
    au.date_joined::date,
    'Seeded workspace account for ' || COALESCE(sp.job_title, 'application user') || '.',
    au.date_joined,
    now()
FROM public.auth_user au
JOIN user_mgmt.users u ON u.id = au.id
JOIN seed_people sp ON sp.username = au.username::text
LEFT JOIN public.identity_userprofile p ON p.user_id = au.id
LEFT JOIN user_mgmt.departments d ON d.name = btrim(p.department)
LEFT JOIN user_mgmt.users mgr ON mgr.username = sp.manager_username
ON CONFLICT (user_id) DO UPDATE SET
    first_name = EXCLUDED.first_name,
    last_name = EXCLUDED.last_name,
    display_name = EXCLUDED.display_name,
    job_title = EXCLUDED.job_title,
    department_id = EXCLUDED.department_id,
    manager_id = EXCLUDED.manager_id,
    employee_number = EXCLUDED.employee_number,
    hire_date = EXCLUDED.hire_date,
    bio = EXCLUDED.bio,
    updated_at = now();

-- ---------------------------------------------------------------------------
-- Contact information
-- ---------------------------------------------------------------------------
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
INSERT INTO user_emails (user_id, email, is_primary, is_verified, verified_at)
SELECT user_id, email, true, true, now()
FROM email_candidates
WHERE rank = 1
ON CONFLICT (email) DO UPDATE SET
    is_primary = true,
    is_verified = true,
    verified_at = COALESCE(user_emails.verified_at, now()),
    updated_at = now();

INSERT INTO user_phones
    (user_id, phone_e164, country_code, is_primary, is_verified, verified_at)
SELECT
    u.id,
    btrim(p.phone),
    CASE WHEN btrim(p.phone) LIKE '+63%' THEN 'PH' ELSE NULL END,
    true,
    true,
    now()
FROM public.identity_userprofile p
JOIN user_mgmt.users u ON u.id = p.user_id
WHERE p.phone ~ '^\+[1-9][0-9]{6,14}$'
ON CONFLICT (user_id, phone_e164) DO UPDATE SET
    is_primary = true,
    is_verified = true,
    verified_at = COALESCE(user_phones.verified_at, now()),
    updated_at = now();

INSERT INTO user_addresses
    (user_id, address_type, line1, city, region, postal_code,
     country_code, is_primary, created_at, updated_at)
SELECT
    u.id, 'work', sp.line1, sp.city, sp.region, sp.postal_code,
    sp.country_code, true, now(), now()
FROM seed_people sp
JOIN user_mgmt.users u ON u.username = sp.username
WHERE NOT EXISTS (
    SELECT 1
    FROM user_addresses a
    WHERE a.user_id = u.id
      AND a.address_type = 'work'
      AND a.line1 = sp.line1
);

-- ---------------------------------------------------------------------------
-- Authentication and MFA
-- ---------------------------------------------------------------------------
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
    (sp.mfa_method IS NOT NULL),
    (SELECT verified_at FROM user_mgmt.user_emails e
     WHERE e.user_id = u.id AND e.is_primary LIMIT 1),
    au.date_joined,
    now()
FROM public.auth_user au
JOIN user_mgmt.users u ON u.id = au.id
JOIN seed_people sp ON sp.username = au.username::text
ON CONFLICT (user_id) DO UPDATE SET
    password_hash = EXCLUDED.password_hash,
    password_algo = EXCLUDED.password_algo,
    password_updated_at = now(),
    must_change_password = false,
    failed_login_attempts = 0,
    locked_until = NULL,
    last_login_at = EXCLUDED.last_login_at,
    mfa_required = EXCLUDED.mfa_required,
    email_verified_at = EXCLUDED.email_verified_at,
    updated_at = now();

INSERT INTO user_mfa_methods
    (user_id, method, secret_reference, is_primary, enrolled_at,
     verified_at, created_at, updated_at)
SELECT
    u.id,
    sp.mfa_method,
    'vault://mfa/' || sp.username || '/' || sp.mfa_method,
    sp.mfa_primary,
    now() - interval '60 days',
    now() - interval '59 days',
    now() - interval '60 days',
    now()
FROM seed_people sp
JOIN user_mgmt.users u ON u.username = sp.username
WHERE sp.mfa_method IS NOT NULL
ON CONFLICT (user_id, method) DO UPDATE SET
    is_primary = EXCLUDED.is_primary,
    verified_at = EXCLUDED.verified_at,
    disabled_at = NULL,
    updated_at = now();

INSERT INTO user_mfa_methods
    (user_id, method, secret_reference, is_primary, enrolled_at,
     verified_at, created_at, updated_at)
SELECT
    u.id,
    'recovery_codes',
    'vault://mfa/sysadmin/recovery',
    false,
    now() - interval '60 days',
    now() - interval '60 days',
    now() - interval '60 days',
    now()
FROM user_mgmt.users u
WHERE u.username = 'sysadmin'
ON CONFLICT (user_id, method) DO NOTHING;

INSERT INTO user_password_history
    (user_id, password_hash, password_algo, changed_at,
     changed_by_user_id, reason)
SELECT
    ua.user_id,
    ua.password_hash,
    ua.password_algo,
    now(),
    (SELECT id FROM user_mgmt.users WHERE username = 'sysadmin'),
    'workspace_seed'
FROM user_mgmt.user_auth ua
WHERE NOT EXISTS (
    SELECT 1
    FROM user_mgmt.user_password_history h
    WHERE h.user_id = ua.user_id
      AND h.password_hash = ua.password_hash
);

-- ---------------------------------------------------------------------------
-- Roles, identities, preferences, notifications
-- ---------------------------------------------------------------------------
INSERT INTO user_roles
    (user_id, role_id, granted_by_user_id, granted_at)
SELECT
    u.id,
    r.id,
    (SELECT id FROM user_mgmt.users WHERE username = 'sysadmin'),
    now()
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
ON CONFLICT (user_id, provider_id) DO UPDATE SET
    subject = EXCLUDED.subject,
    email = EXCLUDED.email,
    last_used_at = EXCLUDED.last_used_at;

INSERT INTO user_preferences
    (user_id, locale, timezone, theme, date_format, time_format,
     week_starts_on, currency)
SELECT
    u.id,
    CASE WHEN u.username = 'sysadmin' THEN 'en_US' ELSE 'en_PH' END,
    'Asia/Manila',
    CASE WHEN u.username = 'sysadmin' THEN 'dark' ELSE 'light' END,
    'YYYY-MM-DD',
    '24h',
    1,
    'PHP'
FROM user_mgmt.users u
ON CONFLICT (user_id) DO UPDATE SET
    locale = EXCLUDED.locale,
    timezone = EXCLUDED.timezone,
    theme = EXCLUDED.theme,
    date_format = EXCLUDED.date_format,
    time_format = EXCLUDED.time_format,
    week_starts_on = EXCLUDED.week_starts_on,
    currency = EXCLUDED.currency,
    updated_at = now();

INSERT INTO user_settings (user_id, setting_key, setting_value, value_type)
SELECT u.id, 'dashboard.default_view', '{"value": "my_work"}'::jsonb, 'string'
FROM user_mgmt.users u
ON CONFLICT (user_id, setting_key) DO UPDATE SET
    setting_value = EXCLUDED.setting_value,
    value_type = EXCLUDED.value_type,
    updated_at = now();

INSERT INTO user_settings (user_id, setting_key, setting_value, value_type)
SELECT u.id, 'profile.show_email', '{"value": true}'::jsonb, 'boolean'
FROM user_mgmt.users u
ON CONFLICT (user_id, setting_key) DO UPDATE SET
    setting_value = EXCLUDED.setting_value,
    value_type = EXCLUDED.value_type,
    updated_at = now();

INSERT INTO user_settings (user_id, setting_key, setting_value, value_type)
SELECT
    u.id,
    'security.mfa_enrollment_required',
    jsonb_build_object('value', sp.mfa_method IS NOT NULL),
    'boolean'
FROM user_mgmt.users u
JOIN seed_people sp ON sp.username = u.username::text
ON CONFLICT (user_id, setting_key) DO UPDATE SET
    setting_value = EXCLUDED.setting_value,
    value_type = EXCLUDED.value_type,
    updated_at = now();

INSERT INTO user_settings (user_id, setting_key, setting_value, value_type)
SELECT u.id, 'seed.source', '{"value": "workspace_v1"}'::jsonb, 'string'
FROM user_mgmt.users u
ON CONFLICT (user_id, setting_key) DO UPDATE SET
    setting_value = EXCLUDED.setting_value,
    value_type = EXCLUDED.value_type,
    updated_at = now();

INSERT INTO user_notification_preferences
    (user_id, notification_type_id, channel_id, enabled)
SELECT
    u.id,
    nt.id,
    nc.id,
    CASE
        WHEN nc.code IN ('email', 'in_app') THEN true
        WHEN nc.code = 'sms'
             AND u.username = 'sysadmin'
             AND nt.code = 'security_alert' THEN true
        WHEN nc.code = 'push'
             AND u.username IN ('sysadmin', 'rgarcia', 'lmendoza')
             AND nt.code IN ('security_alert', 'approval_request') THEN true
        ELSE false
    END
FROM user_mgmt.users u
CROSS JOIN notification_types nt
CROSS JOIN notification_channels nc
ON CONFLICT (user_id, notification_type_id, channel_id) DO UPDATE SET
    enabled = EXCLUDED.enabled,
    updated_at = now();

-- ---------------------------------------------------------------------------
-- Login history, audit, migration traceability
-- ---------------------------------------------------------------------------
INSERT INTO user_login_history
    (user_id, login_at, success, failure_reason, ip, user_agent, mfa_used)
SELECT
    u.id,
    au.last_login,
    true,
    NULL,
    '203.0.113.10'::inet,
    'Seeded login',
    (sp.mfa_method IS NOT NULL)
FROM public.auth_user au
JOIN user_mgmt.users u ON u.id = au.id
JOIN seed_people sp ON sp.username = au.username::text
WHERE au.last_login IS NOT NULL
  AND NOT EXISTS (
      SELECT 1
      FROM user_login_history h
      WHERE h.user_id = u.id
        AND h.login_at = au.last_login
  );

INSERT INTO user_audit_log
    (actor_user_id, target_user_id, action, before_data, after_data, ip, created_at)
SELECT
    (SELECT id FROM user_mgmt.users WHERE username = 'sysadmin'),
    u.id,
    'user.seeded',
    '{}'::jsonb,
    jsonb_build_object(
        'source', 'workspace_v1',
        'username', u.username,
        'email', e.email
    ),
    '203.0.113.10'::inet,
    now()
FROM user_mgmt.users u
LEFT JOIN user_mgmt.user_emails e ON e.user_id = u.id AND e.is_primary
WHERE NOT EXISTS (
    SELECT 1
    FROM user_audit_log l
    WHERE l.action = 'user.seeded'
      AND l.target_user_id = u.id
);

INSERT INTO user_migration_map
    (legacy_system, legacy_user_id, user_id, notes)
SELECT
    'workspace_v1',
    u.username::text,
    u.id,
    'Seeded clean workspace user'
FROM user_mgmt.users u
ON CONFLICT DO NOTHING;

COMMIT;
