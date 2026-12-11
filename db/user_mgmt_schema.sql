--
-- PostgreSQL database dump
--

\restrict HgGKgwD2SAP7l7f2EuLUU1x35yNIw5Y6TBlY4VGX1gkzxf6NcttMuj8FJKW56Si

-- Dumped from database version 17.12
-- Dumped by pg_dump version 18.1

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET transaction_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: user_mgmt; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA user_mgmt;


--
-- Name: set_updated_at(); Type: FUNCTION; Schema: user_mgmt; Owner: -
--

CREATE FUNCTION user_mgmt.set_updated_at() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$;


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: auth_providers; Type: TABLE; Schema: user_mgmt; Owner: -
--

CREATE TABLE user_mgmt.auth_providers (
    id bigint NOT NULL,
    code extensions.citext NOT NULL,
    name character varying(120) NOT NULL,
    is_active boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);
ALTER TABLE ONLY user_mgmt.auth_providers ALTER COLUMN id SET (pg_attver=136823128);
ALTER TABLE ONLY user_mgmt.auth_providers ALTER COLUMN code SET (pg_attver=136823128);
ALTER TABLE ONLY user_mgmt.auth_providers ALTER COLUMN name SET (pg_attver=136823128);
ALTER TABLE ONLY user_mgmt.auth_providers ALTER COLUMN is_active SET (pg_attver=136823128);
ALTER TABLE ONLY user_mgmt.auth_providers ALTER COLUMN created_at SET (pg_attver=136823128);


--
-- Name: auth_providers_id_seq; Type: SEQUENCE; Schema: user_mgmt; Owner: -
--

ALTER TABLE user_mgmt.auth_providers ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME user_mgmt.auth_providers_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: departments; Type: TABLE; Schema: user_mgmt; Owner: -
--

CREATE TABLE user_mgmt.departments (
    id bigint NOT NULL,
    code extensions.citext NOT NULL,
    name character varying(160) NOT NULL,
    parent_id bigint,
    is_active boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT departments_code_not_blank CHECK ((length(btrim((code)::text)) > 0)),
    CONSTRAINT departments_name_not_blank CHECK ((length(btrim((name)::text)) > 0))
);
ALTER TABLE ONLY user_mgmt.departments ALTER COLUMN id SET (pg_attver=136209648);
ALTER TABLE ONLY user_mgmt.departments ALTER COLUMN code SET (pg_attver=136209648);
ALTER TABLE ONLY user_mgmt.departments ALTER COLUMN name SET (pg_attver=136209648);
ALTER TABLE ONLY user_mgmt.departments ALTER COLUMN parent_id SET (pg_attver=136209648);
ALTER TABLE ONLY user_mgmt.departments ALTER COLUMN is_active SET (pg_attver=136209648);
ALTER TABLE ONLY user_mgmt.departments ALTER COLUMN created_at SET (pg_attver=136209648);
ALTER TABLE ONLY user_mgmt.departments ALTER COLUMN updated_at SET (pg_attver=136209648);


--
-- Name: departments_id_seq; Type: SEQUENCE; Schema: user_mgmt; Owner: -
--

ALTER TABLE user_mgmt.departments ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME user_mgmt.departments_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: notification_channels; Type: TABLE; Schema: user_mgmt; Owner: -
--

CREATE TABLE user_mgmt.notification_channels (
    id bigint NOT NULL,
    code extensions.citext NOT NULL,
    name character varying(80) NOT NULL,
    is_active boolean DEFAULT true NOT NULL
);
ALTER TABLE ONLY user_mgmt.notification_channels ALTER COLUMN id SET (pg_attver=137000344);
ALTER TABLE ONLY user_mgmt.notification_channels ALTER COLUMN code SET (pg_attver=137000344);
ALTER TABLE ONLY user_mgmt.notification_channels ALTER COLUMN name SET (pg_attver=137000344);
ALTER TABLE ONLY user_mgmt.notification_channels ALTER COLUMN is_active SET (pg_attver=137000344);


--
-- Name: notification_channels_id_seq; Type: SEQUENCE; Schema: user_mgmt; Owner: -
--

ALTER TABLE user_mgmt.notification_channels ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME user_mgmt.notification_channels_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: notification_types; Type: TABLE; Schema: user_mgmt; Owner: -
--

CREATE TABLE user_mgmt.notification_types (
    id bigint NOT NULL,
    code extensions.citext NOT NULL,
    name character varying(120) NOT NULL,
    is_active boolean DEFAULT true NOT NULL
);
ALTER TABLE ONLY user_mgmt.notification_types ALTER COLUMN id SET (pg_attver=136972248);
ALTER TABLE ONLY user_mgmt.notification_types ALTER COLUMN code SET (pg_attver=136972248);
ALTER TABLE ONLY user_mgmt.notification_types ALTER COLUMN name SET (pg_attver=136972248);
ALTER TABLE ONLY user_mgmt.notification_types ALTER COLUMN is_active SET (pg_attver=136972248);


--
-- Name: notification_types_id_seq; Type: SEQUENCE; Schema: user_mgmt; Owner: -
--

ALTER TABLE user_mgmt.notification_types ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME user_mgmt.notification_types_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: permissions; Type: TABLE; Schema: user_mgmt; Owner: -
--

CREATE TABLE user_mgmt.permissions (
    id bigint NOT NULL,
    code extensions.citext NOT NULL,
    name character varying(160) NOT NULL,
    description text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT permissions_code_not_blank CHECK ((length(btrim((code)::text)) > 0))
);
ALTER TABLE ONLY user_mgmt.permissions ALTER COLUMN id SET (pg_attver=136734968);
ALTER TABLE ONLY user_mgmt.permissions ALTER COLUMN code SET (pg_attver=136734968);
ALTER TABLE ONLY user_mgmt.permissions ALTER COLUMN name SET (pg_attver=136734968);
ALTER TABLE ONLY user_mgmt.permissions ALTER COLUMN description SET (pg_attver=136734968);
ALTER TABLE ONLY user_mgmt.permissions ALTER COLUMN created_at SET (pg_attver=136734968);


--
-- Name: permissions_id_seq; Type: SEQUENCE; Schema: user_mgmt; Owner: -
--

ALTER TABLE user_mgmt.permissions ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME user_mgmt.permissions_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: role_permissions; Type: TABLE; Schema: user_mgmt; Owner: -
--

CREATE TABLE user_mgmt.role_permissions (
    role_id bigint NOT NULL,
    permission_id bigint NOT NULL,
    granted_at timestamp with time zone DEFAULT now() NOT NULL
);
ALTER TABLE ONLY user_mgmt.role_permissions ALTER COLUMN role_id SET (pg_attver=136765040);
ALTER TABLE ONLY user_mgmt.role_permissions ALTER COLUMN permission_id SET (pg_attver=136765040);
ALTER TABLE ONLY user_mgmt.role_permissions ALTER COLUMN granted_at SET (pg_attver=136765040);


--
-- Name: roles; Type: TABLE; Schema: user_mgmt; Owner: -
--

CREATE TABLE user_mgmt.roles (
    id bigint NOT NULL,
    code extensions.citext NOT NULL,
    name character varying(120) NOT NULL,
    description text,
    is_system boolean DEFAULT false NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT roles_code_not_blank CHECK ((length(btrim((code)::text)) > 0)),
    CONSTRAINT roles_name_not_blank CHECK ((length(btrim((name)::text)) > 0))
);
ALTER TABLE ONLY user_mgmt.roles ALTER COLUMN id SET (pg_attver=136693712);
ALTER TABLE ONLY user_mgmt.roles ALTER COLUMN code SET (pg_attver=136693712);
ALTER TABLE ONLY user_mgmt.roles ALTER COLUMN name SET (pg_attver=136693712);
ALTER TABLE ONLY user_mgmt.roles ALTER COLUMN description SET (pg_attver=136693712);
ALTER TABLE ONLY user_mgmt.roles ALTER COLUMN is_system SET (pg_attver=136693712);
ALTER TABLE ONLY user_mgmt.roles ALTER COLUMN created_at SET (pg_attver=136693712);
ALTER TABLE ONLY user_mgmt.roles ALTER COLUMN updated_at SET (pg_attver=136693712);


--
-- Name: roles_id_seq; Type: SEQUENCE; Schema: user_mgmt; Owner: -
--

ALTER TABLE user_mgmt.roles ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME user_mgmt.roles_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: user_addresses; Type: TABLE; Schema: user_mgmt; Owner: -
--

CREATE TABLE user_mgmt.user_addresses (
    id bigint NOT NULL,
    user_id bigint NOT NULL,
    address_type character varying(20) DEFAULT 'home'::character varying NOT NULL,
    line1 character varying(200) NOT NULL,
    line2 character varying(200),
    city character varying(120) NOT NULL,
    region character varying(120),
    postal_code character varying(30),
    country_code character(2) NOT NULL,
    is_primary boolean DEFAULT false NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT user_addresses_country CHECK ((country_code ~ '^[A-Z]{2}$'::text)),
    CONSTRAINT user_addresses_lines_not_blank CHECK (((length(btrim((line1)::text)) > 0) AND (length(btrim((city)::text)) > 0))),
    CONSTRAINT user_addresses_type_valid CHECK (((address_type)::text = ANY ((ARRAY['home'::character varying, 'work'::character varying, 'billing'::character varying, 'shipping'::character varying, 'other'::character varying])::text[])))
);
ALTER TABLE ONLY user_mgmt.user_addresses ALTER COLUMN id SET (pg_attver=136436784);
ALTER TABLE ONLY user_mgmt.user_addresses ALTER COLUMN user_id SET (pg_attver=136436784);
ALTER TABLE ONLY user_mgmt.user_addresses ALTER COLUMN address_type SET (pg_attver=136436784);
ALTER TABLE ONLY user_mgmt.user_addresses ALTER COLUMN line1 SET (pg_attver=136436784);
ALTER TABLE ONLY user_mgmt.user_addresses ALTER COLUMN line2 SET (pg_attver=136436784);
ALTER TABLE ONLY user_mgmt.user_addresses ALTER COLUMN city SET (pg_attver=136436784);
ALTER TABLE ONLY user_mgmt.user_addresses ALTER COLUMN region SET (pg_attver=136436784);
ALTER TABLE ONLY user_mgmt.user_addresses ALTER COLUMN postal_code SET (pg_attver=136436784);
ALTER TABLE ONLY user_mgmt.user_addresses ALTER COLUMN country_code SET (pg_attver=136436784);
ALTER TABLE ONLY user_mgmt.user_addresses ALTER COLUMN is_primary SET (pg_attver=136436784);
ALTER TABLE ONLY user_mgmt.user_addresses ALTER COLUMN created_at SET (pg_attver=136436784);
ALTER TABLE ONLY user_mgmt.user_addresses ALTER COLUMN updated_at SET (pg_attver=136436784);


--
-- Name: user_addresses_id_seq; Type: SEQUENCE; Schema: user_mgmt; Owner: -
--

ALTER TABLE user_mgmt.user_addresses ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME user_mgmt.user_addresses_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: user_audit_log; Type: TABLE; Schema: user_mgmt; Owner: -
--

CREATE TABLE user_mgmt.user_audit_log (
    id bigint NOT NULL,
    actor_user_id bigint,
    target_user_id bigint,
    action character varying(80) NOT NULL,
    before_data jsonb DEFAULT '{}'::jsonb NOT NULL,
    after_data jsonb DEFAULT '{}'::jsonb NOT NULL,
    ip inet,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT user_audit_action_not_blank CHECK ((length(btrim((action)::text)) > 0))
);
ALTER TABLE ONLY user_mgmt.user_audit_log ALTER COLUMN id SET (pg_attver=137059032);
ALTER TABLE ONLY user_mgmt.user_audit_log ALTER COLUMN actor_user_id SET (pg_attver=137059032);
ALTER TABLE ONLY user_mgmt.user_audit_log ALTER COLUMN target_user_id SET (pg_attver=137059032);
ALTER TABLE ONLY user_mgmt.user_audit_log ALTER COLUMN action SET (pg_attver=137059032);
ALTER TABLE ONLY user_mgmt.user_audit_log ALTER COLUMN before_data SET (pg_attver=137059032);
ALTER TABLE ONLY user_mgmt.user_audit_log ALTER COLUMN after_data SET (pg_attver=137059032);
ALTER TABLE ONLY user_mgmt.user_audit_log ALTER COLUMN ip SET (pg_attver=137059032);
ALTER TABLE ONLY user_mgmt.user_audit_log ALTER COLUMN created_at SET (pg_attver=137059032);


--
-- Name: user_audit_log_id_seq; Type: SEQUENCE; Schema: user_mgmt; Owner: -
--

ALTER TABLE user_mgmt.user_audit_log ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME user_mgmt.user_audit_log_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: user_auth; Type: TABLE; Schema: user_mgmt; Owner: -
--

CREATE TABLE user_mgmt.user_auth (
    user_id bigint NOT NULL,
    password_hash text NOT NULL,
    password_algo character varying(40) NOT NULL,
    password_updated_at timestamp with time zone DEFAULT now() NOT NULL,
    must_change_password boolean DEFAULT false NOT NULL,
    failed_login_attempts smallint DEFAULT 0 NOT NULL,
    locked_until timestamp with time zone,
    last_login_at timestamp with time zone,
    last_login_ip inet,
    last_login_user_agent text,
    mfa_required boolean DEFAULT false NOT NULL,
    email_verified_at timestamp with time zone,
    phone_verified_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT user_auth_algo_valid CHECK (((password_algo)::text = ANY ((ARRAY['bcrypt'::character varying, 'argon2id'::character varying, 'pbkdf2_sha256'::character varying, 'scrypt'::character varying, 'django_pbkdf2_sha256'::character varying, 'django_argon2'::character varying, 'django_bcrypt'::character varying])::text[]))),
    CONSTRAINT user_auth_failed_attempts_non_negative CHECK ((failed_login_attempts >= 0)),
    CONSTRAINT user_auth_hash_not_blank CHECK ((length(btrim(password_hash)) > 0))
);
ALTER TABLE ONLY user_mgmt.user_auth ALTER COLUMN user_id SET (pg_attver=136480672);
ALTER TABLE ONLY user_mgmt.user_auth ALTER COLUMN password_hash SET (pg_attver=136480672);
ALTER TABLE ONLY user_mgmt.user_auth ALTER COLUMN password_algo SET (pg_attver=136480672);
ALTER TABLE ONLY user_mgmt.user_auth ALTER COLUMN password_updated_at SET (pg_attver=136480672);
ALTER TABLE ONLY user_mgmt.user_auth ALTER COLUMN must_change_password SET (pg_attver=136480672);
ALTER TABLE ONLY user_mgmt.user_auth ALTER COLUMN failed_login_attempts SET (pg_attver=136480672);
ALTER TABLE ONLY user_mgmt.user_auth ALTER COLUMN locked_until SET (pg_attver=136480672);
ALTER TABLE ONLY user_mgmt.user_auth ALTER COLUMN last_login_at SET (pg_attver=136480672);
ALTER TABLE ONLY user_mgmt.user_auth ALTER COLUMN last_login_ip SET (pg_attver=136480672);
ALTER TABLE ONLY user_mgmt.user_auth ALTER COLUMN last_login_user_agent SET (pg_attver=136480672);
ALTER TABLE ONLY user_mgmt.user_auth ALTER COLUMN mfa_required SET (pg_attver=136480672);
ALTER TABLE ONLY user_mgmt.user_auth ALTER COLUMN email_verified_at SET (pg_attver=136480672);
ALTER TABLE ONLY user_mgmt.user_auth ALTER COLUMN phone_verified_at SET (pg_attver=136480672);
ALTER TABLE ONLY user_mgmt.user_auth ALTER COLUMN created_at SET (pg_attver=136480672);
ALTER TABLE ONLY user_mgmt.user_auth ALTER COLUMN updated_at SET (pg_attver=136480672);


--
-- Name: user_emails; Type: TABLE; Schema: user_mgmt; Owner: -
--

CREATE TABLE user_mgmt.user_emails (
    id bigint NOT NULL,
    user_id bigint NOT NULL,
    email extensions.citext NOT NULL,
    is_primary boolean DEFAULT false NOT NULL,
    is_verified boolean DEFAULT false NOT NULL,
    verified_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT user_emails_format CHECK ((email OPERATOR(extensions.~*) '^[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}$'::extensions.citext)),
    CONSTRAINT user_emails_verification_consistent CHECK (((is_verified AND (verified_at IS NOT NULL)) OR ((NOT is_verified) AND (verified_at IS NULL))))
);
ALTER TABLE ONLY user_mgmt.user_emails ALTER COLUMN id SET (pg_attver=136347616);
ALTER TABLE ONLY user_mgmt.user_emails ALTER COLUMN user_id SET (pg_attver=136347616);
ALTER TABLE ONLY user_mgmt.user_emails ALTER COLUMN email SET (pg_attver=136347616);
ALTER TABLE ONLY user_mgmt.user_emails ALTER COLUMN is_primary SET (pg_attver=136347616);
ALTER TABLE ONLY user_mgmt.user_emails ALTER COLUMN is_verified SET (pg_attver=136347616);
ALTER TABLE ONLY user_mgmt.user_emails ALTER COLUMN verified_at SET (pg_attver=136347616);
ALTER TABLE ONLY user_mgmt.user_emails ALTER COLUMN created_at SET (pg_attver=136347616);
ALTER TABLE ONLY user_mgmt.user_emails ALTER COLUMN updated_at SET (pg_attver=136347616);


--
-- Name: user_emails_id_seq; Type: SEQUENCE; Schema: user_mgmt; Owner: -
--

ALTER TABLE user_mgmt.user_emails ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME user_mgmt.user_emails_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: user_identities; Type: TABLE; Schema: user_mgmt; Owner: -
--

CREATE TABLE user_mgmt.user_identities (
    id bigint NOT NULL,
    user_id bigint NOT NULL,
    provider_id bigint NOT NULL,
    subject character varying(255) NOT NULL,
    email extensions.citext,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    last_used_at timestamp with time zone,
    CONSTRAINT user_identities_subject_not_blank CHECK ((length(btrim((subject)::text)) > 0))
);
ALTER TABLE ONLY user_mgmt.user_identities ALTER COLUMN id SET (pg_attver=136852320);
ALTER TABLE ONLY user_mgmt.user_identities ALTER COLUMN user_id SET (pg_attver=136852320);
ALTER TABLE ONLY user_mgmt.user_identities ALTER COLUMN provider_id SET (pg_attver=136852320);
ALTER TABLE ONLY user_mgmt.user_identities ALTER COLUMN subject SET (pg_attver=136852320);
ALTER TABLE ONLY user_mgmt.user_identities ALTER COLUMN email SET (pg_attver=136852320);
ALTER TABLE ONLY user_mgmt.user_identities ALTER COLUMN created_at SET (pg_attver=136852320);
ALTER TABLE ONLY user_mgmt.user_identities ALTER COLUMN last_used_at SET (pg_attver=136852320);


--
-- Name: user_identities_id_seq; Type: SEQUENCE; Schema: user_mgmt; Owner: -
--

ALTER TABLE user_mgmt.user_identities ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME user_mgmt.user_identities_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: user_login_history; Type: TABLE; Schema: user_mgmt; Owner: -
--

CREATE TABLE user_mgmt.user_login_history (
    id bigint NOT NULL,
    user_id bigint NOT NULL,
    login_at timestamp with time zone DEFAULT now() NOT NULL,
    success boolean NOT NULL,
    failure_reason character varying(120),
    ip inet,
    user_agent text,
    mfa_used boolean DEFAULT false NOT NULL,
    session_id uuid,
    CONSTRAINT user_login_history_outcome_consistent CHECK (((success AND (failure_reason IS NULL)) OR ((NOT success) AND (failure_reason IS NOT NULL))))
);
ALTER TABLE ONLY user_mgmt.user_login_history ALTER COLUMN id SET (pg_attver=136656504);
ALTER TABLE ONLY user_mgmt.user_login_history ALTER COLUMN user_id SET (pg_attver=136656504);
ALTER TABLE ONLY user_mgmt.user_login_history ALTER COLUMN login_at SET (pg_attver=136656504);
ALTER TABLE ONLY user_mgmt.user_login_history ALTER COLUMN success SET (pg_attver=136656504);
ALTER TABLE ONLY user_mgmt.user_login_history ALTER COLUMN failure_reason SET (pg_attver=136656504);
ALTER TABLE ONLY user_mgmt.user_login_history ALTER COLUMN ip SET (pg_attver=136656504);
ALTER TABLE ONLY user_mgmt.user_login_history ALTER COLUMN user_agent SET (pg_attver=136656504);
ALTER TABLE ONLY user_mgmt.user_login_history ALTER COLUMN mfa_used SET (pg_attver=136656504);
ALTER TABLE ONLY user_mgmt.user_login_history ALTER COLUMN session_id SET (pg_attver=136656504);


--
-- Name: user_login_history_id_seq; Type: SEQUENCE; Schema: user_mgmt; Owner: -
--

ALTER TABLE user_mgmt.user_login_history ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME user_mgmt.user_login_history_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: user_mfa_methods; Type: TABLE; Schema: user_mgmt; Owner: -
--

CREATE TABLE user_mgmt.user_mfa_methods (
    id bigint NOT NULL,
    user_id bigint NOT NULL,
    method character varying(20) NOT NULL,
    secret_reference text,
    is_primary boolean DEFAULT false NOT NULL,
    enrolled_at timestamp with time zone DEFAULT now() NOT NULL,
    verified_at timestamp with time zone,
    disabled_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT user_mfa_disabled_after_enrollment CHECK (((disabled_at IS NULL) OR (disabled_at >= enrolled_at))),
    CONSTRAINT user_mfa_method_valid CHECK (((method)::text = ANY ((ARRAY['totp'::character varying, 'webauthn'::character varying, 'sms'::character varying, 'email'::character varying, 'recovery_codes'::character varying])::text[]))),
    CONSTRAINT user_mfa_verified_after_enrollment CHECK (((verified_at IS NULL) OR (verified_at >= enrolled_at)))
);
ALTER TABLE ONLY user_mgmt.user_mfa_methods ALTER COLUMN id SET (pg_attver=136525752);
ALTER TABLE ONLY user_mgmt.user_mfa_methods ALTER COLUMN user_id SET (pg_attver=136525752);
ALTER TABLE ONLY user_mgmt.user_mfa_methods ALTER COLUMN method SET (pg_attver=136525752);
ALTER TABLE ONLY user_mgmt.user_mfa_methods ALTER COLUMN secret_reference SET (pg_attver=136525752);
ALTER TABLE ONLY user_mgmt.user_mfa_methods ALTER COLUMN is_primary SET (pg_attver=136525752);
ALTER TABLE ONLY user_mgmt.user_mfa_methods ALTER COLUMN enrolled_at SET (pg_attver=136525752);
ALTER TABLE ONLY user_mgmt.user_mfa_methods ALTER COLUMN verified_at SET (pg_attver=136525752);
ALTER TABLE ONLY user_mgmt.user_mfa_methods ALTER COLUMN disabled_at SET (pg_attver=136525752);
ALTER TABLE ONLY user_mgmt.user_mfa_methods ALTER COLUMN created_at SET (pg_attver=136525752);
ALTER TABLE ONLY user_mgmt.user_mfa_methods ALTER COLUMN updated_at SET (pg_attver=136525752);


--
-- Name: user_mfa_methods_id_seq; Type: SEQUENCE; Schema: user_mgmt; Owner: -
--

ALTER TABLE user_mgmt.user_mfa_methods ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME user_mgmt.user_mfa_methods_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: user_migration_map; Type: TABLE; Schema: user_mgmt; Owner: -
--

CREATE TABLE user_mgmt.user_migration_map (
    legacy_system character varying(60) NOT NULL,
    legacy_user_id character varying(120) NOT NULL,
    user_id bigint NOT NULL,
    migrated_at timestamp with time zone DEFAULT now() NOT NULL,
    notes text
);
ALTER TABLE ONLY user_mgmt.user_migration_map ALTER COLUMN legacy_system SET (pg_attver=137095384);
ALTER TABLE ONLY user_mgmt.user_migration_map ALTER COLUMN legacy_user_id SET (pg_attver=137095384);
ALTER TABLE ONLY user_mgmt.user_migration_map ALTER COLUMN user_id SET (pg_attver=137095384);
ALTER TABLE ONLY user_mgmt.user_migration_map ALTER COLUMN migrated_at SET (pg_attver=137095384);
ALTER TABLE ONLY user_mgmt.user_migration_map ALTER COLUMN notes SET (pg_attver=137095384);


--
-- Name: user_notification_preferences; Type: TABLE; Schema: user_mgmt; Owner: -
--

CREATE TABLE user_mgmt.user_notification_preferences (
    user_id bigint NOT NULL,
    notification_type_id bigint NOT NULL,
    channel_id bigint NOT NULL,
    enabled boolean DEFAULT true NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);
ALTER TABLE ONLY user_mgmt.user_notification_preferences ALTER COLUMN user_id SET (pg_attver=137024224);
ALTER TABLE ONLY user_mgmt.user_notification_preferences ALTER COLUMN notification_type_id SET (pg_attver=137024224);
ALTER TABLE ONLY user_mgmt.user_notification_preferences ALTER COLUMN channel_id SET (pg_attver=137024224);
ALTER TABLE ONLY user_mgmt.user_notification_preferences ALTER COLUMN enabled SET (pg_attver=137024224);
ALTER TABLE ONLY user_mgmt.user_notification_preferences ALTER COLUMN updated_at SET (pg_attver=137024224);


--
-- Name: user_password_history; Type: TABLE; Schema: user_mgmt; Owner: -
--

CREATE TABLE user_mgmt.user_password_history (
    id bigint NOT NULL,
    user_id bigint NOT NULL,
    password_hash text NOT NULL,
    password_algo character varying(40) NOT NULL,
    changed_at timestamp with time zone DEFAULT now() NOT NULL,
    changed_by_user_id bigint,
    reason character varying(120) DEFAULT 'password_change'::character varying NOT NULL,
    CONSTRAINT user_password_history_hash_not_blank CHECK ((length(btrim(password_hash)) > 0))
);
ALTER TABLE ONLY user_mgmt.user_password_history ALTER COLUMN id SET (pg_attver=136573272);
ALTER TABLE ONLY user_mgmt.user_password_history ALTER COLUMN user_id SET (pg_attver=136573272);
ALTER TABLE ONLY user_mgmt.user_password_history ALTER COLUMN password_hash SET (pg_attver=136573272);
ALTER TABLE ONLY user_mgmt.user_password_history ALTER COLUMN password_algo SET (pg_attver=136573272);
ALTER TABLE ONLY user_mgmt.user_password_history ALTER COLUMN changed_at SET (pg_attver=136573272);
ALTER TABLE ONLY user_mgmt.user_password_history ALTER COLUMN changed_by_user_id SET (pg_attver=136573272);
ALTER TABLE ONLY user_mgmt.user_password_history ALTER COLUMN reason SET (pg_attver=136573272);


--
-- Name: user_password_history_id_seq; Type: SEQUENCE; Schema: user_mgmt; Owner: -
--

ALTER TABLE user_mgmt.user_password_history ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME user_mgmt.user_password_history_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: user_phones; Type: TABLE; Schema: user_mgmt; Owner: -
--

CREATE TABLE user_mgmt.user_phones (
    id bigint NOT NULL,
    user_id bigint NOT NULL,
    phone_e164 character varying(20) NOT NULL,
    country_code character(2),
    is_primary boolean DEFAULT false NOT NULL,
    is_verified boolean DEFAULT false NOT NULL,
    verified_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT user_phones_country CHECK (((country_code IS NULL) OR (country_code ~ '^[A-Z]{2}$'::text))),
    CONSTRAINT user_phones_e164 CHECK (((phone_e164)::text ~ '^\+[1-9][0-9]{6,14}$'::text)),
    CONSTRAINT user_phones_verification_consistent CHECK (((is_verified AND (verified_at IS NOT NULL)) OR ((NOT is_verified) AND (verified_at IS NULL))))
);
ALTER TABLE ONLY user_mgmt.user_phones ALTER COLUMN id SET (pg_attver=136398048);
ALTER TABLE ONLY user_mgmt.user_phones ALTER COLUMN user_id SET (pg_attver=136398048);
ALTER TABLE ONLY user_mgmt.user_phones ALTER COLUMN phone_e164 SET (pg_attver=136398048);
ALTER TABLE ONLY user_mgmt.user_phones ALTER COLUMN country_code SET (pg_attver=136398048);
ALTER TABLE ONLY user_mgmt.user_phones ALTER COLUMN is_primary SET (pg_attver=136398048);
ALTER TABLE ONLY user_mgmt.user_phones ALTER COLUMN is_verified SET (pg_attver=136398048);
ALTER TABLE ONLY user_mgmt.user_phones ALTER COLUMN verified_at SET (pg_attver=136398048);
ALTER TABLE ONLY user_mgmt.user_phones ALTER COLUMN created_at SET (pg_attver=136398048);
ALTER TABLE ONLY user_mgmt.user_phones ALTER COLUMN updated_at SET (pg_attver=136398048);


--
-- Name: user_phones_id_seq; Type: SEQUENCE; Schema: user_mgmt; Owner: -
--

ALTER TABLE user_mgmt.user_phones ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME user_mgmt.user_phones_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: user_preferences; Type: TABLE; Schema: user_mgmt; Owner: -
--

CREATE TABLE user_mgmt.user_preferences (
    user_id bigint NOT NULL,
    locale character varying(12) DEFAULT 'en_US'::character varying NOT NULL,
    timezone character varying(64) DEFAULT 'UTC'::character varying NOT NULL,
    theme character varying(10) DEFAULT 'system'::character varying NOT NULL,
    date_format character varying(20) DEFAULT 'YYYY-MM-DD'::character varying NOT NULL,
    time_format character varying(12) DEFAULT '24h'::character varying NOT NULL,
    week_starts_on smallint DEFAULT 1 NOT NULL,
    currency character(3) DEFAULT 'USD'::bpchar NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT user_preferences_currency_valid CHECK ((currency ~ '^[A-Z]{3}$'::text)),
    CONSTRAINT user_preferences_locale_format CHECK (((locale)::text ~ '^[a-z]{2,3}([_-][A-Z]{2})?$'::text)),
    CONSTRAINT user_preferences_theme_valid CHECK (((theme)::text = ANY ((ARRAY['light'::character varying, 'dark'::character varying, 'system'::character varying])::text[]))),
    CONSTRAINT user_preferences_timezone_not_blank CHECK ((length(btrim((timezone)::text)) > 0)),
    CONSTRAINT user_preferences_week_start_valid CHECK (((week_starts_on >= 0) AND (week_starts_on <= 6)))
);
ALTER TABLE ONLY user_mgmt.user_preferences ALTER COLUMN user_id SET (pg_attver=136893496);
ALTER TABLE ONLY user_mgmt.user_preferences ALTER COLUMN locale SET (pg_attver=136893496);
ALTER TABLE ONLY user_mgmt.user_preferences ALTER COLUMN timezone SET (pg_attver=136893496);
ALTER TABLE ONLY user_mgmt.user_preferences ALTER COLUMN theme SET (pg_attver=136893496);
ALTER TABLE ONLY user_mgmt.user_preferences ALTER COLUMN date_format SET (pg_attver=136893496);
ALTER TABLE ONLY user_mgmt.user_preferences ALTER COLUMN time_format SET (pg_attver=136893496);
ALTER TABLE ONLY user_mgmt.user_preferences ALTER COLUMN week_starts_on SET (pg_attver=136893496);
ALTER TABLE ONLY user_mgmt.user_preferences ALTER COLUMN currency SET (pg_attver=136893496);
ALTER TABLE ONLY user_mgmt.user_preferences ALTER COLUMN created_at SET (pg_attver=136893496);
ALTER TABLE ONLY user_mgmt.user_preferences ALTER COLUMN updated_at SET (pg_attver=136893496);


--
-- Name: user_profiles; Type: TABLE; Schema: user_mgmt; Owner: -
--

CREATE TABLE user_mgmt.user_profiles (
    user_id bigint NOT NULL,
    first_name character varying(100) NOT NULL,
    middle_name character varying(100),
    last_name character varying(100) NOT NULL,
    display_name character varying(220),
    preferred_name character varying(100),
    pronouns character varying(40),
    job_title character varying(160),
    department_id bigint,
    manager_id bigint,
    employee_number character varying(40),
    hire_date date,
    bio text,
    avatar_url text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT user_profiles_names_not_blank CHECK (((length(btrim((first_name)::text)) > 0) AND (length(btrim((last_name)::text)) > 0))),
    CONSTRAINT user_profiles_not_own_manager CHECK (((manager_id IS NULL) OR (manager_id <> user_id)))
);
ALTER TABLE ONLY user_mgmt.user_profiles ALTER COLUMN user_id SET (pg_attver=136288800);
ALTER TABLE ONLY user_mgmt.user_profiles ALTER COLUMN first_name SET (pg_attver=136288800);
ALTER TABLE ONLY user_mgmt.user_profiles ALTER COLUMN middle_name SET (pg_attver=136288800);
ALTER TABLE ONLY user_mgmt.user_profiles ALTER COLUMN last_name SET (pg_attver=136288800);
ALTER TABLE ONLY user_mgmt.user_profiles ALTER COLUMN display_name SET (pg_attver=136288800);
ALTER TABLE ONLY user_mgmt.user_profiles ALTER COLUMN preferred_name SET (pg_attver=136288800);
ALTER TABLE ONLY user_mgmt.user_profiles ALTER COLUMN pronouns SET (pg_attver=136288800);
ALTER TABLE ONLY user_mgmt.user_profiles ALTER COLUMN job_title SET (pg_attver=136288800);
ALTER TABLE ONLY user_mgmt.user_profiles ALTER COLUMN department_id SET (pg_attver=136288800);
ALTER TABLE ONLY user_mgmt.user_profiles ALTER COLUMN manager_id SET (pg_attver=136288800);
ALTER TABLE ONLY user_mgmt.user_profiles ALTER COLUMN employee_number SET (pg_attver=136288800);
ALTER TABLE ONLY user_mgmt.user_profiles ALTER COLUMN hire_date SET (pg_attver=136288800);
ALTER TABLE ONLY user_mgmt.user_profiles ALTER COLUMN bio SET (pg_attver=136288800);
ALTER TABLE ONLY user_mgmt.user_profiles ALTER COLUMN avatar_url SET (pg_attver=136288800);
ALTER TABLE ONLY user_mgmt.user_profiles ALTER COLUMN created_at SET (pg_attver=136288800);
ALTER TABLE ONLY user_mgmt.user_profiles ALTER COLUMN updated_at SET (pg_attver=136288800);


--
-- Name: user_roles; Type: TABLE; Schema: user_mgmt; Owner: -
--

CREATE TABLE user_mgmt.user_roles (
    user_id bigint NOT NULL,
    role_id bigint NOT NULL,
    granted_by_user_id bigint,
    granted_at timestamp with time zone DEFAULT now() NOT NULL,
    expires_at timestamp with time zone,
    CONSTRAINT user_roles_expiry_after_grant CHECK (((expires_at IS NULL) OR (expires_at > granted_at)))
);
ALTER TABLE ONLY user_mgmt.user_roles ALTER COLUMN user_id SET (pg_attver=136787072);
ALTER TABLE ONLY user_mgmt.user_roles ALTER COLUMN role_id SET (pg_attver=136787072);
ALTER TABLE ONLY user_mgmt.user_roles ALTER COLUMN granted_by_user_id SET (pg_attver=136787072);
ALTER TABLE ONLY user_mgmt.user_roles ALTER COLUMN granted_at SET (pg_attver=136787072);
ALTER TABLE ONLY user_mgmt.user_roles ALTER COLUMN expires_at SET (pg_attver=136787072);


--
-- Name: user_sessions; Type: TABLE; Schema: user_mgmt; Owner: -
--

CREATE TABLE user_mgmt.user_sessions (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    user_id bigint NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    last_seen_at timestamp with time zone DEFAULT now() NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    revoked_at timestamp with time zone,
    ip inet,
    user_agent text,
    CONSTRAINT user_sessions_expiry_after_creation CHECK ((expires_at > created_at)),
    CONSTRAINT user_sessions_revocation_after_creation CHECK (((revoked_at IS NULL) OR (revoked_at >= created_at)))
);
ALTER TABLE ONLY user_mgmt.user_sessions ALTER COLUMN id SET (pg_attver=136608816);
ALTER TABLE ONLY user_mgmt.user_sessions ALTER COLUMN user_id SET (pg_attver=136608816);
ALTER TABLE ONLY user_mgmt.user_sessions ALTER COLUMN created_at SET (pg_attver=136608816);
ALTER TABLE ONLY user_mgmt.user_sessions ALTER COLUMN last_seen_at SET (pg_attver=136608816);
ALTER TABLE ONLY user_mgmt.user_sessions ALTER COLUMN expires_at SET (pg_attver=136608816);
ALTER TABLE ONLY user_mgmt.user_sessions ALTER COLUMN revoked_at SET (pg_attver=136608816);
ALTER TABLE ONLY user_mgmt.user_sessions ALTER COLUMN ip SET (pg_attver=136608816);
ALTER TABLE ONLY user_mgmt.user_sessions ALTER COLUMN user_agent SET (pg_attver=136608816);


--
-- Name: user_settings; Type: TABLE; Schema: user_mgmt; Owner: -
--

CREATE TABLE user_mgmt.user_settings (
    user_id bigint NOT NULL,
    setting_key character varying(80) NOT NULL,
    setting_value jsonb DEFAULT '{}'::jsonb NOT NULL,
    value_type character varying(12) DEFAULT 'json'::character varying NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT user_settings_key_not_blank CHECK ((length(btrim((setting_key)::text)) > 0)),
    CONSTRAINT user_settings_type_valid CHECK (((value_type)::text = ANY ((ARRAY['string'::character varying, 'number'::character varying, 'boolean'::character varying, 'json'::character varying, 'array'::character varying])::text[])))
);
ALTER TABLE ONLY user_mgmt.user_settings ALTER COLUMN user_id SET (pg_attver=136933320);
ALTER TABLE ONLY user_mgmt.user_settings ALTER COLUMN setting_key SET (pg_attver=136933320);
ALTER TABLE ONLY user_mgmt.user_settings ALTER COLUMN setting_value SET (pg_attver=136933320);
ALTER TABLE ONLY user_mgmt.user_settings ALTER COLUMN value_type SET (pg_attver=136933320);
ALTER TABLE ONLY user_mgmt.user_settings ALTER COLUMN updated_at SET (pg_attver=136933320);


--
-- Name: users; Type: TABLE; Schema: user_mgmt; Owner: -
--

CREATE TABLE user_mgmt.users (
    id bigint NOT NULL,
    public_id uuid DEFAULT gen_random_uuid() NOT NULL,
    username extensions.citext NOT NULL,
    status character varying(20) DEFAULT 'active'::character varying NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    deleted_at timestamp with time zone,
    CONSTRAINT users_status_valid CHECK (((status)::text = ANY ((ARRAY['active'::character varying, 'inactive'::character varying, 'suspended'::character varying, 'pending'::character varying, 'locked'::character varying])::text[]))),
    CONSTRAINT users_username_not_blank CHECK ((length(btrim((username)::text)) > 0))
);
ALTER TABLE ONLY user_mgmt.users ALTER COLUMN id SET (pg_attver=136253016);
ALTER TABLE ONLY user_mgmt.users ALTER COLUMN public_id SET (pg_attver=136253016);
ALTER TABLE ONLY user_mgmt.users ALTER COLUMN username SET (pg_attver=136253016);
ALTER TABLE ONLY user_mgmt.users ALTER COLUMN status SET (pg_attver=136253016);
ALTER TABLE ONLY user_mgmt.users ALTER COLUMN created_at SET (pg_attver=136253016);
ALTER TABLE ONLY user_mgmt.users ALTER COLUMN updated_at SET (pg_attver=136253016);
ALTER TABLE ONLY user_mgmt.users ALTER COLUMN deleted_at SET (pg_attver=136253016);


--
-- Name: users_id_seq; Type: SEQUENCE; Schema: user_mgmt; Owner: -
--

ALTER TABLE user_mgmt.users ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME user_mgmt.users_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: v_user_directory; Type: VIEW; Schema: user_mgmt; Owner: -
--

CREATE VIEW user_mgmt.v_user_directory AS
 SELECT u.id,
    u.public_id,
    u.username,
    u.status,
    u.created_at,
    p.first_name,
    p.last_name,
    COALESCE(p.display_name, ((((p.first_name)::text || ' '::text) || (p.last_name)::text))::character varying) AS display_name,
    p.job_title,
    d.name AS department,
    e.email AS primary_email,
    ph.phone_e164 AS primary_phone,
    COALESCE(string_agg(DISTINCT (r.code)::text, ', '::text ORDER BY (r.code)::text), ''::text) AS roles
   FROM ((((((user_mgmt.users u
     LEFT JOIN user_mgmt.user_profiles p ON ((p.user_id = u.id)))
     LEFT JOIN user_mgmt.departments d ON ((d.id = p.department_id)))
     LEFT JOIN user_mgmt.user_emails e ON (((e.user_id = u.id) AND e.is_primary)))
     LEFT JOIN user_mgmt.user_phones ph ON (((ph.user_id = u.id) AND ph.is_primary)))
     LEFT JOIN user_mgmt.user_roles ur ON ((ur.user_id = u.id)))
     LEFT JOIN user_mgmt.roles r ON ((r.id = ur.role_id)))
  WHERE (u.deleted_at IS NULL)
  GROUP BY u.id, u.public_id, u.username, u.status, u.created_at, p.first_name, p.last_name, p.display_name, p.job_title, d.name, e.email, ph.phone_e164;


--
-- Name: v_user_mfa_status; Type: VIEW; Schema: user_mgmt; Owner: -
--

CREATE VIEW user_mgmt.v_user_mfa_status AS
 SELECT id AS user_id,
    username,
    (EXISTS ( SELECT 1
           FROM user_mgmt.user_mfa_methods m
          WHERE ((m.user_id = u.id) AND (m.disabled_at IS NULL)))) AS mfa_enabled,
    ( SELECT count(*) AS count
           FROM user_mgmt.user_mfa_methods m
          WHERE ((m.user_id = u.id) AND (m.disabled_at IS NULL))) AS active_method_count
   FROM user_mgmt.users u;


--
-- Name: auth_providers auth_providers_code_key; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.auth_providers
    ADD CONSTRAINT auth_providers_code_key UNIQUE (code);


--
-- Name: auth_providers auth_providers_pkey; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.auth_providers
    ADD CONSTRAINT auth_providers_pkey PRIMARY KEY (id);


--
-- Name: departments departments_code_key; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.departments
    ADD CONSTRAINT departments_code_key UNIQUE (code);


--
-- Name: departments departments_pkey; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.departments
    ADD CONSTRAINT departments_pkey PRIMARY KEY (id);


--
-- Name: notification_channels notification_channels_code_key; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.notification_channels
    ADD CONSTRAINT notification_channels_code_key UNIQUE (code);


--
-- Name: notification_channels notification_channels_pkey; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.notification_channels
    ADD CONSTRAINT notification_channels_pkey PRIMARY KEY (id);


--
-- Name: notification_types notification_types_code_key; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.notification_types
    ADD CONSTRAINT notification_types_code_key UNIQUE (code);


--
-- Name: notification_types notification_types_pkey; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.notification_types
    ADD CONSTRAINT notification_types_pkey PRIMARY KEY (id);


--
-- Name: permissions permissions_code_key; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.permissions
    ADD CONSTRAINT permissions_code_key UNIQUE (code);


--
-- Name: permissions permissions_pkey; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.permissions
    ADD CONSTRAINT permissions_pkey PRIMARY KEY (id);


--
-- Name: role_permissions role_permissions_pkey; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.role_permissions
    ADD CONSTRAINT role_permissions_pkey PRIMARY KEY (role_id, permission_id);


--
-- Name: roles roles_code_key; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.roles
    ADD CONSTRAINT roles_code_key UNIQUE (code);


--
-- Name: roles roles_pkey; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.roles
    ADD CONSTRAINT roles_pkey PRIMARY KEY (id);


--
-- Name: user_addresses user_addresses_pkey; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_addresses
    ADD CONSTRAINT user_addresses_pkey PRIMARY KEY (id);


--
-- Name: user_audit_log user_audit_log_pkey; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_audit_log
    ADD CONSTRAINT user_audit_log_pkey PRIMARY KEY (id);


--
-- Name: user_auth user_auth_pkey; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_auth
    ADD CONSTRAINT user_auth_pkey PRIMARY KEY (user_id);


--
-- Name: user_emails user_emails_pkey; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_emails
    ADD CONSTRAINT user_emails_pkey PRIMARY KEY (id);


--
-- Name: user_emails user_emails_unique_address; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_emails
    ADD CONSTRAINT user_emails_unique_address UNIQUE (email);


--
-- Name: user_emails user_emails_unique_per_user; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_emails
    ADD CONSTRAINT user_emails_unique_per_user UNIQUE (user_id, email);


--
-- Name: user_identities user_identities_pkey; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_identities
    ADD CONSTRAINT user_identities_pkey PRIMARY KEY (id);


--
-- Name: user_identities user_identities_unique_external; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_identities
    ADD CONSTRAINT user_identities_unique_external UNIQUE (provider_id, subject);


--
-- Name: user_identities user_identities_unique_provider_per_user; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_identities
    ADD CONSTRAINT user_identities_unique_provider_per_user UNIQUE (user_id, provider_id);


--
-- Name: user_login_history user_login_history_pkey; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_login_history
    ADD CONSTRAINT user_login_history_pkey PRIMARY KEY (id);


--
-- Name: user_mfa_methods user_mfa_methods_pkey; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_mfa_methods
    ADD CONSTRAINT user_mfa_methods_pkey PRIMARY KEY (id);


--
-- Name: user_mfa_methods user_mfa_unique_method; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_mfa_methods
    ADD CONSTRAINT user_mfa_unique_method UNIQUE (user_id, method);


--
-- Name: user_migration_map user_migration_map_pkey; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_migration_map
    ADD CONSTRAINT user_migration_map_pkey PRIMARY KEY (legacy_system, legacy_user_id);


--
-- Name: user_migration_map user_migration_unique_user_per_system; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_migration_map
    ADD CONSTRAINT user_migration_unique_user_per_system UNIQUE (user_id, legacy_system);


--
-- Name: user_notification_preferences user_notification_preferences_pkey; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_notification_preferences
    ADD CONSTRAINT user_notification_preferences_pkey PRIMARY KEY (user_id, notification_type_id, channel_id);


--
-- Name: user_password_history user_password_history_pkey; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_password_history
    ADD CONSTRAINT user_password_history_pkey PRIMARY KEY (id);


--
-- Name: user_phones user_phones_pkey; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_phones
    ADD CONSTRAINT user_phones_pkey PRIMARY KEY (id);


--
-- Name: user_phones user_phones_unique_per_user; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_phones
    ADD CONSTRAINT user_phones_unique_per_user UNIQUE (user_id, phone_e164);


--
-- Name: user_preferences user_preferences_pkey; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_preferences
    ADD CONSTRAINT user_preferences_pkey PRIMARY KEY (user_id);


--
-- Name: user_profiles user_profiles_employee_number_key; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_profiles
    ADD CONSTRAINT user_profiles_employee_number_key UNIQUE (employee_number);


--
-- Name: user_profiles user_profiles_pkey; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_profiles
    ADD CONSTRAINT user_profiles_pkey PRIMARY KEY (user_id);


--
-- Name: user_roles user_roles_pkey; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_roles
    ADD CONSTRAINT user_roles_pkey PRIMARY KEY (user_id, role_id);


--
-- Name: user_sessions user_sessions_pkey; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_sessions
    ADD CONSTRAINT user_sessions_pkey PRIMARY KEY (id);


--
-- Name: user_settings user_settings_pkey; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_settings
    ADD CONSTRAINT user_settings_pkey PRIMARY KEY (user_id, setting_key);


--
-- Name: users users_pkey; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.users
    ADD CONSTRAINT users_pkey PRIMARY KEY (id);


--
-- Name: users users_public_id_key; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.users
    ADD CONSTRAINT users_public_id_key UNIQUE (public_id);


--
-- Name: users users_username_key; Type: CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.users
    ADD CONSTRAINT users_username_key UNIQUE (username);


--
-- Name: idx_roles_code; Type: INDEX; Schema: user_mgmt; Owner: -
--

CREATE INDEX idx_roles_code ON user_mgmt.roles USING btree (code);


--
-- Name: idx_user_addresses_user; Type: INDEX; Schema: user_mgmt; Owner: -
--

CREATE INDEX idx_user_addresses_user ON user_mgmt.user_addresses USING btree (user_id);


--
-- Name: idx_user_audit_log_actor; Type: INDEX; Schema: user_mgmt; Owner: -
--

CREATE INDEX idx_user_audit_log_actor ON user_mgmt.user_audit_log USING btree (actor_user_id, created_at DESC);


--
-- Name: idx_user_audit_log_target; Type: INDEX; Schema: user_mgmt; Owner: -
--

CREATE INDEX idx_user_audit_log_target ON user_mgmt.user_audit_log USING btree (target_user_id, created_at DESC);


--
-- Name: idx_user_auth_last_login; Type: INDEX; Schema: user_mgmt; Owner: -
--

CREATE INDEX idx_user_auth_last_login ON user_mgmt.user_auth USING btree (last_login_at DESC);


--
-- Name: idx_user_auth_locked_until; Type: INDEX; Schema: user_mgmt; Owner: -
--

CREATE INDEX idx_user_auth_locked_until ON user_mgmt.user_auth USING btree (locked_until) WHERE (locked_until IS NOT NULL);


--
-- Name: idx_user_emails_user; Type: INDEX; Schema: user_mgmt; Owner: -
--

CREATE INDEX idx_user_emails_user ON user_mgmt.user_emails USING btree (user_id);


--
-- Name: idx_user_emails_verified; Type: INDEX; Schema: user_mgmt; Owner: -
--

CREATE INDEX idx_user_emails_verified ON user_mgmt.user_emails USING btree (is_verified) WHERE is_verified;


--
-- Name: idx_user_identities_provider; Type: INDEX; Schema: user_mgmt; Owner: -
--

CREATE INDEX idx_user_identities_provider ON user_mgmt.user_identities USING btree (provider_id, subject);


--
-- Name: idx_user_login_history_failures; Type: INDEX; Schema: user_mgmt; Owner: -
--

CREATE INDEX idx_user_login_history_failures ON user_mgmt.user_login_history USING btree (login_at DESC) WHERE (NOT success);


--
-- Name: idx_user_login_history_ip; Type: INDEX; Schema: user_mgmt; Owner: -
--

CREATE INDEX idx_user_login_history_ip ON user_mgmt.user_login_history USING btree (ip);


--
-- Name: idx_user_login_history_user_time; Type: INDEX; Schema: user_mgmt; Owner: -
--

CREATE INDEX idx_user_login_history_user_time ON user_mgmt.user_login_history USING btree (user_id, login_at DESC);


--
-- Name: idx_user_mfa_user_active; Type: INDEX; Schema: user_mgmt; Owner: -
--

CREATE INDEX idx_user_mfa_user_active ON user_mgmt.user_mfa_methods USING btree (user_id) WHERE (disabled_at IS NULL);


--
-- Name: idx_user_migration_map_user; Type: INDEX; Schema: user_mgmt; Owner: -
--

CREATE INDEX idx_user_migration_map_user ON user_mgmt.user_migration_map USING btree (user_id);


--
-- Name: idx_user_notification_preferences_user; Type: INDEX; Schema: user_mgmt; Owner: -
--

CREATE INDEX idx_user_notification_preferences_user ON user_mgmt.user_notification_preferences USING btree (user_id);


--
-- Name: idx_user_password_history_user_changed; Type: INDEX; Schema: user_mgmt; Owner: -
--

CREATE INDEX idx_user_password_history_user_changed ON user_mgmt.user_password_history USING btree (user_id, changed_at DESC);


--
-- Name: idx_user_phones_user; Type: INDEX; Schema: user_mgmt; Owner: -
--

CREATE INDEX idx_user_phones_user ON user_mgmt.user_phones USING btree (user_id);


--
-- Name: idx_user_preferences_theme; Type: INDEX; Schema: user_mgmt; Owner: -
--

CREATE INDEX idx_user_preferences_theme ON user_mgmt.user_preferences USING btree (theme);


--
-- Name: idx_user_preferences_timezone; Type: INDEX; Schema: user_mgmt; Owner: -
--

CREATE INDEX idx_user_preferences_timezone ON user_mgmt.user_preferences USING btree (timezone);


--
-- Name: idx_user_profiles_department; Type: INDEX; Schema: user_mgmt; Owner: -
--

CREATE INDEX idx_user_profiles_department ON user_mgmt.user_profiles USING btree (department_id);


--
-- Name: idx_user_profiles_manager; Type: INDEX; Schema: user_mgmt; Owner: -
--

CREATE INDEX idx_user_profiles_manager ON user_mgmt.user_profiles USING btree (manager_id);


--
-- Name: idx_user_roles_role; Type: INDEX; Schema: user_mgmt; Owner: -
--

CREATE INDEX idx_user_roles_role ON user_mgmt.user_roles USING btree (role_id);


--
-- Name: idx_user_roles_user; Type: INDEX; Schema: user_mgmt; Owner: -
--

CREATE INDEX idx_user_roles_user ON user_mgmt.user_roles USING btree (user_id);


--
-- Name: idx_user_sessions_active; Type: INDEX; Schema: user_mgmt; Owner: -
--

CREATE INDEX idx_user_sessions_active ON user_mgmt.user_sessions USING btree (user_id, expires_at) WHERE (revoked_at IS NULL);


--
-- Name: idx_user_settings_value_gin; Type: INDEX; Schema: user_mgmt; Owner: -
--

CREATE INDEX idx_user_settings_value_gin ON user_mgmt.user_settings USING gin (setting_value jsonb_path_ops);


--
-- Name: idx_users_created_at; Type: INDEX; Schema: user_mgmt; Owner: -
--

CREATE INDEX idx_users_created_at ON user_mgmt.users USING btree (created_at DESC);


--
-- Name: idx_users_status; Type: INDEX; Schema: user_mgmt; Owner: -
--

CREATE INDEX idx_users_status ON user_mgmt.users USING btree (status) WHERE (deleted_at IS NULL);


--
-- Name: uq_user_addresses_one_primary_per_type; Type: INDEX; Schema: user_mgmt; Owner: -
--

CREATE UNIQUE INDEX uq_user_addresses_one_primary_per_type ON user_mgmt.user_addresses USING btree (user_id, address_type) WHERE is_primary;


--
-- Name: uq_user_emails_one_primary; Type: INDEX; Schema: user_mgmt; Owner: -
--

CREATE UNIQUE INDEX uq_user_emails_one_primary ON user_mgmt.user_emails USING btree (user_id) WHERE is_primary;


--
-- Name: uq_user_mfa_one_primary; Type: INDEX; Schema: user_mgmt; Owner: -
--

CREATE UNIQUE INDEX uq_user_mfa_one_primary ON user_mgmt.user_mfa_methods USING btree (user_id) WHERE (is_primary AND (disabled_at IS NULL));


--
-- Name: uq_user_phones_one_primary; Type: INDEX; Schema: user_mgmt; Owner: -
--

CREATE UNIQUE INDEX uq_user_phones_one_primary ON user_mgmt.user_phones USING btree (user_id) WHERE is_primary;


--
-- Name: departments trg_departments_updated_at; Type: TRIGGER; Schema: user_mgmt; Owner: -
--

CREATE TRIGGER trg_departments_updated_at BEFORE UPDATE ON user_mgmt.departments FOR EACH ROW EXECUTE FUNCTION user_mgmt.set_updated_at();


--
-- Name: roles trg_roles_updated_at; Type: TRIGGER; Schema: user_mgmt; Owner: -
--

CREATE TRIGGER trg_roles_updated_at BEFORE UPDATE ON user_mgmt.roles FOR EACH ROW EXECUTE FUNCTION user_mgmt.set_updated_at();


--
-- Name: user_addresses trg_user_addresses_updated_at; Type: TRIGGER; Schema: user_mgmt; Owner: -
--

CREATE TRIGGER trg_user_addresses_updated_at BEFORE UPDATE ON user_mgmt.user_addresses FOR EACH ROW EXECUTE FUNCTION user_mgmt.set_updated_at();


--
-- Name: user_auth trg_user_auth_updated_at; Type: TRIGGER; Schema: user_mgmt; Owner: -
--

CREATE TRIGGER trg_user_auth_updated_at BEFORE UPDATE ON user_mgmt.user_auth FOR EACH ROW EXECUTE FUNCTION user_mgmt.set_updated_at();


--
-- Name: user_emails trg_user_emails_updated_at; Type: TRIGGER; Schema: user_mgmt; Owner: -
--

CREATE TRIGGER trg_user_emails_updated_at BEFORE UPDATE ON user_mgmt.user_emails FOR EACH ROW EXECUTE FUNCTION user_mgmt.set_updated_at();


--
-- Name: user_mfa_methods trg_user_mfa_methods_updated_at; Type: TRIGGER; Schema: user_mgmt; Owner: -
--

CREATE TRIGGER trg_user_mfa_methods_updated_at BEFORE UPDATE ON user_mgmt.user_mfa_methods FOR EACH ROW EXECUTE FUNCTION user_mgmt.set_updated_at();


--
-- Name: user_notification_preferences trg_user_notification_preferences_updated_at; Type: TRIGGER; Schema: user_mgmt; Owner: -
--

CREATE TRIGGER trg_user_notification_preferences_updated_at BEFORE UPDATE ON user_mgmt.user_notification_preferences FOR EACH ROW EXECUTE FUNCTION user_mgmt.set_updated_at();


--
-- Name: user_phones trg_user_phones_updated_at; Type: TRIGGER; Schema: user_mgmt; Owner: -
--

CREATE TRIGGER trg_user_phones_updated_at BEFORE UPDATE ON user_mgmt.user_phones FOR EACH ROW EXECUTE FUNCTION user_mgmt.set_updated_at();


--
-- Name: user_preferences trg_user_preferences_updated_at; Type: TRIGGER; Schema: user_mgmt; Owner: -
--

CREATE TRIGGER trg_user_preferences_updated_at BEFORE UPDATE ON user_mgmt.user_preferences FOR EACH ROW EXECUTE FUNCTION user_mgmt.set_updated_at();


--
-- Name: user_profiles trg_user_profiles_updated_at; Type: TRIGGER; Schema: user_mgmt; Owner: -
--

CREATE TRIGGER trg_user_profiles_updated_at BEFORE UPDATE ON user_mgmt.user_profiles FOR EACH ROW EXECUTE FUNCTION user_mgmt.set_updated_at();


--
-- Name: user_settings trg_user_settings_updated_at; Type: TRIGGER; Schema: user_mgmt; Owner: -
--

CREATE TRIGGER trg_user_settings_updated_at BEFORE UPDATE ON user_mgmt.user_settings FOR EACH ROW EXECUTE FUNCTION user_mgmt.set_updated_at();


--
-- Name: users trg_users_updated_at; Type: TRIGGER; Schema: user_mgmt; Owner: -
--

CREATE TRIGGER trg_users_updated_at BEFORE UPDATE ON user_mgmt.users FOR EACH ROW EXECUTE FUNCTION user_mgmt.set_updated_at();


--
-- Name: departments departments_parent_id_fkey; Type: FK CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.departments
    ADD CONSTRAINT departments_parent_id_fkey FOREIGN KEY (parent_id) REFERENCES user_mgmt.departments(id) ON DELETE SET NULL;


--
-- Name: role_permissions role_permissions_permission_id_fkey; Type: FK CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.role_permissions
    ADD CONSTRAINT role_permissions_permission_id_fkey FOREIGN KEY (permission_id) REFERENCES user_mgmt.permissions(id) ON DELETE CASCADE;


--
-- Name: role_permissions role_permissions_role_id_fkey; Type: FK CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.role_permissions
    ADD CONSTRAINT role_permissions_role_id_fkey FOREIGN KEY (role_id) REFERENCES user_mgmt.roles(id) ON DELETE CASCADE;


--
-- Name: user_addresses user_addresses_user_id_fkey; Type: FK CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_addresses
    ADD CONSTRAINT user_addresses_user_id_fkey FOREIGN KEY (user_id) REFERENCES user_mgmt.users(id) ON DELETE CASCADE;


--
-- Name: user_audit_log user_audit_log_actor_user_id_fkey; Type: FK CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_audit_log
    ADD CONSTRAINT user_audit_log_actor_user_id_fkey FOREIGN KEY (actor_user_id) REFERENCES user_mgmt.users(id) ON DELETE SET NULL;


--
-- Name: user_audit_log user_audit_log_target_user_id_fkey; Type: FK CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_audit_log
    ADD CONSTRAINT user_audit_log_target_user_id_fkey FOREIGN KEY (target_user_id) REFERENCES user_mgmt.users(id) ON DELETE SET NULL;


--
-- Name: user_auth user_auth_user_id_fkey; Type: FK CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_auth
    ADD CONSTRAINT user_auth_user_id_fkey FOREIGN KEY (user_id) REFERENCES user_mgmt.users(id) ON DELETE CASCADE;


--
-- Name: user_emails user_emails_user_id_fkey; Type: FK CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_emails
    ADD CONSTRAINT user_emails_user_id_fkey FOREIGN KEY (user_id) REFERENCES user_mgmt.users(id) ON DELETE CASCADE;


--
-- Name: user_identities user_identities_provider_id_fkey; Type: FK CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_identities
    ADD CONSTRAINT user_identities_provider_id_fkey FOREIGN KEY (provider_id) REFERENCES user_mgmt.auth_providers(id) ON DELETE CASCADE;


--
-- Name: user_identities user_identities_user_id_fkey; Type: FK CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_identities
    ADD CONSTRAINT user_identities_user_id_fkey FOREIGN KEY (user_id) REFERENCES user_mgmt.users(id) ON DELETE CASCADE;


--
-- Name: user_login_history user_login_history_user_id_fkey; Type: FK CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_login_history
    ADD CONSTRAINT user_login_history_user_id_fkey FOREIGN KEY (user_id) REFERENCES user_mgmt.users(id) ON DELETE CASCADE;


--
-- Name: user_mfa_methods user_mfa_methods_user_id_fkey; Type: FK CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_mfa_methods
    ADD CONSTRAINT user_mfa_methods_user_id_fkey FOREIGN KEY (user_id) REFERENCES user_mgmt.users(id) ON DELETE CASCADE;


--
-- Name: user_migration_map user_migration_map_user_id_fkey; Type: FK CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_migration_map
    ADD CONSTRAINT user_migration_map_user_id_fkey FOREIGN KEY (user_id) REFERENCES user_mgmt.users(id) ON DELETE CASCADE;


--
-- Name: user_notification_preferences user_notification_preferences_channel_id_fkey; Type: FK CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_notification_preferences
    ADD CONSTRAINT user_notification_preferences_channel_id_fkey FOREIGN KEY (channel_id) REFERENCES user_mgmt.notification_channels(id) ON DELETE CASCADE;


--
-- Name: user_notification_preferences user_notification_preferences_notification_type_id_fkey; Type: FK CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_notification_preferences
    ADD CONSTRAINT user_notification_preferences_notification_type_id_fkey FOREIGN KEY (notification_type_id) REFERENCES user_mgmt.notification_types(id) ON DELETE CASCADE;


--
-- Name: user_notification_preferences user_notification_preferences_user_id_fkey; Type: FK CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_notification_preferences
    ADD CONSTRAINT user_notification_preferences_user_id_fkey FOREIGN KEY (user_id) REFERENCES user_mgmt.users(id) ON DELETE CASCADE;


--
-- Name: user_password_history user_password_history_changed_by_user_id_fkey; Type: FK CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_password_history
    ADD CONSTRAINT user_password_history_changed_by_user_id_fkey FOREIGN KEY (changed_by_user_id) REFERENCES user_mgmt.users(id) ON DELETE SET NULL;


--
-- Name: user_password_history user_password_history_user_id_fkey; Type: FK CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_password_history
    ADD CONSTRAINT user_password_history_user_id_fkey FOREIGN KEY (user_id) REFERENCES user_mgmt.users(id) ON DELETE CASCADE;


--
-- Name: user_phones user_phones_user_id_fkey; Type: FK CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_phones
    ADD CONSTRAINT user_phones_user_id_fkey FOREIGN KEY (user_id) REFERENCES user_mgmt.users(id) ON DELETE CASCADE;


--
-- Name: user_preferences user_preferences_user_id_fkey; Type: FK CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_preferences
    ADD CONSTRAINT user_preferences_user_id_fkey FOREIGN KEY (user_id) REFERENCES user_mgmt.users(id) ON DELETE CASCADE;


--
-- Name: user_profiles user_profiles_department_id_fkey; Type: FK CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_profiles
    ADD CONSTRAINT user_profiles_department_id_fkey FOREIGN KEY (department_id) REFERENCES user_mgmt.departments(id) ON DELETE SET NULL;


--
-- Name: user_profiles user_profiles_manager_id_fkey; Type: FK CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_profiles
    ADD CONSTRAINT user_profiles_manager_id_fkey FOREIGN KEY (manager_id) REFERENCES user_mgmt.users(id) ON DELETE SET NULL;


--
-- Name: user_profiles user_profiles_user_id_fkey; Type: FK CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_profiles
    ADD CONSTRAINT user_profiles_user_id_fkey FOREIGN KEY (user_id) REFERENCES user_mgmt.users(id) ON DELETE CASCADE;


--
-- Name: user_roles user_roles_granted_by_user_id_fkey; Type: FK CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_roles
    ADD CONSTRAINT user_roles_granted_by_user_id_fkey FOREIGN KEY (granted_by_user_id) REFERENCES user_mgmt.users(id) ON DELETE SET NULL;


--
-- Name: user_roles user_roles_role_id_fkey; Type: FK CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_roles
    ADD CONSTRAINT user_roles_role_id_fkey FOREIGN KEY (role_id) REFERENCES user_mgmt.roles(id) ON DELETE CASCADE;


--
-- Name: user_roles user_roles_user_id_fkey; Type: FK CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_roles
    ADD CONSTRAINT user_roles_user_id_fkey FOREIGN KEY (user_id) REFERENCES user_mgmt.users(id) ON DELETE CASCADE;


--
-- Name: user_sessions user_sessions_user_id_fkey; Type: FK CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_sessions
    ADD CONSTRAINT user_sessions_user_id_fkey FOREIGN KEY (user_id) REFERENCES user_mgmt.users(id) ON DELETE CASCADE;


--
-- Name: user_settings user_settings_user_id_fkey; Type: FK CONSTRAINT; Schema: user_mgmt; Owner: -
--

ALTER TABLE ONLY user_mgmt.user_settings
    ADD CONSTRAINT user_settings_user_id_fkey FOREIGN KEY (user_id) REFERENCES user_mgmt.users(id) ON DELETE CASCADE;


--
-- PostgreSQL database dump complete
--

\unrestrict HgGKgwD2SAP7l7f2EuLUU1x35yNIw5Y6TBlY4VGX1gkzxf6NcttMuj8FJKW56Si

