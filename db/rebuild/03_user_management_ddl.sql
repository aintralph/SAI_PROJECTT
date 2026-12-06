-- DDL-only user management schema (no demo seed)
-- Generated from db/user_management_schema.sql

-- ============================================================================
-- SAI user management schema
-- Target: PostgreSQL 14+ (tested on Supabase PostgreSQL)
--
-- This file contains DDL only. Legacy user data is imported by
-- 04_user_management_migration.sql.
--
-- WARNING: This script drops and recreates the `user_mgmt` schema.
-- It does not touch the application's public schema.
-- ============================================================================

BEGIN;

CREATE EXTENSION IF NOT EXISTS citext WITH SCHEMA extensions;
CREATE EXTENSION IF NOT EXISTS pgcrypto WITH SCHEMA extensions;

DROP SCHEMA IF EXISTS user_mgmt CASCADE;
CREATE SCHEMA user_mgmt;
SET search_path TO user_mgmt, public, extensions;

-- ----------------------------------------------------------------------------
-- Shared trigger: maintain updated_at on mutable rows
-- ----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION set_updated_at()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$;

-- ----------------------------------------------------------------------------
-- Organization
-- ----------------------------------------------------------------------------
CREATE TABLE departments (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code            citext NOT NULL UNIQUE,
    name            varchar(160) NOT NULL,
    parent_id       bigint REFERENCES departments(id) ON DELETE SET NULL,
    is_active       boolean NOT NULL DEFAULT true,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT departments_code_not_blank CHECK (length(btrim(code::text)) > 0),
    CONSTRAINT departments_name_not_blank CHECK (length(btrim(name)) > 0)
);

-- ----------------------------------------------------------------------------
-- Identity core
-- ----------------------------------------------------------------------------
CREATE TABLE users (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    public_id       uuid NOT NULL DEFAULT gen_random_uuid() UNIQUE,
    username        citext NOT NULL UNIQUE,
    status          varchar(20) NOT NULL DEFAULT 'active',
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    deleted_at      timestamptz,
    CONSTRAINT users_username_not_blank CHECK (length(btrim(username::text)) > 0),
    CONSTRAINT users_status_valid CHECK (
        status IN ('active', 'inactive', 'suspended', 'pending', 'locked')
    )
);

CREATE TABLE user_profiles (
    user_id             bigint PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    first_name          varchar(100) NOT NULL,
    middle_name         varchar(100),
    last_name           varchar(100) NOT NULL,
    display_name        varchar(220),
    preferred_name      varchar(100),
    pronouns            varchar(40),
    job_title           varchar(160),
    department_id       bigint REFERENCES departments(id) ON DELETE SET NULL,
    manager_id          bigint REFERENCES users(id) ON DELETE SET NULL,
    employee_number     varchar(40) UNIQUE,
    hire_date           date,
    bio                 text,
    avatar_url          text,
    created_at          timestamptz NOT NULL DEFAULT now(),
    updated_at          timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT user_profiles_names_not_blank CHECK (
        length(btrim(first_name)) > 0 AND length(btrim(last_name)) > 0
    ),
    CONSTRAINT user_profiles_not_own_manager CHECK (manager_id IS NULL OR manager_id <> user_id)
);

-- ----------------------------------------------------------------------------
-- Contact information (normalized by type)
-- ----------------------------------------------------------------------------
CREATE TABLE user_emails (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id         bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    email           citext NOT NULL,
    is_primary      boolean NOT NULL DEFAULT false,
    is_verified     boolean NOT NULL DEFAULT false,
    verified_at     timestamptz,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT user_emails_format CHECK (
        email ~* '^[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}$'
    ),
    CONSTRAINT user_emails_unique_address UNIQUE (email),
    CONSTRAINT user_emails_unique_per_user UNIQUE (user_id, email),
    CONSTRAINT user_emails_verification_consistent CHECK (
        (is_verified AND verified_at IS NOT NULL)
        OR (NOT is_verified AND verified_at IS NULL)
    )
);

CREATE TABLE user_phones (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id         bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    phone_e164      varchar(20) NOT NULL,
    country_code    char(2),
    is_primary      boolean NOT NULL DEFAULT false,
    is_verified     boolean NOT NULL DEFAULT false,
    verified_at     timestamptz,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT user_phones_e164 CHECK (phone_e164 ~ '^\+[1-9][0-9]{6,14}$'),
    CONSTRAINT user_phones_country CHECK (
        country_code IS NULL OR country_code ~ '^[A-Z]{2}$'
    ),
    CONSTRAINT user_phones_unique_per_user UNIQUE (user_id, phone_e164),
    CONSTRAINT user_phones_verification_consistent CHECK (
        (is_verified AND verified_at IS NOT NULL)
        OR (NOT is_verified AND verified_at IS NULL)
    )
);

CREATE TABLE user_addresses (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id         bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    address_type    varchar(20) NOT NULL DEFAULT 'home',
    line1           varchar(200) NOT NULL,
    line2           varchar(200),
    city            varchar(120) NOT NULL,
    region          varchar(120),
    postal_code     varchar(30),
    country_code    char(2) NOT NULL,
    is_primary      boolean NOT NULL DEFAULT false,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT user_addresses_type_valid CHECK (
        address_type IN ('home', 'work', 'billing', 'shipping', 'other')
    ),
    CONSTRAINT user_addresses_country CHECK (country_code ~ '^[A-Z]{2}$'),
    CONSTRAINT user_addresses_lines_not_blank CHECK (
        length(btrim(line1)) > 0 AND length(btrim(city)) > 0
    )
);

-- ----------------------------------------------------------------------------
-- Authentication metadata
-- ----------------------------------------------------------------------------
CREATE TABLE user_auth (
    user_id                 bigint PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    password_hash           text NOT NULL,
    password_algo           varchar(40) NOT NULL,
    password_updated_at     timestamptz NOT NULL DEFAULT now(),
    must_change_password    boolean NOT NULL DEFAULT false,
    failed_login_attempts   smallint NOT NULL DEFAULT 0,
    locked_until            timestamptz,
    last_login_at           timestamptz,
    last_login_ip           inet,
    last_login_user_agent   text,
    mfa_required            boolean NOT NULL DEFAULT false,
    email_verified_at       timestamptz,
    phone_verified_at       timestamptz,
    created_at              timestamptz NOT NULL DEFAULT now(),
    updated_at              timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT user_auth_hash_not_blank CHECK (length(btrim(password_hash)) > 0),
    CONSTRAINT user_auth_algo_valid CHECK (
        password_algo IN (
            'bcrypt', 'argon2id', 'pbkdf2_sha256', 'scrypt',
            'django_pbkdf2_sha256', 'django_argon2', 'django_bcrypt'
        )
    ),
    CONSTRAINT user_auth_failed_attempts_non_negative CHECK (failed_login_attempts >= 0)
);

CREATE TABLE user_mfa_methods (
    id                  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id             bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    method              varchar(20) NOT NULL,
    secret_reference    text,
    is_primary          boolean NOT NULL DEFAULT false,
    enrolled_at         timestamptz NOT NULL DEFAULT now(),
    verified_at         timestamptz,
    disabled_at         timestamptz,
    created_at          timestamptz NOT NULL DEFAULT now(),
    updated_at          timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT user_mfa_method_valid CHECK (
        method IN ('totp', 'webauthn', 'sms', 'email', 'recovery_codes')
    ),
    CONSTRAINT user_mfa_unique_method UNIQUE (user_id, method),
    CONSTRAINT user_mfa_disabled_after_enrollment CHECK (
        disabled_at IS NULL OR disabled_at >= enrolled_at
    ),
    CONSTRAINT user_mfa_verified_after_enrollment CHECK (
        verified_at IS NULL OR verified_at >= enrolled_at
    )
);

CREATE TABLE user_password_history (
    id                      bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id                 bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    password_hash           text NOT NULL,
    password_algo           varchar(40) NOT NULL,
    changed_at              timestamptz NOT NULL DEFAULT now(),
    changed_by_user_id      bigint REFERENCES users(id) ON DELETE SET NULL,
    reason                  varchar(120) NOT NULL DEFAULT 'password_change',
    CONSTRAINT user_password_history_hash_not_blank CHECK (length(btrim(password_hash)) > 0)
);

CREATE TABLE user_sessions (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at      timestamptz NOT NULL DEFAULT now(),
    last_seen_at    timestamptz NOT NULL DEFAULT now(),
    expires_at      timestamptz NOT NULL,
    revoked_at      timestamptz,
    ip              inet,
    user_agent      text,
    CONSTRAINT user_sessions_expiry_after_creation CHECK (expires_at > created_at),
    CONSTRAINT user_sessions_revocation_after_creation CHECK (
        revoked_at IS NULL OR revoked_at >= created_at
    )
);

CREATE TABLE user_login_history (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id         bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    login_at        timestamptz NOT NULL DEFAULT now(),
    success         boolean NOT NULL,
    failure_reason  varchar(120),
    ip              inet,
    user_agent      text,
    mfa_used        boolean NOT NULL DEFAULT false,
    session_id      uuid,
    CONSTRAINT user_login_history_outcome_consistent CHECK (
        (success AND failure_reason IS NULL)
        OR (NOT success AND failure_reason IS NOT NULL)
    )
);

-- ----------------------------------------------------------------------------
-- Authorization (RBAC)
-- ----------------------------------------------------------------------------
CREATE TABLE roles (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code            citext NOT NULL UNIQUE,
    name            varchar(120) NOT NULL,
    description     text,
    is_system       boolean NOT NULL DEFAULT false,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT roles_code_not_blank CHECK (length(btrim(code::text)) > 0),
    CONSTRAINT roles_name_not_blank CHECK (length(btrim(name)) > 0)
);

CREATE TABLE permissions (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code            citext NOT NULL UNIQUE,
    name            varchar(160) NOT NULL,
    description     text,
    created_at      timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT permissions_code_not_blank CHECK (length(btrim(code::text)) > 0)
);

CREATE TABLE role_permissions (
    role_id         bigint NOT NULL REFERENCES roles(id) ON DELETE CASCADE,
    permission_id   bigint NOT NULL REFERENCES permissions(id) ON DELETE CASCADE,
    granted_at      timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (role_id, permission_id)
);

CREATE TABLE user_roles (
    user_id             bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role_id             bigint NOT NULL REFERENCES roles(id) ON DELETE CASCADE,
    granted_by_user_id  bigint REFERENCES users(id) ON DELETE SET NULL,
    granted_at          timestamptz NOT NULL DEFAULT now(),
    expires_at          timestamptz,
    PRIMARY KEY (user_id, role_id),
    CONSTRAINT user_roles_expiry_after_grant CHECK (
        expires_at IS NULL OR expires_at > granted_at
    )
);

-- ----------------------------------------------------------------------------
-- External identities / SSO
-- ----------------------------------------------------------------------------
CREATE TABLE auth_providers (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code            citext NOT NULL UNIQUE,
    name            varchar(120) NOT NULL,
    is_active       boolean NOT NULL DEFAULT true,
    created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE user_identities (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id         bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    provider_id     bigint NOT NULL REFERENCES auth_providers(id) ON DELETE CASCADE,
    subject         varchar(255) NOT NULL,
    email           citext,
    created_at      timestamptz NOT NULL DEFAULT now(),
    last_used_at    timestamptz,
    CONSTRAINT user_identities_subject_not_blank CHECK (length(btrim(subject)) > 0),
    CONSTRAINT user_identities_unique_external UNIQUE (provider_id, subject),
    CONSTRAINT user_identities_unique_provider_per_user UNIQUE (user_id, provider_id)
);

-- ----------------------------------------------------------------------------
-- Preferences and granular settings
-- ----------------------------------------------------------------------------
CREATE TABLE user_preferences (
    user_id                 bigint PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    locale                  varchar(12) NOT NULL DEFAULT 'en_US',
    timezone                varchar(64) NOT NULL DEFAULT 'UTC',
    theme                   varchar(10) NOT NULL DEFAULT 'system',
    date_format             varchar(20) NOT NULL DEFAULT 'YYYY-MM-DD',
    time_format             varchar(12) NOT NULL DEFAULT '24h',
    week_starts_on          smallint NOT NULL DEFAULT 1,
    currency                char(3) NOT NULL DEFAULT 'USD',
    created_at              timestamptz NOT NULL DEFAULT now(),
    updated_at              timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT user_preferences_locale_format CHECK (
        locale ~ '^[a-z]{2,3}([_-][A-Z]{2})?$'
    ),
    CONSTRAINT user_preferences_timezone_not_blank CHECK (length(btrim(timezone)) > 0),
    CONSTRAINT user_preferences_theme_valid CHECK (
        theme IN ('light', 'dark', 'system')
    ),
    CONSTRAINT user_preferences_week_start_valid CHECK (week_starts_on BETWEEN 0 AND 6),
    CONSTRAINT user_preferences_currency_valid CHECK (currency ~ '^[A-Z]{3}$')
);

CREATE TABLE user_settings (
    user_id         bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    setting_key     varchar(80) NOT NULL,
    setting_value   jsonb NOT NULL DEFAULT '{}'::jsonb,
    value_type      varchar(12) NOT NULL DEFAULT 'json',
    updated_at      timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, setting_key),
    CONSTRAINT user_settings_key_not_blank CHECK (length(btrim(setting_key)) > 0),
    CONSTRAINT user_settings_type_valid CHECK (
        value_type IN ('string', 'number', 'boolean', 'json', 'array')
    )
);

CREATE TABLE notification_types (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code            citext NOT NULL UNIQUE,
    name            varchar(120) NOT NULL,
    is_active       boolean NOT NULL DEFAULT true
);

CREATE TABLE notification_channels (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code            citext NOT NULL UNIQUE,
    name            varchar(80) NOT NULL,
    is_active       boolean NOT NULL DEFAULT true
);

CREATE TABLE user_notification_preferences (
    user_id                 bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    notification_type_id    bigint NOT NULL REFERENCES notification_types(id) ON DELETE CASCADE,
    channel_id              bigint NOT NULL REFERENCES notification_channels(id) ON DELETE CASCADE,
    enabled                 boolean NOT NULL DEFAULT true,
    updated_at              timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, notification_type_id, channel_id)
);

-- ----------------------------------------------------------------------------
-- Audit and migration traceability
-- ----------------------------------------------------------------------------
CREATE TABLE user_audit_log (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    actor_user_id   bigint REFERENCES users(id) ON DELETE SET NULL,
    target_user_id  bigint REFERENCES users(id) ON DELETE SET NULL,
    action          varchar(80) NOT NULL,
    before_data     jsonb NOT NULL DEFAULT '{}'::jsonb,
    after_data      jsonb NOT NULL DEFAULT '{}'::jsonb,
    ip              inet,
    created_at      timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT user_audit_action_not_blank CHECK (length(btrim(action)) > 0)
);

CREATE TABLE user_migration_map (
    legacy_system   varchar(60) NOT NULL,
    legacy_user_id  varchar(120) NOT NULL,
    user_id         bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    migrated_at     timestamptz NOT NULL DEFAULT now(),
    notes           text,
    PRIMARY KEY (legacy_system, legacy_user_id),
    CONSTRAINT user_migration_unique_user_per_system UNIQUE (user_id, legacy_system)
);

-- ----------------------------------------------------------------------------
-- Partial unique indexes for "one primary" semantics
-- ----------------------------------------------------------------------------
CREATE UNIQUE INDEX uq_user_emails_one_primary
    ON user_emails (user_id)
    WHERE is_primary;

CREATE UNIQUE INDEX uq_user_phones_one_primary
    ON user_phones (user_id)
    WHERE is_primary;

CREATE UNIQUE INDEX uq_user_addresses_one_primary_per_type
    ON user_addresses (user_id, address_type)
    WHERE is_primary;

CREATE UNIQUE INDEX uq_user_mfa_one_primary
    ON user_mfa_methods (user_id)
    WHERE is_primary AND disabled_at IS NULL;

-- ----------------------------------------------------------------------------
-- Performance indexes
-- ----------------------------------------------------------------------------
CREATE INDEX idx_users_status ON users (status) WHERE deleted_at IS NULL;
CREATE INDEX idx_users_created_at ON users (created_at DESC);
CREATE INDEX idx_user_profiles_department ON user_profiles (department_id);
CREATE INDEX idx_user_profiles_manager ON user_profiles (manager_id);
CREATE INDEX idx_user_emails_user ON user_emails (user_id);
CREATE INDEX idx_user_emails_verified ON user_emails (is_verified) WHERE is_verified;
CREATE INDEX idx_user_phones_user ON user_phones (user_id);
CREATE INDEX idx_user_addresses_user ON user_addresses (user_id);
CREATE INDEX idx_user_auth_locked_until ON user_auth (locked_until) WHERE locked_until IS NOT NULL;
CREATE INDEX idx_user_auth_last_login ON user_auth (last_login_at DESC);
CREATE INDEX idx_user_mfa_user_active ON user_mfa_methods (user_id) WHERE disabled_at IS NULL;
CREATE INDEX idx_user_password_history_user_changed ON user_password_history (user_id, changed_at DESC);
CREATE INDEX idx_user_sessions_active ON user_sessions (user_id, expires_at)
    WHERE revoked_at IS NULL;
CREATE INDEX idx_user_login_history_user_time ON user_login_history (user_id, login_at DESC);
CREATE INDEX idx_user_login_history_ip ON user_login_history (ip);
CREATE INDEX idx_user_login_history_failures ON user_login_history (login_at DESC)
    WHERE NOT success;
CREATE INDEX idx_roles_code ON roles (code);
CREATE INDEX idx_user_roles_role ON user_roles (role_id);
CREATE INDEX idx_user_roles_user ON user_roles (user_id);
CREATE INDEX idx_user_identities_provider ON user_identities (provider_id, subject);
CREATE INDEX idx_user_preferences_timezone ON user_preferences (timezone);
CREATE INDEX idx_user_preferences_theme ON user_preferences (theme);
CREATE INDEX idx_user_settings_value_gin ON user_settings USING gin (setting_value jsonb_path_ops);
CREATE INDEX idx_user_notification_preferences_user ON user_notification_preferences (user_id);
CREATE INDEX idx_user_audit_log_target ON user_audit_log (target_user_id, created_at DESC);
CREATE INDEX idx_user_audit_log_actor ON user_audit_log (actor_user_id, created_at DESC);
CREATE INDEX idx_user_migration_map_user ON user_migration_map (user_id);

-- ----------------------------------------------------------------------------
-- updated_at triggers
-- ----------------------------------------------------------------------------
CREATE TRIGGER trg_departments_updated_at
    BEFORE UPDATE ON departments
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_users_updated_at
    BEFORE UPDATE ON users
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_user_profiles_updated_at
    BEFORE UPDATE ON user_profiles
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_user_emails_updated_at
    BEFORE UPDATE ON user_emails
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_user_phones_updated_at
    BEFORE UPDATE ON user_phones
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_user_addresses_updated_at
    BEFORE UPDATE ON user_addresses
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_user_auth_updated_at
    BEFORE UPDATE ON user_auth
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_user_mfa_methods_updated_at
    BEFORE UPDATE ON user_mfa_methods
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_roles_updated_at
    BEFORE UPDATE ON roles
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_user_preferences_updated_at
    BEFORE UPDATE ON user_preferences
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_user_settings_updated_at
    BEFORE UPDATE ON user_settings
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_user_notification_preferences_updated_at
    BEFORE UPDATE ON user_notification_preferences
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- ----------------------------------------------------------------------------
-- Read views
-- ----------------------------------------------------------------------------
CREATE VIEW v_user_directory AS
SELECT
    u.id,
    u.public_id,
    u.username,
    u.status,
    u.created_at,
    p.first_name,
    p.last_name,
    COALESCE(p.display_name, p.first_name || ' ' || p.last_name) AS display_name,
    p.job_title,
    d.name AS department,
    e.email AS primary_email,
    ph.phone_e164 AS primary_phone,
    COALESCE(string_agg(DISTINCT r.code::text, ', ' ORDER BY r.code::text), '') AS roles
FROM users u
LEFT JOIN user_profiles p ON p.user_id = u.id
LEFT JOIN departments d ON d.id = p.department_id
LEFT JOIN user_emails e ON e.user_id = u.id AND e.is_primary
LEFT JOIN user_phones ph ON ph.user_id = u.id AND ph.is_primary
LEFT JOIN user_roles ur ON ur.user_id = u.id
LEFT JOIN roles r ON r.id = ur.role_id
WHERE u.deleted_at IS NULL
GROUP BY
    u.id, u.public_id, u.username, u.status, u.created_at,
    p.first_name, p.last_name, p.display_name, p.job_title,
    d.name, e.email, ph.phone_e164;

CREATE VIEW v_user_mfa_status AS
SELECT
    u.id AS user_id,
    u.username,
    EXISTS (
        SELECT 1
        FROM user_mfa_methods m
        WHERE m.user_id = u.id AND m.disabled_at IS NULL
    ) AS mfa_enabled,
    (
        SELECT count(*)
        FROM user_mfa_methods m
        WHERE m.user_id = u.id AND m.disabled_at IS NULL
    ) AS active_method_count
FROM users u;

-- ============================================================================

COMMIT;
