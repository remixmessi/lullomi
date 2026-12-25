-- Lullomi 当前版 PostgreSQL 全量建库脚本（domains.0005_personal_discussion）。
-- 结构来自 Django 正式迁移后的隔离空库，使用 pg_dump 16.2 导出。
-- 以专用空库的所有者执行，数据库须保留默认 public schema。
-- 执行：psql -X -v ON_ERROR_STOP=1 -f sql/01-lullomi-schema.sql
-- 已包含 0005，安装后无需再运行对应增量。一次性初始化，出错整笔回滚。
-- 框架迁移表保持为空。旧版手动库仅按根目录 README.md 的版本顺序执行增量 SQL。

BEGIN;
SET LOCAL search_path TO pg_catalog;

DO $$
DECLARE
    public_oid oid := pg_catalog.to_regnamespace('public');
BEGIN
    IF public_oid IS NULL THEN
        RAISE EXCEPTION '目标库缺少默认 public schema';
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_catalog.pg_namespace
        WHERE nspname NOT IN ('public', 'information_schema') AND nspname !~ '^pg_'
    ) OR EXISTS (
        SELECT 1 FROM pg_catalog.pg_class WHERE relnamespace = public_oid
    ) OR EXISTS (
        SELECT 1 FROM pg_catalog.pg_proc WHERE pronamespace = public_oid
    ) OR EXISTS (
        SELECT 1 FROM pg_catalog.pg_type WHERE typnamespace = public_oid
    ) THEN
        RAISE EXCEPTION '全量建库脚本仅适用于专用空库';
    END IF;
END;
$$;

SET LOCAL statement_timeout = 0;
SET LOCAL lock_timeout = 0;
SET LOCAL idle_in_transaction_session_timeout = 0;
SET LOCAL client_encoding = 'UTF8';
SET LOCAL standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', true);
SET LOCAL check_function_bodies = false;
SET LOCAL xmloption = content;
SET LOCAL client_min_messages = warning;
SET LOCAL row_security = off;

--
-- Name: lullomi; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA lullomi;


--
-- Name: agent_access(); Type: FUNCTION; Schema: lullomi; Owner: -
--

CREATE FUNCTION lullomi.agent_access() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
BEGIN
    IF NEW.version < OLD.version THEN
        RAISE EXCEPTION '旧配置应另存为新版' USING ERRCODE='23514';
    END IF;
    NEW.access_version := OLD.access_version + (OLD.is_enabled AND NOT NEW.is_enabled)::integer;
    RETURN NEW;
END;
$$;


--
-- Name: agent_snapshot_matches(); Type: FUNCTION; Schema: lullomi; Owner: -
--

CREATE FUNCTION lullomi.agent_snapshot_matches() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM lullomi.agent_definition d
               LEFT JOIN lullomi.agent_version v ON v.id=d.current_version_id
               WHERE d.id=NEW.id AND (d.id,d.owner_id,d.project_id,d.version,d.title,d.schema_version,d.definition)
               IS DISTINCT FROM (v.definition_id,v.owner_id,v.project_id,v.version,v.title,v.schema_version,v.definition)) THEN
        RAISE EXCEPTION '当前智能体配置与快照不一致' USING ERRCODE='23514';
    END IF;
    RETURN NULL;
END;
$$;


--
-- Name: agent_snapshot_scope(); Type: FUNCTION; Schema: lullomi; Owner: -
--

CREATE FUNCTION lullomi.agent_snapshot_scope() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM lullomi.agent_definition d
                   WHERE d.id=NEW.definition_id AND d.owner_id=NEW.owner_id
                     AND d.project_id IS NOT DISTINCT FROM NEW.project_id AND d.version>=NEW.version) THEN
        RAISE EXCEPTION '智能体版本超出主表范围' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END;
$$;


--
-- Name: stamp_record(); Type: FUNCTION; Schema: lullomi; Owner: -
--

CREATE FUNCTION lullomi.stamp_record() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
DECLARE
    actor uuid := nullif(current_setting('lullomi.actor_id', true), '')::uuid;
    written_at timestamptz := statement_timestamp();
BEGIN
    IF actor IS NULL THEN
        RAISE EXCEPTION '缺少本事务的写入身份' USING ERRCODE = '23502';
    END IF;
    IF TG_OP = 'INSERT' THEN
        NEW.created_at := written_at;
        NEW.created_by := actor;
        NEW.lock_version := 1;
    ELSE
        IF (NEW.id, NEW.created_at, NEW.created_by) IS DISTINCT FROM
           (OLD.id, OLD.created_at, OLD.created_by) THEN
            RAISE EXCEPTION '主键与创建信息不可修改' USING ERRCODE = '23514';
        END IF;
        IF TG_ARGV[0] = 'fixed' THEN
            IF (to_jsonb(NEW) - ARRAY['updated_at','updated_by','lock_version','is_enabled','is_deleted','deleted_at','deleted_by'])
                IS DISTINCT FROM
               (to_jsonb(OLD) - ARRAY['updated_at','updated_by','lock_version','is_enabled','is_deleted','deleted_at','deleted_by']) THEN
                RAISE EXCEPTION '历史内容不能原地改写' USING ERRCODE = '23514';
            END IF;
        END IF;
        IF TG_ARGV[1] <> 'site' THEN
            IF NEW.owner_id IS DISTINCT FROM OLD.owner_id THEN
                RAISE EXCEPTION '不能变更记录所有者' USING ERRCODE = '23514';
            END IF;
        END IF;
        IF TG_ARGV[1] IN ('project', 'book') THEN
            IF NEW.project_id IS DISTINCT FROM OLD.project_id THEN
                RAISE EXCEPTION '不能移动到其他作品' USING ERRCODE = '23514';
            END IF;
        END IF;
        IF TG_ARGV[1] = 'book' THEN
            IF NEW.branch_id IS DISTINCT FROM OLD.branch_id THEN
                RAISE EXCEPTION '不能移动到其他分支' USING ERRCODE = '23514';
            END IF;
        END IF;
        IF TG_ARGV[1] IN ('study','edition') THEN
            IF NEW.study_id IS DISTINCT FROM OLD.study_id THEN
                RAISE EXCEPTION '不能移动到其他参考书' USING ERRCODE = '23514';
            END IF;
        END IF;
        IF TG_TABLE_NAME = 'task' THEN
            IF (NEW.scope, NEW.project_id, NEW.branch_id, NEW.study_id, NEW.kind, NEW.chapter_id, NEW.base_revision, NEW.author_confirmed_at)
                IS DISTINCT FROM (OLD.scope, OLD.project_id, OLD.branch_id, OLD.study_id, OLD.kind, OLD.chapter_id, OLD.base_revision, OLD.author_confirmed_at) THEN
                RAISE EXCEPTION '改变授权目标需要新建任务' USING ERRCODE = '23514';
            END IF;
        END IF;
        NEW.lock_version := OLD.lock_version + 1;
        written_at := greatest(written_at, OLD.updated_at);
    END IF;
    NEW.updated_at := written_at;
    NEW.updated_by := actor;
    IF NEW.is_deleted THEN
        NEW.is_enabled := false;
        IF TG_OP = 'INSERT' OR NOT OLD.is_deleted THEN
            NEW.deleted_at := written_at;
            NEW.deleted_by := actor;
        ELSE
            NEW.deleted_at := OLD.deleted_at;
            NEW.deleted_by := OLD.deleted_by;
        END IF;
    ELSE
        NEW.deleted_at := NULL;
        NEW.deleted_by := NULL;
    END IF;
    RETURN NEW;
END;
$$;


SET LOCAL default_tablespace = '';

SET LOCAL default_table_access_method = heap;

--
-- Name: account; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.account (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    username text NOT NULL,
    display_name text NOT NULL,
    email text,
    email_verified_at timestamp with time zone,
    password text,
    account_kind text DEFAULT 'author'::text NOT NULL,
    is_staff boolean DEFAULT false NOT NULL,
    is_superuser boolean DEFAULT false NOT NULL,
    last_login timestamp with time zone,
    CONSTRAINT account_account_kind_check CHECK ((account_kind = ANY (ARRAY['author'::text, 'service'::text]))),
    CONSTRAINT account_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT account_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT account_check2 CHECK (((account_kind <> 'service'::text) OR ((password IS NULL) AND (NOT is_staff) AND (NOT is_superuser)))),
    CONSTRAINT account_check3 CHECK (((email IS NOT NULL) OR (email_verified_at IS NULL)))
);


--
-- Name: TABLE account; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.account IS '作者、管理员与不可登录的服务身份';


--
-- Name: COLUMN account.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.account.id IS '主键，生成后不可变';


--
-- Name: COLUMN account.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.account.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN account.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.account.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN account.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.account.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN account.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.account.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN account.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.account.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN account.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.account.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN account.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.account.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN account.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.account.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN account.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.account.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN account.username; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.account.username IS '规范化用户名';


--
-- Name: COLUMN account.display_name; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.account.display_name IS '公开显示名';


--
-- Name: COLUMN account.email; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.account.email IS '规范化邮箱';


--
-- Name: COLUMN account.email_verified_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.account.email_verified_at IS '完成验证时间';


--
-- Name: COLUMN account.password; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.account.password IS 'Django密码编码值，服务身份留空';


--
-- Name: COLUMN account.account_kind; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.account.account_kind IS '账号类别';


--
-- Name: COLUMN account.is_staff; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.account.is_staff IS '管理入口权限';


--
-- Name: COLUMN account.is_superuser; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.account.is_superuser IS '站点维护权限';


--
-- Name: COLUMN account.last_login; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.account.last_login IS '最近登录时间';


--
-- Name: account_recovery; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.account_recovery (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    kind text NOT NULL,
    token_digest text NOT NULL,
    expires_at timestamp with time zone,
    used_at timestamp with time zone,
    revoked_at timestamp with time zone,
    target_email text,
    CONSTRAINT account_recovery_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT account_recovery_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT account_recovery_check2 CHECK (((used_at IS NULL) OR (revoked_at IS NULL))),
    CONSTRAINT account_recovery_kind_check CHECK ((kind = ANY (ARRAY['verify_email'::text, 'reset_password'::text, 'recovery_code'::text])))
);


--
-- Name: TABLE account_recovery; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.account_recovery IS '邮箱验证、密码重置与一次性恢复码';


--
-- Name: COLUMN account_recovery.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.account_recovery.id IS '主键，生成后不可变';


--
-- Name: COLUMN account_recovery.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.account_recovery.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN account_recovery.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.account_recovery.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN account_recovery.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.account_recovery.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN account_recovery.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.account_recovery.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN account_recovery.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.account_recovery.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN account_recovery.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.account_recovery.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN account_recovery.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.account_recovery.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN account_recovery.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.account_recovery.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN account_recovery.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.account_recovery.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN account_recovery.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.account_recovery.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN account_recovery.kind; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.account_recovery.kind IS '业务类型';


--
-- Name: COLUMN account_recovery.token_digest; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.account_recovery.token_digest IS '不可逆凭据摘要，不存原文';


--
-- Name: COLUMN account_recovery.expires_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.account_recovery.expires_at IS '过期时间';


--
-- Name: COLUMN account_recovery.used_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.account_recovery.used_at IS '已使用时间';


--
-- Name: COLUMN account_recovery.revoked_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.account_recovery.revoked_at IS '撤销时间';


--
-- Name: COLUMN account_recovery.target_email; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.account_recovery.target_email IS '待验证邮箱';


--
-- Name: agent_definition; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.agent_definition (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid,
    title text NOT NULL,
    schema_version integer NOT NULL,
    definition jsonb NOT NULL,
    version integer NOT NULL,
    current_version_id uuid NOT NULL,
    is_archived boolean DEFAULT false NOT NULL,
    access_version bigint DEFAULT 1 NOT NULL,
    CONSTRAINT agent_definition_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT agent_definition_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT ck_agent_archive CHECK (((NOT is_archived) OR ((NOT is_deleted) AND (NOT is_enabled)))),
    CONSTRAINT ck_agent_versions CHECK (((access_version > 0) AND (schema_version > 0) AND (version > 0)))
);


--
-- Name: TABLE agent_definition; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.agent_definition IS '智能体当前配置与生命周期';


--
-- Name: COLUMN agent_definition.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.agent_definition.id IS '主键，生成后不可变';


--
-- Name: COLUMN agent_definition.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.agent_definition.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN agent_definition.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.agent_definition.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN agent_definition.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.agent_definition.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN agent_definition.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.agent_definition.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN agent_definition.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.agent_definition.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN agent_definition.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.agent_definition.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN agent_definition.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.agent_definition.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN agent_definition.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.agent_definition.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN agent_definition.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.agent_definition.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN agent_definition.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.agent_definition.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN agent_definition.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.agent_definition.project_id IS '仅在指定作品内可用，空为个人通用';


--
-- Name: COLUMN agent_definition.title; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.agent_definition.title IS '当前显示名称';


--
-- Name: COLUMN agent_definition.schema_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.agent_definition.schema_version IS '当前配置格式版本';


--
-- Name: COLUMN agent_definition.definition; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.agent_definition.definition IS '完整当前配置，包含提示词及可选模型、技能、工具与资料范围';


--
-- Name: COLUMN agent_definition.version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.agent_definition.version IS '当前业务版本号';


--
-- Name: COLUMN agent_definition.current_version_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.agent_definition.current_version_id IS '同一智能体的当前完整快照';


--
-- Name: COLUMN agent_definition.is_archived; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.agent_definition.is_archived IS '归档后停用，回收或恢复时清除';


--
-- Name: COLUMN agent_definition.access_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.agent_definition.access_version IS '授权代次，撤权后旧任务不能继续';


--
-- Name: agent_version; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.agent_version (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    definition_id uuid NOT NULL,
    version integer NOT NULL,
    title text NOT NULL,
    schema_version integer NOT NULL,
    definition jsonb NOT NULL,
    project_id uuid,
    CONSTRAINT agent_version_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT agent_version_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT agent_version_schema_version_check CHECK ((schema_version > 0)),
    CONSTRAINT agent_version_version_check CHECK ((version > 0))
);


--
-- Name: TABLE agent_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.agent_version IS '智能体不可改写的配置快照';


--
-- Name: COLUMN agent_version.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.agent_version.id IS '主键，生成后不可变';


--
-- Name: COLUMN agent_version.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.agent_version.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN agent_version.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.agent_version.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN agent_version.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.agent_version.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN agent_version.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.agent_version.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN agent_version.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.agent_version.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN agent_version.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.agent_version.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN agent_version.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.agent_version.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN agent_version.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.agent_version.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN agent_version.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.agent_version.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN agent_version.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.agent_version.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN agent_version.definition_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.agent_version.definition_id IS '所属智能体主表标识';


--
-- Name: COLUMN agent_version.version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.agent_version.version IS '业务内容版本号';


--
-- Name: COLUMN agent_version.title; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.agent_version.title IS '标题';


--
-- Name: COLUMN agent_version.schema_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.agent_version.schema_version IS '序列化格式版本';


--
-- Name: COLUMN agent_version.definition; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.agent_version.definition IS '该版本保存时的完整智能体配置';


--
-- Name: COLUMN agent_version.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.agent_version.project_id IS '仅在指定作品内可用，空为个人通用';


--
-- Name: alias; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.alias (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    entity_id uuid NOT NULL,
    alias text NOT NULL,
    normalized text NOT NULL,
    CONSTRAINT alias_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT alias_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE alias; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.alias IS '人物与设定的别名检索';


--
-- Name: COLUMN alias.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.alias.id IS '主键，生成后不可变';


--
-- Name: COLUMN alias.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.alias.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN alias.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.alias.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN alias.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.alias.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN alias.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.alias.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN alias.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.alias.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN alias.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.alias.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN alias.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.alias.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN alias.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.alias.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN alias.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.alias.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN alias.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.alias.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN alias.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.alias.project_id IS '所属作品';


--
-- Name: COLUMN alias.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.alias.branch_id IS '所属剧情分支';


--
-- Name: COLUMN alias.entity_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.alias.entity_id IS '故事实体';


--
-- Name: COLUMN alias.alias; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.alias.alias IS '别名';


--
-- Name: COLUMN alias.normalized; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.alias.normalized IS '规范化检索值';


--
-- Name: analysis_item; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.analysis_item (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    task_id uuid NOT NULL,
    chapter_id uuid NOT NULL,
    revision_id uuid NOT NULL,
    config_hash text NOT NULL,
    status text NOT NULL,
    result_ref text,
    CONSTRAINT analysis_item_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT analysis_item_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE analysis_item; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.analysis_item IS '历史分析逐章覆盖状态';


--
-- Name: COLUMN analysis_item.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.analysis_item.id IS '主键，生成后不可变';


--
-- Name: COLUMN analysis_item.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.analysis_item.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN analysis_item.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.analysis_item.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN analysis_item.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.analysis_item.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN analysis_item.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.analysis_item.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN analysis_item.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.analysis_item.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN analysis_item.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.analysis_item.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN analysis_item.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.analysis_item.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN analysis_item.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.analysis_item.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN analysis_item.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.analysis_item.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN analysis_item.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.analysis_item.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN analysis_item.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.analysis_item.project_id IS '所属作品';


--
-- Name: COLUMN analysis_item.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.analysis_item.branch_id IS '所属剧情分支';


--
-- Name: COLUMN analysis_item.task_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.analysis_item.task_id IS '所属任务';


--
-- Name: COLUMN analysis_item.chapter_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.analysis_item.chapter_id IS '所属章节';


--
-- Name: COLUMN analysis_item.revision_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.analysis_item.revision_id IS '对应的不可变正文版本';


--
-- Name: COLUMN analysis_item.config_hash; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.analysis_item.config_hash IS '配置指纹';


--
-- Name: COLUMN analysis_item.status; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.analysis_item.status IS '业务状态，独立于启用与删除标识';


--
-- Name: COLUMN analysis_item.result_ref; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.analysis_item.result_ref IS '有效分析结果位置';


--
-- Name: annotation; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.annotation (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    chapter_id uuid NOT NULL,
    revision_id uuid NOT NULL,
    paragraph_id uuid NOT NULL,
    range_start integer NOT NULL,
    range_end integer NOT NULL,
    kind text NOT NULL,
    body text,
    current_revision_id uuid,
    current_anchor jsonb,
    status text NOT NULL,
    CONSTRAINT annotation_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT annotation_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT annotation_check2 CHECK (((range_start >= 0) AND (range_end >= range_start))),
    CONSTRAINT annotation_kind_check CHECK ((kind = ANY (ARRAY['comment'::text, 'bookmark'::text])))
);


--
-- Name: TABLE annotation; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.annotation IS '批注、书签与原选区';


--
-- Name: COLUMN annotation.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.annotation.id IS '主键，生成后不可变';


--
-- Name: COLUMN annotation.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.annotation.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN annotation.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.annotation.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN annotation.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.annotation.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN annotation.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.annotation.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN annotation.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.annotation.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN annotation.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.annotation.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN annotation.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.annotation.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN annotation.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.annotation.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN annotation.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.annotation.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN annotation.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.annotation.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN annotation.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.annotation.project_id IS '所属作品';


--
-- Name: COLUMN annotation.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.annotation.branch_id IS '所属剧情分支';


--
-- Name: COLUMN annotation.chapter_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.annotation.chapter_id IS '所属章节';


--
-- Name: COLUMN annotation.revision_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.annotation.revision_id IS '对应的不可变正文版本';


--
-- Name: COLUMN annotation.paragraph_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.annotation.paragraph_id IS '正文内稳定段落标识';


--
-- Name: COLUMN annotation.range_start; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.annotation.range_start IS '起始字符位置（含）';


--
-- Name: COLUMN annotation.range_end; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.annotation.range_end IS '结束字符位置（不含）';


--
-- Name: COLUMN annotation.kind; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.annotation.kind IS '业务类型';


--
-- Name: COLUMN annotation.body; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.annotation.body IS '批注文字';


--
-- Name: COLUMN annotation.current_revision_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.annotation.current_revision_id IS '当前定位版本';


--
-- Name: COLUMN annotation.current_anchor; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.annotation.current_anchor IS '重定位后的段落与选区';


--
-- Name: COLUMN annotation.status; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.annotation.status IS '业务状态，独立于启用与删除标识';


--
-- Name: answer_evidence; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.answer_evidence (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    question_id uuid NOT NULL,
    chapter_id uuid NOT NULL,
    revision_id uuid NOT NULL,
    paragraph_id uuid NOT NULL,
    range_start integer NOT NULL,
    range_end integer NOT NULL,
    quote text NOT NULL,
    CONSTRAINT answer_evidence_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT answer_evidence_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT answer_evidence_check2 CHECK (((range_start >= 0) AND (range_end > range_start)))
);


--
-- Name: TABLE answer_evidence; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.answer_evidence IS '问答对应的原文证据';


--
-- Name: COLUMN answer_evidence.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.answer_evidence.id IS '主键，生成后不可变';


--
-- Name: COLUMN answer_evidence.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.answer_evidence.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN answer_evidence.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.answer_evidence.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN answer_evidence.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.answer_evidence.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN answer_evidence.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.answer_evidence.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN answer_evidence.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.answer_evidence.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN answer_evidence.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.answer_evidence.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN answer_evidence.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.answer_evidence.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN answer_evidence.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.answer_evidence.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN answer_evidence.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.answer_evidence.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN answer_evidence.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.answer_evidence.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN answer_evidence.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.answer_evidence.project_id IS '所属作品';


--
-- Name: COLUMN answer_evidence.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.answer_evidence.branch_id IS '所属剧情分支';


--
-- Name: COLUMN answer_evidence.question_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.answer_evidence.question_id IS '提问';


--
-- Name: COLUMN answer_evidence.chapter_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.answer_evidence.chapter_id IS '所属章节';


--
-- Name: COLUMN answer_evidence.revision_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.answer_evidence.revision_id IS '对应的不可变正文版本';


--
-- Name: COLUMN answer_evidence.paragraph_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.answer_evidence.paragraph_id IS '正文内稳定段落标识';


--
-- Name: COLUMN answer_evidence.range_start; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.answer_evidence.range_start IS '起始字符位置（含）';


--
-- Name: COLUMN answer_evidence.range_end; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.answer_evidence.range_end IS '结束字符位置（不含）';


--
-- Name: COLUMN answer_evidence.quote; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.answer_evidence.quote IS '已核对原句';


--
-- Name: approved_endpoint; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.approved_endpoint (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    endpoint text NOT NULL,
    private_network boolean NOT NULL,
    approved_at timestamp with time zone NOT NULL,
    approved_by uuid NOT NULL,
    CONSTRAINT approved_endpoint_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT approved_endpoint_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE approved_endpoint; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.approved_endpoint IS '部署者核准的模型目标';


--
-- Name: COLUMN approved_endpoint.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.approved_endpoint.id IS '主键，生成后不可变';


--
-- Name: COLUMN approved_endpoint.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.approved_endpoint.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN approved_endpoint.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.approved_endpoint.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN approved_endpoint.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.approved_endpoint.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN approved_endpoint.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.approved_endpoint.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN approved_endpoint.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.approved_endpoint.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN approved_endpoint.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.approved_endpoint.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN approved_endpoint.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.approved_endpoint.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN approved_endpoint.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.approved_endpoint.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN approved_endpoint.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.approved_endpoint.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN approved_endpoint.endpoint; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.approved_endpoint.endpoint IS '规范化目标地址';


--
-- Name: COLUMN approved_endpoint.private_network; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.approved_endpoint.private_network IS '是否属于私有服务';


--
-- Name: COLUMN approved_endpoint.approved_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.approved_endpoint.approved_at IS '审核通过时间';


--
-- Name: COLUMN approved_endpoint.approved_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.approved_endpoint.approved_by IS '核准管理员';


--
-- Name: asset; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.asset (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    title text NOT NULL,
    kind text NOT NULL,
    file_id uuid,
    body text,
    checksum text NOT NULL,
    tags jsonb NOT NULL,
    source_label text,
    CONSTRAINT asset_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT asset_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT asset_check2 CHECK (((file_id IS NOT NULL) OR (body IS NOT NULL)))
);


--
-- Name: TABLE asset; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.asset IS '私人素材、笔记及灵感';


--
-- Name: COLUMN asset.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.asset.id IS '主键，生成后不可变';


--
-- Name: COLUMN asset.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.asset.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN asset.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.asset.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN asset.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.asset.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN asset.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.asset.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN asset.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.asset.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN asset.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.asset.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN asset.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.asset.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN asset.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.asset.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN asset.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.asset.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN asset.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.asset.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN asset.title; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.asset.title IS '标题';


--
-- Name: COLUMN asset.kind; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.asset.kind IS '业务类型';


--
-- Name: COLUMN asset.file_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.asset.file_id IS '私有文件';


--
-- Name: COLUMN asset.body; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.asset.body IS '纯文本内容';


--
-- Name: COLUMN asset.checksum; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.asset.checksum IS '内容校验值';


--
-- Name: COLUMN asset.tags; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.asset.tags IS '个人标签';


--
-- Name: COLUMN asset.source_label; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.asset.source_label IS '来源提示，不附原书正文';


--
-- Name: audit_event; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.audit_event (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    actor_id uuid,
    action text NOT NULL,
    target_kind text NOT NULL,
    target_id uuid,
    outcome text NOT NULL,
    request_id uuid NOT NULL,
    occurred_at timestamp with time zone NOT NULL,
    CONSTRAINT audit_event_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT audit_event_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE audit_event; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.audit_event IS '脱敏操作和登录审计';


--
-- Name: COLUMN audit_event.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.audit_event.id IS '主键，生成后不可变';


--
-- Name: COLUMN audit_event.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.audit_event.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN audit_event.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.audit_event.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN audit_event.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.audit_event.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN audit_event.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.audit_event.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN audit_event.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.audit_event.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN audit_event.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.audit_event.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN audit_event.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.audit_event.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN audit_event.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.audit_event.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN audit_event.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.audit_event.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN audit_event.actor_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.audit_event.actor_id IS '发起账号，匿名登录失败可空';


--
-- Name: COLUMN audit_event.action; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.audit_event.action IS '业务动作';


--
-- Name: COLUMN audit_event.target_kind; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.audit_event.target_kind IS '资源类别';


--
-- Name: COLUMN audit_event.target_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.audit_event.target_id IS '目标标识';


--
-- Name: COLUMN audit_event.outcome; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.audit_event.outcome IS '结果代码';


--
-- Name: COLUMN audit_event.request_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.audit_event.request_id IS '请求跟踪号';


--
-- Name: COLUMN audit_event.occurred_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.audit_event.occurred_at IS '事件发生时间';


--
-- Name: author_preference; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.author_preference (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    feature text NOT NULL,
    feature_enabled boolean,
    value_json jsonb NOT NULL,
    CONSTRAINT author_preference_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT author_preference_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE author_preference; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.author_preference IS '作者个人偏好与默认开关';


--
-- Name: COLUMN author_preference.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.author_preference.id IS '主键，生成后不可变';


--
-- Name: COLUMN author_preference.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.author_preference.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN author_preference.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.author_preference.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN author_preference.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.author_preference.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN author_preference.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.author_preference.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN author_preference.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.author_preference.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN author_preference.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.author_preference.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN author_preference.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.author_preference.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN author_preference.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.author_preference.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN author_preference.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.author_preference.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN author_preference.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.author_preference.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN author_preference.feature; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.author_preference.feature IS '偏好项';


--
-- Name: COLUMN author_preference.feature_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.author_preference.feature_enabled IS '功能开关，区别于整行启用';


--
-- Name: COLUMN author_preference.value_json; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.author_preference.value_json IS '主题、模型或编辑器偏好';


--
-- Name: backup_manifest; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.backup_manifest (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    scope text NOT NULL,
    project_id uuid,
    schema_version integer NOT NULL,
    storage_key text NOT NULL,
    checksum text NOT NULL,
    verified_at timestamp with time zone,
    entries jsonb NOT NULL,
    base_id uuid,
    CONSTRAINT backup_manifest_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT backup_manifest_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT backup_manifest_check2 CHECK (((scope = 'project'::text) = (project_id IS NOT NULL))),
    CONSTRAINT backup_manifest_schema_version_check CHECK ((schema_version > 0)),
    CONSTRAINT backup_manifest_scope_check CHECK ((scope = ANY (ARRAY['project'::text, 'personal'::text, 'site'::text])))
);


--
-- Name: TABLE backup_manifest; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.backup_manifest IS '作品、个人资料或站点备份清单';


--
-- Name: COLUMN backup_manifest.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.backup_manifest.id IS '主键，生成后不可变';


--
-- Name: COLUMN backup_manifest.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.backup_manifest.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN backup_manifest.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.backup_manifest.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN backup_manifest.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.backup_manifest.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN backup_manifest.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.backup_manifest.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN backup_manifest.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.backup_manifest.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN backup_manifest.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.backup_manifest.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN backup_manifest.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.backup_manifest.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN backup_manifest.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.backup_manifest.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN backup_manifest.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.backup_manifest.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN backup_manifest.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.backup_manifest.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN backup_manifest.scope; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.backup_manifest.scope IS '适用范围';


--
-- Name: COLUMN backup_manifest.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.backup_manifest.project_id IS '所属作品';


--
-- Name: COLUMN backup_manifest.schema_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.backup_manifest.schema_version IS '序列化格式版本';


--
-- Name: COLUMN backup_manifest.storage_key; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.backup_manifest.storage_key IS '服务端私有存储定位符';


--
-- Name: COLUMN backup_manifest.checksum; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.backup_manifest.checksum IS '内容校验值';


--
-- Name: COLUMN backup_manifest.verified_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.backup_manifest.verified_at IS '校验完成时间';


--
-- Name: COLUMN backup_manifest.entries; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.backup_manifest.entries IS '文件、对象和依赖清单';


--
-- Name: COLUMN backup_manifest.base_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.backup_manifest.base_id IS '后续增量基线';


--
-- Name: branch; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.branch (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    name text NOT NULL,
    parent_id uuid,
    fork_revision_id uuid,
    order_version bigint DEFAULT 1 NOT NULL,
    CONSTRAINT branch_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT branch_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT branch_check2 CHECK (((parent_id IS NULL) OR (parent_id <> id))),
    CONSTRAINT branch_check3 CHECK (((fork_revision_id IS NULL) OR (parent_id IS NOT NULL))),
    CONSTRAINT branch_order_version_check CHECK ((order_version > 0))
);


--
-- Name: TABLE branch; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.branch IS '主线及未来分支的所有权边界';


--
-- Name: COLUMN branch.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.branch.id IS '主键，生成后不可变';


--
-- Name: COLUMN branch.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.branch.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN branch.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.branch.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN branch.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.branch.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN branch.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.branch.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN branch.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.branch.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN branch.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.branch.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN branch.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.branch.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN branch.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.branch.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN branch.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.branch.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN branch.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.branch.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN branch.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.branch.project_id IS '所属作品';


--
-- Name: COLUMN branch.name; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.branch.name IS '显示名称';


--
-- Name: COLUMN branch.parent_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.branch.parent_id IS '上级记录';


--
-- Name: COLUMN branch.fork_revision_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.branch.fork_revision_id IS '同一作品内父分支的分叉版本';


--
-- Name: COLUMN branch.order_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.branch.order_version IS '目录顺序版本号';


--
-- Name: branch_clock; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.branch_clock (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    chapter_id uuid NOT NULL,
    story_time bigint,
    disclosure_order bigint NOT NULL,
    CONSTRAINT branch_clock_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT branch_clock_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE branch_clock; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.branch_clock IS '故事时间和读者获知顺序';


--
-- Name: COLUMN branch_clock.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.branch_clock.id IS '主键，生成后不可变';


--
-- Name: COLUMN branch_clock.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.branch_clock.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN branch_clock.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.branch_clock.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN branch_clock.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.branch_clock.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN branch_clock.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.branch_clock.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN branch_clock.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.branch_clock.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN branch_clock.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.branch_clock.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN branch_clock.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.branch_clock.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN branch_clock.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.branch_clock.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN branch_clock.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.branch_clock.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN branch_clock.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.branch_clock.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN branch_clock.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.branch_clock.project_id IS '所属作品';


--
-- Name: COLUMN branch_clock.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.branch_clock.branch_id IS '所属剧情分支';


--
-- Name: COLUMN branch_clock.chapter_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.branch_clock.chapter_id IS '所属章节';


--
-- Name: COLUMN branch_clock.story_time; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.branch_clock.story_time IS '叙事时间刻度';


--
-- Name: COLUMN branch_clock.disclosure_order; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.branch_clock.disclosure_order IS '披露顺序';


--
-- Name: chapter; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.chapter (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    volume_id uuid,
    title text NOT NULL,
    sort_key bigint NOT NULL,
    chapter_kind text DEFAULT 'body'::text NOT NULL,
    display_number text,
    CONSTRAINT chapter_chapter_kind_check CHECK ((chapter_kind = ANY (ARRAY['prologue'::text, 'body'::text, 'extra'::text, 'epilogue'::text]))),
    CONSTRAINT chapter_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT chapter_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE chapter; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.chapter IS '章节身份、分类与排序';


--
-- Name: COLUMN chapter.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter.id IS '主键，生成后不可变';


--
-- Name: COLUMN chapter.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN chapter.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN chapter.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN chapter.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN chapter.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN chapter.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN chapter.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN chapter.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN chapter.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN chapter.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN chapter.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter.project_id IS '所属作品';


--
-- Name: COLUMN chapter.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter.branch_id IS '所属剧情分支';


--
-- Name: COLUMN chapter.volume_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter.volume_id IS '所属卷，空为未分卷';


--
-- Name: COLUMN chapter.title; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter.title IS '标题';


--
-- Name: COLUMN chapter.sort_key; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter.sort_key IS '稳定排序键';


--
-- Name: COLUMN chapter.chapter_kind; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter.chapter_kind IS '章节类别';


--
-- Name: COLUMN chapter.display_number; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter.display_number IS '展示编号，非主键';


--
-- Name: chapter_handoff; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.chapter_handoff (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    chapter_id uuid NOT NULL,
    revision_id uuid NOT NULL,
    status text NOT NULL,
    summary text,
    pending_items jsonb NOT NULL,
    source_refs jsonb NOT NULL,
    author_notes text,
    approved_at timestamp with time zone,
    CONSTRAINT chapter_handoff_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT chapter_handoff_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE chapter_handoff; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.chapter_handoff IS '定稿交接、悬念与作者手记';


--
-- Name: COLUMN chapter_handoff.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_handoff.id IS '主键，生成后不可变';


--
-- Name: COLUMN chapter_handoff.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_handoff.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN chapter_handoff.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_handoff.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN chapter_handoff.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_handoff.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN chapter_handoff.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_handoff.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN chapter_handoff.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_handoff.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN chapter_handoff.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_handoff.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN chapter_handoff.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_handoff.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN chapter_handoff.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_handoff.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN chapter_handoff.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_handoff.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN chapter_handoff.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_handoff.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN chapter_handoff.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_handoff.project_id IS '所属作品';


--
-- Name: COLUMN chapter_handoff.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_handoff.branch_id IS '所属剧情分支';


--
-- Name: COLUMN chapter_handoff.chapter_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_handoff.chapter_id IS '所属章节';


--
-- Name: COLUMN chapter_handoff.revision_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_handoff.revision_id IS '对应的不可变正文版本';


--
-- Name: COLUMN chapter_handoff.status; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_handoff.status IS '业务状态，独立于启用与删除标识';


--
-- Name: COLUMN chapter_handoff.summary; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_handoff.summary IS '内容摘要';


--
-- Name: COLUMN chapter_handoff.pending_items; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_handoff.pending_items IS '开放问题和下一章待办，分区保存';


--
-- Name: COLUMN chapter_handoff.source_refs; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_handoff.source_refs IS '同版提取项及原文定位';


--
-- Name: COLUMN chapter_handoff.author_notes; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_handoff.author_notes IS '作者手记';


--
-- Name: COLUMN chapter_handoff.approved_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_handoff.approved_at IS '审核通过时间';


--
-- Name: chapter_head; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.chapter_head (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    chapter_id uuid NOT NULL,
    draft_id uuid NOT NULL,
    final_id uuid,
    CONSTRAINT chapter_head_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT chapter_head_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE chapter_head; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.chapter_head IS '当前草稿与有效定稿双指针';


--
-- Name: COLUMN chapter_head.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_head.id IS '主键，生成后不可变';


--
-- Name: COLUMN chapter_head.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_head.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN chapter_head.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_head.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN chapter_head.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_head.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN chapter_head.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_head.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN chapter_head.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_head.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN chapter_head.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_head.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN chapter_head.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_head.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN chapter_head.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_head.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN chapter_head.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_head.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN chapter_head.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_head.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN chapter_head.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_head.project_id IS '所属作品';


--
-- Name: COLUMN chapter_head.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_head.branch_id IS '所属剧情分支';


--
-- Name: COLUMN chapter_head.chapter_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_head.chapter_id IS '所属章节';


--
-- Name: COLUMN chapter_head.draft_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_head.draft_id IS '当前草稿版本';


--
-- Name: COLUMN chapter_head.final_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_head.final_id IS '当前生效定稿版本';


--
-- Name: chapter_operation; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.chapter_operation (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    kind text NOT NULL,
    before_snapshot_id uuid NOT NULL,
    after_snapshot_id uuid NOT NULL,
    affected_ids jsonb NOT NULL,
    inverse_of uuid,
    actor_id uuid NOT NULL,
    CONSTRAINT chapter_operation_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT chapter_operation_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE chapter_operation; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.chapter_operation IS '批量整理、替换与撤销历史';


--
-- Name: COLUMN chapter_operation.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_operation.id IS '主键，生成后不可变';


--
-- Name: COLUMN chapter_operation.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_operation.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN chapter_operation.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_operation.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN chapter_operation.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_operation.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN chapter_operation.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_operation.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN chapter_operation.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_operation.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN chapter_operation.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_operation.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN chapter_operation.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_operation.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN chapter_operation.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_operation.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN chapter_operation.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_operation.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN chapter_operation.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_operation.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN chapter_operation.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_operation.project_id IS '所属作品';


--
-- Name: COLUMN chapter_operation.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_operation.branch_id IS '所属剧情分支';


--
-- Name: COLUMN chapter_operation.kind; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_operation.kind IS '业务类型';


--
-- Name: COLUMN chapter_operation.before_snapshot_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_operation.before_snapshot_id IS '操作前快照';


--
-- Name: COLUMN chapter_operation.after_snapshot_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_operation.after_snapshot_id IS '操作后快照';


--
-- Name: COLUMN chapter_operation.affected_ids; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_operation.affected_ids IS '受影响的章与引用清单';


--
-- Name: COLUMN chapter_operation.inverse_of; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_operation.inverse_of IS '被撤销的原操作';


--
-- Name: COLUMN chapter_operation.actor_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.chapter_operation.actor_id IS '触发操作的账号';


--
-- Name: data_policy; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.data_policy (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    external_allowed boolean DEFAULT false NOT NULL,
    policy_version integer DEFAULT 1 NOT NULL,
    CONSTRAINT data_policy_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT data_policy_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE data_policy; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.data_policy IS '作品外发总开关';


--
-- Name: COLUMN data_policy.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.data_policy.id IS '主键，生成后不可变';


--
-- Name: COLUMN data_policy.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.data_policy.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN data_policy.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.data_policy.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN data_policy.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.data_policy.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN data_policy.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.data_policy.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN data_policy.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.data_policy.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN data_policy.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.data_policy.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN data_policy.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.data_policy.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN data_policy.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.data_policy.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN data_policy.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.data_policy.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN data_policy.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.data_policy.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN data_policy.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.data_policy.project_id IS '所属作品';


--
-- Name: COLUMN data_policy.external_allowed; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.data_policy.external_allowed IS '是否允许向外部模型发送';


--
-- Name: COLUMN data_policy.policy_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.data_policy.policy_version IS '审核时使用的策略版本';


--
-- Name: deletion_request; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.deletion_request (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    impact_version bigint NOT NULL,
    impact jsonb NOT NULL,
    requested_at timestamp with time zone NOT NULL,
    confirmed_at timestamp with time zone,
    revoked_at timestamp with time zone,
    purged_at timestamp with time zone,
    status text NOT NULL,
    CONSTRAINT deletion_request_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT deletion_request_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT deletion_request_check2 CHECK (((purged_at IS NULL) OR (revoked_at IS NOT NULL))),
    CONSTRAINT deletion_request_check3 CHECK (((revoked_at IS NULL) OR (confirmed_at IS NOT NULL))),
    CONSTRAINT deletion_request_status_check CHECK ((status = ANY (ARRAY['preview'::text, 'confirmed'::text, 'revoked'::text, 'purged'::text, 'cancelled'::text])))
);


--
-- Name: TABLE deletion_request; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.deletion_request IS '注销预览、重新验证和清理进度';


--
-- Name: COLUMN deletion_request.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.deletion_request.id IS '主键，生成后不可变';


--
-- Name: COLUMN deletion_request.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.deletion_request.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN deletion_request.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.deletion_request.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN deletion_request.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.deletion_request.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN deletion_request.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.deletion_request.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN deletion_request.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.deletion_request.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN deletion_request.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.deletion_request.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN deletion_request.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.deletion_request.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN deletion_request.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.deletion_request.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN deletion_request.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.deletion_request.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN deletion_request.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.deletion_request.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN deletion_request.impact_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.deletion_request.impact_version IS '预览版本';


--
-- Name: COLUMN deletion_request.impact; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.deletion_request.impact IS '影响范围与保留期';


--
-- Name: COLUMN deletion_request.requested_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.deletion_request.requested_at IS '发起时间';


--
-- Name: COLUMN deletion_request.confirmed_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.deletion_request.confirmed_at IS '再次确认时间';


--
-- Name: COLUMN deletion_request.revoked_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.deletion_request.revoked_at IS '撤销时间';


--
-- Name: COLUMN deletion_request.purged_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.deletion_request.purged_at IS '清理完成时间';


--
-- Name: COLUMN deletion_request.status; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.deletion_request.status IS '业务状态，独立于启用与删除标识';


--
-- Name: dependency; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.dependency (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    source_version uuid NOT NULL,
    derived_id uuid NOT NULL,
    CONSTRAINT dependency_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT dependency_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE dependency; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.dependency IS '原文版本到派生对象的依赖边';


--
-- Name: COLUMN dependency.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.dependency.id IS '主键，生成后不可变';


--
-- Name: COLUMN dependency.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.dependency.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN dependency.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.dependency.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN dependency.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.dependency.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN dependency.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.dependency.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN dependency.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.dependency.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN dependency.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.dependency.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN dependency.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.dependency.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN dependency.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.dependency.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN dependency.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.dependency.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN dependency.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.dependency.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN dependency.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.dependency.project_id IS '所属作品';


--
-- Name: COLUMN dependency.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.dependency.branch_id IS '所属剧情分支';


--
-- Name: COLUMN dependency.source_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.dependency.source_version IS '依赖的正文版本';


--
-- Name: COLUMN dependency.derived_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.dependency.derived_id IS '派生记录';


--
-- Name: derived_record; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.derived_record (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    kind text NOT NULL,
    revision_id uuid NOT NULL,
    payload jsonb NOT NULL,
    status text NOT NULL,
    order_version bigint NOT NULL,
    CONSTRAINT derived_record_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT derived_record_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE derived_record; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.derived_record IS '按版本生成的摘要与检索材料';


--
-- Name: COLUMN derived_record.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.derived_record.id IS '主键，生成后不可变';


--
-- Name: COLUMN derived_record.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.derived_record.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN derived_record.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.derived_record.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN derived_record.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.derived_record.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN derived_record.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.derived_record.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN derived_record.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.derived_record.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN derived_record.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.derived_record.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN derived_record.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.derived_record.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN derived_record.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.derived_record.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN derived_record.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.derived_record.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN derived_record.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.derived_record.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN derived_record.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.derived_record.project_id IS '所属作品';


--
-- Name: COLUMN derived_record.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.derived_record.branch_id IS '所属剧情分支';


--
-- Name: COLUMN derived_record.kind; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.derived_record.kind IS '业务类型';


--
-- Name: COLUMN derived_record.revision_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.derived_record.revision_id IS '对应的不可变正文版本';


--
-- Name: COLUMN derived_record.payload; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.derived_record.payload IS '摘要或索引定位信息';


--
-- Name: COLUMN derived_record.status; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.derived_record.status IS '业务状态，独立于启用与删除标识';


--
-- Name: COLUMN derived_record.order_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.derived_record.order_version IS '目录顺序版本号';


--
-- Name: device_session; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.device_session (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    session_ref text NOT NULL,
    device_label text NOT NULL,
    trusted boolean DEFAULT false NOT NULL,
    last_seen timestamp with time zone NOT NULL,
    last_sync timestamp with time zone,
    revoked_at timestamp with time zone,
    expires_at timestamp with time zone NOT NULL,
    CONSTRAINT device_session_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT device_session_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE device_session; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.device_session IS '登录设备与同步状态';


--
-- Name: COLUMN device_session.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.device_session.id IS '主键，生成后不可变';


--
-- Name: COLUMN device_session.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.device_session.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN device_session.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.device_session.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN device_session.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.device_session.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN device_session.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.device_session.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN device_session.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.device_session.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN device_session.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.device_session.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN device_session.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.device_session.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN device_session.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.device_session.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN device_session.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.device_session.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN device_session.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.device_session.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN device_session.session_ref; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.device_session.session_ref IS '会话摘要';


--
-- Name: COLUMN device_session.device_label; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.device_session.device_label IS '设备名称';


--
-- Name: COLUMN device_session.trusted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.device_session.trusted IS '是否为个人设备';


--
-- Name: COLUMN device_session.last_seen; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.device_session.last_seen IS '最后在线时间';


--
-- Name: COLUMN device_session.last_sync; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.device_session.last_sync IS '最近同步时间';


--
-- Name: COLUMN device_session.revoked_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.device_session.revoked_at IS '撤销时间';


--
-- Name: COLUMN device_session.expires_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.device_session.expires_at IS '过期时间';


--
-- Name: entity; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.entity (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    world_id uuid NOT NULL,
    type_id uuid NOT NULL,
    name text NOT NULL,
    normalized text NOT NULL,
    attributes jsonb NOT NULL,
    locked boolean DEFAULT false NOT NULL,
    CONSTRAINT entity_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT entity_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE entity; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.entity IS '人物、地点、势力与物品';


--
-- Name: COLUMN entity.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity.id IS '主键，生成后不可变';


--
-- Name: COLUMN entity.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN entity.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN entity.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN entity.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN entity.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN entity.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN entity.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN entity.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN entity.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN entity.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN entity.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity.project_id IS '所属作品';


--
-- Name: COLUMN entity.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity.branch_id IS '所属剧情分支';


--
-- Name: COLUMN entity.world_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity.world_id IS '所属世界';


--
-- Name: COLUMN entity.type_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity.type_id IS '类型模板版本';


--
-- Name: COLUMN entity.name; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity.name IS '显示名称';


--
-- Name: COLUMN entity.normalized; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity.normalized IS '规范化检索值';


--
-- Name: COLUMN entity.attributes; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity.attributes IS '自定义属性';


--
-- Name: COLUMN entity.locked; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity.locked IS '设定是否锁定';


--
-- Name: entity_state; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.entity_state (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    entity_id uuid NOT NULL,
    state_json jsonb NOT NULL,
    event_id uuid NOT NULL,
    source_id uuid NOT NULL,
    valid_from bigint NOT NULL,
    valid_to bigint,
    CONSTRAINT entity_state_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT entity_state_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT entity_state_check2 CHECK (((valid_to IS NULL) OR (valid_to > valid_from)))
);


--
-- Name: TABLE entity_state; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.entity_state IS '实体在事件前后的状态';


--
-- Name: COLUMN entity_state.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity_state.id IS '主键，生成后不可变';


--
-- Name: COLUMN entity_state.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity_state.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN entity_state.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity_state.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN entity_state.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity_state.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN entity_state.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity_state.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN entity_state.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity_state.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN entity_state.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity_state.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN entity_state.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity_state.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN entity_state.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity_state.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN entity_state.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity_state.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN entity_state.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity_state.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN entity_state.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity_state.project_id IS '所属作品';


--
-- Name: COLUMN entity_state.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity_state.branch_id IS '所属剧情分支';


--
-- Name: COLUMN entity_state.entity_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity_state.entity_id IS '故事实体';


--
-- Name: COLUMN entity_state.state_json; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity_state.state_json IS '伤势、位置、持有物等';


--
-- Name: COLUMN entity_state.event_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity_state.event_id IS '故事事件';


--
-- Name: COLUMN entity_state.source_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity_state.source_id IS '依据记录';


--
-- Name: COLUMN entity_state.valid_from; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity_state.valid_from IS '生效起点';


--
-- Name: COLUMN entity_state.valid_to; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity_state.valid_to IS '失效边界，不含该位置';


--
-- Name: entity_type; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.entity_type (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    world_id uuid NOT NULL,
    definition_id uuid NOT NULL,
    version integer NOT NULL,
    name text NOT NULL,
    schema_json jsonb NOT NULL,
    CONSTRAINT entity_type_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT entity_type_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT entity_type_version_check CHECK ((version > 0))
);


--
-- Name: TABLE entity_type; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.entity_type IS '可版本化的角色与设定字段模板';


--
-- Name: COLUMN entity_type.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity_type.id IS '主键，生成后不可变';


--
-- Name: COLUMN entity_type.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity_type.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN entity_type.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity_type.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN entity_type.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity_type.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN entity_type.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity_type.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN entity_type.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity_type.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN entity_type.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity_type.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN entity_type.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity_type.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN entity_type.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity_type.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN entity_type.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity_type.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN entity_type.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity_type.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN entity_type.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity_type.project_id IS '所属作品';


--
-- Name: COLUMN entity_type.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity_type.branch_id IS '所属剧情分支';


--
-- Name: COLUMN entity_type.world_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity_type.world_id IS '所属世界';


--
-- Name: COLUMN entity_type.definition_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity_type.definition_id IS '跨版本稳定定义标识';


--
-- Name: COLUMN entity_type.version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity_type.version IS '业务内容版本号';


--
-- Name: COLUMN entity_type.name; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity_type.name IS '显示名称';


--
-- Name: COLUMN entity_type.schema_json; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.entity_type.schema_json IS '自定义字段定义';


--
-- Name: export_job; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.export_job (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    scope text NOT NULL,
    manifest_id uuid,
    file_id uuid,
    include_study_source boolean DEFAULT false NOT NULL,
    status text NOT NULL,
    expires_at timestamp with time zone,
    CONSTRAINT export_job_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT export_job_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT export_job_check2 CHECK (((NOT include_study_source) OR (scope = 'personal'::text))),
    CONSTRAINT export_job_scope_check CHECK ((scope = ANY (ARRAY['reading'::text, 'project'::text, 'personal'::text, 'study'::text])))
);


--
-- Name: TABLE export_job; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.export_job IS '阅读稿、资料包和整书包的导出进度';


--
-- Name: COLUMN export_job.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.export_job.id IS '主键，生成后不可变';


--
-- Name: COLUMN export_job.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.export_job.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN export_job.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.export_job.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN export_job.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.export_job.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN export_job.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.export_job.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN export_job.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.export_job.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN export_job.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.export_job.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN export_job.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.export_job.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN export_job.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.export_job.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN export_job.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.export_job.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN export_job.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.export_job.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN export_job.scope; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.export_job.scope IS '适用范围';


--
-- Name: COLUMN export_job.manifest_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.export_job.manifest_id IS '备份或迁移清单';


--
-- Name: COLUMN export_job.file_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.export_job.file_id IS '私有文件';


--
-- Name: COLUMN export_job.include_study_source; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.export_job.include_study_source IS '是否由本人主动包含拆书原件';


--
-- Name: COLUMN export_job.status; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.export_job.status IS '业务状态，独立于启用与删除标识';


--
-- Name: COLUMN export_job.expires_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.export_job.expires_at IS '过期时间';


--
-- Name: fact; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.fact (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    kind text NOT NULL,
    body text NOT NULL,
    status text NOT NULL,
    importance text NOT NULL,
    policy_version integer NOT NULL,
    origin text NOT NULL,
    CONSTRAINT fact_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT fact_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT fact_status_check CHECK ((status = ANY (ARRAY['pending'::text, 'accepted'::text, 'rejected'::text, 'revoked'::text, 'stale'::text])))
);


--
-- Name: TABLE fact; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.fact IS '手记、记忆候选及已确认事实';


--
-- Name: COLUMN fact.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact.id IS '主键，生成后不可变';


--
-- Name: COLUMN fact.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN fact.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN fact.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN fact.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN fact.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN fact.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN fact.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN fact.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN fact.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN fact.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN fact.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact.project_id IS '所属作品';


--
-- Name: COLUMN fact.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact.branch_id IS '所属剧情分支';


--
-- Name: COLUMN fact.kind; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact.kind IS '业务类型';


--
-- Name: COLUMN fact.body; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact.body IS '事实内容';


--
-- Name: COLUMN fact.status; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact.status IS '业务状态，独立于启用与删除标识';


--
-- Name: COLUMN fact.importance; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact.importance IS '重要程度';


--
-- Name: COLUMN fact.policy_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact.policy_version IS '审核时使用的策略版本';


--
-- Name: COLUMN fact.origin; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact.origin IS '写入来源';


--
-- Name: fact_source; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.fact_source (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    fact_id uuid NOT NULL,
    chapter_id uuid NOT NULL,
    revision_id uuid NOT NULL,
    paragraph_id uuid NOT NULL,
    quote text NOT NULL,
    checksum text NOT NULL,
    CONSTRAINT fact_source_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT fact_source_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE fact_source; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.fact_source IS '事实的版本化原文依据';


--
-- Name: COLUMN fact_source.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact_source.id IS '主键，生成后不可变';


--
-- Name: COLUMN fact_source.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact_source.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN fact_source.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact_source.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN fact_source.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact_source.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN fact_source.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact_source.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN fact_source.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact_source.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN fact_source.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact_source.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN fact_source.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact_source.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN fact_source.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact_source.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN fact_source.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact_source.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN fact_source.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact_source.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN fact_source.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact_source.project_id IS '所属作品';


--
-- Name: COLUMN fact_source.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact_source.branch_id IS '所属剧情分支';


--
-- Name: COLUMN fact_source.fact_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact_source.fact_id IS '关联的故事事实';


--
-- Name: COLUMN fact_source.chapter_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact_source.chapter_id IS '所属章节';


--
-- Name: COLUMN fact_source.revision_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact_source.revision_id IS '对应的不可变正文版本';


--
-- Name: COLUMN fact_source.paragraph_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact_source.paragraph_id IS '正文内稳定段落标识';


--
-- Name: COLUMN fact_source.quote; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact_source.quote IS '核对短引';


--
-- Name: COLUMN fact_source.checksum; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.fact_source.checksum IS '内容校验值';


--
-- Name: file_object; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.file_object (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    storage_key text NOT NULL,
    checksum text NOT NULL,
    media_type text NOT NULL,
    size_bytes bigint NOT NULL,
    status text NOT NULL,
    expires_at timestamp with time zone,
    CONSTRAINT file_object_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT file_object_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT file_object_size_bytes_check CHECK ((size_bytes >= 0))
);


--
-- Name: TABLE file_object; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.file_object IS '账号私有文件和完整性记录';


--
-- Name: COLUMN file_object.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.file_object.id IS '主键，生成后不可变';


--
-- Name: COLUMN file_object.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.file_object.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN file_object.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.file_object.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN file_object.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.file_object.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN file_object.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.file_object.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN file_object.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.file_object.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN file_object.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.file_object.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN file_object.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.file_object.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN file_object.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.file_object.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN file_object.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.file_object.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN file_object.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.file_object.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN file_object.storage_key; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.file_object.storage_key IS '服务端私有存储定位符';


--
-- Name: COLUMN file_object.checksum; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.file_object.checksum IS '内容校验值';


--
-- Name: COLUMN file_object.media_type; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.file_object.media_type IS '内容类型';


--
-- Name: COLUMN file_object.size_bytes; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.file_object.size_bytes IS '字节数';


--
-- Name: COLUMN file_object.status; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.file_object.status IS '业务状态，独立于启用与删除标识';


--
-- Name: COLUMN file_object.expires_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.file_object.expires_at IS '过期时间';


--
-- Name: finalization; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.finalization (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    chapter_id uuid NOT NULL,
    revision_id uuid NOT NULL,
    approved_by uuid NOT NULL,
    confirmed_at timestamp with time zone NOT NULL,
    revoked_at timestamp with time zone,
    replaced_at timestamp with time zone,
    operation_id uuid NOT NULL,
    CONSTRAINT finalization_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT finalization_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT finalization_check2 CHECK ((approved_by = owner_id)),
    CONSTRAINT finalization_check3 CHECK (((revoked_at IS NULL) OR (replaced_at IS NULL)))
);


--
-- Name: TABLE finalization; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.finalization IS '作者定稿和撤销记录';


--
-- Name: COLUMN finalization.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.finalization.id IS '主键，生成后不可变';


--
-- Name: COLUMN finalization.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.finalization.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN finalization.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.finalization.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN finalization.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.finalization.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN finalization.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.finalization.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN finalization.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.finalization.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN finalization.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.finalization.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN finalization.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.finalization.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN finalization.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.finalization.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN finalization.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.finalization.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN finalization.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.finalization.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN finalization.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.finalization.project_id IS '所属作品';


--
-- Name: COLUMN finalization.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.finalization.branch_id IS '所属剧情分支';


--
-- Name: COLUMN finalization.chapter_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.finalization.chapter_id IS '所属章节';


--
-- Name: COLUMN finalization.revision_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.finalization.revision_id IS '对应的不可变正文版本';


--
-- Name: COLUMN finalization.approved_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.finalization.approved_by IS '终审作者';


--
-- Name: COLUMN finalization.confirmed_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.finalization.confirmed_at IS '定稿时间';


--
-- Name: COLUMN finalization.revoked_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.finalization.revoked_at IS '撤销时间';


--
-- Name: COLUMN finalization.replaced_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.finalization.replaced_at IS '被新版本替换时间';


--
-- Name: COLUMN finalization.operation_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.finalization.operation_id IS '业务操作标识，用于去重';


--
-- Name: flow_binding; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.flow_binding (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    flow_version_id uuid NOT NULL,
    node_id text NOT NULL,
    agent_version_id uuid,
    model_profile_id uuid,
    CONSTRAINT flow_binding_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT flow_binding_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE flow_binding; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.flow_binding IS '节点、智能体与模型绑定';


--
-- Name: COLUMN flow_binding.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.flow_binding.id IS '主键，生成后不可变';


--
-- Name: COLUMN flow_binding.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.flow_binding.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN flow_binding.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.flow_binding.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN flow_binding.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.flow_binding.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN flow_binding.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.flow_binding.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN flow_binding.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.flow_binding.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN flow_binding.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.flow_binding.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN flow_binding.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.flow_binding.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN flow_binding.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.flow_binding.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN flow_binding.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.flow_binding.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN flow_binding.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.flow_binding.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN flow_binding.flow_version_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.flow_binding.flow_version_id IS '流程版本';


--
-- Name: COLUMN flow_binding.node_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.flow_binding.node_id IS '流程定义内的节点标识';


--
-- Name: COLUMN flow_binding.agent_version_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.flow_binding.agent_version_id IS '智能体版本';


--
-- Name: COLUMN flow_binding.model_profile_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.flow_binding.model_profile_id IS '个人模型配置';


--
-- Name: flow_version; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.flow_version (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    definition_id uuid NOT NULL,
    version integer NOT NULL,
    title text NOT NULL,
    schema_version integer NOT NULL,
    definition jsonb NOT NULL,
    project_id uuid,
    CONSTRAINT flow_version_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT flow_version_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT flow_version_schema_version_check CHECK ((schema_version > 0)),
    CONSTRAINT flow_version_version_check CHECK ((version > 0))
);


--
-- Name: TABLE flow_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.flow_version IS '工作流独立版本';


--
-- Name: COLUMN flow_version.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.flow_version.id IS '主键，生成后不可变';


--
-- Name: COLUMN flow_version.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.flow_version.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN flow_version.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.flow_version.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN flow_version.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.flow_version.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN flow_version.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.flow_version.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN flow_version.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.flow_version.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN flow_version.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.flow_version.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN flow_version.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.flow_version.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN flow_version.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.flow_version.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN flow_version.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.flow_version.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN flow_version.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.flow_version.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN flow_version.definition_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.flow_version.definition_id IS '跨版本稳定定义标识';


--
-- Name: COLUMN flow_version.version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.flow_version.version IS '业务内容版本号';


--
-- Name: COLUMN flow_version.title; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.flow_version.title IS '标题';


--
-- Name: COLUMN flow_version.schema_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.flow_version.schema_version IS '序列化格式版本';


--
-- Name: COLUMN flow_version.definition; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.flow_version.definition IS '带格式版本的定义与模板';


--
-- Name: COLUMN flow_version.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.flow_version.project_id IS '仅在指定作品内可用，空为个人通用';


--
-- Name: foreshadow; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.foreshadow (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    title text NOT NULL,
    status text NOT NULL,
    planned_chapter_id uuid,
    note text,
    CONSTRAINT foreshadow_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT foreshadow_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE foreshadow; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.foreshadow IS '伏笔计划和回收状态';


--
-- Name: COLUMN foreshadow.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.foreshadow.id IS '主键，生成后不可变';


--
-- Name: COLUMN foreshadow.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.foreshadow.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN foreshadow.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.foreshadow.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN foreshadow.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.foreshadow.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN foreshadow.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.foreshadow.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN foreshadow.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.foreshadow.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN foreshadow.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.foreshadow.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN foreshadow.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.foreshadow.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN foreshadow.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.foreshadow.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN foreshadow.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.foreshadow.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN foreshadow.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.foreshadow.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN foreshadow.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.foreshadow.project_id IS '所属作品';


--
-- Name: COLUMN foreshadow.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.foreshadow.branch_id IS '所属剧情分支';


--
-- Name: COLUMN foreshadow.title; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.foreshadow.title IS '标题';


--
-- Name: COLUMN foreshadow.status; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.foreshadow.status IS '业务状态，独立于启用与删除标识';


--
-- Name: COLUMN foreshadow.planned_chapter_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.foreshadow.planned_chapter_id IS '预计回收章';


--
-- Name: COLUMN foreshadow.note; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.foreshadow.note IS '补充说明';


--
-- Name: foreshadow_event; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.foreshadow_event (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    foreshadow_id uuid NOT NULL,
    chapter_id uuid NOT NULL,
    revision_id uuid NOT NULL,
    action text NOT NULL,
    note text,
    CONSTRAINT foreshadow_event_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT foreshadow_event_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE foreshadow_event; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.foreshadow_event IS '伏笔埋设、强化、延期和回收记录';


--
-- Name: COLUMN foreshadow_event.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.foreshadow_event.id IS '主键，生成后不可变';


--
-- Name: COLUMN foreshadow_event.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.foreshadow_event.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN foreshadow_event.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.foreshadow_event.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN foreshadow_event.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.foreshadow_event.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN foreshadow_event.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.foreshadow_event.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN foreshadow_event.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.foreshadow_event.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN foreshadow_event.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.foreshadow_event.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN foreshadow_event.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.foreshadow_event.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN foreshadow_event.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.foreshadow_event.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN foreshadow_event.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.foreshadow_event.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN foreshadow_event.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.foreshadow_event.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN foreshadow_event.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.foreshadow_event.project_id IS '所属作品';


--
-- Name: COLUMN foreshadow_event.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.foreshadow_event.branch_id IS '所属剧情分支';


--
-- Name: COLUMN foreshadow_event.foreshadow_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.foreshadow_event.foreshadow_id IS '伏笔';


--
-- Name: COLUMN foreshadow_event.chapter_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.foreshadow_event.chapter_id IS '所属章节';


--
-- Name: COLUMN foreshadow_event.revision_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.foreshadow_event.revision_id IS '对应的不可变正文版本';


--
-- Name: COLUMN foreshadow_event.action; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.foreshadow_event.action IS '业务动作';


--
-- Name: COLUMN foreshadow_event.note; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.foreshadow_event.note IS '补充说明';


--
-- Name: idempotency_record; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.idempotency_record (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    action text NOT NULL,
    request_key text NOT NULL,
    request_hash text NOT NULL,
    result_ref text NOT NULL,
    expires_at timestamp with time zone,
    CONSTRAINT idempotency_record_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT idempotency_record_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE idempotency_record; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.idempotency_record IS '可重放的写入请求结果';


--
-- Name: COLUMN idempotency_record.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.idempotency_record.id IS '主键，生成后不可变';


--
-- Name: COLUMN idempotency_record.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.idempotency_record.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN idempotency_record.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.idempotency_record.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN idempotency_record.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.idempotency_record.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN idempotency_record.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.idempotency_record.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN idempotency_record.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.idempotency_record.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN idempotency_record.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.idempotency_record.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN idempotency_record.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.idempotency_record.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN idempotency_record.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.idempotency_record.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN idempotency_record.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.idempotency_record.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN idempotency_record.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.idempotency_record.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN idempotency_record.action; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.idempotency_record.action IS '业务动作';


--
-- Name: COLUMN idempotency_record.request_key; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.idempotency_record.request_key IS '幂等键';


--
-- Name: COLUMN idempotency_record.request_hash; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.idempotency_record.request_hash IS '请求内容指纹';


--
-- Name: COLUMN idempotency_record.result_ref; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.idempotency_record.result_ref IS '已完成结果标识';


--
-- Name: COLUMN idempotency_record.expires_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.idempotency_record.expires_at IS '过期时间';


--
-- Name: import_job; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.import_job (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    file_id uuid NOT NULL,
    manifest_hash text NOT NULL,
    mode text NOT NULL,
    mapping jsonb NOT NULL,
    order_version bigint NOT NULL,
    status text NOT NULL,
    CONSTRAINT import_job_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT import_job_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT import_job_mode_check CHECK ((mode = ANY (ARRAY['new'::text, 'append'::text])))
);


--
-- Name: TABLE import_job; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.import_job IS '初次或追加导入的私有预览';


--
-- Name: COLUMN import_job.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.import_job.id IS '主键，生成后不可变';


--
-- Name: COLUMN import_job.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.import_job.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN import_job.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.import_job.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN import_job.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.import_job.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN import_job.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.import_job.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN import_job.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.import_job.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN import_job.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.import_job.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN import_job.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.import_job.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN import_job.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.import_job.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN import_job.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.import_job.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN import_job.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.import_job.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN import_job.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.import_job.project_id IS '所属作品';


--
-- Name: COLUMN import_job.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.import_job.branch_id IS '所属剧情分支';


--
-- Name: COLUMN import_job.file_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.import_job.file_id IS '私有文件';


--
-- Name: COLUMN import_job.manifest_hash; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.import_job.manifest_hash IS '原稿目录及内容校验值';


--
-- Name: COLUMN import_job.mode; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.import_job.mode IS '使用模式';


--
-- Name: COLUMN import_job.mapping; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.import_job.mapping IS '章界、比较及修订方案';


--
-- Name: COLUMN import_job.order_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.import_job.order_version IS '目录顺序版本号';


--
-- Name: COLUMN import_job.status; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.import_job.status IS '业务状态，独立于启用与删除标识';


--
-- Name: invalidation; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.invalidation (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    invalid_version uuid NOT NULL,
    invalidated_at timestamp with time zone NOT NULL,
    reason text NOT NULL,
    CONSTRAINT invalidation_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT invalidation_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE invalidation; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.invalidation IS '换版与撤回的即时失效记录';


--
-- Name: COLUMN invalidation.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.invalidation.id IS '主键，生成后不可变';


--
-- Name: COLUMN invalidation.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.invalidation.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN invalidation.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.invalidation.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN invalidation.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.invalidation.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN invalidation.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.invalidation.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN invalidation.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.invalidation.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN invalidation.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.invalidation.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN invalidation.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.invalidation.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN invalidation.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.invalidation.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN invalidation.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.invalidation.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN invalidation.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.invalidation.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN invalidation.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.invalidation.project_id IS '所属作品';


--
-- Name: COLUMN invalidation.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.invalidation.branch_id IS '所属剧情分支';


--
-- Name: COLUMN invalidation.invalid_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.invalidation.invalid_version IS '停用的正文版本';


--
-- Name: COLUMN invalidation.invalidated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.invalidation.invalidated_at IS '停止生效时间';


--
-- Name: COLUMN invalidation.reason; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.invalidation.reason IS '原因说明';


--
-- Name: invite; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.invite (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    issuer_id uuid NOT NULL,
    token_digest text NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    redeemed_at timestamp with time zone,
    redeemed_by uuid,
    revoked_at timestamp with time zone,
    CONSTRAINT invite_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT invite_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT invite_check2 CHECK (((redeemed_at IS NULL) = (redeemed_by IS NULL))),
    CONSTRAINT invite_check3 CHECK (((redeemed_at IS NULL) OR ((revoked_at IS NULL) AND (redeemed_at <= expires_at))))
);


--
-- Name: TABLE invite; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.invite IS '单次注册邀请';


--
-- Name: COLUMN invite.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.invite.id IS '主键，生成后不可变';


--
-- Name: COLUMN invite.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.invite.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN invite.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.invite.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN invite.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.invite.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN invite.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.invite.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN invite.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.invite.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN invite.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.invite.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN invite.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.invite.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN invite.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.invite.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN invite.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.invite.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN invite.issuer_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.invite.issuer_id IS '签发账号';


--
-- Name: COLUMN invite.token_digest; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.invite.token_digest IS '不可逆凭据摘要，不存原文';


--
-- Name: COLUMN invite.expires_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.invite.expires_at IS '过期时间';


--
-- Name: COLUMN invite.redeemed_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.invite.redeemed_at IS '核销时间';


--
-- Name: COLUMN invite.redeemed_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.invite.redeemed_by IS '兑换账号';


--
-- Name: COLUMN invite.revoked_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.invite.revoked_at IS '撤销时间';


--
-- Name: knowledge; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.knowledge (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    character_id uuid NOT NULL,
    fact_id uuid NOT NULL,
    learned_at uuid NOT NULL,
    belief text NOT NULL,
    CONSTRAINT knowledge_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT knowledge_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE knowledge; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.knowledge IS '角色所知与主观误解';


--
-- Name: COLUMN knowledge.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.knowledge.id IS '主键，生成后不可变';


--
-- Name: COLUMN knowledge.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.knowledge.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN knowledge.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.knowledge.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN knowledge.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.knowledge.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN knowledge.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.knowledge.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN knowledge.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.knowledge.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN knowledge.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.knowledge.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN knowledge.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.knowledge.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN knowledge.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.knowledge.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN knowledge.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.knowledge.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN knowledge.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.knowledge.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN knowledge.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.knowledge.project_id IS '所属作品';


--
-- Name: COLUMN knowledge.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.knowledge.branch_id IS '所属剧情分支';


--
-- Name: COLUMN knowledge.character_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.knowledge.character_id IS '角色';


--
-- Name: COLUMN knowledge.fact_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.knowledge.fact_id IS '关联的故事事实';


--
-- Name: COLUMN knowledge.learned_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.knowledge.learned_at IS '获知章节';


--
-- Name: COLUMN knowledge.belief; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.knowledge.belief IS '相信、怀疑或误解';


--
-- Name: memory_decision; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.memory_decision (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    fact_id uuid NOT NULL,
    actor_id uuid NOT NULL,
    before_state text NOT NULL,
    after_state text NOT NULL,
    reason text,
    CONSTRAINT memory_decision_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT memory_decision_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE memory_decision; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.memory_decision IS '作者或自动策略的审核历史';


--
-- Name: COLUMN memory_decision.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.memory_decision.id IS '主键，生成后不可变';


--
-- Name: COLUMN memory_decision.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.memory_decision.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN memory_decision.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.memory_decision.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN memory_decision.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.memory_decision.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN memory_decision.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.memory_decision.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN memory_decision.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.memory_decision.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN memory_decision.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.memory_decision.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN memory_decision.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.memory_decision.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN memory_decision.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.memory_decision.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN memory_decision.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.memory_decision.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN memory_decision.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.memory_decision.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN memory_decision.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.memory_decision.project_id IS '所属作品';


--
-- Name: COLUMN memory_decision.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.memory_decision.branch_id IS '所属剧情分支';


--
-- Name: COLUMN memory_decision.fact_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.memory_decision.fact_id IS '关联的故事事实';


--
-- Name: COLUMN memory_decision.actor_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.memory_decision.actor_id IS '触发操作的账号';


--
-- Name: COLUMN memory_decision.before_state; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.memory_decision.before_state IS '审核前状态';


--
-- Name: COLUMN memory_decision.after_state; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.memory_decision.after_state IS '审核后状态';


--
-- Name: COLUMN memory_decision.reason; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.memory_decision.reason IS '原因说明';


--
-- Name: memory_policy; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.memory_policy (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    fact_kind text NOT NULL,
    mode text NOT NULL,
    version integer NOT NULL,
    CONSTRAINT memory_policy_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT memory_policy_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT memory_policy_mode_check CHECK ((mode = ANY (ARRAY['strict'::text, 'balanced'::text, 'automatic'::text]))),
    CONSTRAINT memory_policy_version_check CHECK ((version > 0))
);


--
-- Name: TABLE memory_policy; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.memory_policy IS '按事实类型配置审核策略';


--
-- Name: COLUMN memory_policy.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.memory_policy.id IS '主键，生成后不可变';


--
-- Name: COLUMN memory_policy.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.memory_policy.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN memory_policy.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.memory_policy.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN memory_policy.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.memory_policy.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN memory_policy.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.memory_policy.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN memory_policy.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.memory_policy.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN memory_policy.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.memory_policy.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN memory_policy.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.memory_policy.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN memory_policy.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.memory_policy.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN memory_policy.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.memory_policy.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN memory_policy.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.memory_policy.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN memory_policy.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.memory_policy.project_id IS '所属作品';


--
-- Name: COLUMN memory_policy.fact_kind; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.memory_policy.fact_kind IS '事实类型';


--
-- Name: COLUMN memory_policy.mode; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.memory_policy.mode IS '使用模式';


--
-- Name: COLUMN memory_policy.version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.memory_policy.version IS '业务内容版本号';


--
-- Name: model_call; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.model_call (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    node_run_id uuid NOT NULL,
    call_id uuid NOT NULL,
    model_profile_id uuid NOT NULL,
    model_name text NOT NULL,
    provider_ref text,
    input_tokens bigint,
    output_tokens bigint,
    amount numeric(24,10),
    currency text,
    basis text DEFAULT 'unknown'::text NOT NULL,
    status text NOT NULL,
    CONSTRAINT model_call_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT model_call_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT model_call_check2 CHECK (((input_tokens >= 0) AND (output_tokens >= 0) AND (amount >= (0)::numeric))),
    CONSTRAINT model_call_check3 CHECK ((((basis = 'unknown'::text) AND (amount IS NULL)) OR ((basis = ANY (ARRAY['provider'::text, 'estimated'::text])) AND (amount IS NOT NULL) AND (currency IS NOT NULL))))
);


--
-- Name: TABLE model_call; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.model_call IS '每次实际模型请求的统计明细';


--
-- Name: COLUMN model_call.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_call.id IS '主键，生成后不可变';


--
-- Name: COLUMN model_call.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_call.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN model_call.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_call.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN model_call.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_call.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN model_call.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_call.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN model_call.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_call.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN model_call.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_call.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN model_call.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_call.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN model_call.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_call.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN model_call.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_call.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN model_call.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_call.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN model_call.node_run_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_call.node_run_id IS '实际节点执行记录';


--
-- Name: COLUMN model_call.call_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_call.call_id IS '调用唯一标识';


--
-- Name: COLUMN model_call.model_profile_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_call.model_profile_id IS '个人模型配置';


--
-- Name: COLUMN model_call.model_name; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_call.model_name IS '实际模型名';


--
-- Name: COLUMN model_call.provider_ref; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_call.provider_ref IS '服务商回执';


--
-- Name: COLUMN model_call.input_tokens; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_call.input_tokens IS '实际输入数';


--
-- Name: COLUMN model_call.output_tokens; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_call.output_tokens IS '实际输出数';


--
-- Name: COLUMN model_call.amount; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_call.amount IS '金额，未知时留空';


--
-- Name: COLUMN model_call.currency; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_call.currency IS '币种';


--
-- Name: COLUMN model_call.basis; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_call.basis IS '计费依据';


--
-- Name: COLUMN model_call.status; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_call.status IS '业务状态，独立于启用与删除标识';


--
-- Name: model_connection; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.model_connection (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    name text NOT NULL,
    endpoint text NOT NULL,
    protocol text NOT NULL,
    secret_ref text,
    endpoint_version bigint DEFAULT 1 NOT NULL,
    authorized_version bigint,
    tested_at timestamp with time zone,
    CONSTRAINT model_connection_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT model_connection_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT model_connection_check2 CHECK (((authorized_version IS NULL) OR (authorized_version <= endpoint_version)))
);


--
-- Name: TABLE model_connection; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.model_connection IS '作者服务地址、协议与密钥引用';


--
-- Name: COLUMN model_connection.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_connection.id IS '主键，生成后不可变';


--
-- Name: COLUMN model_connection.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_connection.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN model_connection.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_connection.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN model_connection.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_connection.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN model_connection.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_connection.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN model_connection.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_connection.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN model_connection.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_connection.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN model_connection.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_connection.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN model_connection.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_connection.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN model_connection.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_connection.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN model_connection.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_connection.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN model_connection.name; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_connection.name IS '显示名称';


--
-- Name: COLUMN model_connection.endpoint; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_connection.endpoint IS '服务基础地址';


--
-- Name: COLUMN model_connection.protocol; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_connection.protocol IS '请求协议';


--
-- Name: COLUMN model_connection.secret_ref; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_connection.secret_ref IS '加密密钥存储引用';


--
-- Name: COLUMN model_connection.endpoint_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_connection.endpoint_version IS '目标版本';


--
-- Name: COLUMN model_connection.authorized_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_connection.authorized_version IS '已授权目标版本';


--
-- Name: COLUMN model_connection.tested_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_connection.tested_at IS '上次测试时间';


--
-- Name: model_grant; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.model_grant (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    model_profile_id uuid NOT NULL,
    endpoint_version bigint NOT NULL,
    purpose text NOT NULL,
    allow_fallback boolean DEFAULT false NOT NULL,
    revoked_at timestamp with time zone,
    CONSTRAINT model_grant_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT model_grant_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE model_grant; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.model_grant IS '作品的模型与备用连接授权';


--
-- Name: COLUMN model_grant.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_grant.id IS '主键，生成后不可变';


--
-- Name: COLUMN model_grant.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_grant.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN model_grant.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_grant.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN model_grant.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_grant.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN model_grant.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_grant.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN model_grant.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_grant.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN model_grant.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_grant.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN model_grant.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_grant.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN model_grant.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_grant.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN model_grant.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_grant.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN model_grant.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_grant.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN model_grant.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_grant.project_id IS '所属作品';


--
-- Name: COLUMN model_grant.model_profile_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_grant.model_profile_id IS '个人模型配置';


--
-- Name: COLUMN model_grant.endpoint_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_grant.endpoint_version IS '授权目标版本';


--
-- Name: COLUMN model_grant.purpose; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_grant.purpose IS '使用节点或任务类型';


--
-- Name: COLUMN model_grant.allow_fallback; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_grant.allow_fallback IS '是否允许作为备用';


--
-- Name: COLUMN model_grant.revoked_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_grant.revoked_at IS '撤销时间';


--
-- Name: model_profile; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.model_profile (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    connection_id uuid NOT NULL,
    model_name text NOT NULL,
    abilities jsonb NOT NULL,
    params jsonb NOT NULL,
    input_price numeric(24,10),
    output_price numeric(24,10),
    currency text,
    CONSTRAINT model_profile_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT model_profile_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT model_profile_check2 CHECK (((input_price >= (0)::numeric) AND (output_price >= (0)::numeric))),
    CONSTRAINT model_profile_check3 CHECK ((((input_price IS NULL) AND (output_price IS NULL)) OR (currency IS NOT NULL)))
);


--
-- Name: TABLE model_profile; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.model_profile IS '模型能力、参数与可选计价';


--
-- Name: COLUMN model_profile.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_profile.id IS '主键，生成后不可变';


--
-- Name: COLUMN model_profile.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_profile.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN model_profile.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_profile.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN model_profile.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_profile.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN model_profile.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_profile.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN model_profile.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_profile.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN model_profile.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_profile.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN model_profile.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_profile.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN model_profile.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_profile.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN model_profile.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_profile.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN model_profile.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_profile.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN model_profile.connection_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_profile.connection_id IS '个人连接';


--
-- Name: COLUMN model_profile.model_name; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_profile.model_name IS '模型名';


--
-- Name: COLUMN model_profile.abilities; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_profile.abilities IS '模型能力';


--
-- Name: COLUMN model_profile.params; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_profile.params IS '默认请求参数';


--
-- Name: COLUMN model_profile.input_price; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_profile.input_price IS '每百万输入Token单价';


--
-- Name: COLUMN model_profile.output_price; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_profile.output_price IS '每百万输出Token单价';


--
-- Name: COLUMN model_profile.currency; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.model_profile.currency IS '计价币种';


--
-- Name: module_permission; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.module_permission (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    module_key text NOT NULL,
    allowed boolean NOT NULL,
    CONSTRAINT module_permission_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT module_permission_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE module_permission; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.module_permission IS '用户按模块授权';


--
-- Name: COLUMN module_permission.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.module_permission.id IS '主键，生成后不可变';


--
-- Name: COLUMN module_permission.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.module_permission.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN module_permission.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.module_permission.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN module_permission.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.module_permission.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN module_permission.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.module_permission.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN module_permission.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.module_permission.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN module_permission.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.module_permission.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN module_permission.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.module_permission.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN module_permission.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.module_permission.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN module_permission.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.module_permission.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN module_permission.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.module_permission.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN module_permission.module_key; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.module_permission.module_key IS '模块代码';


--
-- Name: COLUMN module_permission.allowed; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.module_permission.allowed IS '是否授予此能力';


--
-- Name: node_run; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.node_run (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    task_id uuid NOT NULL,
    generation integer NOT NULL,
    node_path text NOT NULL,
    round_no integer NOT NULL,
    attempt integer NOT NULL,
    status text NOT NULL,
    lease_until timestamp with time zone,
    lease_owner text,
    output_ref text,
    CONSTRAINT node_run_attempt_check CHECK ((attempt > 0)),
    CONSTRAINT node_run_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT node_run_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT node_run_generation_check CHECK ((generation > 0)),
    CONSTRAINT node_run_round_no_check CHECK ((round_no >= 0))
);


--
-- Name: TABLE node_run; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.node_run IS '工作流节点执行与租约';


--
-- Name: COLUMN node_run.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.node_run.id IS '主键，生成后不可变';


--
-- Name: COLUMN node_run.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.node_run.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN node_run.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.node_run.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN node_run.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.node_run.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN node_run.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.node_run.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN node_run.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.node_run.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN node_run.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.node_run.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN node_run.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.node_run.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN node_run.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.node_run.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN node_run.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.node_run.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN node_run.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.node_run.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN node_run.task_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.node_run.task_id IS '所属任务';


--
-- Name: COLUMN node_run.generation; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.node_run.generation IS '执行代次，旧代次结果不可写回';


--
-- Name: COLUMN node_run.node_path; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.node_run.node_path IS '流程内节点路径';


--
-- Name: COLUMN node_run.round_no; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.node_run.round_no IS '修订轮次';


--
-- Name: COLUMN node_run.attempt; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.node_run.attempt IS '尝试序号';


--
-- Name: COLUMN node_run.status; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.node_run.status IS '业务状态，独立于启用与删除标识';


--
-- Name: COLUMN node_run.lease_until; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.node_run.lease_until IS '租约截止';


--
-- Name: COLUMN node_run.lease_owner; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.node_run.lease_owner IS '当前执行者标记';


--
-- Name: COLUMN node_run.output_ref; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.node_run.output_ref IS '作者私有输出定位';


--
-- Name: notification; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.notification (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    task_id uuid NOT NULL,
    event_seq bigint NOT NULL,
    read_at timestamp with time zone,
    CONSTRAINT notification_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT notification_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE notification; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.notification IS '本人站内任务通知';


--
-- Name: COLUMN notification.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.notification.id IS '主键，生成后不可变';


--
-- Name: COLUMN notification.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.notification.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN notification.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.notification.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN notification.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.notification.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN notification.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.notification.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN notification.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.notification.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN notification.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.notification.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN notification.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.notification.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN notification.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.notification.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN notification.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.notification.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN notification.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.notification.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN notification.task_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.notification.task_id IS '所属任务';


--
-- Name: COLUMN notification.event_seq; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.notification.event_seq IS '事件序号';


--
-- Name: COLUMN notification.read_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.notification.read_at IS '首次阅读时间';


--
-- Name: offline_chapter; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.offline_chapter (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    client_chapter_id uuid NOT NULL,
    chapter_id uuid NOT NULL,
    operation_id uuid NOT NULL,
    CONSTRAINT offline_chapter_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT offline_chapter_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE offline_chapter; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.offline_chapter IS '离线建章永久去重映射';


--
-- Name: COLUMN offline_chapter.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.offline_chapter.id IS '主键，生成后不可变';


--
-- Name: COLUMN offline_chapter.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.offline_chapter.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN offline_chapter.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.offline_chapter.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN offline_chapter.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.offline_chapter.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN offline_chapter.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.offline_chapter.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN offline_chapter.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.offline_chapter.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN offline_chapter.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.offline_chapter.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN offline_chapter.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.offline_chapter.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN offline_chapter.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.offline_chapter.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN offline_chapter.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.offline_chapter.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN offline_chapter.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.offline_chapter.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN offline_chapter.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.offline_chapter.project_id IS '所属作品';


--
-- Name: COLUMN offline_chapter.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.offline_chapter.branch_id IS '所属剧情分支';


--
-- Name: COLUMN offline_chapter.client_chapter_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.offline_chapter.client_chapter_id IS '本机章标识';


--
-- Name: COLUMN offline_chapter.chapter_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.offline_chapter.chapter_id IS '所属章节';


--
-- Name: COLUMN offline_chapter.operation_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.offline_chapter.operation_id IS '业务操作标识，用于去重';


--
-- Name: outbox; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.outbox (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    task_id uuid NOT NULL,
    kind text NOT NULL,
    event_key text NOT NULL,
    deliver_after timestamp with time zone NOT NULL,
    processed_at timestamp with time zone,
    attempt integer DEFAULT 0 NOT NULL,
    CONSTRAINT outbox_attempt_check CHECK ((attempt >= 0)),
    CONSTRAINT outbox_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT outbox_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE outbox; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.outbox IS '事务内登记的待投递事件';


--
-- Name: COLUMN outbox.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outbox.id IS '主键，生成后不可变';


--
-- Name: COLUMN outbox.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outbox.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN outbox.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outbox.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN outbox.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outbox.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN outbox.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outbox.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN outbox.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outbox.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN outbox.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outbox.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN outbox.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outbox.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN outbox.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outbox.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN outbox.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outbox.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN outbox.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outbox.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN outbox.task_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outbox.task_id IS '所属任务';


--
-- Name: COLUMN outbox.kind; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outbox.kind IS '业务类型';


--
-- Name: COLUMN outbox.event_key; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outbox.event_key IS '事件去重键';


--
-- Name: COLUMN outbox.deliver_after; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outbox.deliver_after IS '计划投递时间';


--
-- Name: COLUMN outbox.processed_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outbox.processed_at IS '处理完成时间';


--
-- Name: COLUMN outbox.attempt; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outbox.attempt IS '尝试序号';


--
-- Name: outline_node; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.outline_node (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    parent_id uuid,
    chapter_id uuid,
    title text NOT NULL,
    kind text NOT NULL,
    "position" bigint NOT NULL,
    body text NOT NULL,
    locked boolean DEFAULT false NOT NULL,
    revision_no integer DEFAULT 1 NOT NULL,
    status text NOT NULL,
    CONSTRAINT outline_node_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT outline_node_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT outline_node_check2 CHECK (((parent_id IS NULL) OR (parent_id <> id)))
);


--
-- Name: TABLE outline_node; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.outline_node IS '树形大纲、章纲及剧情卡';


--
-- Name: COLUMN outline_node.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outline_node.id IS '主键，生成后不可变';


--
-- Name: COLUMN outline_node.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outline_node.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN outline_node.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outline_node.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN outline_node.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outline_node.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN outline_node.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outline_node.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN outline_node.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outline_node.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN outline_node.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outline_node.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN outline_node.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outline_node.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN outline_node.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outline_node.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN outline_node.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outline_node.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN outline_node.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outline_node.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN outline_node.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outline_node.project_id IS '所属作品';


--
-- Name: COLUMN outline_node.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outline_node.branch_id IS '所属剧情分支';


--
-- Name: COLUMN outline_node.parent_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outline_node.parent_id IS '上级记录';


--
-- Name: COLUMN outline_node.chapter_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outline_node.chapter_id IS '所属章节';


--
-- Name: COLUMN outline_node.title; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outline_node.title IS '标题';


--
-- Name: COLUMN outline_node.kind; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outline_node.kind IS '业务类型';


--
-- Name: COLUMN outline_node."position"; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outline_node."position" IS '排序位置';


--
-- Name: COLUMN outline_node.body; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outline_node.body IS '计划内容';


--
-- Name: COLUMN outline_node.locked; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outline_node.locked IS '是否锁定';


--
-- Name: COLUMN outline_node.revision_no; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outline_node.revision_no IS '大纲业务版本';


--
-- Name: COLUMN outline_node.status; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.outline_node.status IS '业务状态，独立于启用与删除标识';


--
-- Name: paragraph_map; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.paragraph_map (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    old_revision uuid NOT NULL,
    old_paragraph uuid NOT NULL,
    new_revision uuid NOT NULL,
    new_paragraph uuid NOT NULL,
    CONSTRAINT paragraph_map_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT paragraph_map_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE paragraph_map; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.paragraph_map IS '拆章、合章与改稿后段落映射';


--
-- Name: COLUMN paragraph_map.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.paragraph_map.id IS '主键，生成后不可变';


--
-- Name: COLUMN paragraph_map.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.paragraph_map.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN paragraph_map.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.paragraph_map.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN paragraph_map.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.paragraph_map.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN paragraph_map.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.paragraph_map.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN paragraph_map.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.paragraph_map.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN paragraph_map.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.paragraph_map.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN paragraph_map.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.paragraph_map.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN paragraph_map.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.paragraph_map.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN paragraph_map.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.paragraph_map.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN paragraph_map.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.paragraph_map.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN paragraph_map.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.paragraph_map.project_id IS '所属作品';


--
-- Name: COLUMN paragraph_map.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.paragraph_map.branch_id IS '所属剧情分支';


--
-- Name: COLUMN paragraph_map.old_revision; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.paragraph_map.old_revision IS '原版本';


--
-- Name: COLUMN paragraph_map.old_paragraph; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.paragraph_map.old_paragraph IS '原段落';


--
-- Name: COLUMN paragraph_map.new_revision; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.paragraph_map.new_revision IS '新版本';


--
-- Name: COLUMN paragraph_map.new_paragraph; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.paragraph_map.new_paragraph IS '新段落';


--
-- Name: planning_item; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.planning_item (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    mode text NOT NULL,
    outline_id uuid,
    proposal jsonb NOT NULL,
    status text NOT NULL,
    locked boolean DEFAULT false NOT NULL,
    CONSTRAINT planning_item_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT planning_item_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE planning_item; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.planning_item IS '自由策划、向导及对话备选';


--
-- Name: COLUMN planning_item.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.planning_item.id IS '主键，生成后不可变';


--
-- Name: COLUMN planning_item.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.planning_item.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN planning_item.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.planning_item.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN planning_item.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.planning_item.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN planning_item.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.planning_item.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN planning_item.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.planning_item.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN planning_item.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.planning_item.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN planning_item.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.planning_item.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN planning_item.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.planning_item.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN planning_item.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.planning_item.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN planning_item.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.planning_item.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN planning_item.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.planning_item.project_id IS '所属作品';


--
-- Name: COLUMN planning_item.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.planning_item.branch_id IS '所属剧情分支';


--
-- Name: COLUMN planning_item.mode; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.planning_item.mode IS '使用模式';


--
-- Name: COLUMN planning_item.outline_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.planning_item.outline_id IS '关联大纲';


--
-- Name: COLUMN planning_item.proposal; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.planning_item.proposal IS '作者输入或备选方案';


--
-- Name: COLUMN planning_item.status; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.planning_item.status IS '业务状态，独立于启用与删除标识';


--
-- Name: COLUMN planning_item.locked; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.planning_item.locked IS '是否锁定';


--
-- Name: plotline; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.plotline (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    title text NOT NULL,
    summary text,
    status text NOT NULL,
    CONSTRAINT plotline_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT plotline_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE plotline; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.plotline IS '主线及支线';


--
-- Name: COLUMN plotline.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.plotline.id IS '主键，生成后不可变';


--
-- Name: COLUMN plotline.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.plotline.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN plotline.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.plotline.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN plotline.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.plotline.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN plotline.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.plotline.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN plotline.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.plotline.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN plotline.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.plotline.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN plotline.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.plotline.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN plotline.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.plotline.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN plotline.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.plotline.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN plotline.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.plotline.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN plotline.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.plotline.project_id IS '所属作品';


--
-- Name: COLUMN plotline.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.plotline.branch_id IS '所属剧情分支';


--
-- Name: COLUMN plotline.title; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.plotline.title IS '标题';


--
-- Name: COLUMN plotline.summary; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.plotline.summary IS '内容摘要';


--
-- Name: COLUMN plotline.status; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.plotline.status IS '业务状态，独立于启用与删除标识';


--
-- Name: plotline_link; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.plotline_link (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    plotline_id uuid NOT NULL,
    outline_id uuid NOT NULL,
    CONSTRAINT plotline_link_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT plotline_link_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE plotline_link; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.plotline_link IS '剧情线与大纲的多对多关联';


--
-- Name: COLUMN plotline_link.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.plotline_link.id IS '主键，生成后不可变';


--
-- Name: COLUMN plotline_link.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.plotline_link.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN plotline_link.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.plotline_link.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN plotline_link.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.plotline_link.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN plotline_link.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.plotline_link.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN plotline_link.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.plotline_link.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN plotline_link.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.plotline_link.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN plotline_link.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.plotline_link.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN plotline_link.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.plotline_link.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN plotline_link.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.plotline_link.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN plotline_link.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.plotline_link.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN plotline_link.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.plotline_link.project_id IS '所属作品';


--
-- Name: COLUMN plotline_link.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.plotline_link.branch_id IS '所属剧情分支';


--
-- Name: COLUMN plotline_link.plotline_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.plotline_link.plotline_id IS '剧情线';


--
-- Name: COLUMN plotline_link.outline_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.plotline_link.outline_id IS '大纲节点';


--
-- Name: project; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.project (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    title text NOT NULL,
    main_branch_id uuid NOT NULL,
    synopsis text,
    genre text,
    cover_id uuid,
    status text NOT NULL,
    CONSTRAINT project_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT project_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE project; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.project IS '作品与唯一主分支入口';


--
-- Name: COLUMN project.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.project.id IS '主键，生成后不可变';


--
-- Name: COLUMN project.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.project.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN project.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.project.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN project.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.project.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN project.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.project.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN project.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.project.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN project.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.project.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN project.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.project.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN project.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.project.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN project.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.project.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN project.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.project.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN project.title; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.project.title IS '标题';


--
-- Name: COLUMN project.main_branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.project.main_branch_id IS '主分支，创建时预分配';


--
-- Name: COLUMN project.synopsis; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.project.synopsis IS '作品简介';


--
-- Name: COLUMN project.genre; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.project.genre IS '题材';


--
-- Name: COLUMN project.cover_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.project.cover_id IS '封面文件';


--
-- Name: COLUMN project.status; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.project.status IS '业务状态，独立于启用与删除标识';


--
-- Name: project_override; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.project_override (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    feature text NOT NULL,
    mode text NOT NULL,
    value_json jsonb,
    CONSTRAINT project_override_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT project_override_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT project_override_mode_check CHECK ((mode = ANY (ARRAY['inherit'::text, 'on'::text, 'off'::text, 'custom'::text])))
);


--
-- Name: TABLE project_override; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.project_override IS '单本作品偏好覆盖';


--
-- Name: COLUMN project_override.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.project_override.id IS '主键，生成后不可变';


--
-- Name: COLUMN project_override.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.project_override.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN project_override.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.project_override.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN project_override.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.project_override.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN project_override.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.project_override.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN project_override.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.project_override.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN project_override.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.project_override.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN project_override.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.project_override.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN project_override.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.project_override.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN project_override.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.project_override.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN project_override.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.project_override.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN project_override.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.project_override.project_id IS '所属作品';


--
-- Name: COLUMN project_override.feature; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.project_override.feature IS '功能代码';


--
-- Name: COLUMN project_override.mode; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.project_override.mode IS '使用模式';


--
-- Name: COLUMN project_override.value_json; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.project_override.value_json IS '作品个性配置';


--
-- Name: protected_range; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.protected_range (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    chapter_id uuid NOT NULL,
    revision_id uuid NOT NULL,
    paragraph_id uuid NOT NULL,
    range_start integer NOT NULL,
    range_end integer NOT NULL,
    reason text,
    CONSTRAINT protected_range_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT protected_range_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT protected_range_check2 CHECK (((range_start >= 0) AND (range_end > range_start)))
);


--
-- Name: TABLE protected_range; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.protected_range IS '锁定段与候选应用边界';


--
-- Name: COLUMN protected_range.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.protected_range.id IS '主键，生成后不可变';


--
-- Name: COLUMN protected_range.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.protected_range.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN protected_range.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.protected_range.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN protected_range.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.protected_range.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN protected_range.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.protected_range.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN protected_range.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.protected_range.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN protected_range.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.protected_range.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN protected_range.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.protected_range.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN protected_range.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.protected_range.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN protected_range.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.protected_range.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN protected_range.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.protected_range.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN protected_range.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.protected_range.project_id IS '所属作品';


--
-- Name: COLUMN protected_range.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.protected_range.branch_id IS '所属剧情分支';


--
-- Name: COLUMN protected_range.chapter_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.protected_range.chapter_id IS '所属章节';


--
-- Name: COLUMN protected_range.revision_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.protected_range.revision_id IS '对应的不可变正文版本';


--
-- Name: COLUMN protected_range.paragraph_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.protected_range.paragraph_id IS '正文内稳定段落标识';


--
-- Name: COLUMN protected_range.range_start; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.protected_range.range_start IS '起始字符位置（含）';


--
-- Name: COLUMN protected_range.range_end; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.protected_range.range_end IS '结束字符位置（不含）';


--
-- Name: COLUMN protected_range.reason; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.protected_range.reason IS '原因说明';


--
-- Name: public_resource; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.public_resource (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    submission_id uuid NOT NULL,
    title text NOT NULL,
    kind text NOT NULL,
    version integer NOT NULL,
    package jsonb NOT NULL,
    CONSTRAINT public_resource_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT public_resource_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE public_resource; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.public_resource IS '审核后的独立公共副本';


--
-- Name: COLUMN public_resource.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.public_resource.id IS '主键，生成后不可变';


--
-- Name: COLUMN public_resource.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.public_resource.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN public_resource.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.public_resource.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN public_resource.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.public_resource.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN public_resource.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.public_resource.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN public_resource.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.public_resource.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN public_resource.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.public_resource.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN public_resource.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.public_resource.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN public_resource.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.public_resource.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN public_resource.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.public_resource.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN public_resource.submission_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.public_resource.submission_id IS '通过审核的提交';


--
-- Name: COLUMN public_resource.title; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.public_resource.title IS '标题';


--
-- Name: COLUMN public_resource.kind; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.public_resource.kind IS '业务类型';


--
-- Name: COLUMN public_resource.version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.public_resource.version IS '业务内容版本号';


--
-- Name: COLUMN public_resource.package; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.public_resource.package IS '独立公共包，仅保留允许分享的配置';


--
-- Name: question_scope; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.question_scope (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    task_id uuid NOT NULL,
    through_chapter_id uuid NOT NULL,
    order_version bigint NOT NULL,
    viewpoint_id uuid,
    source_manifest jsonb NOT NULL,
    question text NOT NULL,
    answer text,
    status text NOT NULL,
    CONSTRAINT question_scope_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT question_scope_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE question_scope; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.question_scope IS '问答截止章节与角色视角';


--
-- Name: COLUMN question_scope.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.question_scope.id IS '主键，生成后不可变';


--
-- Name: COLUMN question_scope.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.question_scope.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN question_scope.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.question_scope.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN question_scope.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.question_scope.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN question_scope.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.question_scope.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN question_scope.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.question_scope.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN question_scope.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.question_scope.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN question_scope.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.question_scope.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN question_scope.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.question_scope.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN question_scope.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.question_scope.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN question_scope.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.question_scope.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN question_scope.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.question_scope.project_id IS '所属作品';


--
-- Name: COLUMN question_scope.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.question_scope.branch_id IS '所属剧情分支';


--
-- Name: COLUMN question_scope.task_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.question_scope.task_id IS '所属任务';


--
-- Name: COLUMN question_scope.through_chapter_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.question_scope.through_chapter_id IS '截止章节，包含本章';


--
-- Name: COLUMN question_scope.order_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.question_scope.order_version IS '目录顺序版本号';


--
-- Name: COLUMN question_scope.viewpoint_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.question_scope.viewpoint_id IS '角色，空为读者';


--
-- Name: COLUMN question_scope.source_manifest; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.question_scope.source_manifest IS '检索范围与原文版本';


--
-- Name: COLUMN question_scope.question; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.question_scope.question IS '作者问题';


--
-- Name: COLUMN question_scope.answer; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.question_scope.answer IS '只读回答';


--
-- Name: COLUMN question_scope.status; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.question_scope.status IS '业务状态，独立于启用与删除标识';


--
-- Name: rate_limit_bucket; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.rate_limit_bucket (
    key text NOT NULL,
    window_start timestamp with time zone NOT NULL,
    attempts integer NOT NULL,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    CONSTRAINT rate_limit_bucket_attempts_check CHECK ((attempts > 0)),
    CONSTRAINT rate_limit_bucket_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT rate_limit_bucket_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE rate_limit_bucket; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.rate_limit_bucket IS '公开注册和登录的共享限流窗口';


--
-- Name: COLUMN rate_limit_bucket.key; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.rate_limit_bucket.key IS '入口和维度摘要组成的唯一限流键';


--
-- Name: COLUMN rate_limit_bucket.window_start; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.rate_limit_bucket.window_start IS '该键当前限流窗口的起点';


--
-- Name: COLUMN rate_limit_bucket.attempts; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.rate_limit_bucket.attempts IS '该窗口已计入的请求次数';


--
-- Name: COLUMN rate_limit_bucket.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.rate_limit_bucket.id IS '主键，生成后不可变';


--
-- Name: COLUMN rate_limit_bucket.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.rate_limit_bucket.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN rate_limit_bucket.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.rate_limit_bucket.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN rate_limit_bucket.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.rate_limit_bucket.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN rate_limit_bucket.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.rate_limit_bucket.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN rate_limit_bucket.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.rate_limit_bucket.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN rate_limit_bucket.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.rate_limit_bucket.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN rate_limit_bucket.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.rate_limit_bucket.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN rate_limit_bucket.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.rate_limit_bucket.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN rate_limit_bucket.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.rate_limit_bucket.lock_version IS '并发版本号，每次写入递增';


--
-- Name: relation; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.relation (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    subject_id uuid NOT NULL,
    predicate text NOT NULL,
    object_id uuid NOT NULL,
    event_id uuid NOT NULL,
    source_id uuid NOT NULL,
    valid_from bigint NOT NULL,
    valid_to bigint,
    CONSTRAINT relation_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT relation_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT relation_check2 CHECK (((valid_to IS NULL) OR (valid_to > valid_from)))
);


--
-- Name: TABLE relation; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.relation IS '有方向的人物及设定关系';


--
-- Name: COLUMN relation.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.relation.id IS '主键，生成后不可变';


--
-- Name: COLUMN relation.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.relation.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN relation.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.relation.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN relation.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.relation.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN relation.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.relation.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN relation.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.relation.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN relation.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.relation.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN relation.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.relation.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN relation.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.relation.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN relation.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.relation.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN relation.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.relation.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN relation.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.relation.project_id IS '所属作品';


--
-- Name: COLUMN relation.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.relation.branch_id IS '所属剧情分支';


--
-- Name: COLUMN relation.subject_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.relation.subject_id IS '发起实体';


--
-- Name: COLUMN relation.predicate; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.relation.predicate IS '关系类型';


--
-- Name: COLUMN relation.object_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.relation.object_id IS '关联实体';


--
-- Name: COLUMN relation.event_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.relation.event_id IS '故事事件';


--
-- Name: COLUMN relation.source_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.relation.source_id IS '依据记录';


--
-- Name: COLUMN relation.valid_from; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.relation.valid_from IS '生效起点';


--
-- Name: COLUMN relation.valid_to; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.relation.valid_to IS '失效边界，不含该位置';


--
-- Name: release_record; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.release_record (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    chapter_id uuid NOT NULL,
    revision_id uuid NOT NULL,
    channel text NOT NULL,
    published_at timestamp with time zone NOT NULL,
    marked_at timestamp with time zone NOT NULL,
    queue_version bigint NOT NULL,
    "position" integer NOT NULL,
    note text,
    CONSTRAINT release_record_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT release_record_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT release_record_position_check CHECK (("position" > 0)),
    CONSTRAINT release_record_queue_version_check CHECK ((queue_version > 0))
);


--
-- Name: TABLE release_record; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.release_record IS '手工登记的已发布版本';


--
-- Name: COLUMN release_record.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_record.id IS '主键，生成后不可变';


--
-- Name: COLUMN release_record.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_record.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN release_record.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_record.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN release_record.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_record.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN release_record.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_record.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN release_record.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_record.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN release_record.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_record.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN release_record.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_record.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN release_record.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_record.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN release_record.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_record.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN release_record.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_record.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN release_record.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_record.project_id IS '所属作品';


--
-- Name: COLUMN release_record.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_record.branch_id IS '所属剧情分支';


--
-- Name: COLUMN release_record.chapter_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_record.chapter_id IS '所属章节';


--
-- Name: COLUMN release_record.revision_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_record.revision_id IS '对应的不可变正文版本';


--
-- Name: COLUMN release_record.channel; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_record.channel IS '实际平台';


--
-- Name: COLUMN release_record.published_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_record.published_at IS '发布时间';


--
-- Name: COLUMN release_record.marked_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_record.marked_at IS '登记时间';


--
-- Name: COLUMN release_record.queue_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_record.queue_version IS '发布队列版本号';


--
-- Name: COLUMN release_record."position"; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_record."position" IS '排序位置';


--
-- Name: COLUMN release_record.note; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_record.note IS '补充说明';


--
-- Name: release_slot; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.release_slot (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    queue_version bigint NOT NULL,
    "position" integer NOT NULL,
    chapter_id uuid,
    kind text NOT NULL,
    CONSTRAINT release_slot_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT release_slot_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT release_slot_position_check CHECK (("position" > 0)),
    CONSTRAINT release_slot_queue_version_check CHECK ((queue_version > 0))
);


--
-- Name: TABLE release_slot; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.release_slot IS '发布序列与缺章占位';


--
-- Name: COLUMN release_slot.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_slot.id IS '主键，生成后不可变';


--
-- Name: COLUMN release_slot.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_slot.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN release_slot.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_slot.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN release_slot.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_slot.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN release_slot.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_slot.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN release_slot.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_slot.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN release_slot.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_slot.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN release_slot.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_slot.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN release_slot.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_slot.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN release_slot.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_slot.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN release_slot.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_slot.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN release_slot.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_slot.project_id IS '所属作品';


--
-- Name: COLUMN release_slot.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_slot.branch_id IS '所属剧情分支';


--
-- Name: COLUMN release_slot.queue_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_slot.queue_version IS '发布队列版本号';


--
-- Name: COLUMN release_slot."position"; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_slot."position" IS '排序位置';


--
-- Name: COLUMN release_slot.chapter_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_slot.chapter_id IS '所属章节';


--
-- Name: COLUMN release_slot.kind; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.release_slot.kind IS '业务类型';


--
-- Name: resource_grant; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.resource_grant (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    asset_id uuid NOT NULL,
    revoked_at timestamp with time zone,
    CONSTRAINT resource_grant_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT resource_grant_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE resource_grant; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.resource_grant IS '私人素材按书授权';


--
-- Name: COLUMN resource_grant.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.resource_grant.id IS '主键，生成后不可变';


--
-- Name: COLUMN resource_grant.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.resource_grant.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN resource_grant.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.resource_grant.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN resource_grant.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.resource_grant.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN resource_grant.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.resource_grant.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN resource_grant.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.resource_grant.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN resource_grant.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.resource_grant.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN resource_grant.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.resource_grant.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN resource_grant.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.resource_grant.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN resource_grant.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.resource_grant.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN resource_grant.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.resource_grant.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN resource_grant.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.resource_grant.project_id IS '所属作品';


--
-- Name: COLUMN resource_grant.asset_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.resource_grant.asset_id IS '私人素材';


--
-- Name: COLUMN resource_grant.revoked_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.resource_grant.revoked_at IS '撤销时间';


--
-- Name: resource_reference; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.resource_reference (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    revision_id uuid NOT NULL,
    grant_id uuid NOT NULL,
    paragraph_id uuid NOT NULL,
    CONSTRAINT resource_reference_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT resource_reference_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE resource_reference; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.resource_reference IS '章节对授权素材的引用';


--
-- Name: COLUMN resource_reference.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.resource_reference.id IS '主键，生成后不可变';


--
-- Name: COLUMN resource_reference.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.resource_reference.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN resource_reference.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.resource_reference.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN resource_reference.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.resource_reference.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN resource_reference.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.resource_reference.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN resource_reference.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.resource_reference.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN resource_reference.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.resource_reference.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN resource_reference.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.resource_reference.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN resource_reference.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.resource_reference.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN resource_reference.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.resource_reference.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN resource_reference.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.resource_reference.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN resource_reference.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.resource_reference.project_id IS '所属作品';


--
-- Name: COLUMN resource_reference.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.resource_reference.branch_id IS '所属剧情分支';


--
-- Name: COLUMN resource_reference.revision_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.resource_reference.revision_id IS '对应的不可变正文版本';


--
-- Name: COLUMN resource_reference.grant_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.resource_reference.grant_id IS '引用的授权记录';


--
-- Name: COLUMN resource_reference.paragraph_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.resource_reference.paragraph_id IS '正文内稳定段落标识';


--
-- Name: restore_job; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.restore_job (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    manifest_id uuid NOT NULL,
    mode text NOT NULL,
    status text NOT NULL,
    request_key text NOT NULL,
    restore_mapping jsonb NOT NULL,
    completed_at timestamp with time zone,
    CONSTRAINT restore_job_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT restore_job_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE restore_job; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.restore_job IS '恢复预览与新副本提交记录';


--
-- Name: COLUMN restore_job.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.restore_job.id IS '主键，生成后不可变';


--
-- Name: COLUMN restore_job.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.restore_job.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN restore_job.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.restore_job.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN restore_job.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.restore_job.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN restore_job.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.restore_job.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN restore_job.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.restore_job.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN restore_job.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.restore_job.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN restore_job.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.restore_job.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN restore_job.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.restore_job.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN restore_job.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.restore_job.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN restore_job.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.restore_job.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN restore_job.manifest_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.restore_job.manifest_id IS '备份或迁移清单';


--
-- Name: COLUMN restore_job.mode; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.restore_job.mode IS '使用模式';


--
-- Name: COLUMN restore_job.status; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.restore_job.status IS '业务状态，独立于启用与删除标识';


--
-- Name: COLUMN restore_job.request_key; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.restore_job.request_key IS '恢复幂等标识';


--
-- Name: COLUMN restore_job.restore_mapping; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.restore_job.restore_mapping IS '同名项和缺失授权的处理结果';


--
-- Name: COLUMN restore_job.completed_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.restore_job.completed_at IS '完成时间';


--
-- Name: review_issue; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.review_issue (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    task_id uuid NOT NULL,
    node_run_id uuid NOT NULL,
    chapter_id uuid NOT NULL,
    revision_id uuid NOT NULL,
    kind text NOT NULL,
    evidence_refs jsonb NOT NULL,
    severity text NOT NULL,
    disposition text NOT NULL,
    reason text,
    CONSTRAINT review_issue_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT review_issue_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE review_issue; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.review_issue IS '审核问题、证据与例外';


--
-- Name: COLUMN review_issue.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.review_issue.id IS '主键，生成后不可变';


--
-- Name: COLUMN review_issue.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.review_issue.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN review_issue.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.review_issue.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN review_issue.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.review_issue.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN review_issue.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.review_issue.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN review_issue.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.review_issue.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN review_issue.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.review_issue.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN review_issue.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.review_issue.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN review_issue.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.review_issue.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN review_issue.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.review_issue.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN review_issue.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.review_issue.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN review_issue.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.review_issue.project_id IS '所属作品';


--
-- Name: COLUMN review_issue.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.review_issue.branch_id IS '所属剧情分支';


--
-- Name: COLUMN review_issue.task_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.review_issue.task_id IS '所属任务';


--
-- Name: COLUMN review_issue.node_run_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.review_issue.node_run_id IS '实际节点执行记录';


--
-- Name: COLUMN review_issue.chapter_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.review_issue.chapter_id IS '所属章节';


--
-- Name: COLUMN review_issue.revision_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.review_issue.revision_id IS '对应的不可变正文版本';


--
-- Name: COLUMN review_issue.kind; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.review_issue.kind IS '业务类型';


--
-- Name: COLUMN review_issue.evidence_refs; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.review_issue.evidence_refs IS '章段版本和核验结果';


--
-- Name: COLUMN review_issue.severity; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.review_issue.severity IS '影响级别';


--
-- Name: COLUMN review_issue.disposition; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.review_issue.disposition IS '处理方式';


--
-- Name: COLUMN review_issue.reason; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.review_issue.reason IS '原因说明';


--
-- Name: revision; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.revision (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    chapter_id uuid NOT NULL,
    seq bigint NOT NULL,
    parent_id uuid,
    content_json jsonb NOT NULL,
    plain_text text NOT NULL,
    schema_version integer NOT NULL,
    checksum text NOT NULL,
    origin text NOT NULL,
    word_count integer NOT NULL,
    CONSTRAINT revision_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT revision_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT revision_check2 CHECK (((parent_id IS NULL) OR (parent_id <> id))),
    CONSTRAINT revision_schema_version_check CHECK ((schema_version > 0)),
    CONSTRAINT revision_seq_check CHECK ((seq > 0)),
    CONSTRAINT revision_word_count_check CHECK ((word_count >= 0))
);


--
-- Name: TABLE revision; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.revision IS '章内不可变正文版本';


--
-- Name: COLUMN revision.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.revision.id IS '主键，生成后不可变';


--
-- Name: COLUMN revision.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.revision.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN revision.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.revision.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN revision.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.revision.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN revision.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.revision.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN revision.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.revision.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN revision.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.revision.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN revision.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.revision.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN revision.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.revision.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN revision.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.revision.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN revision.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.revision.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN revision.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.revision.project_id IS '所属作品';


--
-- Name: COLUMN revision.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.revision.branch_id IS '所属剧情分支';


--
-- Name: COLUMN revision.chapter_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.revision.chapter_id IS '所属章节';


--
-- Name: COLUMN revision.seq; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.revision.seq IS '单调递增的序号';


--
-- Name: COLUMN revision.parent_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.revision.parent_id IS '上级记录';


--
-- Name: COLUMN revision.content_json; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.revision.content_json IS '带段落标识的结构化正文';


--
-- Name: COLUMN revision.plain_text; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.revision.plain_text IS '同版检索正文';


--
-- Name: COLUMN revision.schema_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.revision.schema_version IS '序列化格式版本';


--
-- Name: COLUMN revision.checksum; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.revision.checksum IS '内容校验值';


--
-- Name: COLUMN revision.origin; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.revision.origin IS '写入来源';


--
-- Name: COLUMN revision.word_count; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.revision.word_count IS '正文非空白字符数，含标点';


--
-- Name: site_policy; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.site_policy (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    singleton boolean DEFAULT true NOT NULL,
    site_name text NOT NULL,
    registration_mode text NOT NULL,
    verify_email boolean DEFAULT false NOT NULL,
    mail_reset boolean DEFAULT false NOT NULL,
    smtp_ref text,
    resource_profile text NOT NULL,
    upload_bytes bigint NOT NULL,
    storage_bytes bigint NOT NULL,
    worker_limit integer NOT NULL,
    retention jsonb NOT NULL,
    CONSTRAINT site_policy_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT site_policy_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT site_policy_check2 CHECK ((((NOT verify_email) AND (NOT mail_reset)) OR (smtp_ref IS NOT NULL))),
    CONSTRAINT site_policy_registration_mode_check CHECK ((registration_mode = ANY (ARRAY['open'::text, 'invite'::text, 'closed'::text]))),
    CONSTRAINT site_policy_singleton_check CHECK (singleton),
    CONSTRAINT site_policy_storage_bytes_check CHECK ((storage_bytes > 0)),
    CONSTRAINT site_policy_upload_bytes_check CHECK ((upload_bytes > 0)),
    CONSTRAINT site_policy_worker_limit_check CHECK ((worker_limit > 0))
);


--
-- Name: TABLE site_policy; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.site_policy IS '站点唯一配置与部署资源限制';


--
-- Name: COLUMN site_policy.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.site_policy.id IS '主键，生成后不可变';


--
-- Name: COLUMN site_policy.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.site_policy.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN site_policy.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.site_policy.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN site_policy.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.site_policy.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN site_policy.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.site_policy.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN site_policy.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.site_policy.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN site_policy.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.site_policy.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN site_policy.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.site_policy.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN site_policy.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.site_policy.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN site_policy.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.site_policy.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN site_policy.singleton; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.site_policy.singleton IS '单例标记';


--
-- Name: COLUMN site_policy.site_name; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.site_policy.site_name IS '站点名称';


--
-- Name: COLUMN site_policy.registration_mode; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.site_policy.registration_mode IS '注册方式';


--
-- Name: COLUMN site_policy.verify_email; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.site_policy.verify_email IS '注册是否验证邮箱';


--
-- Name: COLUMN site_policy.mail_reset; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.site_policy.mail_reset IS '是否允许邮件找回';


--
-- Name: COLUMN site_policy.smtp_ref; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.site_policy.smtp_ref IS '发信配置引用';


--
-- Name: COLUMN site_policy.resource_profile; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.site_policy.resource_profile IS '资源档位';


--
-- Name: COLUMN site_policy.upload_bytes; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.site_policy.upload_bytes IS '单个上传上限';


--
-- Name: COLUMN site_policy.storage_bytes; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.site_policy.storage_bytes IS '默认个人容量';


--
-- Name: COLUMN site_policy.worker_limit; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.site_policy.worker_limit IS '并发任务数';


--
-- Name: COLUMN site_policy.retention; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.site_policy.retention IS '备份保留策略';


--
-- Name: skill_grant; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.skill_grant (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    agent_version_id uuid NOT NULL,
    skill_version_id uuid NOT NULL,
    scope text NOT NULL,
    CONSTRAINT skill_grant_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT skill_grant_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE skill_grant; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.skill_grant IS '智能体挂载的技能版本';


--
-- Name: COLUMN skill_grant.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.skill_grant.id IS '主键，生成后不可变';


--
-- Name: COLUMN skill_grant.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.skill_grant.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN skill_grant.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.skill_grant.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN skill_grant.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.skill_grant.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN skill_grant.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.skill_grant.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN skill_grant.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.skill_grant.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN skill_grant.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.skill_grant.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN skill_grant.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.skill_grant.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN skill_grant.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.skill_grant.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN skill_grant.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.skill_grant.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN skill_grant.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.skill_grant.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN skill_grant.agent_version_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.skill_grant.agent_version_id IS '智能体版本';


--
-- Name: COLUMN skill_grant.skill_version_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.skill_grant.skill_version_id IS '技能版本';


--
-- Name: COLUMN skill_grant.scope; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.skill_grant.scope IS '适用范围';


--
-- Name: skill_version; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.skill_version (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    definition_id uuid NOT NULL,
    version integer NOT NULL,
    title text NOT NULL,
    schema_version integer NOT NULL,
    definition jsonb NOT NULL,
    project_id uuid,
    CONSTRAINT skill_version_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT skill_version_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT skill_version_schema_version_check CHECK ((schema_version > 0)),
    CONSTRAINT skill_version_version_check CHECK ((version > 0))
);


--
-- Name: TABLE skill_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.skill_version IS '技能独立版本';


--
-- Name: COLUMN skill_version.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.skill_version.id IS '主键，生成后不可变';


--
-- Name: COLUMN skill_version.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.skill_version.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN skill_version.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.skill_version.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN skill_version.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.skill_version.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN skill_version.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.skill_version.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN skill_version.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.skill_version.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN skill_version.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.skill_version.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN skill_version.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.skill_version.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN skill_version.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.skill_version.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN skill_version.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.skill_version.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN skill_version.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.skill_version.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN skill_version.definition_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.skill_version.definition_id IS '跨版本稳定定义标识';


--
-- Name: COLUMN skill_version.version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.skill_version.version IS '业务内容版本号';


--
-- Name: COLUMN skill_version.title; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.skill_version.title IS '标题';


--
-- Name: COLUMN skill_version.schema_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.skill_version.schema_version IS '序列化格式版本';


--
-- Name: COLUMN skill_version.definition; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.skill_version.definition IS '带格式版本的定义与模板';


--
-- Name: COLUMN skill_version.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.skill_version.project_id IS '仅在指定作品内可用，空为个人通用';


--
-- Name: snapshot; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.snapshot (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    reason text NOT NULL,
    order_version bigint NOT NULL,
    manifest_hash text NOT NULL,
    CONSTRAINT snapshot_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT snapshot_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE snapshot; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.snapshot IS '本书同一时点的版本快照';


--
-- Name: COLUMN snapshot.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.snapshot.id IS '主键，生成后不可变';


--
-- Name: COLUMN snapshot.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.snapshot.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN snapshot.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.snapshot.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN snapshot.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.snapshot.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN snapshot.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.snapshot.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN snapshot.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.snapshot.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN snapshot.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.snapshot.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN snapshot.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.snapshot.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN snapshot.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.snapshot.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN snapshot.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.snapshot.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN snapshot.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.snapshot.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN snapshot.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.snapshot.project_id IS '所属作品';


--
-- Name: COLUMN snapshot.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.snapshot.branch_id IS '所属剧情分支';


--
-- Name: COLUMN snapshot.reason; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.snapshot.reason IS '原因说明';


--
-- Name: COLUMN snapshot.order_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.snapshot.order_version IS '目录顺序版本号';


--
-- Name: COLUMN snapshot.manifest_hash; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.snapshot.manifest_hash IS '内容清单校验值';


--
-- Name: snapshot_item; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.snapshot_item (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    snapshot_id uuid NOT NULL,
    object_kind text NOT NULL,
    object_id uuid NOT NULL,
    revision_id uuid,
    frozen_data jsonb,
    CONSTRAINT snapshot_item_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT snapshot_item_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT snapshot_item_check2 CHECK ((((object_kind = 'chapter'::text) AND (revision_id IS NOT NULL)) OR ((object_kind <> 'chapter'::text) AND (revision_id IS NULL) AND (frozen_data IS NOT NULL))))
);


--
-- Name: TABLE snapshot_item; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.snapshot_item IS '快照中的正文版本与资料副本';


--
-- Name: COLUMN snapshot_item.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.snapshot_item.id IS '主键，生成后不可变';


--
-- Name: COLUMN snapshot_item.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.snapshot_item.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN snapshot_item.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.snapshot_item.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN snapshot_item.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.snapshot_item.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN snapshot_item.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.snapshot_item.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN snapshot_item.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.snapshot_item.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN snapshot_item.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.snapshot_item.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN snapshot_item.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.snapshot_item.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN snapshot_item.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.snapshot_item.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN snapshot_item.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.snapshot_item.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN snapshot_item.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.snapshot_item.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN snapshot_item.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.snapshot_item.project_id IS '所属作品';


--
-- Name: COLUMN snapshot_item.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.snapshot_item.branch_id IS '所属剧情分支';


--
-- Name: COLUMN snapshot_item.snapshot_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.snapshot_item.snapshot_id IS '一致性快照';


--
-- Name: COLUMN snapshot_item.object_kind; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.snapshot_item.object_kind IS '正文或设定等对象类型';


--
-- Name: COLUMN snapshot_item.object_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.snapshot_item.object_id IS '对象原始标识';


--
-- Name: COLUMN snapshot_item.revision_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.snapshot_item.revision_id IS '对应的不可变正文版本';


--
-- Name: COLUMN snapshot_item.frozen_data; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.snapshot_item.frozen_data IS '非正文对象的不可变副本';


--
-- Name: story_event; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.story_event (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    chapter_id uuid NOT NULL,
    revision_id uuid NOT NULL,
    title text NOT NULL,
    story_time bigint,
    status text NOT NULL,
    CONSTRAINT story_event_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT story_event_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE story_event; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.story_event IS '发生于已知章节的故事事件';


--
-- Name: COLUMN story_event.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.story_event.id IS '主键，生成后不可变';


--
-- Name: COLUMN story_event.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.story_event.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN story_event.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.story_event.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN story_event.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.story_event.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN story_event.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.story_event.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN story_event.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.story_event.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN story_event.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.story_event.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN story_event.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.story_event.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN story_event.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.story_event.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN story_event.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.story_event.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN story_event.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.story_event.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN story_event.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.story_event.project_id IS '所属作品';


--
-- Name: COLUMN story_event.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.story_event.branch_id IS '所属剧情分支';


--
-- Name: COLUMN story_event.chapter_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.story_event.chapter_id IS '所属章节';


--
-- Name: COLUMN story_event.revision_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.story_event.revision_id IS '对应的不可变正文版本';


--
-- Name: COLUMN story_event.title; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.story_event.title IS '标题';


--
-- Name: COLUMN story_event.story_time; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.story_event.story_time IS '事件发生次序';


--
-- Name: COLUMN story_event.status; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.story_event.status IS '业务状态，独立于启用与删除标识';


--
-- Name: study; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.study (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    title text NOT NULL,
    status text NOT NULL,
    CONSTRAINT study_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT study_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE study; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.study IS '私人参考书，独立于作品';


--
-- Name: COLUMN study.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study.id IS '主键，生成后不可变';


--
-- Name: COLUMN study.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN study.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN study.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN study.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN study.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN study.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN study.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN study.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN study.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN study.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN study.title; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study.title IS '标题';


--
-- Name: COLUMN study.status; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study.status IS '业务状态，独立于启用与删除标识';


--
-- Name: study_chapter; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.study_chapter (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    study_id uuid NOT NULL,
    version_id uuid NOT NULL,
    chapter_key uuid NOT NULL,
    ordinal integer NOT NULL,
    title text NOT NULL,
    text_ref text,
    checksum text NOT NULL,
    CONSTRAINT study_chapter_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT study_chapter_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT study_chapter_ordinal_check CHECK ((ordinal > 0))
);


--
-- Name: TABLE study_chapter; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.study_chapter IS '参考书版本内的独立章节';


--
-- Name: COLUMN study_chapter.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_chapter.id IS '主键，生成后不可变';


--
-- Name: COLUMN study_chapter.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_chapter.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN study_chapter.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_chapter.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN study_chapter.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_chapter.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN study_chapter.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_chapter.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN study_chapter.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_chapter.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN study_chapter.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_chapter.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN study_chapter.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_chapter.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN study_chapter.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_chapter.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN study_chapter.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_chapter.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN study_chapter.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_chapter.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN study_chapter.study_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_chapter.study_id IS '私有参考书';


--
-- Name: COLUMN study_chapter.version_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_chapter.version_id IS '参考书版本';


--
-- Name: COLUMN study_chapter.chapter_key; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_chapter.chapter_key IS '参考章节标识';


--
-- Name: COLUMN study_chapter.ordinal; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_chapter.ordinal IS '从 1 开始的位置';


--
-- Name: COLUMN study_chapter.title; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_chapter.title IS '标题';


--
-- Name: COLUMN study_chapter.text_ref; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_chapter.text_ref IS '原文位置，迁移缺原件时为空';


--
-- Name: COLUMN study_chapter.checksum; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_chapter.checksum IS '内容校验值';


--
-- Name: study_dimension; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.study_dimension (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    definition_id uuid NOT NULL,
    version integer NOT NULL,
    name text NOT NULL,
    question text NOT NULL,
    output_schema jsonb NOT NULL,
    example text,
    CONSTRAINT study_dimension_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT study_dimension_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT study_dimension_version_check CHECK ((version > 0))
);


--
-- Name: TABLE study_dimension; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.study_dimension IS '拆书分析条件和问题版本';


--
-- Name: COLUMN study_dimension.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_dimension.id IS '主键，生成后不可变';


--
-- Name: COLUMN study_dimension.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_dimension.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN study_dimension.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_dimension.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN study_dimension.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_dimension.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN study_dimension.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_dimension.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN study_dimension.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_dimension.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN study_dimension.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_dimension.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN study_dimension.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_dimension.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN study_dimension.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_dimension.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN study_dimension.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_dimension.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN study_dimension.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_dimension.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN study_dimension.definition_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_dimension.definition_id IS '跨版本稳定定义标识';


--
-- Name: COLUMN study_dimension.version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_dimension.version IS '业务内容版本号';


--
-- Name: COLUMN study_dimension.name; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_dimension.name IS '显示名称';


--
-- Name: COLUMN study_dimension.question; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_dimension.question IS '分析问题';


--
-- Name: COLUMN study_dimension.output_schema; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_dimension.output_schema IS '回答结构';


--
-- Name: COLUMN study_dimension.example; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_dimension.example IS '作者示例';


--
-- Name: study_evidence; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.study_evidence (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    study_id uuid NOT NULL,
    version_id uuid NOT NULL,
    run_id uuid NOT NULL,
    finding_id uuid NOT NULL,
    chapter_key uuid NOT NULL,
    part_no integer NOT NULL,
    item_status text DEFAULT 'completed'::text NOT NULL,
    paragraph_id uuid NOT NULL,
    range_start integer NOT NULL,
    range_end integer NOT NULL,
    quote text NOT NULL,
    checksum text NOT NULL,
    CONSTRAINT study_evidence_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT study_evidence_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT study_evidence_check2 CHECK (((range_start >= 0) AND (range_end > range_start))),
    CONSTRAINT study_evidence_item_status_check CHECK ((item_status = 'completed'::text))
);


--
-- Name: TABLE study_evidence; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.study_evidence IS '限定在同次分析已完成分片内的短引';


--
-- Name: COLUMN study_evidence.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_evidence.id IS '主键，生成后不可变';


--
-- Name: COLUMN study_evidence.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_evidence.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN study_evidence.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_evidence.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN study_evidence.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_evidence.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN study_evidence.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_evidence.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN study_evidence.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_evidence.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN study_evidence.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_evidence.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN study_evidence.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_evidence.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN study_evidence.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_evidence.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN study_evidence.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_evidence.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN study_evidence.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_evidence.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN study_evidence.study_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_evidence.study_id IS '私有参考书';


--
-- Name: COLUMN study_evidence.version_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_evidence.version_id IS '参考书版本';


--
-- Name: COLUMN study_evidence.run_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_evidence.run_id IS '拆书运行批次';


--
-- Name: COLUMN study_evidence.finding_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_evidence.finding_id IS '分析结论';


--
-- Name: COLUMN study_evidence.chapter_key; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_evidence.chapter_key IS '参考章节标识';


--
-- Name: COLUMN study_evidence.part_no; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_evidence.part_no IS '来源分片';


--
-- Name: COLUMN study_evidence.item_status; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_evidence.item_status IS '只允许已完成片段';


--
-- Name: COLUMN study_evidence.paragraph_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_evidence.paragraph_id IS '正文内稳定段落标识';


--
-- Name: COLUMN study_evidence.range_start; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_evidence.range_start IS '起始字符位置（含）';


--
-- Name: COLUMN study_evidence.range_end; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_evidence.range_end IS '结束字符位置（不含）';


--
-- Name: COLUMN study_evidence.quote; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_evidence.quote IS '必要短引';


--
-- Name: COLUMN study_evidence.checksum; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_evidence.checksum IS '内容校验值';


--
-- Name: study_finding; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.study_finding (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    study_id uuid NOT NULL,
    version_id uuid NOT NULL,
    run_id uuid NOT NULL,
    report_id uuid NOT NULL,
    dimension text NOT NULL,
    claim text NOT NULL,
    kind text NOT NULL,
    exercise text,
    CONSTRAINT study_finding_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT study_finding_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE study_finding; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.study_finding IS '逐维度结论与练习建议';


--
-- Name: COLUMN study_finding.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_finding.id IS '主键，生成后不可变';


--
-- Name: COLUMN study_finding.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_finding.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN study_finding.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_finding.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN study_finding.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_finding.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN study_finding.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_finding.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN study_finding.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_finding.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN study_finding.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_finding.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN study_finding.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_finding.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN study_finding.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_finding.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN study_finding.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_finding.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN study_finding.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_finding.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN study_finding.study_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_finding.study_id IS '私有参考书';


--
-- Name: COLUMN study_finding.version_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_finding.version_id IS '参考书版本';


--
-- Name: COLUMN study_finding.run_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_finding.run_id IS '拆书运行批次';


--
-- Name: COLUMN study_finding.report_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_finding.report_id IS '报告版本';


--
-- Name: COLUMN study_finding.dimension; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_finding.dimension IS '分析维度';


--
-- Name: COLUMN study_finding.claim; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_finding.claim IS '分析结论';


--
-- Name: COLUMN study_finding.kind; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_finding.kind IS '业务类型';


--
-- Name: COLUMN study_finding.exercise; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_finding.exercise IS '练习建议';


--
-- Name: study_item; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.study_item (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    study_id uuid NOT NULL,
    version_id uuid NOT NULL,
    run_id uuid NOT NULL,
    chapter_key uuid NOT NULL,
    part_no integer NOT NULL,
    status text NOT NULL,
    result_ref text,
    CONSTRAINT study_item_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT study_item_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT study_item_part_no_check CHECK ((part_no > 0)),
    CONSTRAINT study_item_status_check CHECK ((status = ANY (ARRAY['queued'::text, 'running'::text, 'completed'::text, 'failed'::text, 'uncertain'::text, 'cancelled'::text])))
);


--
-- Name: TABLE study_item; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.study_item IS '拆书分段进度和可恢复结果';


--
-- Name: COLUMN study_item.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_item.id IS '主键，生成后不可变';


--
-- Name: COLUMN study_item.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_item.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN study_item.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_item.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN study_item.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_item.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN study_item.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_item.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN study_item.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_item.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN study_item.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_item.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN study_item.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_item.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN study_item.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_item.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN study_item.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_item.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN study_item.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_item.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN study_item.study_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_item.study_id IS '私有参考书';


--
-- Name: COLUMN study_item.version_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_item.version_id IS '参考书版本';


--
-- Name: COLUMN study_item.run_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_item.run_id IS '拆书运行批次';


--
-- Name: COLUMN study_item.chapter_key; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_item.chapter_key IS '参考章节标识';


--
-- Name: COLUMN study_item.part_no; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_item.part_no IS '分片号';


--
-- Name: COLUMN study_item.status; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_item.status IS '业务状态，独立于启用与删除标识';


--
-- Name: COLUMN study_item.result_ref; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_item.result_ref IS '已处理片段引用';


--
-- Name: study_report; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.study_report (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    study_id uuid NOT NULL,
    version_id uuid NOT NULL,
    run_id uuid NOT NULL,
    generation integer NOT NULL,
    coverage jsonb NOT NULL,
    summary text NOT NULL,
    CONSTRAINT study_report_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT study_report_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT study_report_generation_check CHECK ((generation > 0))
);


--
-- Name: TABLE study_report; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.study_report IS '拆书报告与完成范围快照';


--
-- Name: COLUMN study_report.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_report.id IS '主键，生成后不可变';


--
-- Name: COLUMN study_report.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_report.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN study_report.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_report.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN study_report.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_report.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN study_report.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_report.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN study_report.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_report.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN study_report.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_report.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN study_report.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_report.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN study_report.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_report.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN study_report.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_report.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN study_report.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_report.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN study_report.study_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_report.study_id IS '私有参考书';


--
-- Name: COLUMN study_report.version_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_report.version_id IS '参考书版本';


--
-- Name: COLUMN study_report.run_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_report.run_id IS '拆书运行批次';


--
-- Name: COLUMN study_report.generation; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_report.generation IS '执行代次，旧代次结果不可写回';


--
-- Name: COLUMN study_report.coverage; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_report.coverage IS '当次已完成与缺失章节';


--
-- Name: COLUMN study_report.summary; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_report.summary IS '内容摘要';


--
-- Name: study_run; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.study_run (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    study_id uuid NOT NULL,
    version_id uuid NOT NULL,
    task_id uuid NOT NULL,
    scope text NOT NULL,
    template_version_id uuid,
    dimensions jsonb NOT NULL,
    config_hash text NOT NULL,
    CONSTRAINT study_run_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT study_run_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT study_run_scope_check CHECK ((scope = ANY (ARRAY['all'::text, 'selected'::text])))
);


--
-- Name: TABLE study_run; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.study_run IS '一次全书或选章拆解';


--
-- Name: COLUMN study_run.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_run.id IS '主键，生成后不可变';


--
-- Name: COLUMN study_run.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_run.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN study_run.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_run.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN study_run.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_run.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN study_run.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_run.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN study_run.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_run.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN study_run.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_run.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN study_run.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_run.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN study_run.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_run.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN study_run.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_run.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN study_run.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_run.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN study_run.study_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_run.study_id IS '私有参考书';


--
-- Name: COLUMN study_run.version_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_run.version_id IS '参考书版本';


--
-- Name: COLUMN study_run.task_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_run.task_id IS '所属任务';


--
-- Name: COLUMN study_run.scope; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_run.scope IS '适用范围';


--
-- Name: COLUMN study_run.template_version_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_run.template_version_id IS '分析模板版本';


--
-- Name: COLUMN study_run.dimensions; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_run.dimensions IS '冻结实际维度、问题及格式';


--
-- Name: COLUMN study_run.config_hash; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_run.config_hash IS '配置指纹';


--
-- Name: study_selection; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.study_selection (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    study_id uuid NOT NULL,
    version_id uuid NOT NULL,
    run_id uuid NOT NULL,
    chapter_key uuid NOT NULL,
    CONSTRAINT study_selection_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT study_selection_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE study_selection; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.study_selection IS '拆书运行获准的章节白名单';


--
-- Name: COLUMN study_selection.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_selection.id IS '主键，生成后不可变';


--
-- Name: COLUMN study_selection.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_selection.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN study_selection.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_selection.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN study_selection.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_selection.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN study_selection.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_selection.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN study_selection.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_selection.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN study_selection.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_selection.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN study_selection.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_selection.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN study_selection.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_selection.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN study_selection.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_selection.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN study_selection.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_selection.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN study_selection.study_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_selection.study_id IS '私有参考书';


--
-- Name: COLUMN study_selection.version_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_selection.version_id IS '参考书版本';


--
-- Name: COLUMN study_selection.run_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_selection.run_id IS '拆书运行批次';


--
-- Name: COLUMN study_selection.chapter_key; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_selection.chapter_key IS '参考章节标识';


--
-- Name: study_template; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.study_template (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    definition_id uuid NOT NULL,
    title text NOT NULL,
    version integer NOT NULL,
    CONSTRAINT study_template_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT study_template_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT study_template_version_check CHECK ((version > 0))
);


--
-- Name: TABLE study_template; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.study_template IS '私人分析模板版本';


--
-- Name: COLUMN study_template.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_template.id IS '主键，生成后不可变';


--
-- Name: COLUMN study_template.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_template.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN study_template.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_template.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN study_template.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_template.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN study_template.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_template.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN study_template.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_template.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN study_template.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_template.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN study_template.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_template.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN study_template.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_template.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN study_template.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_template.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN study_template.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_template.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN study_template.definition_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_template.definition_id IS '跨版本稳定定义标识';


--
-- Name: COLUMN study_template.title; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_template.title IS '标题';


--
-- Name: COLUMN study_template.version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_template.version IS '业务内容版本号';


--
-- Name: study_template_item; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.study_template_item (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    template_version_id uuid NOT NULL,
    dimension_version_id uuid NOT NULL,
    "position" integer NOT NULL,
    CONSTRAINT study_template_item_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT study_template_item_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE study_template_item; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.study_template_item IS '模板选定的维度与顺序';


--
-- Name: COLUMN study_template_item.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_template_item.id IS '主键，生成后不可变';


--
-- Name: COLUMN study_template_item.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_template_item.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN study_template_item.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_template_item.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN study_template_item.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_template_item.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN study_template_item.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_template_item.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN study_template_item.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_template_item.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN study_template_item.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_template_item.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN study_template_item.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_template_item.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN study_template_item.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_template_item.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN study_template_item.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_template_item.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN study_template_item.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_template_item.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN study_template_item.template_version_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_template_item.template_version_id IS '模板具体版本';


--
-- Name: COLUMN study_template_item.dimension_version_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_template_item.dimension_version_id IS '维度具体版本';


--
-- Name: COLUMN study_template_item."position"; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_template_item."position" IS '排序位置';


--
-- Name: study_version; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.study_version (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    study_id uuid NOT NULL,
    version integer NOT NULL,
    file_id uuid,
    manifest_hash text NOT NULL,
    source_status text NOT NULL,
    CONSTRAINT study_version_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT study_version_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT study_version_check2 CHECK ((((source_status = 'available'::text) AND (file_id IS NOT NULL)) OR ((source_status = 'missing'::text) AND (file_id IS NULL)))),
    CONSTRAINT study_version_version_check CHECK ((version > 0))
);


--
-- Name: TABLE study_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.study_version IS '参考书原件和分章版本';


--
-- Name: COLUMN study_version.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_version.id IS '主键，生成后不可变';


--
-- Name: COLUMN study_version.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_version.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN study_version.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_version.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN study_version.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_version.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN study_version.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_version.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN study_version.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_version.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN study_version.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_version.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN study_version.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_version.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN study_version.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_version.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN study_version.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_version.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN study_version.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_version.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN study_version.study_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_version.study_id IS '私有参考书';


--
-- Name: COLUMN study_version.version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_version.version IS '业务内容版本号';


--
-- Name: COLUMN study_version.file_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_version.file_id IS '私有文件';


--
-- Name: COLUMN study_version.manifest_hash; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_version.manifest_hash IS '分章清单摘要';


--
-- Name: COLUMN study_version.source_status; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.study_version.source_status IS '原件可见性';


--
-- Name: style_profile; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.style_profile (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    definition_id uuid NOT NULL,
    scene text NOT NULL,
    version integer NOT NULL,
    method_text text NOT NULL,
    sample_refs jsonb NOT NULL,
    approval text NOT NULL,
    approved_at timestamp with time zone,
    CONSTRAINT style_profile_approval_check CHECK ((approval = ANY (ARRAY['pending'::text, 'approved'::text, 'rejected'::text, 'revoked'::text]))),
    CONSTRAINT style_profile_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT style_profile_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT style_profile_check2 CHECK (((approval <> 'approved'::text) OR (approved_at IS NOT NULL)))
);


--
-- Name: TABLE style_profile; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.style_profile IS '文风档案的版本和适用范围';


--
-- Name: COLUMN style_profile.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.style_profile.id IS '主键，生成后不可变';


--
-- Name: COLUMN style_profile.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.style_profile.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN style_profile.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.style_profile.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN style_profile.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.style_profile.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN style_profile.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.style_profile.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN style_profile.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.style_profile.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN style_profile.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.style_profile.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN style_profile.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.style_profile.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN style_profile.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.style_profile.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN style_profile.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.style_profile.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN style_profile.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.style_profile.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN style_profile.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.style_profile.project_id IS '所属作品';


--
-- Name: COLUMN style_profile.definition_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.style_profile.definition_id IS '跨版本稳定定义标识';


--
-- Name: COLUMN style_profile.scene; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.style_profile.scene IS '适用场景';


--
-- Name: COLUMN style_profile.version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.style_profile.version IS '业务内容版本号';


--
-- Name: COLUMN style_profile.method_text; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.style_profile.method_text IS '审核过的写法';


--
-- Name: COLUMN style_profile.sample_refs; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.style_profile.sample_refs IS '同书获准样本清单';


--
-- Name: COLUMN style_profile.approval; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.style_profile.approval IS '授权审核状态';


--
-- Name: COLUMN style_profile.approved_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.style_profile.approved_at IS '审核通过时间';


--
-- Name: style_proposal; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.style_proposal (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    method_text text NOT NULL,
    source_run_id uuid,
    status text NOT NULL,
    style_profile_id uuid,
    project_id uuid,
    approved_version integer,
    CONSTRAINT style_proposal_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT style_proposal_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT style_proposal_check2 CHECK ((((status = 'approved'::text) AND (style_profile_id IS NOT NULL) AND (project_id IS NOT NULL) AND (approved_version IS NOT NULL)) OR ((status <> 'approved'::text) AND (style_profile_id IS NULL) AND (approved_version IS NULL))))
);


--
-- Name: TABLE style_proposal; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.style_proposal IS '作者摘编的待审文风候选';


--
-- Name: COLUMN style_proposal.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.style_proposal.id IS '主键，生成后不可变';


--
-- Name: COLUMN style_proposal.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.style_proposal.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN style_proposal.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.style_proposal.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN style_proposal.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.style_proposal.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN style_proposal.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.style_proposal.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN style_proposal.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.style_proposal.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN style_proposal.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.style_proposal.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN style_proposal.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.style_proposal.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN style_proposal.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.style_proposal.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN style_proposal.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.style_proposal.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN style_proposal.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.style_proposal.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN style_proposal.method_text; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.style_proposal.method_text IS '作者改写的方法';


--
-- Name: COLUMN style_proposal.source_run_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.style_proposal.source_run_id IS '来源拆书运行，可解除';


--
-- Name: COLUMN style_proposal.status; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.style_proposal.status IS '业务状态，独立于启用与删除标识';


--
-- Name: COLUMN style_proposal.style_profile_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.style_proposal.style_profile_id IS '明确授权后生成的文风版本';


--
-- Name: COLUMN style_proposal.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.style_proposal.project_id IS '目标作品';


--
-- Name: COLUMN style_proposal.approved_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.style_proposal.approved_version IS '审核通过的内容版本';


--
-- Name: submission; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.submission (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    kind text NOT NULL,
    source_version uuid NOT NULL,
    title text NOT NULL,
    sanitized_package jsonb NOT NULL,
    status text NOT NULL,
    reviewed_by uuid,
    reviewed_at timestamp with time zone,
    note text,
    CONSTRAINT submission_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT submission_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE submission; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.submission IS '站内资源按版本送审';


--
-- Name: COLUMN submission.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.submission.id IS '主键，生成后不可变';


--
-- Name: COLUMN submission.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.submission.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN submission.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.submission.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN submission.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.submission.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN submission.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.submission.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN submission.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.submission.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN submission.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.submission.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN submission.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.submission.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN submission.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.submission.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN submission.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.submission.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN submission.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.submission.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN submission.kind; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.submission.kind IS '业务类型';


--
-- Name: COLUMN submission.source_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.submission.source_version IS '作者私库提交版本';


--
-- Name: COLUMN submission.title; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.submission.title IS '标题';


--
-- Name: COLUMN submission.sanitized_package; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.submission.sanitized_package IS '去私稿与凭据的分享包';


--
-- Name: COLUMN submission.status; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.submission.status IS '业务状态，独立于启用与删除标识';


--
-- Name: COLUMN submission.reviewed_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.submission.reviewed_by IS '审核管理员';


--
-- Name: COLUMN submission.reviewed_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.submission.reviewed_at IS '处理时间';


--
-- Name: COLUMN submission.note; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.submission.note IS '补充说明';


--
-- Name: suggestion; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.suggestion (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    task_id uuid NOT NULL,
    node_run_id uuid NOT NULL,
    chapter_id uuid NOT NULL,
    base_revision uuid NOT NULL,
    range_ref jsonb NOT NULL,
    candidate_ref text NOT NULL,
    status text NOT NULL,
    CONSTRAINT suggestion_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT suggestion_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE suggestion; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.suggestion IS '单章候选与多轮修订';


--
-- Name: COLUMN suggestion.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.suggestion.id IS '主键，生成后不可变';


--
-- Name: COLUMN suggestion.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.suggestion.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN suggestion.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.suggestion.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN suggestion.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.suggestion.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN suggestion.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.suggestion.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN suggestion.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.suggestion.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN suggestion.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.suggestion.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN suggestion.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.suggestion.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN suggestion.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.suggestion.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN suggestion.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.suggestion.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN suggestion.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.suggestion.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN suggestion.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.suggestion.project_id IS '所属作品';


--
-- Name: COLUMN suggestion.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.suggestion.branch_id IS '所属剧情分支';


--
-- Name: COLUMN suggestion.task_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.suggestion.task_id IS '所属任务';


--
-- Name: COLUMN suggestion.node_run_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.suggestion.node_run_id IS '实际节点执行记录';


--
-- Name: COLUMN suggestion.chapter_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.suggestion.chapter_id IS '所属章节';


--
-- Name: COLUMN suggestion.base_revision; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.suggestion.base_revision IS '候选基准版本';


--
-- Name: COLUMN suggestion.range_ref; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.suggestion.range_ref IS '预览选区';


--
-- Name: COLUMN suggestion.candidate_ref; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.suggestion.candidate_ref IS '候选稿私有定位';


--
-- Name: COLUMN suggestion.status; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.suggestion.status IS '业务状态，独立于启用与删除标识';


--
-- Name: task; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.task (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    scope text NOT NULL,
    project_id uuid,
    branch_id uuid,
    study_id uuid,
    kind text NOT NULL,
    chapter_id uuid,
    base_revision uuid,
    author_confirmed_at timestamp with time zone,
    flow_version_id uuid,
    idempotency_key text NOT NULL,
    request_hash text NOT NULL,
    status text NOT NULL,
    generation integer DEFAULT 1 NOT NULL,
    input_refs jsonb NOT NULL,
    queue_reason text,
    available_at timestamp with time zone NOT NULL,
    CONSTRAINT task_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT task_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT ck_task_scope CHECK (((branch_id IS NOT NULL AND project_id IS NOT NULL AND scope = 'project' AND study_id IS NULL AND NOT (kind IN ('study', 'book_discussion'))) OR (base_revision IS NULL AND branch_id IS NULL AND chapter_id IS NULL AND flow_version_id IS NULL AND kind = 'study' AND project_id IS NULL AND scope = 'study' AND study_id IS NOT NULL) OR (author_confirmed_at IS NOT NULL AND base_revision IS NULL AND branch_id IS NULL AND chapter_id IS NULL AND flow_version_id IS NULL AND kind = 'book_discussion' AND project_id IS NULL AND scope = 'personal' AND study_id IS NULL))),
    CONSTRAINT task_check3 CHECK (((kind <> 'write'::text) OR ((chapter_id IS NOT NULL) AND (base_revision IS NOT NULL) AND (author_confirmed_at IS NOT NULL)))),
    CONSTRAINT task_check4 CHECK (((base_revision IS NULL) OR (chapter_id IS NOT NULL))),
    CONSTRAINT task_generation_check CHECK ((generation > 0)),
    CONSTRAINT task_status_check CHECK ((status = ANY (ARRAY['queued'::text, 'running'::text, 'awaiting_confirmation'::text, 'paused'::text, 'uncertain'::text, 'failed'::text, 'stale'::text, 'completed'::text, 'cancelled'::text])))
);


--
-- Name: TABLE task; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.task IS '作品、拆书与建书前个人对话任务的互斥归属';


--
-- Name: COLUMN task.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task.id IS '主键，生成后不可变';


--
-- Name: COLUMN task.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN task.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN task.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN task.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN task.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN task.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN task.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN task.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN task.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN task.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN task.scope; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task.scope IS '适用范围';


--
-- Name: COLUMN task.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task.project_id IS '所属作品';


--
-- Name: COLUMN task.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task.branch_id IS '所属剧情分支';


--
-- Name: COLUMN task.study_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task.study_id IS '私有参考书';


--
-- Name: COLUMN task.kind; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task.kind IS '业务类型';


--
-- Name: COLUMN task.chapter_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task.chapter_id IS '所属章节';


--
-- Name: COLUMN task.base_revision; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task.base_revision IS '生成或编辑的基准版本';


--
-- Name: COLUMN task.author_confirmed_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task.author_confirmed_at IS '作者确认本次范围的时间';


--
-- Name: COLUMN task.flow_version_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task.flow_version_id IS '冻结工作流版本';


--
-- Name: COLUMN task.idempotency_key; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task.idempotency_key IS '提交幂等键';


--
-- Name: COLUMN task.request_hash; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task.request_hash IS '请求内容指纹';


--
-- Name: COLUMN task.status; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task.status IS '业务状态，独立于启用与删除标识';


--
-- Name: COLUMN task.generation; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task.generation IS '执行代次，旧代次结果不可写回';


--
-- Name: COLUMN task.input_refs; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task.input_refs IS '已确认来源清单与配置快照';


--
-- Name: COLUMN task.queue_reason; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task.queue_reason IS '排队原因';


--
-- Name: COLUMN task.available_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task.available_at IS '最早可执行时间';


--
-- Name: task_event; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.task_event (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    task_id uuid NOT NULL,
    seq bigint NOT NULL,
    generation integer NOT NULL,
    kind text NOT NULL,
    payload_ref text,
    CONSTRAINT task_event_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT task_event_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT task_event_generation_check CHECK ((generation > 0)),
    CONSTRAINT task_event_seq_check CHECK ((seq > 0))
);


--
-- Name: TABLE task_event; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.task_event IS '断线可续接的任务事件';


--
-- Name: COLUMN task_event.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task_event.id IS '主键，生成后不可变';


--
-- Name: COLUMN task_event.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task_event.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN task_event.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task_event.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN task_event.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task_event.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN task_event.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task_event.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN task_event.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task_event.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN task_event.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task_event.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN task_event.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task_event.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN task_event.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task_event.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN task_event.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task_event.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN task_event.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task_event.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN task_event.task_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task_event.task_id IS '所属任务';


--
-- Name: COLUMN task_event.seq; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task_event.seq IS '单调递增的序号';


--
-- Name: COLUMN task_event.generation; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task_event.generation IS '执行代次，旧代次结果不可写回';


--
-- Name: COLUMN task_event.kind; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task_event.kind IS '业务类型';


--
-- Name: COLUMN task_event.payload_ref; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.task_event.payload_ref IS '当前作者可读取的事件内容引用';


--
-- Name: transfer_item; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.transfer_item (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    restore_id uuid NOT NULL,
    manifest_id uuid NOT NULL,
    item_type text NOT NULL,
    source_id uuid NOT NULL,
    target_id uuid,
    state text NOT NULL,
    CONSTRAINT transfer_item_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT transfer_item_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE transfer_item; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.transfer_item IS '逐个迁移对象的身份重映射';


--
-- Name: COLUMN transfer_item.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.transfer_item.id IS '主键，生成后不可变';


--
-- Name: COLUMN transfer_item.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.transfer_item.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN transfer_item.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.transfer_item.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN transfer_item.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.transfer_item.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN transfer_item.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.transfer_item.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN transfer_item.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.transfer_item.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN transfer_item.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.transfer_item.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN transfer_item.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.transfer_item.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN transfer_item.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.transfer_item.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN transfer_item.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.transfer_item.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN transfer_item.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.transfer_item.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN transfer_item.restore_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.transfer_item.restore_id IS '本次恢复';


--
-- Name: COLUMN transfer_item.manifest_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.transfer_item.manifest_id IS '备份或迁移清单';


--
-- Name: COLUMN transfer_item.item_type; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.transfer_item.item_type IS '对象类型';


--
-- Name: COLUMN transfer_item.source_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.transfer_item.source_id IS '包内原始标识，不能直接授权';


--
-- Name: COLUMN transfer_item.target_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.transfer_item.target_id IS '目标标识';


--
-- Name: COLUMN transfer_item.state; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.transfer_item.state IS '当前处理状态';


--
-- Name: volume; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.volume (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    title text NOT NULL,
    sort_key bigint NOT NULL,
    CONSTRAINT volume_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT volume_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE volume; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.volume IS '卷与目录排序';


--
-- Name: COLUMN volume.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.volume.id IS '主键，生成后不可变';


--
-- Name: COLUMN volume.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.volume.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN volume.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.volume.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN volume.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.volume.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN volume.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.volume.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN volume.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.volume.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN volume.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.volume.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN volume.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.volume.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN volume.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.volume.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN volume.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.volume.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN volume.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.volume.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN volume.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.volume.project_id IS '所属作品';


--
-- Name: COLUMN volume.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.volume.branch_id IS '所属剧情分支';


--
-- Name: COLUMN volume.title; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.volume.title IS '标题';


--
-- Name: COLUMN volume.sort_key; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.volume.sort_key IS '目录位置';


--
-- Name: workspace_state; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.workspace_state (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    device_id uuid NOT NULL,
    layout_key text NOT NULL,
    state_json jsonb NOT NULL,
    CONSTRAINT workspace_state_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT workspace_state_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE workspace_state; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.workspace_state IS '个人设备在作品内的编辑器现场';


--
-- Name: COLUMN workspace_state.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.workspace_state.id IS '主键，生成后不可变';


--
-- Name: COLUMN workspace_state.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.workspace_state.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN workspace_state.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.workspace_state.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN workspace_state.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.workspace_state.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN workspace_state.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.workspace_state.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN workspace_state.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.workspace_state.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN workspace_state.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.workspace_state.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN workspace_state.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.workspace_state.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN workspace_state.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.workspace_state.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN workspace_state.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.workspace_state.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN workspace_state.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.workspace_state.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN workspace_state.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.workspace_state.project_id IS '所属作品';


--
-- Name: COLUMN workspace_state.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.workspace_state.branch_id IS '所属剧情分支';


--
-- Name: COLUMN workspace_state.device_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.workspace_state.device_id IS '当前设备布局';


--
-- Name: COLUMN workspace_state.layout_key; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.workspace_state.layout_key IS '布局标识';


--
-- Name: COLUMN workspace_state.state_json; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.workspace_state.state_json IS '多标签、光标、滚动位置与面板';


--
-- Name: world; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.world (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    name text NOT NULL,
    description text,
    rules jsonb NOT NULL,
    CONSTRAINT world_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT world_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL))))
);


--
-- Name: TABLE world; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.world IS '作品世界和背景规则';


--
-- Name: COLUMN world.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.world.id IS '主键，生成后不可变';


--
-- Name: COLUMN world.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.world.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN world.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.world.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN world.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.world.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN world.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.world.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN world.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.world.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN world.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.world.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN world.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.world.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN world.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.world.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN world.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.world.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN world.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.world.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN world.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.world.project_id IS '所属作品';


--
-- Name: COLUMN world.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.world.branch_id IS '所属剧情分支';


--
-- Name: COLUMN world.name; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.world.name IS '显示名称';


--
-- Name: COLUMN world.description; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.world.description IS '世界背景';


--
-- Name: COLUMN world.rules; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.world.rules IS '规则、限制及例外';


--
-- Name: writing_delta; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.writing_delta (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    chapter_id uuid NOT NULL,
    revision_id uuid NOT NULL,
    operation_id uuid NOT NULL,
    manual_added integer NOT NULL,
    ai_accepted integer NOT NULL,
    removed integer NOT NULL,
    origin text NOT NULL,
    recorded_at timestamp with time zone NOT NULL,
    CONSTRAINT writing_delta_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT writing_delta_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT writing_delta_check2 CHECK (((manual_added >= 0) AND (ai_accepted >= 0) AND (removed >= 0))),
    CONSTRAINT writing_delta_check3 CHECK (((origin <> ALL (ARRAY['import'::text, 'restore'::text, 'switch'::text])) OR ((manual_added = 0) AND (ai_accepted = 0) AND (removed = 0))))
);


--
-- Name: TABLE writing_delta; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.writing_delta IS '去重后的手写、采纳与删除字数';


--
-- Name: COLUMN writing_delta.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.writing_delta.id IS '主键，生成后不可变';


--
-- Name: COLUMN writing_delta.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.writing_delta.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN writing_delta.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.writing_delta.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN writing_delta.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.writing_delta.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN writing_delta.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.writing_delta.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN writing_delta.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.writing_delta.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN writing_delta.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.writing_delta.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN writing_delta.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.writing_delta.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN writing_delta.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.writing_delta.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN writing_delta.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.writing_delta.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN writing_delta.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.writing_delta.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN writing_delta.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.writing_delta.project_id IS '所属作品';


--
-- Name: COLUMN writing_delta.branch_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.writing_delta.branch_id IS '所属剧情分支';


--
-- Name: COLUMN writing_delta.chapter_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.writing_delta.chapter_id IS '所属章节';


--
-- Name: COLUMN writing_delta.revision_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.writing_delta.revision_id IS '对应的不可变正文版本';


--
-- Name: COLUMN writing_delta.operation_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.writing_delta.operation_id IS '业务操作标识，用于去重';


--
-- Name: COLUMN writing_delta.manual_added; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.writing_delta.manual_added IS '手写新增';


--
-- Name: COLUMN writing_delta.ai_accepted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.writing_delta.ai_accepted IS '采纳字数';


--
-- Name: COLUMN writing_delta.removed; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.writing_delta.removed IS '删除字数';


--
-- Name: COLUMN writing_delta.origin; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.writing_delta.origin IS '写入来源';


--
-- Name: COLUMN writing_delta.recorded_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.writing_delta.recorded_at IS '业务发生时间';


--
-- Name: writing_goal; Type: TABLE; Schema: lullomi; Owner: -
--

CREATE TABLE lullomi.writing_goal (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    created_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    updated_at timestamp with time zone DEFAULT statement_timestamp() NOT NULL,
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean DEFAULT true NOT NULL,
    is_deleted boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by uuid,
    lock_version bigint DEFAULT 1 NOT NULL,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    period text NOT NULL,
    metric text NOT NULL,
    target bigint,
    CONSTRAINT writing_goal_check CHECK (((lock_version >= 1) AND (updated_at >= created_at))),
    CONSTRAINT writing_goal_check1 CHECK ((((NOT is_deleted) AND (deleted_at IS NULL) AND (deleted_by IS NULL)) OR (is_deleted AND (NOT is_enabled) AND (deleted_at IS NOT NULL) AND (deleted_by IS NOT NULL)))),
    CONSTRAINT writing_goal_metric_check CHECK ((metric = ANY (ARRAY['words'::text, 'chapters'::text]))),
    CONSTRAINT writing_goal_target_check CHECK ((target > 0))
);


--
-- Name: TABLE writing_goal; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON TABLE lullomi.writing_goal IS '日、周与完本目标';


--
-- Name: COLUMN writing_goal.id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.writing_goal.id IS '主键，生成后不可变';


--
-- Name: COLUMN writing_goal.created_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.writing_goal.created_at IS '创建时间，写入后不可变';


--
-- Name: COLUMN writing_goal.updated_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.writing_goal.updated_at IS '修改时间，每次更新时刷新';


--
-- Name: COLUMN writing_goal.created_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.writing_goal.created_by IS '创建人，引用账号，写入后不可变';


--
-- Name: COLUMN writing_goal.updated_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.writing_goal.updated_by IS '修改人，引用本次事务的操作者';


--
-- Name: COLUMN writing_goal.is_enabled; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.writing_goal.is_enabled IS '启用标识，停用记录不能参与业务';


--
-- Name: COLUMN writing_goal.is_deleted; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.writing_goal.is_deleted IS '删除标识，回收后为真';


--
-- Name: COLUMN writing_goal.deleted_at; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.writing_goal.deleted_at IS '本次逻辑删除时间，恢复后清空';


--
-- Name: COLUMN writing_goal.deleted_by; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.writing_goal.deleted_by IS '本次删除人，恢复后清空';


--
-- Name: COLUMN writing_goal.lock_version; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.writing_goal.lock_version IS '并发版本号，每次写入递增';


--
-- Name: COLUMN writing_goal.owner_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.writing_goal.owner_id IS '资料归属账号，与操作者分开';


--
-- Name: COLUMN writing_goal.project_id; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.writing_goal.project_id IS '所属作品';


--
-- Name: COLUMN writing_goal.period; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.writing_goal.period IS '统计周期';


--
-- Name: COLUMN writing_goal.metric; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.writing_goal.metric IS '计量单位';


--
-- Name: COLUMN writing_goal.target; Type: COMMENT; Schema: lullomi; Owner: -
--

COMMENT ON COLUMN lullomi.writing_goal.target IS '正数目标，留空为不设定';


--
-- Name: auth_group; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.auth_group (
    id integer NOT NULL,
    name character varying(150) NOT NULL
);


--
-- Name: auth_group_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.auth_group ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.auth_group_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: auth_group_permissions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.auth_group_permissions (
    id bigint NOT NULL,
    group_id integer NOT NULL,
    permission_id integer NOT NULL
);


--
-- Name: auth_group_permissions_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.auth_group_permissions ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.auth_group_permissions_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: auth_permission; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.auth_permission (
    id integer NOT NULL,
    name character varying(255) NOT NULL,
    content_type_id integer NOT NULL,
    codename character varying(100) NOT NULL
);


--
-- Name: auth_permission_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.auth_permission ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.auth_permission_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: django_content_type; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.django_content_type (
    id integer NOT NULL,
    app_label character varying(100) NOT NULL,
    model character varying(100) NOT NULL
);


--
-- Name: django_content_type_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.django_content_type ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.django_content_type_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: django_migrations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.django_migrations (
    id bigint NOT NULL,
    app character varying(255) NOT NULL,
    name character varying(255) NOT NULL,
    applied timestamp with time zone NOT NULL
);


--
-- Name: django_migrations_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.django_migrations ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.django_migrations_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: django_session; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.django_session (
    session_key character varying(40) NOT NULL,
    session_data text NOT NULL,
    expire_date timestamp with time zone NOT NULL
);


--
-- Name: account account_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.account
    ADD CONSTRAINT account_pkey PRIMARY KEY (id);


--
-- Name: account_recovery account_recovery_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.account_recovery
    ADD CONSTRAINT account_recovery_pkey PRIMARY KEY (id);


--
-- Name: account_recovery account_recovery_token_digest_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.account_recovery
    ADD CONSTRAINT account_recovery_token_digest_key UNIQUE (token_digest);


--
-- Name: account account_username_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.account
    ADD CONSTRAINT account_username_key UNIQUE (username);


--
-- Name: agent_definition agent_definition_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.agent_definition
    ADD CONSTRAINT agent_definition_pkey PRIMARY KEY (id);


--
-- Name: agent_version agent_version_owner_id_definition_id_version_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.agent_version
    ADD CONSTRAINT agent_version_owner_id_definition_id_version_key UNIQUE (owner_id, definition_id, version);


--
-- Name: agent_version agent_version_owner_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.agent_version
    ADD CONSTRAINT agent_version_owner_id_id_key UNIQUE (owner_id, id);


--
-- Name: agent_version agent_version_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.agent_version
    ADD CONSTRAINT agent_version_pkey PRIMARY KEY (id);


--
-- Name: alias alias_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.alias
    ADD CONSTRAINT alias_pkey PRIMARY KEY (id);


--
-- Name: analysis_item analysis_item_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.analysis_item
    ADD CONSTRAINT analysis_item_pkey PRIMARY KEY (id);


--
-- Name: analysis_item analysis_item_task_id_revision_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.analysis_item
    ADD CONSTRAINT analysis_item_task_id_revision_id_key UNIQUE (task_id, revision_id);


--
-- Name: annotation annotation_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.annotation
    ADD CONSTRAINT annotation_pkey PRIMARY KEY (id);


--
-- Name: answer_evidence answer_evidence_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.answer_evidence
    ADD CONSTRAINT answer_evidence_pkey PRIMARY KEY (id);


--
-- Name: approved_endpoint approved_endpoint_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.approved_endpoint
    ADD CONSTRAINT approved_endpoint_pkey PRIMARY KEY (id);


--
-- Name: asset asset_owner_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.asset
    ADD CONSTRAINT asset_owner_id_id_key UNIQUE (owner_id, id);


--
-- Name: asset asset_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.asset
    ADD CONSTRAINT asset_pkey PRIMARY KEY (id);


--
-- Name: audit_event audit_event_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.audit_event
    ADD CONSTRAINT audit_event_pkey PRIMARY KEY (id);


--
-- Name: author_preference author_preference_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.author_preference
    ADD CONSTRAINT author_preference_pkey PRIMARY KEY (id);


--
-- Name: backup_manifest backup_manifest_owner_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.backup_manifest
    ADD CONSTRAINT backup_manifest_owner_id_id_key UNIQUE (owner_id, id);


--
-- Name: backup_manifest backup_manifest_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.backup_manifest
    ADD CONSTRAINT backup_manifest_pkey PRIMARY KEY (id);


--
-- Name: branch_clock branch_clock_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.branch_clock
    ADD CONSTRAINT branch_clock_pkey PRIMARY KEY (id);


--
-- Name: branch branch_owner_id_project_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.branch
    ADD CONSTRAINT branch_owner_id_project_id_id_key UNIQUE (owner_id, project_id, id);


--
-- Name: branch branch_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.branch
    ADD CONSTRAINT branch_pkey PRIMARY KEY (id);


--
-- Name: chapter_handoff chapter_handoff_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.chapter_handoff
    ADD CONSTRAINT chapter_handoff_pkey PRIMARY KEY (id);


--
-- Name: chapter_head chapter_head_chapter_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.chapter_head
    ADD CONSTRAINT chapter_head_chapter_id_key UNIQUE (chapter_id);


--
-- Name: chapter_head chapter_head_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.chapter_head
    ADD CONSTRAINT chapter_head_pkey PRIMARY KEY (id);


--
-- Name: chapter_operation chapter_operation_owner_id_project_id_branch_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.chapter_operation
    ADD CONSTRAINT chapter_operation_owner_id_project_id_branch_id_id_key UNIQUE (owner_id, project_id, branch_id, id);


--
-- Name: chapter_operation chapter_operation_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.chapter_operation
    ADD CONSTRAINT chapter_operation_pkey PRIMARY KEY (id);


--
-- Name: chapter chapter_owner_id_project_id_branch_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.chapter
    ADD CONSTRAINT chapter_owner_id_project_id_branch_id_id_key UNIQUE (owner_id, project_id, branch_id, id);


--
-- Name: chapter chapter_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.chapter
    ADD CONSTRAINT chapter_pkey PRIMARY KEY (id);


--
-- Name: data_policy data_policy_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.data_policy
    ADD CONSTRAINT data_policy_pkey PRIMARY KEY (id);


--
-- Name: data_policy data_policy_project_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.data_policy
    ADD CONSTRAINT data_policy_project_id_key UNIQUE (project_id);


--
-- Name: deletion_request deletion_request_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.deletion_request
    ADD CONSTRAINT deletion_request_pkey PRIMARY KEY (id);


--
-- Name: dependency dependency_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.dependency
    ADD CONSTRAINT dependency_pkey PRIMARY KEY (id);


--
-- Name: dependency dependency_source_version_derived_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.dependency
    ADD CONSTRAINT dependency_source_version_derived_id_key UNIQUE (source_version, derived_id);


--
-- Name: derived_record derived_record_owner_id_project_id_branch_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.derived_record
    ADD CONSTRAINT derived_record_owner_id_project_id_branch_id_id_key UNIQUE (owner_id, project_id, branch_id, id);


--
-- Name: derived_record derived_record_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.derived_record
    ADD CONSTRAINT derived_record_pkey PRIMARY KEY (id);


--
-- Name: device_session device_session_owner_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.device_session
    ADD CONSTRAINT device_session_owner_id_id_key UNIQUE (owner_id, id);


--
-- Name: device_session device_session_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.device_session
    ADD CONSTRAINT device_session_pkey PRIMARY KEY (id);


--
-- Name: device_session device_session_session_ref_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.device_session
    ADD CONSTRAINT device_session_session_ref_key UNIQUE (session_ref);


--
-- Name: entity entity_owner_id_project_id_branch_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.entity
    ADD CONSTRAINT entity_owner_id_project_id_branch_id_id_key UNIQUE (owner_id, project_id, branch_id, id);


--
-- Name: entity entity_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.entity
    ADD CONSTRAINT entity_pkey PRIMARY KEY (id);


--
-- Name: entity_state entity_state_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.entity_state
    ADD CONSTRAINT entity_state_pkey PRIMARY KEY (id);


--
-- Name: entity_type entity_type_branch_id_definition_id_version_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.entity_type
    ADD CONSTRAINT entity_type_branch_id_definition_id_version_key UNIQUE (branch_id, definition_id, version);


--
-- Name: entity_type entity_type_owner_id_project_id_branch_id_world_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.entity_type
    ADD CONSTRAINT entity_type_owner_id_project_id_branch_id_world_id_id_key UNIQUE (owner_id, project_id, branch_id, world_id, id);


--
-- Name: entity_type entity_type_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.entity_type
    ADD CONSTRAINT entity_type_pkey PRIMARY KEY (id);


--
-- Name: export_job export_job_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.export_job
    ADD CONSTRAINT export_job_pkey PRIMARY KEY (id);


--
-- Name: fact fact_owner_id_project_id_branch_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.fact
    ADD CONSTRAINT fact_owner_id_project_id_branch_id_id_key UNIQUE (owner_id, project_id, branch_id, id);


--
-- Name: fact fact_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.fact
    ADD CONSTRAINT fact_pkey PRIMARY KEY (id);


--
-- Name: fact_source fact_source_owner_id_project_id_branch_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.fact_source
    ADD CONSTRAINT fact_source_owner_id_project_id_branch_id_id_key UNIQUE (owner_id, project_id, branch_id, id);


--
-- Name: fact_source fact_source_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.fact_source
    ADD CONSTRAINT fact_source_pkey PRIMARY KEY (id);


--
-- Name: file_object file_object_owner_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.file_object
    ADD CONSTRAINT file_object_owner_id_id_key UNIQUE (owner_id, id);


--
-- Name: file_object file_object_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.file_object
    ADD CONSTRAINT file_object_pkey PRIMARY KEY (id);


--
-- Name: file_object file_object_storage_key_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.file_object
    ADD CONSTRAINT file_object_storage_key_key UNIQUE (storage_key);


--
-- Name: finalization finalization_chapter_id_operation_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.finalization
    ADD CONSTRAINT finalization_chapter_id_operation_id_key UNIQUE (chapter_id, operation_id);


--
-- Name: finalization finalization_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.finalization
    ADD CONSTRAINT finalization_pkey PRIMARY KEY (id);


--
-- Name: flow_binding flow_binding_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.flow_binding
    ADD CONSTRAINT flow_binding_pkey PRIMARY KEY (id);


--
-- Name: flow_version flow_version_owner_id_definition_id_version_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.flow_version
    ADD CONSTRAINT flow_version_owner_id_definition_id_version_key UNIQUE (owner_id, definition_id, version);


--
-- Name: flow_version flow_version_owner_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.flow_version
    ADD CONSTRAINT flow_version_owner_id_id_key UNIQUE (owner_id, id);


--
-- Name: flow_version flow_version_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.flow_version
    ADD CONSTRAINT flow_version_pkey PRIMARY KEY (id);


--
-- Name: foreshadow_event foreshadow_event_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.foreshadow_event
    ADD CONSTRAINT foreshadow_event_pkey PRIMARY KEY (id);


--
-- Name: foreshadow foreshadow_owner_id_project_id_branch_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.foreshadow
    ADD CONSTRAINT foreshadow_owner_id_project_id_branch_id_id_key UNIQUE (owner_id, project_id, branch_id, id);


--
-- Name: foreshadow foreshadow_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.foreshadow
    ADD CONSTRAINT foreshadow_pkey PRIMARY KEY (id);


--
-- Name: idempotency_record idempotency_record_owner_id_action_request_key_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.idempotency_record
    ADD CONSTRAINT idempotency_record_owner_id_action_request_key_key UNIQUE (owner_id, action, request_key);


--
-- Name: idempotency_record idempotency_record_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.idempotency_record
    ADD CONSTRAINT idempotency_record_pkey PRIMARY KEY (id);


--
-- Name: import_job import_job_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.import_job
    ADD CONSTRAINT import_job_pkey PRIMARY KEY (id);


--
-- Name: invalidation invalidation_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.invalidation
    ADD CONSTRAINT invalidation_pkey PRIMARY KEY (id);


--
-- Name: invite invite_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.invite
    ADD CONSTRAINT invite_pkey PRIMARY KEY (id);


--
-- Name: invite invite_token_digest_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.invite
    ADD CONSTRAINT invite_token_digest_key UNIQUE (token_digest);


--
-- Name: knowledge knowledge_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.knowledge
    ADD CONSTRAINT knowledge_pkey PRIMARY KEY (id);


--
-- Name: memory_decision memory_decision_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.memory_decision
    ADD CONSTRAINT memory_decision_pkey PRIMARY KEY (id);


--
-- Name: memory_policy memory_policy_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.memory_policy
    ADD CONSTRAINT memory_policy_pkey PRIMARY KEY (id);


--
-- Name: model_call model_call_call_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.model_call
    ADD CONSTRAINT model_call_call_id_key UNIQUE (call_id);


--
-- Name: model_call model_call_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.model_call
    ADD CONSTRAINT model_call_pkey PRIMARY KEY (id);


--
-- Name: model_connection model_connection_owner_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.model_connection
    ADD CONSTRAINT model_connection_owner_id_id_key UNIQUE (owner_id, id);


--
-- Name: model_connection model_connection_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.model_connection
    ADD CONSTRAINT model_connection_pkey PRIMARY KEY (id);


--
-- Name: model_grant model_grant_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.model_grant
    ADD CONSTRAINT model_grant_pkey PRIMARY KEY (id);


--
-- Name: model_profile model_profile_owner_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.model_profile
    ADD CONSTRAINT model_profile_owner_id_id_key UNIQUE (owner_id, id);


--
-- Name: model_profile model_profile_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.model_profile
    ADD CONSTRAINT model_profile_pkey PRIMARY KEY (id);


--
-- Name: module_permission module_permission_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.module_permission
    ADD CONSTRAINT module_permission_pkey PRIMARY KEY (id);


--
-- Name: node_run node_run_owner_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.node_run
    ADD CONSTRAINT node_run_owner_id_id_key UNIQUE (owner_id, id);


--
-- Name: node_run node_run_owner_id_task_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.node_run
    ADD CONSTRAINT node_run_owner_id_task_id_id_key UNIQUE (owner_id, task_id, id);


--
-- Name: node_run node_run_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.node_run
    ADD CONSTRAINT node_run_pkey PRIMARY KEY (id);


--
-- Name: node_run node_run_task_id_generation_node_path_round_no_attempt_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.node_run
    ADD CONSTRAINT node_run_task_id_generation_node_path_round_no_attempt_key UNIQUE (task_id, generation, node_path, round_no, attempt);


--
-- Name: notification notification_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.notification
    ADD CONSTRAINT notification_pkey PRIMARY KEY (id);


--
-- Name: notification notification_task_id_event_seq_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.notification
    ADD CONSTRAINT notification_task_id_event_seq_key UNIQUE (task_id, event_seq);


--
-- Name: offline_chapter offline_chapter_branch_id_chapter_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.offline_chapter
    ADD CONSTRAINT offline_chapter_branch_id_chapter_id_key UNIQUE (branch_id, chapter_id);


--
-- Name: offline_chapter offline_chapter_branch_id_client_chapter_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.offline_chapter
    ADD CONSTRAINT offline_chapter_branch_id_client_chapter_id_key UNIQUE (branch_id, client_chapter_id);


--
-- Name: offline_chapter offline_chapter_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.offline_chapter
    ADD CONSTRAINT offline_chapter_pkey PRIMARY KEY (id);


--
-- Name: outbox outbox_owner_id_event_key_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.outbox
    ADD CONSTRAINT outbox_owner_id_event_key_key UNIQUE (owner_id, event_key);


--
-- Name: outbox outbox_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.outbox
    ADD CONSTRAINT outbox_pkey PRIMARY KEY (id);


--
-- Name: outline_node outline_node_owner_id_project_id_branch_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.outline_node
    ADD CONSTRAINT outline_node_owner_id_project_id_branch_id_id_key UNIQUE (owner_id, project_id, branch_id, id);


--
-- Name: outline_node outline_node_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.outline_node
    ADD CONSTRAINT outline_node_pkey PRIMARY KEY (id);


--
-- Name: paragraph_map paragraph_map_old_revision_old_paragraph_new_revision_new_p_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.paragraph_map
    ADD CONSTRAINT paragraph_map_old_revision_old_paragraph_new_revision_new_p_key UNIQUE (old_revision, old_paragraph, new_revision, new_paragraph);


--
-- Name: paragraph_map paragraph_map_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.paragraph_map
    ADD CONSTRAINT paragraph_map_pkey PRIMARY KEY (id);


--
-- Name: planning_item planning_item_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.planning_item
    ADD CONSTRAINT planning_item_pkey PRIMARY KEY (id);


--
-- Name: plotline_link plotline_link_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.plotline_link
    ADD CONSTRAINT plotline_link_pkey PRIMARY KEY (id);


--
-- Name: plotline plotline_owner_id_project_id_branch_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.plotline
    ADD CONSTRAINT plotline_owner_id_project_id_branch_id_id_key UNIQUE (owner_id, project_id, branch_id, id);


--
-- Name: plotline plotline_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.plotline
    ADD CONSTRAINT plotline_pkey PRIMARY KEY (id);


--
-- Name: project_override project_override_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.project_override
    ADD CONSTRAINT project_override_pkey PRIMARY KEY (id);


--
-- Name: project project_owner_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.project
    ADD CONSTRAINT project_owner_id_id_key UNIQUE (owner_id, id);


--
-- Name: project project_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.project
    ADD CONSTRAINT project_pkey PRIMARY KEY (id);


--
-- Name: protected_range protected_range_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.protected_range
    ADD CONSTRAINT protected_range_pkey PRIMARY KEY (id);


--
-- Name: public_resource public_resource_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.public_resource
    ADD CONSTRAINT public_resource_pkey PRIMARY KEY (id);


--
-- Name: public_resource public_resource_submission_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.public_resource
    ADD CONSTRAINT public_resource_submission_id_key UNIQUE (submission_id);


--
-- Name: question_scope question_scope_owner_id_project_id_branch_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.question_scope
    ADD CONSTRAINT question_scope_owner_id_project_id_branch_id_id_key UNIQUE (owner_id, project_id, branch_id, id);


--
-- Name: question_scope question_scope_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.question_scope
    ADD CONSTRAINT question_scope_pkey PRIMARY KEY (id);


--
-- Name: question_scope question_scope_task_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.question_scope
    ADD CONSTRAINT question_scope_task_id_key UNIQUE (task_id);


--
-- Name: rate_limit_bucket rate_limit_bucket_key_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.rate_limit_bucket
    ADD CONSTRAINT rate_limit_bucket_key_key UNIQUE (key);


--
-- Name: rate_limit_bucket rate_limit_bucket_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.rate_limit_bucket
    ADD CONSTRAINT rate_limit_bucket_pkey PRIMARY KEY (id);


--
-- Name: relation relation_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.relation
    ADD CONSTRAINT relation_pkey PRIMARY KEY (id);


--
-- Name: release_record release_record_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.release_record
    ADD CONSTRAINT release_record_pkey PRIMARY KEY (id);


--
-- Name: release_slot release_slot_branch_id_kind_queue_version_chapter_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.release_slot
    ADD CONSTRAINT release_slot_branch_id_kind_queue_version_chapter_id_key UNIQUE (branch_id, kind, queue_version, chapter_id);


--
-- Name: release_slot release_slot_branch_id_kind_queue_version_position_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.release_slot
    ADD CONSTRAINT release_slot_branch_id_kind_queue_version_position_key UNIQUE (branch_id, kind, queue_version, "position");


--
-- Name: release_slot release_slot_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.release_slot
    ADD CONSTRAINT release_slot_pkey PRIMARY KEY (id);


--
-- Name: resource_grant resource_grant_owner_id_project_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.resource_grant
    ADD CONSTRAINT resource_grant_owner_id_project_id_id_key UNIQUE (owner_id, project_id, id);


--
-- Name: resource_grant resource_grant_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.resource_grant
    ADD CONSTRAINT resource_grant_pkey PRIMARY KEY (id);


--
-- Name: resource_reference resource_reference_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.resource_reference
    ADD CONSTRAINT resource_reference_pkey PRIMARY KEY (id);


--
-- Name: restore_job restore_job_owner_id_id_manifest_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.restore_job
    ADD CONSTRAINT restore_job_owner_id_id_manifest_id_key UNIQUE (owner_id, id, manifest_id);


--
-- Name: restore_job restore_job_owner_id_request_key_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.restore_job
    ADD CONSTRAINT restore_job_owner_id_request_key_key UNIQUE (owner_id, request_key);


--
-- Name: restore_job restore_job_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.restore_job
    ADD CONSTRAINT restore_job_pkey PRIMARY KEY (id);


--
-- Name: review_issue review_issue_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.review_issue
    ADD CONSTRAINT review_issue_pkey PRIMARY KEY (id);


--
-- Name: revision revision_chapter_id_seq_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.revision
    ADD CONSTRAINT revision_chapter_id_seq_key UNIQUE (chapter_id, seq);


--
-- Name: revision revision_owner_id_project_id_branch_id_chapter_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.revision
    ADD CONSTRAINT revision_owner_id_project_id_branch_id_chapter_id_id_key UNIQUE (owner_id, project_id, branch_id, chapter_id, id);


--
-- Name: revision revision_owner_id_project_id_branch_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.revision
    ADD CONSTRAINT revision_owner_id_project_id_branch_id_id_key UNIQUE (owner_id, project_id, branch_id, id);


--
-- Name: revision revision_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.revision
    ADD CONSTRAINT revision_pkey PRIMARY KEY (id);


--
-- Name: site_policy site_policy_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.site_policy
    ADD CONSTRAINT site_policy_pkey PRIMARY KEY (id);


--
-- Name: site_policy site_policy_singleton_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.site_policy
    ADD CONSTRAINT site_policy_singleton_key UNIQUE (singleton);


--
-- Name: skill_grant skill_grant_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.skill_grant
    ADD CONSTRAINT skill_grant_pkey PRIMARY KEY (id);


--
-- Name: skill_version skill_version_owner_id_definition_id_version_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.skill_version
    ADD CONSTRAINT skill_version_owner_id_definition_id_version_key UNIQUE (owner_id, definition_id, version);


--
-- Name: skill_version skill_version_owner_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.skill_version
    ADD CONSTRAINT skill_version_owner_id_id_key UNIQUE (owner_id, id);


--
-- Name: skill_version skill_version_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.skill_version
    ADD CONSTRAINT skill_version_pkey PRIMARY KEY (id);


--
-- Name: snapshot_item snapshot_item_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.snapshot_item
    ADD CONSTRAINT snapshot_item_pkey PRIMARY KEY (id);


--
-- Name: snapshot_item snapshot_item_snapshot_id_object_kind_object_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.snapshot_item
    ADD CONSTRAINT snapshot_item_snapshot_id_object_kind_object_id_key UNIQUE (snapshot_id, object_kind, object_id);


--
-- Name: snapshot snapshot_owner_id_project_id_branch_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.snapshot
    ADD CONSTRAINT snapshot_owner_id_project_id_branch_id_id_key UNIQUE (owner_id, project_id, branch_id, id);


--
-- Name: snapshot snapshot_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.snapshot
    ADD CONSTRAINT snapshot_pkey PRIMARY KEY (id);


--
-- Name: story_event story_event_owner_id_project_id_branch_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.story_event
    ADD CONSTRAINT story_event_owner_id_project_id_branch_id_id_key UNIQUE (owner_id, project_id, branch_id, id);


--
-- Name: story_event story_event_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.story_event
    ADD CONSTRAINT story_event_pkey PRIMARY KEY (id);


--
-- Name: study_chapter study_chapter_owner_id_study_id_version_id_chapter_key_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_chapter
    ADD CONSTRAINT study_chapter_owner_id_study_id_version_id_chapter_key_key UNIQUE (owner_id, study_id, version_id, chapter_key);


--
-- Name: study_chapter study_chapter_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_chapter
    ADD CONSTRAINT study_chapter_pkey PRIMARY KEY (id);


--
-- Name: study_chapter study_chapter_version_id_chapter_key_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_chapter
    ADD CONSTRAINT study_chapter_version_id_chapter_key_key UNIQUE (version_id, chapter_key);


--
-- Name: study_chapter study_chapter_version_id_ordinal_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_chapter
    ADD CONSTRAINT study_chapter_version_id_ordinal_key UNIQUE (version_id, ordinal);


--
-- Name: study_dimension study_dimension_owner_id_definition_id_version_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_dimension
    ADD CONSTRAINT study_dimension_owner_id_definition_id_version_key UNIQUE (owner_id, definition_id, version);


--
-- Name: study_dimension study_dimension_owner_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_dimension
    ADD CONSTRAINT study_dimension_owner_id_id_key UNIQUE (owner_id, id);


--
-- Name: study_dimension study_dimension_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_dimension
    ADD CONSTRAINT study_dimension_pkey PRIMARY KEY (id);


--
-- Name: study_evidence study_evidence_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_evidence
    ADD CONSTRAINT study_evidence_pkey PRIMARY KEY (id);


--
-- Name: study_finding study_finding_owner_id_study_id_version_id_run_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_finding
    ADD CONSTRAINT study_finding_owner_id_study_id_version_id_run_id_id_key UNIQUE (owner_id, study_id, version_id, run_id, id);


--
-- Name: study_finding study_finding_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_finding
    ADD CONSTRAINT study_finding_pkey PRIMARY KEY (id);


--
-- Name: study_item study_item_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_item
    ADD CONSTRAINT study_item_pkey PRIMARY KEY (id);


--
-- Name: study_item study_item_run_id_chapter_key_part_no_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_item
    ADD CONSTRAINT study_item_run_id_chapter_key_part_no_key UNIQUE (run_id, chapter_key, part_no);


--
-- Name: study_item study_item_run_id_chapter_key_part_no_status_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_item
    ADD CONSTRAINT study_item_run_id_chapter_key_part_no_status_key UNIQUE (run_id, chapter_key, part_no, status);


--
-- Name: study study_owner_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study
    ADD CONSTRAINT study_owner_id_id_key UNIQUE (owner_id, id);


--
-- Name: study study_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study
    ADD CONSTRAINT study_pkey PRIMARY KEY (id);


--
-- Name: study_report study_report_owner_id_study_id_version_id_run_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_report
    ADD CONSTRAINT study_report_owner_id_study_id_version_id_run_id_id_key UNIQUE (owner_id, study_id, version_id, run_id, id);


--
-- Name: study_report study_report_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_report
    ADD CONSTRAINT study_report_pkey PRIMARY KEY (id);


--
-- Name: study_report study_report_run_id_generation_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_report
    ADD CONSTRAINT study_report_run_id_generation_key UNIQUE (run_id, generation);


--
-- Name: study_run study_run_owner_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_run
    ADD CONSTRAINT study_run_owner_id_id_key UNIQUE (owner_id, id);


--
-- Name: study_run study_run_owner_id_study_id_version_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_run
    ADD CONSTRAINT study_run_owner_id_study_id_version_id_id_key UNIQUE (owner_id, study_id, version_id, id);


--
-- Name: study_run study_run_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_run
    ADD CONSTRAINT study_run_pkey PRIMARY KEY (id);


--
-- Name: study_run study_run_task_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_run
    ADD CONSTRAINT study_run_task_id_key UNIQUE (task_id);


--
-- Name: study_selection study_selection_owner_id_study_id_version_id_run_id_chapter_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_selection
    ADD CONSTRAINT study_selection_owner_id_study_id_version_id_run_id_chapter_key UNIQUE (owner_id, study_id, version_id, run_id, chapter_key);


--
-- Name: study_selection study_selection_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_selection
    ADD CONSTRAINT study_selection_pkey PRIMARY KEY (id);


--
-- Name: study_selection study_selection_run_id_chapter_key_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_selection
    ADD CONSTRAINT study_selection_run_id_chapter_key_key UNIQUE (run_id, chapter_key);


--
-- Name: study_template_item study_template_item_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_template_item
    ADD CONSTRAINT study_template_item_pkey PRIMARY KEY (id);


--
-- Name: study_template_item study_template_item_template_version_id_dimension_version_i_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_template_item
    ADD CONSTRAINT study_template_item_template_version_id_dimension_version_i_key UNIQUE (template_version_id, dimension_version_id);


--
-- Name: study_template_item study_template_item_template_version_id_position_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_template_item
    ADD CONSTRAINT study_template_item_template_version_id_position_key UNIQUE (template_version_id, "position");


--
-- Name: study_template study_template_owner_id_definition_id_version_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_template
    ADD CONSTRAINT study_template_owner_id_definition_id_version_key UNIQUE (owner_id, definition_id, version);


--
-- Name: study_template study_template_owner_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_template
    ADD CONSTRAINT study_template_owner_id_id_key UNIQUE (owner_id, id);


--
-- Name: study_template study_template_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_template
    ADD CONSTRAINT study_template_pkey PRIMARY KEY (id);


--
-- Name: study_version study_version_owner_id_study_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_version
    ADD CONSTRAINT study_version_owner_id_study_id_id_key UNIQUE (owner_id, study_id, id);


--
-- Name: study_version study_version_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_version
    ADD CONSTRAINT study_version_pkey PRIMARY KEY (id);


--
-- Name: study_version study_version_study_id_version_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_version
    ADD CONSTRAINT study_version_study_id_version_key UNIQUE (study_id, version);


--
-- Name: style_profile style_profile_owner_id_project_id_id_version_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.style_profile
    ADD CONSTRAINT style_profile_owner_id_project_id_id_version_key UNIQUE (owner_id, project_id, id, version);


--
-- Name: style_profile style_profile_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.style_profile
    ADD CONSTRAINT style_profile_pkey PRIMARY KEY (id);


--
-- Name: style_profile style_profile_project_id_definition_id_version_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.style_profile
    ADD CONSTRAINT style_profile_project_id_definition_id_version_key UNIQUE (project_id, definition_id, version);


--
-- Name: style_proposal style_proposal_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.style_proposal
    ADD CONSTRAINT style_proposal_pkey PRIMARY KEY (id);


--
-- Name: submission submission_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.submission
    ADD CONSTRAINT submission_pkey PRIMARY KEY (id);


--
-- Name: suggestion suggestion_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.suggestion
    ADD CONSTRAINT suggestion_pkey PRIMARY KEY (id);


--
-- Name: task_event task_event_owner_id_task_id_seq_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.task_event
    ADD CONSTRAINT task_event_owner_id_task_id_seq_key UNIQUE (owner_id, task_id, seq);


--
-- Name: task_event task_event_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.task_event
    ADD CONSTRAINT task_event_pkey PRIMARY KEY (id);


--
-- Name: task_event task_event_task_id_seq_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.task_event
    ADD CONSTRAINT task_event_task_id_seq_key UNIQUE (task_id, seq);


--
-- Name: task task_id_chapter_id_base_revision_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.task
    ADD CONSTRAINT task_id_chapter_id_base_revision_key UNIQUE (id, chapter_id, base_revision);


--
-- Name: task task_owner_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.task
    ADD CONSTRAINT task_owner_id_id_key UNIQUE (owner_id, id);


--
-- Name: task task_owner_id_idempotency_key_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.task
    ADD CONSTRAINT task_owner_id_idempotency_key_key UNIQUE (owner_id, idempotency_key);


--
-- Name: task task_owner_id_project_id_branch_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.task
    ADD CONSTRAINT task_owner_id_project_id_branch_id_id_key UNIQUE (owner_id, project_id, branch_id, id);


--
-- Name: task task_owner_id_study_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.task
    ADD CONSTRAINT task_owner_id_study_id_id_key UNIQUE (owner_id, study_id, id);


--
-- Name: task task_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.task
    ADD CONSTRAINT task_pkey PRIMARY KEY (id);


--
-- Name: transfer_item transfer_item_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.transfer_item
    ADD CONSTRAINT transfer_item_pkey PRIMARY KEY (id);


--
-- Name: transfer_item transfer_item_restore_id_item_type_source_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.transfer_item
    ADD CONSTRAINT transfer_item_restore_id_item_type_source_id_key UNIQUE (restore_id, item_type, source_id);


--
-- Name: agent_definition uq_agent_owner_id; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.agent_definition
    ADD CONSTRAINT uq_agent_owner_id UNIQUE (owner_id, id);


--
-- Name: volume volume_owner_id_project_id_branch_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.volume
    ADD CONSTRAINT volume_owner_id_project_id_branch_id_id_key UNIQUE (owner_id, project_id, branch_id, id);


--
-- Name: volume volume_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.volume
    ADD CONSTRAINT volume_pkey PRIMARY KEY (id);


--
-- Name: workspace_state workspace_state_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.workspace_state
    ADD CONSTRAINT workspace_state_pkey PRIMARY KEY (id);


--
-- Name: world world_owner_id_project_id_branch_id_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.world
    ADD CONSTRAINT world_owner_id_project_id_branch_id_id_key UNIQUE (owner_id, project_id, branch_id, id);


--
-- Name: world world_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.world
    ADD CONSTRAINT world_pkey PRIMARY KEY (id);


--
-- Name: writing_delta writing_delta_chapter_id_operation_id_key; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.writing_delta
    ADD CONSTRAINT writing_delta_chapter_id_operation_id_key UNIQUE (chapter_id, operation_id);


--
-- Name: writing_delta writing_delta_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.writing_delta
    ADD CONSTRAINT writing_delta_pkey PRIMARY KEY (id);


--
-- Name: writing_goal writing_goal_pkey; Type: CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.writing_goal
    ADD CONSTRAINT writing_goal_pkey PRIMARY KEY (id);


--
-- Name: auth_group auth_group_name_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_group
    ADD CONSTRAINT auth_group_name_key UNIQUE (name);


--
-- Name: auth_group_permissions auth_group_permissions_group_id_permission_id_0cd325b0_uniq; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_group_permissions
    ADD CONSTRAINT auth_group_permissions_group_id_permission_id_0cd325b0_uniq UNIQUE (group_id, permission_id);


--
-- Name: auth_group_permissions auth_group_permissions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_group_permissions
    ADD CONSTRAINT auth_group_permissions_pkey PRIMARY KEY (id);


--
-- Name: auth_group auth_group_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_group
    ADD CONSTRAINT auth_group_pkey PRIMARY KEY (id);


--
-- Name: auth_permission auth_permission_content_type_id_codename_01ab375a_uniq; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_permission
    ADD CONSTRAINT auth_permission_content_type_id_codename_01ab375a_uniq UNIQUE (content_type_id, codename);


--
-- Name: auth_permission auth_permission_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_permission
    ADD CONSTRAINT auth_permission_pkey PRIMARY KEY (id);


--
-- Name: django_content_type django_content_type_app_label_model_76bd3d3b_uniq; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.django_content_type
    ADD CONSTRAINT django_content_type_app_label_model_76bd3d3b_uniq UNIQUE (app_label, model);


--
-- Name: django_content_type django_content_type_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.django_content_type
    ADD CONSTRAINT django_content_type_pkey PRIMARY KEY (id);


--
-- Name: django_migrations django_migrations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.django_migrations
    ADD CONSTRAINT django_migrations_pkey PRIMARY KEY (id);


--
-- Name: django_session django_session_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.django_session
    ADD CONSTRAINT django_session_pkey PRIMARY KEY (session_key);


--
-- Name: ix_account_recovery_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_account_recovery_1 ON lullomi.account_recovery USING btree (owner_id, kind);


--
-- Name: ix_agent_catalog; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_agent_catalog ON lullomi.agent_definition USING btree (owner_id, updated_at DESC, id);


--
-- Name: ix_alias_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_alias_1 ON lullomi.alias USING btree (branch_id, normalized);


--
-- Name: ix_analysis_item_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_analysis_item_1 ON lullomi.analysis_item USING btree (revision_id, config_hash);


--
-- Name: ix_annotation_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_annotation_1 ON lullomi.annotation USING btree (branch_id, chapter_id, status);


--
-- Name: ix_answer_evidence_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_answer_evidence_1 ON lullomi.answer_evidence USING btree (question_id);


--
-- Name: ix_answer_evidence_2; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_answer_evidence_2 ON lullomi.answer_evidence USING btree (revision_id);


--
-- Name: ix_asset_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_asset_1 ON lullomi.asset USING btree (owner_id, kind, updated_at);


--
-- Name: ix_audit_event_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_audit_event_1 ON lullomi.audit_event USING btree (actor_id, occurred_at);


--
-- Name: ix_audit_event_2; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_audit_event_2 ON lullomi.audit_event USING btree (target_kind, target_id);


--
-- Name: ix_backup_manifest_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_backup_manifest_1 ON lullomi.backup_manifest USING btree (owner_id, scope, created_at);


--
-- Name: ix_branch_clock_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_branch_clock_1 ON lullomi.branch_clock USING btree (branch_id, disclosure_order);


--
-- Name: ix_chapter_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_chapter_1 ON lullomi.chapter USING btree (branch_id, volume_id, sort_key, id);


--
-- Name: ix_chapter_operation_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_chapter_operation_1 ON lullomi.chapter_operation USING btree (branch_id, created_at);


--
-- Name: ix_chapter_trash; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_chapter_trash ON lullomi.chapter USING btree (branch_id, deleted_at DESC) WHERE is_deleted;


--
-- Name: ix_deletion_request_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_deletion_request_1 ON lullomi.deletion_request USING btree (owner_id, status);


--
-- Name: ix_dependency_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_dependency_1 ON lullomi.dependency USING btree (derived_id);


--
-- Name: ix_derived_record_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_derived_record_1 ON lullomi.derived_record USING btree (revision_id, status);


--
-- Name: ix_device_session_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_device_session_1 ON lullomi.device_session USING btree (owner_id, last_seen);


--
-- Name: ix_entity_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_entity_1 ON lullomi.entity USING btree (branch_id, normalized);


--
-- Name: ix_entity_state_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_entity_state_1 ON lullomi.entity_state USING btree (branch_id, entity_id, valid_from);


--
-- Name: ix_export_job_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_export_job_1 ON lullomi.export_job USING btree (owner_id, status);


--
-- Name: ix_fact_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_fact_1 ON lullomi.fact USING btree (branch_id, status, kind);


--
-- Name: ix_fact_source_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_fact_source_1 ON lullomi.fact_source USING btree (revision_id, fact_id);


--
-- Name: ix_fact_source_2; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_fact_source_2 ON lullomi.fact_source USING btree (fact_id);


--
-- Name: ix_file_object_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_file_object_1 ON lullomi.file_object USING btree (owner_id, status);


--
-- Name: ix_finalization_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_finalization_1 ON lullomi.finalization USING btree (chapter_id, confirmed_at);


--
-- Name: ix_foreshadow_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_foreshadow_1 ON lullomi.foreshadow USING btree (branch_id, status);


--
-- Name: ix_foreshadow_event_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_foreshadow_event_1 ON lullomi.foreshadow_event USING btree (foreshadow_id, created_at);


--
-- Name: ix_import_job_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_import_job_1 ON lullomi.import_job USING btree (branch_id, status);


--
-- Name: ix_invalidation_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_invalidation_1 ON lullomi.invalidation USING btree (invalid_version, invalidated_at);


--
-- Name: ix_knowledge_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_knowledge_1 ON lullomi.knowledge USING btree (branch_id, character_id, learned_at);


--
-- Name: ix_memory_decision_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_memory_decision_1 ON lullomi.memory_decision USING btree (fact_id, created_at);


--
-- Name: ix_model_call_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_model_call_1 ON lullomi.model_call USING btree (owner_id, created_at);


--
-- Name: ix_model_call_2; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_model_call_2 ON lullomi.model_call USING btree (node_run_id);


--
-- Name: ix_model_connection_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_model_connection_1 ON lullomi.model_connection USING btree (owner_id, name);


--
-- Name: ix_model_profile_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_model_profile_1 ON lullomi.model_profile USING btree (owner_id, connection_id);


--
-- Name: ix_node_run_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_node_run_1 ON lullomi.node_run USING btree (status, lease_until);


--
-- Name: ix_notification_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_notification_1 ON lullomi.notification USING btree (owner_id, read_at);


--
-- Name: ix_outbox_pending; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_outbox_pending ON lullomi.outbox USING btree (deliver_after, id) WHERE ((processed_at IS NULL) AND is_enabled AND (NOT is_deleted));


--
-- Name: ix_outline_node_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_outline_node_1 ON lullomi.outline_node USING btree (branch_id, parent_id, "position");


--
-- Name: ix_paragraph_map_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_paragraph_map_1 ON lullomi.paragraph_map USING btree (new_revision, new_paragraph);


--
-- Name: ix_planning_item_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_planning_item_1 ON lullomi.planning_item USING btree (branch_id, status);


--
-- Name: ix_plotline_link_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_plotline_link_1 ON lullomi.plotline_link USING btree (outline_id);


--
-- Name: ix_project_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_project_1 ON lullomi.project USING btree (owner_id, updated_at);


--
-- Name: ix_project_trash; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_project_trash ON lullomi.project USING btree (owner_id, deleted_at DESC) WHERE is_deleted;


--
-- Name: ix_protected_range_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_protected_range_1 ON lullomi.protected_range USING btree (revision_id, paragraph_id);


--
-- Name: ix_public_resource_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_public_resource_1 ON lullomi.public_resource USING btree (kind, title);


--
-- Name: ix_relation_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_relation_1 ON lullomi.relation USING btree (branch_id, subject_id, valid_from);


--
-- Name: ix_release_record_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_release_record_1 ON lullomi.release_record USING btree (branch_id, chapter_id);


--
-- Name: ix_release_record_2; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_release_record_2 ON lullomi.release_record USING btree (channel, published_at);


--
-- Name: ix_resource_reference_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_resource_reference_1 ON lullomi.resource_reference USING btree (grant_id, revision_id);


--
-- Name: ix_review_issue_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_review_issue_1 ON lullomi.review_issue USING btree (revision_id, kind);


--
-- Name: ix_snapshot_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_snapshot_1 ON lullomi.snapshot USING btree (branch_id, created_at);


--
-- Name: ix_story_event_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_story_event_1 ON lullomi.story_event USING btree (branch_id, story_time);


--
-- Name: ix_study_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_study_1 ON lullomi.study USING btree (owner_id, updated_at);


--
-- Name: ix_study_evidence_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_study_evidence_1 ON lullomi.study_evidence USING btree (finding_id);


--
-- Name: ix_study_evidence_2; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_study_evidence_2 ON lullomi.study_evidence USING btree (run_id, chapter_key, part_no);


--
-- Name: ix_study_finding_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_study_finding_1 ON lullomi.study_finding USING btree (report_id, dimension);


--
-- Name: ix_study_item_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_study_item_1 ON lullomi.study_item USING btree (run_id, status);


--
-- Name: ix_study_run_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_study_run_1 ON lullomi.study_run USING btree (study_id, created_at);


--
-- Name: ix_style_profile_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_style_profile_1 ON lullomi.style_profile USING btree (project_id, scene, approval);


--
-- Name: ix_style_proposal_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_style_proposal_1 ON lullomi.style_proposal USING btree (owner_id, status);


--
-- Name: ix_submission_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_submission_1 ON lullomi.submission USING btree (status, created_at);


--
-- Name: ix_suggestion_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_suggestion_1 ON lullomi.suggestion USING btree (chapter_id, status);


--
-- Name: ix_task_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_task_1 ON lullomi.task USING btree (owner_id, status, updated_at);


--
-- Name: ix_task_2; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_task_2 ON lullomi.task USING btree (branch_id, kind, created_at);


--
-- Name: ix_task_event_owner_started; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_task_event_owner_started ON lullomi.task_event USING btree (owner_id, created_at DESC) WHERE ((kind = 'started'::text) AND is_enabled AND (NOT is_deleted));


--
-- Name: ix_task_ready; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_task_ready ON lullomi.task USING btree (available_at, id) WHERE ((status = 'queued'::text) AND is_enabled AND (NOT is_deleted));


--
-- Name: ix_volume_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_volume_1 ON lullomi.volume USING btree (branch_id, sort_key, id);


--
-- Name: ix_world_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_world_1 ON lullomi.world USING btree (branch_id, name);


--
-- Name: ix_writing_delta_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX ix_writing_delta_1 ON lullomi.writing_delta USING btree (branch_id, recorded_at);


--
-- Name: rate_limit_bucket_window_idx; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE INDEX rate_limit_bucket_window_idx ON lullomi.rate_limit_bucket USING btree (window_start);


--
-- Name: uq_account_live_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE UNIQUE INDEX uq_account_live_1 ON lullomi.account USING btree (email) WHERE (NOT is_deleted);


--
-- Name: uq_alias_live_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE UNIQUE INDEX uq_alias_live_1 ON lullomi.alias USING btree (entity_id, normalized) WHERE (NOT is_deleted);


--
-- Name: uq_approved_endpoint_live_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE UNIQUE INDEX uq_approved_endpoint_live_1 ON lullomi.approved_endpoint USING btree (endpoint) WHERE (NOT is_deleted);


--
-- Name: uq_author_preference_live_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE UNIQUE INDEX uq_author_preference_live_1 ON lullomi.author_preference USING btree (owner_id, feature) WHERE (NOT is_deleted);


--
-- Name: uq_branch_clock_live_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE UNIQUE INDEX uq_branch_clock_live_1 ON lullomi.branch_clock USING btree (branch_id, chapter_id) WHERE (NOT is_deleted);


--
-- Name: uq_chapter_handoff_live_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE UNIQUE INDEX uq_chapter_handoff_live_1 ON lullomi.chapter_handoff USING btree (chapter_id, revision_id) WHERE (NOT is_deleted);


--
-- Name: uq_finalization_current; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE UNIQUE INDEX uq_finalization_current ON lullomi.finalization USING btree (chapter_id) WHERE ((revoked_at IS NULL) AND (replaced_at IS NULL) AND (NOT is_deleted));


--
-- Name: uq_flow_binding_live_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE UNIQUE INDEX uq_flow_binding_live_1 ON lullomi.flow_binding USING btree (flow_version_id, node_id) WHERE (NOT is_deleted);


--
-- Name: uq_memory_policy_live_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE UNIQUE INDEX uq_memory_policy_live_1 ON lullomi.memory_policy USING btree (project_id, fact_kind) WHERE (NOT is_deleted);


--
-- Name: uq_model_grant_live_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE UNIQUE INDEX uq_model_grant_live_1 ON lullomi.model_grant USING btree (project_id, model_profile_id, purpose) WHERE (NOT is_deleted);


--
-- Name: uq_module_permission_live_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE UNIQUE INDEX uq_module_permission_live_1 ON lullomi.module_permission USING btree (owner_id, module_key) WHERE (NOT is_deleted);


--
-- Name: uq_plotline_link_live_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE UNIQUE INDEX uq_plotline_link_live_1 ON lullomi.plotline_link USING btree (plotline_id, outline_id) WHERE (NOT is_deleted);


--
-- Name: uq_project_override_live_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE UNIQUE INDEX uq_project_override_live_1 ON lullomi.project_override USING btree (project_id, feature) WHERE (NOT is_deleted);


--
-- Name: uq_recovery_code; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE UNIQUE INDEX uq_recovery_code ON lullomi.account_recovery USING btree (owner_id) WHERE ((kind = 'recovery_code'::text) AND (used_at IS NULL) AND (revoked_at IS NULL) AND (NOT is_deleted));


--
-- Name: uq_resource_grant_live_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE UNIQUE INDEX uq_resource_grant_live_1 ON lullomi.resource_grant USING btree (project_id, asset_id) WHERE (NOT is_deleted);


--
-- Name: uq_skill_grant_live_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE UNIQUE INDEX uq_skill_grant_live_1 ON lullomi.skill_grant USING btree (agent_version_id, skill_version_id, scope) WHERE (NOT is_deleted);


--
-- Name: uq_workspace_state_live_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE UNIQUE INDEX uq_workspace_state_live_1 ON lullomi.workspace_state USING btree (branch_id, device_id) WHERE (NOT is_deleted);


--
-- Name: uq_writing_goal_live_1; Type: INDEX; Schema: lullomi; Owner: -
--

CREATE UNIQUE INDEX uq_writing_goal_live_1 ON lullomi.writing_goal USING btree (project_id, period, metric) WHERE (NOT is_deleted);


--
-- Name: auth_group_name_a6ea08ec_like; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX auth_group_name_a6ea08ec_like ON public.auth_group USING btree (name varchar_pattern_ops);


--
-- Name: auth_group_permissions_group_id_b120cbf9; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX auth_group_permissions_group_id_b120cbf9 ON public.auth_group_permissions USING btree (group_id);


--
-- Name: auth_group_permissions_permission_id_84c5c92e; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX auth_group_permissions_permission_id_84c5c92e ON public.auth_group_permissions USING btree (permission_id);


--
-- Name: auth_permission_content_type_id_2f476e4b; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX auth_permission_content_type_id_2f476e4b ON public.auth_permission USING btree (content_type_id);


--
-- Name: django_session_expire_date_a5c62663; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX django_session_expire_date_a5c62663 ON public.django_session USING btree (expire_date);


--
-- Name: django_session_session_key_c0390e0f_like; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX django_session_session_key_c0390e0f_like ON public.django_session USING btree (session_key varchar_pattern_ops);


--
-- Name: agent_definition check_agent_current; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE CONSTRAINT TRIGGER check_agent_current AFTER INSERT OR UPDATE ON lullomi.agent_definition DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION lullomi.agent_snapshot_matches();


--
-- Name: agent_version check_agent_scope; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER check_agent_scope BEFORE INSERT ON lullomi.agent_version FOR EACH ROW EXECUTE FUNCTION lullomi.agent_snapshot_scope();


--
-- Name: account stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.account FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'site');


--
-- Name: account_recovery stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.account_recovery FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'user');


--
-- Name: agent_definition stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.agent_definition FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'project');


--
-- Name: agent_version stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.agent_version FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('fixed', 'user');


--
-- Name: alias stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.alias FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'book');


--
-- Name: analysis_item stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.analysis_item FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'book');


--
-- Name: annotation stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.annotation FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'book');


--
-- Name: answer_evidence stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.answer_evidence FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('fixed', 'book');


--
-- Name: approved_endpoint stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.approved_endpoint FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'site');


--
-- Name: asset stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.asset FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'user');


--
-- Name: audit_event stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.audit_event FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('fixed', 'site');


--
-- Name: author_preference stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.author_preference FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'user');


--
-- Name: backup_manifest stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.backup_manifest FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'user');


--
-- Name: branch stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.branch FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'project');


--
-- Name: branch_clock stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.branch_clock FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'book');


--
-- Name: chapter stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.chapter FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'book');


--
-- Name: chapter_handoff stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.chapter_handoff FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'book');


--
-- Name: chapter_head stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.chapter_head FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'book');


--
-- Name: chapter_operation stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.chapter_operation FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('fixed', 'book');


--
-- Name: data_policy stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.data_policy FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'project');


--
-- Name: deletion_request stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.deletion_request FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'user');


--
-- Name: dependency stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.dependency FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'book');


--
-- Name: derived_record stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.derived_record FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'book');


--
-- Name: device_session stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.device_session FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'user');


--
-- Name: entity stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.entity FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'book');


--
-- Name: entity_state stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.entity_state FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'book');


--
-- Name: entity_type stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.entity_type FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('fixed', 'book');


--
-- Name: export_job stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.export_job FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'user');


--
-- Name: fact stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.fact FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'book');


--
-- Name: fact_source stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.fact_source FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('fixed', 'book');


--
-- Name: file_object stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.file_object FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'user');


--
-- Name: finalization stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.finalization FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'book');


--
-- Name: flow_binding stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.flow_binding FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'user');


--
-- Name: flow_version stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.flow_version FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('fixed', 'user');


--
-- Name: foreshadow stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.foreshadow FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'book');


--
-- Name: foreshadow_event stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.foreshadow_event FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('fixed', 'book');


--
-- Name: idempotency_record stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.idempotency_record FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'user');


--
-- Name: import_job stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.import_job FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'book');


--
-- Name: invalidation stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.invalidation FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('fixed', 'book');


--
-- Name: invite stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.invite FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'site');


--
-- Name: knowledge stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.knowledge FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'book');


--
-- Name: memory_decision stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.memory_decision FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('fixed', 'book');


--
-- Name: memory_policy stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.memory_policy FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'project');


--
-- Name: model_call stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.model_call FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'user');


--
-- Name: model_connection stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.model_connection FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'user');


--
-- Name: model_grant stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.model_grant FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'project');


--
-- Name: model_profile stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.model_profile FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'user');


--
-- Name: module_permission stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.module_permission FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'user');


--
-- Name: node_run stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.node_run FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'user');


--
-- Name: notification stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.notification FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'user');


--
-- Name: offline_chapter stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.offline_chapter FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('fixed', 'book');


--
-- Name: outbox stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.outbox FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'user');


--
-- Name: outline_node stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.outline_node FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'book');


--
-- Name: paragraph_map stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.paragraph_map FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('fixed', 'book');


--
-- Name: planning_item stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.planning_item FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'book');


--
-- Name: plotline stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.plotline FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'book');


--
-- Name: plotline_link stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.plotline_link FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'book');


--
-- Name: project stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.project FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'user');


--
-- Name: project_override stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.project_override FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'project');


--
-- Name: protected_range stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.protected_range FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'book');


--
-- Name: public_resource stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.public_resource FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'site');


--
-- Name: question_scope stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.question_scope FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'book');


--
-- Name: rate_limit_bucket stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.rate_limit_bucket FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'site');


--
-- Name: relation stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.relation FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'book');


--
-- Name: release_record stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.release_record FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('fixed', 'book');


--
-- Name: release_slot stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.release_slot FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'book');


--
-- Name: resource_grant stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.resource_grant FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'project');


--
-- Name: resource_reference stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.resource_reference FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'book');


--
-- Name: restore_job stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.restore_job FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'user');


--
-- Name: review_issue stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.review_issue FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'book');


--
-- Name: revision stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.revision FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('fixed', 'book');


--
-- Name: site_policy stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.site_policy FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'site');


--
-- Name: skill_grant stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.skill_grant FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'user');


--
-- Name: skill_version stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.skill_version FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('fixed', 'user');


--
-- Name: snapshot stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.snapshot FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('fixed', 'book');


--
-- Name: snapshot_item stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.snapshot_item FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('fixed', 'book');


--
-- Name: story_event stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.story_event FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'book');


--
-- Name: study stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.study FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'user');


--
-- Name: study_chapter stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.study_chapter FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'edition');


--
-- Name: study_dimension stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.study_dimension FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('fixed', 'user');


--
-- Name: study_evidence stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.study_evidence FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('fixed', 'edition');


--
-- Name: study_finding stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.study_finding FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('fixed', 'edition');


--
-- Name: study_item stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.study_item FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'edition');


--
-- Name: study_report stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.study_report FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('fixed', 'edition');


--
-- Name: study_run stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.study_run FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('fixed', 'edition');


--
-- Name: study_selection stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.study_selection FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('fixed', 'edition');


--
-- Name: study_template stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.study_template FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('fixed', 'user');


--
-- Name: study_template_item stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.study_template_item FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('fixed', 'user');


--
-- Name: study_version stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.study_version FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'study');


--
-- Name: style_profile stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.style_profile FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'project');


--
-- Name: style_proposal stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.style_proposal FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'user');


--
-- Name: submission stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.submission FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'user');


--
-- Name: suggestion stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.suggestion FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'book');


--
-- Name: task stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.task FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'user');


--
-- Name: task_event stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.task_event FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('fixed', 'user');


--
-- Name: transfer_item stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.transfer_item FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'user');


--
-- Name: volume stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.volume FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'book');


--
-- Name: workspace_state stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.workspace_state FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'book');


--
-- Name: world stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.world FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'book');


--
-- Name: writing_delta stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.writing_delta FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('fixed', 'book');


--
-- Name: writing_goal stamp_record; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.writing_goal FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'project');


--
-- Name: agent_definition update_agent_access; Type: TRIGGER; Schema: lullomi; Owner: -
--

CREATE TRIGGER update_agent_access BEFORE UPDATE ON lullomi.agent_definition FOR EACH ROW EXECUTE FUNCTION lullomi.agent_access();


--
-- Name: account account_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.account
    ADD CONSTRAINT account_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: account account_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.account
    ADD CONSTRAINT account_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: account_recovery account_recovery_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.account_recovery
    ADD CONSTRAINT account_recovery_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: account_recovery account_recovery_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.account_recovery
    ADD CONSTRAINT account_recovery_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: account_recovery account_recovery_owner_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.account_recovery
    ADD CONSTRAINT account_recovery_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES lullomi.account(id);


--
-- Name: account_recovery account_recovery_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.account_recovery
    ADD CONSTRAINT account_recovery_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: account account_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.account
    ADD CONSTRAINT account_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: agent_definition agent_definition_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.agent_definition
    ADD CONSTRAINT agent_definition_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: agent_definition agent_definition_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.agent_definition
    ADD CONSTRAINT agent_definition_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: agent_definition agent_definition_owner_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.agent_definition
    ADD CONSTRAINT agent_definition_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES lullomi.account(id);


--
-- Name: agent_definition agent_definition_owner_id_project_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.agent_definition
    ADD CONSTRAINT agent_definition_owner_id_project_id_fkey FOREIGN KEY (owner_id, project_id) REFERENCES lullomi.project(owner_id, id);


--
-- Name: agent_definition agent_definition_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.agent_definition
    ADD CONSTRAINT agent_definition_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: agent_version agent_version_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.agent_version
    ADD CONSTRAINT agent_version_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: agent_version agent_version_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.agent_version
    ADD CONSTRAINT agent_version_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: agent_version agent_version_owner_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.agent_version
    ADD CONSTRAINT agent_version_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES lullomi.account(id);


--
-- Name: agent_version agent_version_owner_id_project_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.agent_version
    ADD CONSTRAINT agent_version_owner_id_project_id_fkey FOREIGN KEY (owner_id, project_id) REFERENCES lullomi.project(owner_id, id);


--
-- Name: agent_version agent_version_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.agent_version
    ADD CONSTRAINT agent_version_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: alias alias_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.alias
    ADD CONSTRAINT alias_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: alias alias_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.alias
    ADD CONSTRAINT alias_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: alias alias_owner_id_project_id_branch_id_entity_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.alias
    ADD CONSTRAINT alias_owner_id_project_id_branch_id_entity_id_fkey FOREIGN KEY (owner_id, project_id, branch_id, entity_id) REFERENCES lullomi.entity(owner_id, project_id, branch_id, id);


--
-- Name: alias alias_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.alias
    ADD CONSTRAINT alias_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: alias alias_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.alias
    ADD CONSTRAINT alias_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: analysis_item analysis_item_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.analysis_item
    ADD CONSTRAINT analysis_item_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: analysis_item analysis_item_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.analysis_item
    ADD CONSTRAINT analysis_item_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: analysis_item analysis_item_owner_id_project_id_branch_id_chapter_id_rev_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.analysis_item
    ADD CONSTRAINT analysis_item_owner_id_project_id_branch_id_chapter_id_rev_fkey FOREIGN KEY (owner_id, project_id, branch_id, chapter_id, revision_id) REFERENCES lullomi.revision(owner_id, project_id, branch_id, chapter_id, id);


--
-- Name: analysis_item analysis_item_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.analysis_item
    ADD CONSTRAINT analysis_item_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: analysis_item analysis_item_owner_id_project_id_branch_id_task_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.analysis_item
    ADD CONSTRAINT analysis_item_owner_id_project_id_branch_id_task_id_fkey FOREIGN KEY (owner_id, project_id, branch_id, task_id) REFERENCES lullomi.task(owner_id, project_id, branch_id, id);


--
-- Name: analysis_item analysis_item_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.analysis_item
    ADD CONSTRAINT analysis_item_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: annotation annotation_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.annotation
    ADD CONSTRAINT annotation_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: annotation annotation_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.annotation
    ADD CONSTRAINT annotation_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: annotation annotation_owner_id_project_id_branch_id_chapter_id_revisi_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.annotation
    ADD CONSTRAINT annotation_owner_id_project_id_branch_id_chapter_id_revisi_fkey FOREIGN KEY (owner_id, project_id, branch_id, chapter_id, revision_id) REFERENCES lullomi.revision(owner_id, project_id, branch_id, chapter_id, id);


--
-- Name: annotation annotation_owner_id_project_id_branch_id_current_revision__fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.annotation
    ADD CONSTRAINT annotation_owner_id_project_id_branch_id_current_revision__fkey FOREIGN KEY (owner_id, project_id, branch_id, current_revision_id) REFERENCES lullomi.revision(owner_id, project_id, branch_id, id);


--
-- Name: annotation annotation_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.annotation
    ADD CONSTRAINT annotation_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: annotation annotation_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.annotation
    ADD CONSTRAINT annotation_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: answer_evidence answer_evidence_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.answer_evidence
    ADD CONSTRAINT answer_evidence_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: answer_evidence answer_evidence_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.answer_evidence
    ADD CONSTRAINT answer_evidence_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: answer_evidence answer_evidence_owner_id_project_id_branch_id_chapter_id_r_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.answer_evidence
    ADD CONSTRAINT answer_evidence_owner_id_project_id_branch_id_chapter_id_r_fkey FOREIGN KEY (owner_id, project_id, branch_id, chapter_id, revision_id) REFERENCES lullomi.revision(owner_id, project_id, branch_id, chapter_id, id);


--
-- Name: answer_evidence answer_evidence_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.answer_evidence
    ADD CONSTRAINT answer_evidence_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: answer_evidence answer_evidence_owner_id_project_id_branch_id_question_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.answer_evidence
    ADD CONSTRAINT answer_evidence_owner_id_project_id_branch_id_question_id_fkey FOREIGN KEY (owner_id, project_id, branch_id, question_id) REFERENCES lullomi.question_scope(owner_id, project_id, branch_id, id);


--
-- Name: answer_evidence answer_evidence_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.answer_evidence
    ADD CONSTRAINT answer_evidence_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: approved_endpoint approved_endpoint_approved_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.approved_endpoint
    ADD CONSTRAINT approved_endpoint_approved_by_fkey FOREIGN KEY (approved_by) REFERENCES lullomi.account(id);


--
-- Name: approved_endpoint approved_endpoint_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.approved_endpoint
    ADD CONSTRAINT approved_endpoint_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: approved_endpoint approved_endpoint_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.approved_endpoint
    ADD CONSTRAINT approved_endpoint_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: approved_endpoint approved_endpoint_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.approved_endpoint
    ADD CONSTRAINT approved_endpoint_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: asset asset_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.asset
    ADD CONSTRAINT asset_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: asset asset_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.asset
    ADD CONSTRAINT asset_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: asset asset_owner_id_file_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.asset
    ADD CONSTRAINT asset_owner_id_file_id_fkey FOREIGN KEY (owner_id, file_id) REFERENCES lullomi.file_object(owner_id, id);


--
-- Name: asset asset_owner_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.asset
    ADD CONSTRAINT asset_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES lullomi.account(id);


--
-- Name: asset asset_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.asset
    ADD CONSTRAINT asset_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: audit_event audit_event_actor_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.audit_event
    ADD CONSTRAINT audit_event_actor_id_fkey FOREIGN KEY (actor_id) REFERENCES lullomi.account(id);


--
-- Name: audit_event audit_event_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.audit_event
    ADD CONSTRAINT audit_event_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: audit_event audit_event_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.audit_event
    ADD CONSTRAINT audit_event_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: audit_event audit_event_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.audit_event
    ADD CONSTRAINT audit_event_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: author_preference author_preference_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.author_preference
    ADD CONSTRAINT author_preference_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: author_preference author_preference_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.author_preference
    ADD CONSTRAINT author_preference_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: author_preference author_preference_owner_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.author_preference
    ADD CONSTRAINT author_preference_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES lullomi.account(id);


--
-- Name: author_preference author_preference_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.author_preference
    ADD CONSTRAINT author_preference_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: backup_manifest backup_manifest_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.backup_manifest
    ADD CONSTRAINT backup_manifest_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: backup_manifest backup_manifest_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.backup_manifest
    ADD CONSTRAINT backup_manifest_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: backup_manifest backup_manifest_owner_id_base_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.backup_manifest
    ADD CONSTRAINT backup_manifest_owner_id_base_id_fkey FOREIGN KEY (owner_id, base_id) REFERENCES lullomi.backup_manifest(owner_id, id);


--
-- Name: backup_manifest backup_manifest_owner_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.backup_manifest
    ADD CONSTRAINT backup_manifest_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES lullomi.account(id);


--
-- Name: backup_manifest backup_manifest_owner_id_project_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.backup_manifest
    ADD CONSTRAINT backup_manifest_owner_id_project_id_fkey FOREIGN KEY (owner_id, project_id) REFERENCES lullomi.project(owner_id, id);


--
-- Name: backup_manifest backup_manifest_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.backup_manifest
    ADD CONSTRAINT backup_manifest_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: branch_clock branch_clock_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.branch_clock
    ADD CONSTRAINT branch_clock_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: branch_clock branch_clock_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.branch_clock
    ADD CONSTRAINT branch_clock_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: branch_clock branch_clock_owner_id_project_id_branch_id_chapter_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.branch_clock
    ADD CONSTRAINT branch_clock_owner_id_project_id_branch_id_chapter_id_fkey FOREIGN KEY (owner_id, project_id, branch_id, chapter_id) REFERENCES lullomi.chapter(owner_id, project_id, branch_id, id);


--
-- Name: branch_clock branch_clock_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.branch_clock
    ADD CONSTRAINT branch_clock_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: branch_clock branch_clock_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.branch_clock
    ADD CONSTRAINT branch_clock_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: branch branch_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.branch
    ADD CONSTRAINT branch_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: branch branch_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.branch
    ADD CONSTRAINT branch_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: branch branch_owner_id_project_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.branch
    ADD CONSTRAINT branch_owner_id_project_id_fkey FOREIGN KEY (owner_id, project_id) REFERENCES lullomi.project(owner_id, id);


--
-- Name: branch branch_owner_id_project_id_parent_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.branch
    ADD CONSTRAINT branch_owner_id_project_id_parent_id_fkey FOREIGN KEY (owner_id, project_id, parent_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: branch branch_owner_id_project_id_parent_id_fork_revision_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.branch
    ADD CONSTRAINT branch_owner_id_project_id_parent_id_fork_revision_id_fkey FOREIGN KEY (owner_id, project_id, parent_id, fork_revision_id) REFERENCES lullomi.revision(owner_id, project_id, branch_id, id);


--
-- Name: branch branch_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.branch
    ADD CONSTRAINT branch_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: chapter chapter_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.chapter
    ADD CONSTRAINT chapter_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: chapter chapter_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.chapter
    ADD CONSTRAINT chapter_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: chapter_handoff chapter_handoff_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.chapter_handoff
    ADD CONSTRAINT chapter_handoff_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: chapter_handoff chapter_handoff_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.chapter_handoff
    ADD CONSTRAINT chapter_handoff_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: chapter_handoff chapter_handoff_owner_id_project_id_branch_id_chapter_id_r_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.chapter_handoff
    ADD CONSTRAINT chapter_handoff_owner_id_project_id_branch_id_chapter_id_r_fkey FOREIGN KEY (owner_id, project_id, branch_id, chapter_id, revision_id) REFERENCES lullomi.revision(owner_id, project_id, branch_id, chapter_id, id);


--
-- Name: chapter_handoff chapter_handoff_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.chapter_handoff
    ADD CONSTRAINT chapter_handoff_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: chapter_handoff chapter_handoff_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.chapter_handoff
    ADD CONSTRAINT chapter_handoff_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: chapter_head chapter_head_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.chapter_head
    ADD CONSTRAINT chapter_head_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: chapter_head chapter_head_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.chapter_head
    ADD CONSTRAINT chapter_head_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: chapter_head chapter_head_owner_id_project_id_branch_id_chapter_id_draf_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.chapter_head
    ADD CONSTRAINT chapter_head_owner_id_project_id_branch_id_chapter_id_draf_fkey FOREIGN KEY (owner_id, project_id, branch_id, chapter_id, draft_id) REFERENCES lullomi.revision(owner_id, project_id, branch_id, chapter_id, id);


--
-- Name: chapter_head chapter_head_owner_id_project_id_branch_id_chapter_id_fina_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.chapter_head
    ADD CONSTRAINT chapter_head_owner_id_project_id_branch_id_chapter_id_fina_fkey FOREIGN KEY (owner_id, project_id, branch_id, chapter_id, final_id) REFERENCES lullomi.revision(owner_id, project_id, branch_id, chapter_id, id);


--
-- Name: chapter_head chapter_head_owner_id_project_id_branch_id_chapter_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.chapter_head
    ADD CONSTRAINT chapter_head_owner_id_project_id_branch_id_chapter_id_fkey FOREIGN KEY (owner_id, project_id, branch_id, chapter_id) REFERENCES lullomi.chapter(owner_id, project_id, branch_id, id);


--
-- Name: chapter_head chapter_head_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.chapter_head
    ADD CONSTRAINT chapter_head_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: chapter_head chapter_head_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.chapter_head
    ADD CONSTRAINT chapter_head_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: chapter chapter_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.chapter
    ADD CONSTRAINT chapter_id_fkey FOREIGN KEY (id) REFERENCES lullomi.chapter_head(chapter_id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: chapter_operation chapter_operation_actor_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.chapter_operation
    ADD CONSTRAINT chapter_operation_actor_id_fkey FOREIGN KEY (actor_id) REFERENCES lullomi.account(id);


--
-- Name: chapter_operation chapter_operation_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.chapter_operation
    ADD CONSTRAINT chapter_operation_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: chapter_operation chapter_operation_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.chapter_operation
    ADD CONSTRAINT chapter_operation_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: chapter_operation chapter_operation_owner_id_project_id_branch_id_after_snap_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.chapter_operation
    ADD CONSTRAINT chapter_operation_owner_id_project_id_branch_id_after_snap_fkey FOREIGN KEY (owner_id, project_id, branch_id, after_snapshot_id) REFERENCES lullomi.snapshot(owner_id, project_id, branch_id, id);


--
-- Name: chapter_operation chapter_operation_owner_id_project_id_branch_id_before_sna_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.chapter_operation
    ADD CONSTRAINT chapter_operation_owner_id_project_id_branch_id_before_sna_fkey FOREIGN KEY (owner_id, project_id, branch_id, before_snapshot_id) REFERENCES lullomi.snapshot(owner_id, project_id, branch_id, id);


--
-- Name: chapter_operation chapter_operation_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.chapter_operation
    ADD CONSTRAINT chapter_operation_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: chapter_operation chapter_operation_owner_id_project_id_branch_id_inverse_of_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.chapter_operation
    ADD CONSTRAINT chapter_operation_owner_id_project_id_branch_id_inverse_of_fkey FOREIGN KEY (owner_id, project_id, branch_id, inverse_of) REFERENCES lullomi.chapter_operation(owner_id, project_id, branch_id, id);


--
-- Name: chapter_operation chapter_operation_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.chapter_operation
    ADD CONSTRAINT chapter_operation_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: chapter chapter_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.chapter
    ADD CONSTRAINT chapter_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: chapter chapter_owner_id_project_id_branch_id_volume_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.chapter
    ADD CONSTRAINT chapter_owner_id_project_id_branch_id_volume_id_fkey FOREIGN KEY (owner_id, project_id, branch_id, volume_id) REFERENCES lullomi.volume(owner_id, project_id, branch_id, id);


--
-- Name: chapter chapter_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.chapter
    ADD CONSTRAINT chapter_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: data_policy data_policy_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.data_policy
    ADD CONSTRAINT data_policy_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: data_policy data_policy_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.data_policy
    ADD CONSTRAINT data_policy_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: data_policy data_policy_owner_id_project_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.data_policy
    ADD CONSTRAINT data_policy_owner_id_project_id_fkey FOREIGN KEY (owner_id, project_id) REFERENCES lullomi.project(owner_id, id);


--
-- Name: data_policy data_policy_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.data_policy
    ADD CONSTRAINT data_policy_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: deletion_request deletion_request_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.deletion_request
    ADD CONSTRAINT deletion_request_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: deletion_request deletion_request_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.deletion_request
    ADD CONSTRAINT deletion_request_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: deletion_request deletion_request_owner_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.deletion_request
    ADD CONSTRAINT deletion_request_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES lullomi.account(id);


--
-- Name: deletion_request deletion_request_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.deletion_request
    ADD CONSTRAINT deletion_request_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: dependency dependency_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.dependency
    ADD CONSTRAINT dependency_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: dependency dependency_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.dependency
    ADD CONSTRAINT dependency_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: dependency dependency_owner_id_project_id_branch_id_derived_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.dependency
    ADD CONSTRAINT dependency_owner_id_project_id_branch_id_derived_id_fkey FOREIGN KEY (owner_id, project_id, branch_id, derived_id) REFERENCES lullomi.derived_record(owner_id, project_id, branch_id, id);


--
-- Name: dependency dependency_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.dependency
    ADD CONSTRAINT dependency_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: dependency dependency_owner_id_project_id_branch_id_source_version_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.dependency
    ADD CONSTRAINT dependency_owner_id_project_id_branch_id_source_version_fkey FOREIGN KEY (owner_id, project_id, branch_id, source_version) REFERENCES lullomi.revision(owner_id, project_id, branch_id, id);


--
-- Name: dependency dependency_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.dependency
    ADD CONSTRAINT dependency_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: derived_record derived_record_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.derived_record
    ADD CONSTRAINT derived_record_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: derived_record derived_record_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.derived_record
    ADD CONSTRAINT derived_record_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: derived_record derived_record_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.derived_record
    ADD CONSTRAINT derived_record_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: derived_record derived_record_owner_id_project_id_branch_id_revision_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.derived_record
    ADD CONSTRAINT derived_record_owner_id_project_id_branch_id_revision_id_fkey FOREIGN KEY (owner_id, project_id, branch_id, revision_id) REFERENCES lullomi.revision(owner_id, project_id, branch_id, id);


--
-- Name: derived_record derived_record_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.derived_record
    ADD CONSTRAINT derived_record_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: device_session device_session_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.device_session
    ADD CONSTRAINT device_session_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: device_session device_session_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.device_session
    ADD CONSTRAINT device_session_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: device_session device_session_owner_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.device_session
    ADD CONSTRAINT device_session_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES lullomi.account(id);


--
-- Name: device_session device_session_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.device_session
    ADD CONSTRAINT device_session_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: entity entity_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.entity
    ADD CONSTRAINT entity_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: entity entity_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.entity
    ADD CONSTRAINT entity_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: entity entity_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.entity
    ADD CONSTRAINT entity_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: entity entity_owner_id_project_id_branch_id_world_id_type_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.entity
    ADD CONSTRAINT entity_owner_id_project_id_branch_id_world_id_type_id_fkey FOREIGN KEY (owner_id, project_id, branch_id, world_id, type_id) REFERENCES lullomi.entity_type(owner_id, project_id, branch_id, world_id, id);


--
-- Name: entity_state entity_state_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.entity_state
    ADD CONSTRAINT entity_state_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: entity_state entity_state_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.entity_state
    ADD CONSTRAINT entity_state_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: entity_state entity_state_owner_id_project_id_branch_id_entity_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.entity_state
    ADD CONSTRAINT entity_state_owner_id_project_id_branch_id_entity_id_fkey FOREIGN KEY (owner_id, project_id, branch_id, entity_id) REFERENCES lullomi.entity(owner_id, project_id, branch_id, id);


--
-- Name: entity_state entity_state_owner_id_project_id_branch_id_event_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.entity_state
    ADD CONSTRAINT entity_state_owner_id_project_id_branch_id_event_id_fkey FOREIGN KEY (owner_id, project_id, branch_id, event_id) REFERENCES lullomi.story_event(owner_id, project_id, branch_id, id);


--
-- Name: entity_state entity_state_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.entity_state
    ADD CONSTRAINT entity_state_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: entity_state entity_state_owner_id_project_id_branch_id_source_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.entity_state
    ADD CONSTRAINT entity_state_owner_id_project_id_branch_id_source_id_fkey FOREIGN KEY (owner_id, project_id, branch_id, source_id) REFERENCES lullomi.fact_source(owner_id, project_id, branch_id, id);


--
-- Name: entity_state entity_state_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.entity_state
    ADD CONSTRAINT entity_state_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: entity_type entity_type_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.entity_type
    ADD CONSTRAINT entity_type_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: entity_type entity_type_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.entity_type
    ADD CONSTRAINT entity_type_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: entity_type entity_type_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.entity_type
    ADD CONSTRAINT entity_type_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: entity_type entity_type_owner_id_project_id_branch_id_world_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.entity_type
    ADD CONSTRAINT entity_type_owner_id_project_id_branch_id_world_id_fkey FOREIGN KEY (owner_id, project_id, branch_id, world_id) REFERENCES lullomi.world(owner_id, project_id, branch_id, id);


--
-- Name: entity_type entity_type_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.entity_type
    ADD CONSTRAINT entity_type_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: entity entity_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.entity
    ADD CONSTRAINT entity_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: export_job export_job_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.export_job
    ADD CONSTRAINT export_job_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: export_job export_job_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.export_job
    ADD CONSTRAINT export_job_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: export_job export_job_owner_id_file_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.export_job
    ADD CONSTRAINT export_job_owner_id_file_id_fkey FOREIGN KEY (owner_id, file_id) REFERENCES lullomi.file_object(owner_id, id);


--
-- Name: export_job export_job_owner_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.export_job
    ADD CONSTRAINT export_job_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES lullomi.account(id);


--
-- Name: export_job export_job_owner_id_manifest_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.export_job
    ADD CONSTRAINT export_job_owner_id_manifest_id_fkey FOREIGN KEY (owner_id, manifest_id) REFERENCES lullomi.backup_manifest(owner_id, id);


--
-- Name: export_job export_job_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.export_job
    ADD CONSTRAINT export_job_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: fact fact_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.fact
    ADD CONSTRAINT fact_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: fact fact_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.fact
    ADD CONSTRAINT fact_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: fact fact_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.fact
    ADD CONSTRAINT fact_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: fact_source fact_source_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.fact_source
    ADD CONSTRAINT fact_source_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: fact_source fact_source_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.fact_source
    ADD CONSTRAINT fact_source_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: fact_source fact_source_owner_id_project_id_branch_id_chapter_id_revis_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.fact_source
    ADD CONSTRAINT fact_source_owner_id_project_id_branch_id_chapter_id_revis_fkey FOREIGN KEY (owner_id, project_id, branch_id, chapter_id, revision_id) REFERENCES lullomi.revision(owner_id, project_id, branch_id, chapter_id, id);


--
-- Name: fact_source fact_source_owner_id_project_id_branch_id_fact_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.fact_source
    ADD CONSTRAINT fact_source_owner_id_project_id_branch_id_fact_id_fkey FOREIGN KEY (owner_id, project_id, branch_id, fact_id) REFERENCES lullomi.fact(owner_id, project_id, branch_id, id);


--
-- Name: fact_source fact_source_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.fact_source
    ADD CONSTRAINT fact_source_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: fact_source fact_source_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.fact_source
    ADD CONSTRAINT fact_source_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: fact fact_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.fact
    ADD CONSTRAINT fact_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: file_object file_object_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.file_object
    ADD CONSTRAINT file_object_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: file_object file_object_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.file_object
    ADD CONSTRAINT file_object_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: file_object file_object_owner_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.file_object
    ADD CONSTRAINT file_object_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES lullomi.account(id);


--
-- Name: file_object file_object_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.file_object
    ADD CONSTRAINT file_object_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: finalization finalization_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.finalization
    ADD CONSTRAINT finalization_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: finalization finalization_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.finalization
    ADD CONSTRAINT finalization_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: finalization finalization_owner_id_project_id_branch_id_chapter_id_revi_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.finalization
    ADD CONSTRAINT finalization_owner_id_project_id_branch_id_chapter_id_revi_fkey FOREIGN KEY (owner_id, project_id, branch_id, chapter_id, revision_id) REFERENCES lullomi.revision(owner_id, project_id, branch_id, chapter_id, id);


--
-- Name: finalization finalization_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.finalization
    ADD CONSTRAINT finalization_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: finalization finalization_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.finalization
    ADD CONSTRAINT finalization_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: agent_definition fk_agent_current; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.agent_definition
    ADD CONSTRAINT fk_agent_current FOREIGN KEY (current_version_id) REFERENCES lullomi.agent_version(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: agent_version fk_agent_definition; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.agent_version
    ADD CONSTRAINT fk_agent_definition FOREIGN KEY (owner_id, definition_id) REFERENCES lullomi.agent_definition(owner_id, id);


--
-- Name: flow_binding flow_binding_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.flow_binding
    ADD CONSTRAINT flow_binding_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: flow_binding flow_binding_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.flow_binding
    ADD CONSTRAINT flow_binding_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: flow_binding flow_binding_owner_id_agent_version_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.flow_binding
    ADD CONSTRAINT flow_binding_owner_id_agent_version_id_fkey FOREIGN KEY (owner_id, agent_version_id) REFERENCES lullomi.agent_version(owner_id, id);


--
-- Name: flow_binding flow_binding_owner_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.flow_binding
    ADD CONSTRAINT flow_binding_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES lullomi.account(id);


--
-- Name: flow_binding flow_binding_owner_id_flow_version_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.flow_binding
    ADD CONSTRAINT flow_binding_owner_id_flow_version_id_fkey FOREIGN KEY (owner_id, flow_version_id) REFERENCES lullomi.flow_version(owner_id, id);


--
-- Name: flow_binding flow_binding_owner_id_model_profile_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.flow_binding
    ADD CONSTRAINT flow_binding_owner_id_model_profile_id_fkey FOREIGN KEY (owner_id, model_profile_id) REFERENCES lullomi.model_profile(owner_id, id);


--
-- Name: flow_binding flow_binding_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.flow_binding
    ADD CONSTRAINT flow_binding_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: flow_version flow_version_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.flow_version
    ADD CONSTRAINT flow_version_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: flow_version flow_version_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.flow_version
    ADD CONSTRAINT flow_version_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: flow_version flow_version_owner_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.flow_version
    ADD CONSTRAINT flow_version_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES lullomi.account(id);


--
-- Name: flow_version flow_version_owner_id_project_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.flow_version
    ADD CONSTRAINT flow_version_owner_id_project_id_fkey FOREIGN KEY (owner_id, project_id) REFERENCES lullomi.project(owner_id, id);


--
-- Name: flow_version flow_version_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.flow_version
    ADD CONSTRAINT flow_version_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: foreshadow foreshadow_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.foreshadow
    ADD CONSTRAINT foreshadow_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: foreshadow foreshadow_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.foreshadow
    ADD CONSTRAINT foreshadow_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: foreshadow_event foreshadow_event_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.foreshadow_event
    ADD CONSTRAINT foreshadow_event_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: foreshadow_event foreshadow_event_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.foreshadow_event
    ADD CONSTRAINT foreshadow_event_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: foreshadow_event foreshadow_event_owner_id_project_id_branch_id_chapter_id__fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.foreshadow_event
    ADD CONSTRAINT foreshadow_event_owner_id_project_id_branch_id_chapter_id__fkey FOREIGN KEY (owner_id, project_id, branch_id, chapter_id, revision_id) REFERENCES lullomi.revision(owner_id, project_id, branch_id, chapter_id, id);


--
-- Name: foreshadow_event foreshadow_event_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.foreshadow_event
    ADD CONSTRAINT foreshadow_event_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: foreshadow_event foreshadow_event_owner_id_project_id_branch_id_foreshadow__fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.foreshadow_event
    ADD CONSTRAINT foreshadow_event_owner_id_project_id_branch_id_foreshadow__fkey FOREIGN KEY (owner_id, project_id, branch_id, foreshadow_id) REFERENCES lullomi.foreshadow(owner_id, project_id, branch_id, id);


--
-- Name: foreshadow_event foreshadow_event_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.foreshadow_event
    ADD CONSTRAINT foreshadow_event_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: foreshadow foreshadow_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.foreshadow
    ADD CONSTRAINT foreshadow_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: foreshadow foreshadow_owner_id_project_id_branch_id_planned_chapter_i_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.foreshadow
    ADD CONSTRAINT foreshadow_owner_id_project_id_branch_id_planned_chapter_i_fkey FOREIGN KEY (owner_id, project_id, branch_id, planned_chapter_id) REFERENCES lullomi.chapter(owner_id, project_id, branch_id, id);


--
-- Name: foreshadow foreshadow_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.foreshadow
    ADD CONSTRAINT foreshadow_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: idempotency_record idempotency_record_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.idempotency_record
    ADD CONSTRAINT idempotency_record_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: idempotency_record idempotency_record_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.idempotency_record
    ADD CONSTRAINT idempotency_record_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: idempotency_record idempotency_record_owner_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.idempotency_record
    ADD CONSTRAINT idempotency_record_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES lullomi.account(id);


--
-- Name: idempotency_record idempotency_record_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.idempotency_record
    ADD CONSTRAINT idempotency_record_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: import_job import_job_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.import_job
    ADD CONSTRAINT import_job_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: import_job import_job_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.import_job
    ADD CONSTRAINT import_job_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: import_job import_job_owner_id_file_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.import_job
    ADD CONSTRAINT import_job_owner_id_file_id_fkey FOREIGN KEY (owner_id, file_id) REFERENCES lullomi.file_object(owner_id, id);


--
-- Name: import_job import_job_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.import_job
    ADD CONSTRAINT import_job_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: import_job import_job_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.import_job
    ADD CONSTRAINT import_job_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: invalidation invalidation_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.invalidation
    ADD CONSTRAINT invalidation_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: invalidation invalidation_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.invalidation
    ADD CONSTRAINT invalidation_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: invalidation invalidation_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.invalidation
    ADD CONSTRAINT invalidation_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: invalidation invalidation_owner_id_project_id_branch_id_invalid_version_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.invalidation
    ADD CONSTRAINT invalidation_owner_id_project_id_branch_id_invalid_version_fkey FOREIGN KEY (owner_id, project_id, branch_id, invalid_version) REFERENCES lullomi.revision(owner_id, project_id, branch_id, id);


--
-- Name: invalidation invalidation_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.invalidation
    ADD CONSTRAINT invalidation_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: invite invite_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.invite
    ADD CONSTRAINT invite_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: invite invite_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.invite
    ADD CONSTRAINT invite_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: invite invite_issuer_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.invite
    ADD CONSTRAINT invite_issuer_id_fkey FOREIGN KEY (issuer_id) REFERENCES lullomi.account(id);


--
-- Name: invite invite_redeemed_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.invite
    ADD CONSTRAINT invite_redeemed_by_fkey FOREIGN KEY (redeemed_by) REFERENCES lullomi.account(id);


--
-- Name: invite invite_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.invite
    ADD CONSTRAINT invite_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: knowledge knowledge_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.knowledge
    ADD CONSTRAINT knowledge_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: knowledge knowledge_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.knowledge
    ADD CONSTRAINT knowledge_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: knowledge knowledge_owner_id_project_id_branch_id_character_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.knowledge
    ADD CONSTRAINT knowledge_owner_id_project_id_branch_id_character_id_fkey FOREIGN KEY (owner_id, project_id, branch_id, character_id) REFERENCES lullomi.entity(owner_id, project_id, branch_id, id);


--
-- Name: knowledge knowledge_owner_id_project_id_branch_id_fact_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.knowledge
    ADD CONSTRAINT knowledge_owner_id_project_id_branch_id_fact_id_fkey FOREIGN KEY (owner_id, project_id, branch_id, fact_id) REFERENCES lullomi.fact(owner_id, project_id, branch_id, id);


--
-- Name: knowledge knowledge_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.knowledge
    ADD CONSTRAINT knowledge_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: knowledge knowledge_owner_id_project_id_branch_id_learned_at_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.knowledge
    ADD CONSTRAINT knowledge_owner_id_project_id_branch_id_learned_at_fkey FOREIGN KEY (owner_id, project_id, branch_id, learned_at) REFERENCES lullomi.chapter(owner_id, project_id, branch_id, id);


--
-- Name: knowledge knowledge_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.knowledge
    ADD CONSTRAINT knowledge_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: memory_decision memory_decision_actor_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.memory_decision
    ADD CONSTRAINT memory_decision_actor_id_fkey FOREIGN KEY (actor_id) REFERENCES lullomi.account(id);


--
-- Name: memory_decision memory_decision_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.memory_decision
    ADD CONSTRAINT memory_decision_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: memory_decision memory_decision_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.memory_decision
    ADD CONSTRAINT memory_decision_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: memory_decision memory_decision_owner_id_project_id_branch_id_fact_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.memory_decision
    ADD CONSTRAINT memory_decision_owner_id_project_id_branch_id_fact_id_fkey FOREIGN KEY (owner_id, project_id, branch_id, fact_id) REFERENCES lullomi.fact(owner_id, project_id, branch_id, id);


--
-- Name: memory_decision memory_decision_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.memory_decision
    ADD CONSTRAINT memory_decision_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: memory_decision memory_decision_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.memory_decision
    ADD CONSTRAINT memory_decision_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: memory_policy memory_policy_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.memory_policy
    ADD CONSTRAINT memory_policy_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: memory_policy memory_policy_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.memory_policy
    ADD CONSTRAINT memory_policy_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: memory_policy memory_policy_owner_id_project_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.memory_policy
    ADD CONSTRAINT memory_policy_owner_id_project_id_fkey FOREIGN KEY (owner_id, project_id) REFERENCES lullomi.project(owner_id, id);


--
-- Name: memory_policy memory_policy_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.memory_policy
    ADD CONSTRAINT memory_policy_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: model_call model_call_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.model_call
    ADD CONSTRAINT model_call_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: model_call model_call_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.model_call
    ADD CONSTRAINT model_call_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: model_call model_call_owner_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.model_call
    ADD CONSTRAINT model_call_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES lullomi.account(id);


--
-- Name: model_call model_call_owner_id_model_profile_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.model_call
    ADD CONSTRAINT model_call_owner_id_model_profile_id_fkey FOREIGN KEY (owner_id, model_profile_id) REFERENCES lullomi.model_profile(owner_id, id);


--
-- Name: model_call model_call_owner_id_node_run_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.model_call
    ADD CONSTRAINT model_call_owner_id_node_run_id_fkey FOREIGN KEY (owner_id, node_run_id) REFERENCES lullomi.node_run(owner_id, id);


--
-- Name: model_call model_call_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.model_call
    ADD CONSTRAINT model_call_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: model_connection model_connection_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.model_connection
    ADD CONSTRAINT model_connection_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: model_connection model_connection_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.model_connection
    ADD CONSTRAINT model_connection_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: model_connection model_connection_owner_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.model_connection
    ADD CONSTRAINT model_connection_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES lullomi.account(id);


--
-- Name: model_connection model_connection_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.model_connection
    ADD CONSTRAINT model_connection_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: model_grant model_grant_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.model_grant
    ADD CONSTRAINT model_grant_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: model_grant model_grant_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.model_grant
    ADD CONSTRAINT model_grant_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: model_grant model_grant_owner_id_model_profile_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.model_grant
    ADD CONSTRAINT model_grant_owner_id_model_profile_id_fkey FOREIGN KEY (owner_id, model_profile_id) REFERENCES lullomi.model_profile(owner_id, id);


--
-- Name: model_grant model_grant_owner_id_project_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.model_grant
    ADD CONSTRAINT model_grant_owner_id_project_id_fkey FOREIGN KEY (owner_id, project_id) REFERENCES lullomi.project(owner_id, id);


--
-- Name: model_grant model_grant_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.model_grant
    ADD CONSTRAINT model_grant_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: model_profile model_profile_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.model_profile
    ADD CONSTRAINT model_profile_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: model_profile model_profile_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.model_profile
    ADD CONSTRAINT model_profile_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: model_profile model_profile_owner_id_connection_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.model_profile
    ADD CONSTRAINT model_profile_owner_id_connection_id_fkey FOREIGN KEY (owner_id, connection_id) REFERENCES lullomi.model_connection(owner_id, id);


--
-- Name: model_profile model_profile_owner_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.model_profile
    ADD CONSTRAINT model_profile_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES lullomi.account(id);


--
-- Name: model_profile model_profile_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.model_profile
    ADD CONSTRAINT model_profile_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: module_permission module_permission_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.module_permission
    ADD CONSTRAINT module_permission_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: module_permission module_permission_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.module_permission
    ADD CONSTRAINT module_permission_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: module_permission module_permission_owner_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.module_permission
    ADD CONSTRAINT module_permission_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES lullomi.account(id);


--
-- Name: module_permission module_permission_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.module_permission
    ADD CONSTRAINT module_permission_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: node_run node_run_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.node_run
    ADD CONSTRAINT node_run_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: node_run node_run_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.node_run
    ADD CONSTRAINT node_run_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: node_run node_run_owner_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.node_run
    ADD CONSTRAINT node_run_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES lullomi.account(id);


--
-- Name: node_run node_run_owner_id_task_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.node_run
    ADD CONSTRAINT node_run_owner_id_task_id_fkey FOREIGN KEY (owner_id, task_id) REFERENCES lullomi.task(owner_id, id);


--
-- Name: node_run node_run_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.node_run
    ADD CONSTRAINT node_run_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: notification notification_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.notification
    ADD CONSTRAINT notification_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: notification notification_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.notification
    ADD CONSTRAINT notification_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: notification notification_owner_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.notification
    ADD CONSTRAINT notification_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES lullomi.account(id);


--
-- Name: notification notification_owner_id_task_id_event_seq_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.notification
    ADD CONSTRAINT notification_owner_id_task_id_event_seq_fkey FOREIGN KEY (owner_id, task_id, event_seq) REFERENCES lullomi.task_event(owner_id, task_id, seq);


--
-- Name: notification notification_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.notification
    ADD CONSTRAINT notification_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: offline_chapter offline_chapter_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.offline_chapter
    ADD CONSTRAINT offline_chapter_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: offline_chapter offline_chapter_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.offline_chapter
    ADD CONSTRAINT offline_chapter_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: offline_chapter offline_chapter_owner_id_project_id_branch_id_chapter_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.offline_chapter
    ADD CONSTRAINT offline_chapter_owner_id_project_id_branch_id_chapter_id_fkey FOREIGN KEY (owner_id, project_id, branch_id, chapter_id) REFERENCES lullomi.chapter(owner_id, project_id, branch_id, id);


--
-- Name: offline_chapter offline_chapter_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.offline_chapter
    ADD CONSTRAINT offline_chapter_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: offline_chapter offline_chapter_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.offline_chapter
    ADD CONSTRAINT offline_chapter_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: outbox outbox_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.outbox
    ADD CONSTRAINT outbox_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: outbox outbox_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.outbox
    ADD CONSTRAINT outbox_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: outbox outbox_owner_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.outbox
    ADD CONSTRAINT outbox_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES lullomi.account(id);


--
-- Name: outbox outbox_owner_id_task_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.outbox
    ADD CONSTRAINT outbox_owner_id_task_id_fkey FOREIGN KEY (owner_id, task_id) REFERENCES lullomi.task(owner_id, id);


--
-- Name: outbox outbox_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.outbox
    ADD CONSTRAINT outbox_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: outline_node outline_node_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.outline_node
    ADD CONSTRAINT outline_node_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: outline_node outline_node_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.outline_node
    ADD CONSTRAINT outline_node_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: outline_node outline_node_owner_id_project_id_branch_id_chapter_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.outline_node
    ADD CONSTRAINT outline_node_owner_id_project_id_branch_id_chapter_id_fkey FOREIGN KEY (owner_id, project_id, branch_id, chapter_id) REFERENCES lullomi.chapter(owner_id, project_id, branch_id, id);


--
-- Name: outline_node outline_node_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.outline_node
    ADD CONSTRAINT outline_node_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: outline_node outline_node_owner_id_project_id_branch_id_parent_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.outline_node
    ADD CONSTRAINT outline_node_owner_id_project_id_branch_id_parent_id_fkey FOREIGN KEY (owner_id, project_id, branch_id, parent_id) REFERENCES lullomi.outline_node(owner_id, project_id, branch_id, id);


--
-- Name: outline_node outline_node_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.outline_node
    ADD CONSTRAINT outline_node_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: paragraph_map paragraph_map_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.paragraph_map
    ADD CONSTRAINT paragraph_map_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: paragraph_map paragraph_map_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.paragraph_map
    ADD CONSTRAINT paragraph_map_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: paragraph_map paragraph_map_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.paragraph_map
    ADD CONSTRAINT paragraph_map_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: paragraph_map paragraph_map_owner_id_project_id_branch_id_new_revision_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.paragraph_map
    ADD CONSTRAINT paragraph_map_owner_id_project_id_branch_id_new_revision_fkey FOREIGN KEY (owner_id, project_id, branch_id, new_revision) REFERENCES lullomi.revision(owner_id, project_id, branch_id, id);


--
-- Name: paragraph_map paragraph_map_owner_id_project_id_branch_id_old_revision_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.paragraph_map
    ADD CONSTRAINT paragraph_map_owner_id_project_id_branch_id_old_revision_fkey FOREIGN KEY (owner_id, project_id, branch_id, old_revision) REFERENCES lullomi.revision(owner_id, project_id, branch_id, id);


--
-- Name: paragraph_map paragraph_map_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.paragraph_map
    ADD CONSTRAINT paragraph_map_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: planning_item planning_item_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.planning_item
    ADD CONSTRAINT planning_item_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: planning_item planning_item_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.planning_item
    ADD CONSTRAINT planning_item_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: planning_item planning_item_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.planning_item
    ADD CONSTRAINT planning_item_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: planning_item planning_item_owner_id_project_id_branch_id_outline_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.planning_item
    ADD CONSTRAINT planning_item_owner_id_project_id_branch_id_outline_id_fkey FOREIGN KEY (owner_id, project_id, branch_id, outline_id) REFERENCES lullomi.outline_node(owner_id, project_id, branch_id, id);


--
-- Name: planning_item planning_item_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.planning_item
    ADD CONSTRAINT planning_item_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: plotline plotline_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.plotline
    ADD CONSTRAINT plotline_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: plotline plotline_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.plotline
    ADD CONSTRAINT plotline_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: plotline_link plotline_link_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.plotline_link
    ADD CONSTRAINT plotline_link_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: plotline_link plotline_link_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.plotline_link
    ADD CONSTRAINT plotline_link_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: plotline_link plotline_link_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.plotline_link
    ADD CONSTRAINT plotline_link_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: plotline_link plotline_link_owner_id_project_id_branch_id_outline_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.plotline_link
    ADD CONSTRAINT plotline_link_owner_id_project_id_branch_id_outline_id_fkey FOREIGN KEY (owner_id, project_id, branch_id, outline_id) REFERENCES lullomi.outline_node(owner_id, project_id, branch_id, id);


--
-- Name: plotline_link plotline_link_owner_id_project_id_branch_id_plotline_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.plotline_link
    ADD CONSTRAINT plotline_link_owner_id_project_id_branch_id_plotline_id_fkey FOREIGN KEY (owner_id, project_id, branch_id, plotline_id) REFERENCES lullomi.plotline(owner_id, project_id, branch_id, id);


--
-- Name: plotline_link plotline_link_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.plotline_link
    ADD CONSTRAINT plotline_link_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: plotline plotline_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.plotline
    ADD CONSTRAINT plotline_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: plotline plotline_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.plotline
    ADD CONSTRAINT plotline_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: project project_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.project
    ADD CONSTRAINT project_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: project project_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.project
    ADD CONSTRAINT project_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: project_override project_override_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.project_override
    ADD CONSTRAINT project_override_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: project_override project_override_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.project_override
    ADD CONSTRAINT project_override_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: project_override project_override_owner_id_project_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.project_override
    ADD CONSTRAINT project_override_owner_id_project_id_fkey FOREIGN KEY (owner_id, project_id) REFERENCES lullomi.project(owner_id, id);


--
-- Name: project_override project_override_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.project_override
    ADD CONSTRAINT project_override_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: project project_owner_id_cover_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.project
    ADD CONSTRAINT project_owner_id_cover_id_fkey FOREIGN KEY (owner_id, cover_id) REFERENCES lullomi.file_object(owner_id, id);


--
-- Name: project project_owner_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.project
    ADD CONSTRAINT project_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES lullomi.account(id);


--
-- Name: project project_owner_id_id_main_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.project
    ADD CONSTRAINT project_owner_id_id_main_branch_id_fkey FOREIGN KEY (owner_id, id, main_branch_id) REFERENCES lullomi.branch(owner_id, project_id, id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: project project_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.project
    ADD CONSTRAINT project_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: protected_range protected_range_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.protected_range
    ADD CONSTRAINT protected_range_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: protected_range protected_range_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.protected_range
    ADD CONSTRAINT protected_range_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: protected_range protected_range_owner_id_project_id_branch_id_chapter_id_r_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.protected_range
    ADD CONSTRAINT protected_range_owner_id_project_id_branch_id_chapter_id_r_fkey FOREIGN KEY (owner_id, project_id, branch_id, chapter_id, revision_id) REFERENCES lullomi.revision(owner_id, project_id, branch_id, chapter_id, id);


--
-- Name: protected_range protected_range_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.protected_range
    ADD CONSTRAINT protected_range_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: protected_range protected_range_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.protected_range
    ADD CONSTRAINT protected_range_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: public_resource public_resource_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.public_resource
    ADD CONSTRAINT public_resource_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: public_resource public_resource_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.public_resource
    ADD CONSTRAINT public_resource_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: public_resource public_resource_submission_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.public_resource
    ADD CONSTRAINT public_resource_submission_id_fkey FOREIGN KEY (submission_id) REFERENCES lullomi.submission(id);


--
-- Name: public_resource public_resource_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.public_resource
    ADD CONSTRAINT public_resource_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: question_scope question_scope_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.question_scope
    ADD CONSTRAINT question_scope_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: question_scope question_scope_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.question_scope
    ADD CONSTRAINT question_scope_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: question_scope question_scope_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.question_scope
    ADD CONSTRAINT question_scope_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: question_scope question_scope_owner_id_project_id_branch_id_task_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.question_scope
    ADD CONSTRAINT question_scope_owner_id_project_id_branch_id_task_id_fkey FOREIGN KEY (owner_id, project_id, branch_id, task_id) REFERENCES lullomi.task(owner_id, project_id, branch_id, id);


--
-- Name: question_scope question_scope_owner_id_project_id_branch_id_through_chapt_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.question_scope
    ADD CONSTRAINT question_scope_owner_id_project_id_branch_id_through_chapt_fkey FOREIGN KEY (owner_id, project_id, branch_id, through_chapter_id) REFERENCES lullomi.chapter(owner_id, project_id, branch_id, id);


--
-- Name: question_scope question_scope_owner_id_project_id_branch_id_viewpoint_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.question_scope
    ADD CONSTRAINT question_scope_owner_id_project_id_branch_id_viewpoint_id_fkey FOREIGN KEY (owner_id, project_id, branch_id, viewpoint_id) REFERENCES lullomi.entity(owner_id, project_id, branch_id, id);


--
-- Name: question_scope question_scope_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.question_scope
    ADD CONSTRAINT question_scope_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: rate_limit_bucket rate_limit_bucket_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.rate_limit_bucket
    ADD CONSTRAINT rate_limit_bucket_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: rate_limit_bucket rate_limit_bucket_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.rate_limit_bucket
    ADD CONSTRAINT rate_limit_bucket_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: rate_limit_bucket rate_limit_bucket_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.rate_limit_bucket
    ADD CONSTRAINT rate_limit_bucket_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: relation relation_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.relation
    ADD CONSTRAINT relation_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: relation relation_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.relation
    ADD CONSTRAINT relation_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: relation relation_owner_id_project_id_branch_id_event_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.relation
    ADD CONSTRAINT relation_owner_id_project_id_branch_id_event_id_fkey FOREIGN KEY (owner_id, project_id, branch_id, event_id) REFERENCES lullomi.story_event(owner_id, project_id, branch_id, id);


--
-- Name: relation relation_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.relation
    ADD CONSTRAINT relation_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: relation relation_owner_id_project_id_branch_id_object_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.relation
    ADD CONSTRAINT relation_owner_id_project_id_branch_id_object_id_fkey FOREIGN KEY (owner_id, project_id, branch_id, object_id) REFERENCES lullomi.entity(owner_id, project_id, branch_id, id);


--
-- Name: relation relation_owner_id_project_id_branch_id_source_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.relation
    ADD CONSTRAINT relation_owner_id_project_id_branch_id_source_id_fkey FOREIGN KEY (owner_id, project_id, branch_id, source_id) REFERENCES lullomi.fact_source(owner_id, project_id, branch_id, id);


--
-- Name: relation relation_owner_id_project_id_branch_id_subject_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.relation
    ADD CONSTRAINT relation_owner_id_project_id_branch_id_subject_id_fkey FOREIGN KEY (owner_id, project_id, branch_id, subject_id) REFERENCES lullomi.entity(owner_id, project_id, branch_id, id);


--
-- Name: relation relation_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.relation
    ADD CONSTRAINT relation_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: release_record release_record_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.release_record
    ADD CONSTRAINT release_record_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: release_record release_record_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.release_record
    ADD CONSTRAINT release_record_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: release_record release_record_owner_id_project_id_branch_id_chapter_id_re_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.release_record
    ADD CONSTRAINT release_record_owner_id_project_id_branch_id_chapter_id_re_fkey FOREIGN KEY (owner_id, project_id, branch_id, chapter_id, revision_id) REFERENCES lullomi.revision(owner_id, project_id, branch_id, chapter_id, id);


--
-- Name: release_record release_record_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.release_record
    ADD CONSTRAINT release_record_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: release_record release_record_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.release_record
    ADD CONSTRAINT release_record_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: release_slot release_slot_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.release_slot
    ADD CONSTRAINT release_slot_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: release_slot release_slot_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.release_slot
    ADD CONSTRAINT release_slot_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: release_slot release_slot_owner_id_project_id_branch_id_chapter_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.release_slot
    ADD CONSTRAINT release_slot_owner_id_project_id_branch_id_chapter_id_fkey FOREIGN KEY (owner_id, project_id, branch_id, chapter_id) REFERENCES lullomi.chapter(owner_id, project_id, branch_id, id);


--
-- Name: release_slot release_slot_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.release_slot
    ADD CONSTRAINT release_slot_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: release_slot release_slot_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.release_slot
    ADD CONSTRAINT release_slot_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: resource_grant resource_grant_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.resource_grant
    ADD CONSTRAINT resource_grant_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: resource_grant resource_grant_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.resource_grant
    ADD CONSTRAINT resource_grant_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: resource_grant resource_grant_owner_id_asset_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.resource_grant
    ADD CONSTRAINT resource_grant_owner_id_asset_id_fkey FOREIGN KEY (owner_id, asset_id) REFERENCES lullomi.asset(owner_id, id);


--
-- Name: resource_grant resource_grant_owner_id_project_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.resource_grant
    ADD CONSTRAINT resource_grant_owner_id_project_id_fkey FOREIGN KEY (owner_id, project_id) REFERENCES lullomi.project(owner_id, id);


--
-- Name: resource_grant resource_grant_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.resource_grant
    ADD CONSTRAINT resource_grant_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: resource_reference resource_reference_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.resource_reference
    ADD CONSTRAINT resource_reference_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: resource_reference resource_reference_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.resource_reference
    ADD CONSTRAINT resource_reference_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: resource_reference resource_reference_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.resource_reference
    ADD CONSTRAINT resource_reference_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: resource_reference resource_reference_owner_id_project_id_branch_id_revision__fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.resource_reference
    ADD CONSTRAINT resource_reference_owner_id_project_id_branch_id_revision__fkey FOREIGN KEY (owner_id, project_id, branch_id, revision_id) REFERENCES lullomi.revision(owner_id, project_id, branch_id, id);


--
-- Name: resource_reference resource_reference_owner_id_project_id_grant_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.resource_reference
    ADD CONSTRAINT resource_reference_owner_id_project_id_grant_id_fkey FOREIGN KEY (owner_id, project_id, grant_id) REFERENCES lullomi.resource_grant(owner_id, project_id, id);


--
-- Name: resource_reference resource_reference_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.resource_reference
    ADD CONSTRAINT resource_reference_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: restore_job restore_job_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.restore_job
    ADD CONSTRAINT restore_job_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: restore_job restore_job_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.restore_job
    ADD CONSTRAINT restore_job_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: restore_job restore_job_owner_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.restore_job
    ADD CONSTRAINT restore_job_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES lullomi.account(id);


--
-- Name: restore_job restore_job_owner_id_manifest_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.restore_job
    ADD CONSTRAINT restore_job_owner_id_manifest_id_fkey FOREIGN KEY (owner_id, manifest_id) REFERENCES lullomi.backup_manifest(owner_id, id);


--
-- Name: restore_job restore_job_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.restore_job
    ADD CONSTRAINT restore_job_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: review_issue review_issue_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.review_issue
    ADD CONSTRAINT review_issue_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: review_issue review_issue_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.review_issue
    ADD CONSTRAINT review_issue_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: review_issue review_issue_owner_id_project_id_branch_id_chapter_id_revi_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.review_issue
    ADD CONSTRAINT review_issue_owner_id_project_id_branch_id_chapter_id_revi_fkey FOREIGN KEY (owner_id, project_id, branch_id, chapter_id, revision_id) REFERENCES lullomi.revision(owner_id, project_id, branch_id, chapter_id, id);


--
-- Name: review_issue review_issue_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.review_issue
    ADD CONSTRAINT review_issue_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: review_issue review_issue_owner_id_project_id_branch_id_task_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.review_issue
    ADD CONSTRAINT review_issue_owner_id_project_id_branch_id_task_id_fkey FOREIGN KEY (owner_id, project_id, branch_id, task_id) REFERENCES lullomi.task(owner_id, project_id, branch_id, id);


--
-- Name: review_issue review_issue_owner_id_task_id_node_run_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.review_issue
    ADD CONSTRAINT review_issue_owner_id_task_id_node_run_id_fkey FOREIGN KEY (owner_id, task_id, node_run_id) REFERENCES lullomi.node_run(owner_id, task_id, id);


--
-- Name: review_issue review_issue_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.review_issue
    ADD CONSTRAINT review_issue_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: revision revision_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.revision
    ADD CONSTRAINT revision_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: revision revision_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.revision
    ADD CONSTRAINT revision_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: revision revision_owner_id_project_id_branch_id_chapter_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.revision
    ADD CONSTRAINT revision_owner_id_project_id_branch_id_chapter_id_fkey FOREIGN KEY (owner_id, project_id, branch_id, chapter_id) REFERENCES lullomi.chapter(owner_id, project_id, branch_id, id);


--
-- Name: revision revision_owner_id_project_id_branch_id_chapter_id_parent_i_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.revision
    ADD CONSTRAINT revision_owner_id_project_id_branch_id_chapter_id_parent_i_fkey FOREIGN KEY (owner_id, project_id, branch_id, chapter_id, parent_id) REFERENCES lullomi.revision(owner_id, project_id, branch_id, chapter_id, id);


--
-- Name: revision revision_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.revision
    ADD CONSTRAINT revision_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: revision revision_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.revision
    ADD CONSTRAINT revision_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: site_policy site_policy_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.site_policy
    ADD CONSTRAINT site_policy_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: site_policy site_policy_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.site_policy
    ADD CONSTRAINT site_policy_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: site_policy site_policy_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.site_policy
    ADD CONSTRAINT site_policy_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: skill_grant skill_grant_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.skill_grant
    ADD CONSTRAINT skill_grant_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: skill_grant skill_grant_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.skill_grant
    ADD CONSTRAINT skill_grant_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: skill_grant skill_grant_owner_id_agent_version_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.skill_grant
    ADD CONSTRAINT skill_grant_owner_id_agent_version_id_fkey FOREIGN KEY (owner_id, agent_version_id) REFERENCES lullomi.agent_version(owner_id, id);


--
-- Name: skill_grant skill_grant_owner_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.skill_grant
    ADD CONSTRAINT skill_grant_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES lullomi.account(id);


--
-- Name: skill_grant skill_grant_owner_id_skill_version_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.skill_grant
    ADD CONSTRAINT skill_grant_owner_id_skill_version_id_fkey FOREIGN KEY (owner_id, skill_version_id) REFERENCES lullomi.skill_version(owner_id, id);


--
-- Name: skill_grant skill_grant_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.skill_grant
    ADD CONSTRAINT skill_grant_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: skill_version skill_version_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.skill_version
    ADD CONSTRAINT skill_version_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: skill_version skill_version_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.skill_version
    ADD CONSTRAINT skill_version_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: skill_version skill_version_owner_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.skill_version
    ADD CONSTRAINT skill_version_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES lullomi.account(id);


--
-- Name: skill_version skill_version_owner_id_project_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.skill_version
    ADD CONSTRAINT skill_version_owner_id_project_id_fkey FOREIGN KEY (owner_id, project_id) REFERENCES lullomi.project(owner_id, id);


--
-- Name: skill_version skill_version_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.skill_version
    ADD CONSTRAINT skill_version_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: snapshot snapshot_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.snapshot
    ADD CONSTRAINT snapshot_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: snapshot snapshot_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.snapshot
    ADD CONSTRAINT snapshot_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: snapshot_item snapshot_item_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.snapshot_item
    ADD CONSTRAINT snapshot_item_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: snapshot_item snapshot_item_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.snapshot_item
    ADD CONSTRAINT snapshot_item_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: snapshot_item snapshot_item_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.snapshot_item
    ADD CONSTRAINT snapshot_item_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: snapshot_item snapshot_item_owner_id_project_id_branch_id_object_id_revi_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.snapshot_item
    ADD CONSTRAINT snapshot_item_owner_id_project_id_branch_id_object_id_revi_fkey FOREIGN KEY (owner_id, project_id, branch_id, object_id, revision_id) REFERENCES lullomi.revision(owner_id, project_id, branch_id, chapter_id, id);


--
-- Name: snapshot_item snapshot_item_owner_id_project_id_branch_id_snapshot_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.snapshot_item
    ADD CONSTRAINT snapshot_item_owner_id_project_id_branch_id_snapshot_id_fkey FOREIGN KEY (owner_id, project_id, branch_id, snapshot_id) REFERENCES lullomi.snapshot(owner_id, project_id, branch_id, id);


--
-- Name: snapshot_item snapshot_item_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.snapshot_item
    ADD CONSTRAINT snapshot_item_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: snapshot snapshot_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.snapshot
    ADD CONSTRAINT snapshot_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: snapshot snapshot_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.snapshot
    ADD CONSTRAINT snapshot_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: story_event story_event_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.story_event
    ADD CONSTRAINT story_event_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: story_event story_event_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.story_event
    ADD CONSTRAINT story_event_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: story_event story_event_owner_id_project_id_branch_id_chapter_id_revis_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.story_event
    ADD CONSTRAINT story_event_owner_id_project_id_branch_id_chapter_id_revis_fkey FOREIGN KEY (owner_id, project_id, branch_id, chapter_id, revision_id) REFERENCES lullomi.revision(owner_id, project_id, branch_id, chapter_id, id);


--
-- Name: story_event story_event_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.story_event
    ADD CONSTRAINT story_event_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: story_event story_event_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.story_event
    ADD CONSTRAINT story_event_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: study_chapter study_chapter_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_chapter
    ADD CONSTRAINT study_chapter_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: study_chapter study_chapter_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_chapter
    ADD CONSTRAINT study_chapter_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: study_chapter study_chapter_owner_id_study_id_version_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_chapter
    ADD CONSTRAINT study_chapter_owner_id_study_id_version_id_fkey FOREIGN KEY (owner_id, study_id, version_id) REFERENCES lullomi.study_version(owner_id, study_id, id);


--
-- Name: study_chapter study_chapter_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_chapter
    ADD CONSTRAINT study_chapter_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: study study_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study
    ADD CONSTRAINT study_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: study study_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study
    ADD CONSTRAINT study_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: study_dimension study_dimension_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_dimension
    ADD CONSTRAINT study_dimension_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: study_dimension study_dimension_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_dimension
    ADD CONSTRAINT study_dimension_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: study_dimension study_dimension_owner_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_dimension
    ADD CONSTRAINT study_dimension_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES lullomi.account(id);


--
-- Name: study_dimension study_dimension_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_dimension
    ADD CONSTRAINT study_dimension_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: study_evidence study_evidence_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_evidence
    ADD CONSTRAINT study_evidence_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: study_evidence study_evidence_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_evidence
    ADD CONSTRAINT study_evidence_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: study_evidence study_evidence_owner_id_study_id_version_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_evidence
    ADD CONSTRAINT study_evidence_owner_id_study_id_version_id_fkey FOREIGN KEY (owner_id, study_id, version_id) REFERENCES lullomi.study_version(owner_id, study_id, id);


--
-- Name: study_evidence study_evidence_owner_id_study_id_version_id_run_id_chapter_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_evidence
    ADD CONSTRAINT study_evidence_owner_id_study_id_version_id_run_id_chapter_fkey FOREIGN KEY (owner_id, study_id, version_id, run_id, chapter_key) REFERENCES lullomi.study_selection(owner_id, study_id, version_id, run_id, chapter_key);


--
-- Name: study_evidence study_evidence_owner_id_study_id_version_id_run_id_finding_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_evidence
    ADD CONSTRAINT study_evidence_owner_id_study_id_version_id_run_id_finding_fkey FOREIGN KEY (owner_id, study_id, version_id, run_id, finding_id) REFERENCES lullomi.study_finding(owner_id, study_id, version_id, run_id, id);


--
-- Name: study_evidence study_evidence_run_id_chapter_key_part_no_item_status_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_evidence
    ADD CONSTRAINT study_evidence_run_id_chapter_key_part_no_item_status_fkey FOREIGN KEY (run_id, chapter_key, part_no, item_status) REFERENCES lullomi.study_item(run_id, chapter_key, part_no, status);


--
-- Name: study_evidence study_evidence_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_evidence
    ADD CONSTRAINT study_evidence_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: study_finding study_finding_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_finding
    ADD CONSTRAINT study_finding_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: study_finding study_finding_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_finding
    ADD CONSTRAINT study_finding_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: study_finding study_finding_owner_id_study_id_version_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_finding
    ADD CONSTRAINT study_finding_owner_id_study_id_version_id_fkey FOREIGN KEY (owner_id, study_id, version_id) REFERENCES lullomi.study_version(owner_id, study_id, id);


--
-- Name: study_finding study_finding_owner_id_study_id_version_id_run_id_report_i_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_finding
    ADD CONSTRAINT study_finding_owner_id_study_id_version_id_run_id_report_i_fkey FOREIGN KEY (owner_id, study_id, version_id, run_id, report_id) REFERENCES lullomi.study_report(owner_id, study_id, version_id, run_id, id);


--
-- Name: study_finding study_finding_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_finding
    ADD CONSTRAINT study_finding_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: study_item study_item_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_item
    ADD CONSTRAINT study_item_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: study_item study_item_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_item
    ADD CONSTRAINT study_item_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: study_item study_item_owner_id_study_id_version_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_item
    ADD CONSTRAINT study_item_owner_id_study_id_version_id_fkey FOREIGN KEY (owner_id, study_id, version_id) REFERENCES lullomi.study_version(owner_id, study_id, id);


--
-- Name: study_item study_item_owner_id_study_id_version_id_run_id_chapter_key_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_item
    ADD CONSTRAINT study_item_owner_id_study_id_version_id_run_id_chapter_key_fkey FOREIGN KEY (owner_id, study_id, version_id, run_id, chapter_key) REFERENCES lullomi.study_selection(owner_id, study_id, version_id, run_id, chapter_key);


--
-- Name: study_item study_item_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_item
    ADD CONSTRAINT study_item_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: study study_owner_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study
    ADD CONSTRAINT study_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES lullomi.account(id);


--
-- Name: study_report study_report_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_report
    ADD CONSTRAINT study_report_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: study_report study_report_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_report
    ADD CONSTRAINT study_report_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: study_report study_report_owner_id_study_id_version_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_report
    ADD CONSTRAINT study_report_owner_id_study_id_version_id_fkey FOREIGN KEY (owner_id, study_id, version_id) REFERENCES lullomi.study_version(owner_id, study_id, id);


--
-- Name: study_report study_report_owner_id_study_id_version_id_run_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_report
    ADD CONSTRAINT study_report_owner_id_study_id_version_id_run_id_fkey FOREIGN KEY (owner_id, study_id, version_id, run_id) REFERENCES lullomi.study_run(owner_id, study_id, version_id, id);


--
-- Name: study_report study_report_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_report
    ADD CONSTRAINT study_report_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: study_run study_run_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_run
    ADD CONSTRAINT study_run_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: study_run study_run_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_run
    ADD CONSTRAINT study_run_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: study_run study_run_owner_id_study_id_task_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_run
    ADD CONSTRAINT study_run_owner_id_study_id_task_id_fkey FOREIGN KEY (owner_id, study_id, task_id) REFERENCES lullomi.task(owner_id, study_id, id);


--
-- Name: study_run study_run_owner_id_study_id_version_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_run
    ADD CONSTRAINT study_run_owner_id_study_id_version_id_fkey FOREIGN KEY (owner_id, study_id, version_id) REFERENCES lullomi.study_version(owner_id, study_id, id);


--
-- Name: study_run study_run_owner_id_template_version_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_run
    ADD CONSTRAINT study_run_owner_id_template_version_id_fkey FOREIGN KEY (owner_id, template_version_id) REFERENCES lullomi.study_template(owner_id, id);


--
-- Name: study_run study_run_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_run
    ADD CONSTRAINT study_run_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: study_selection study_selection_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_selection
    ADD CONSTRAINT study_selection_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: study_selection study_selection_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_selection
    ADD CONSTRAINT study_selection_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: study_selection study_selection_owner_id_study_id_version_id_chapter_key_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_selection
    ADD CONSTRAINT study_selection_owner_id_study_id_version_id_chapter_key_fkey FOREIGN KEY (owner_id, study_id, version_id, chapter_key) REFERENCES lullomi.study_chapter(owner_id, study_id, version_id, chapter_key);


--
-- Name: study_selection study_selection_owner_id_study_id_version_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_selection
    ADD CONSTRAINT study_selection_owner_id_study_id_version_id_fkey FOREIGN KEY (owner_id, study_id, version_id) REFERENCES lullomi.study_version(owner_id, study_id, id);


--
-- Name: study_selection study_selection_owner_id_study_id_version_id_run_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_selection
    ADD CONSTRAINT study_selection_owner_id_study_id_version_id_run_id_fkey FOREIGN KEY (owner_id, study_id, version_id, run_id) REFERENCES lullomi.study_run(owner_id, study_id, version_id, id);


--
-- Name: study_selection study_selection_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_selection
    ADD CONSTRAINT study_selection_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: study_template study_template_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_template
    ADD CONSTRAINT study_template_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: study_template study_template_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_template
    ADD CONSTRAINT study_template_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: study_template_item study_template_item_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_template_item
    ADD CONSTRAINT study_template_item_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: study_template_item study_template_item_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_template_item
    ADD CONSTRAINT study_template_item_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: study_template_item study_template_item_owner_id_dimension_version_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_template_item
    ADD CONSTRAINT study_template_item_owner_id_dimension_version_id_fkey FOREIGN KEY (owner_id, dimension_version_id) REFERENCES lullomi.study_dimension(owner_id, id);


--
-- Name: study_template_item study_template_item_owner_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_template_item
    ADD CONSTRAINT study_template_item_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES lullomi.account(id);


--
-- Name: study_template_item study_template_item_owner_id_template_version_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_template_item
    ADD CONSTRAINT study_template_item_owner_id_template_version_id_fkey FOREIGN KEY (owner_id, template_version_id) REFERENCES lullomi.study_template(owner_id, id);


--
-- Name: study_template_item study_template_item_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_template_item
    ADD CONSTRAINT study_template_item_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: study_template study_template_owner_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_template
    ADD CONSTRAINT study_template_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES lullomi.account(id);


--
-- Name: study_template study_template_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_template
    ADD CONSTRAINT study_template_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: study study_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study
    ADD CONSTRAINT study_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: study_version study_version_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_version
    ADD CONSTRAINT study_version_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: study_version study_version_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_version
    ADD CONSTRAINT study_version_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: study_version study_version_owner_id_file_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_version
    ADD CONSTRAINT study_version_owner_id_file_id_fkey FOREIGN KEY (owner_id, file_id) REFERENCES lullomi.file_object(owner_id, id);


--
-- Name: study_version study_version_owner_id_study_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_version
    ADD CONSTRAINT study_version_owner_id_study_id_fkey FOREIGN KEY (owner_id, study_id) REFERENCES lullomi.study(owner_id, id);


--
-- Name: study_version study_version_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.study_version
    ADD CONSTRAINT study_version_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: style_profile style_profile_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.style_profile
    ADD CONSTRAINT style_profile_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: style_profile style_profile_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.style_profile
    ADD CONSTRAINT style_profile_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: style_profile style_profile_owner_id_project_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.style_profile
    ADD CONSTRAINT style_profile_owner_id_project_id_fkey FOREIGN KEY (owner_id, project_id) REFERENCES lullomi.project(owner_id, id);


--
-- Name: style_profile style_profile_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.style_profile
    ADD CONSTRAINT style_profile_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: style_proposal style_proposal_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.style_proposal
    ADD CONSTRAINT style_proposal_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: style_proposal style_proposal_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.style_proposal
    ADD CONSTRAINT style_proposal_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: style_proposal style_proposal_owner_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.style_proposal
    ADD CONSTRAINT style_proposal_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES lullomi.account(id);


--
-- Name: style_proposal style_proposal_owner_id_project_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.style_proposal
    ADD CONSTRAINT style_proposal_owner_id_project_id_fkey FOREIGN KEY (owner_id, project_id) REFERENCES lullomi.project(owner_id, id);


--
-- Name: style_proposal style_proposal_owner_id_project_id_style_profile_id_approv_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.style_proposal
    ADD CONSTRAINT style_proposal_owner_id_project_id_style_profile_id_approv_fkey FOREIGN KEY (owner_id, project_id, style_profile_id, approved_version) REFERENCES lullomi.style_profile(owner_id, project_id, id, version);


--
-- Name: style_proposal style_proposal_owner_id_source_run_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.style_proposal
    ADD CONSTRAINT style_proposal_owner_id_source_run_id_fkey FOREIGN KEY (owner_id, source_run_id) REFERENCES lullomi.study_run(owner_id, id);


--
-- Name: style_proposal style_proposal_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.style_proposal
    ADD CONSTRAINT style_proposal_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: submission submission_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.submission
    ADD CONSTRAINT submission_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: submission submission_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.submission
    ADD CONSTRAINT submission_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: submission submission_owner_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.submission
    ADD CONSTRAINT submission_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES lullomi.account(id);


--
-- Name: submission submission_reviewed_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.submission
    ADD CONSTRAINT submission_reviewed_by_fkey FOREIGN KEY (reviewed_by) REFERENCES lullomi.account(id);


--
-- Name: submission submission_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.submission
    ADD CONSTRAINT submission_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: suggestion suggestion_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.suggestion
    ADD CONSTRAINT suggestion_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: suggestion suggestion_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.suggestion
    ADD CONSTRAINT suggestion_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: suggestion suggestion_owner_id_project_id_branch_id_chapter_id_base_r_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.suggestion
    ADD CONSTRAINT suggestion_owner_id_project_id_branch_id_chapter_id_base_r_fkey FOREIGN KEY (owner_id, project_id, branch_id, chapter_id, base_revision) REFERENCES lullomi.revision(owner_id, project_id, branch_id, chapter_id, id);


--
-- Name: suggestion suggestion_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.suggestion
    ADD CONSTRAINT suggestion_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: suggestion suggestion_owner_id_project_id_branch_id_task_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.suggestion
    ADD CONSTRAINT suggestion_owner_id_project_id_branch_id_task_id_fkey FOREIGN KEY (owner_id, project_id, branch_id, task_id) REFERENCES lullomi.task(owner_id, project_id, branch_id, id);


--
-- Name: suggestion suggestion_owner_id_task_id_node_run_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.suggestion
    ADD CONSTRAINT suggestion_owner_id_task_id_node_run_id_fkey FOREIGN KEY (owner_id, task_id, node_run_id) REFERENCES lullomi.node_run(owner_id, task_id, id);


--
-- Name: suggestion suggestion_task_id_chapter_id_base_revision_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.suggestion
    ADD CONSTRAINT suggestion_task_id_chapter_id_base_revision_fkey FOREIGN KEY (task_id, chapter_id, base_revision) REFERENCES lullomi.task(id, chapter_id, base_revision);


--
-- Name: suggestion suggestion_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.suggestion
    ADD CONSTRAINT suggestion_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: task task_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.task
    ADD CONSTRAINT task_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: task task_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.task
    ADD CONSTRAINT task_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: task_event task_event_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.task_event
    ADD CONSTRAINT task_event_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: task_event task_event_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.task_event
    ADD CONSTRAINT task_event_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: task_event task_event_owner_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.task_event
    ADD CONSTRAINT task_event_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES lullomi.account(id);


--
-- Name: task_event task_event_owner_id_task_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.task_event
    ADD CONSTRAINT task_event_owner_id_task_id_fkey FOREIGN KEY (owner_id, task_id) REFERENCES lullomi.task(owner_id, id);


--
-- Name: task_event task_event_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.task_event
    ADD CONSTRAINT task_event_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: task task_owner_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.task
    ADD CONSTRAINT task_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES lullomi.account(id);


--
-- Name: task task_owner_id_flow_version_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.task
    ADD CONSTRAINT task_owner_id_flow_version_id_fkey FOREIGN KEY (owner_id, flow_version_id) REFERENCES lullomi.flow_version(owner_id, id);


--
-- Name: task task_owner_id_project_id_branch_id_chapter_id_base_revisio_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.task
    ADD CONSTRAINT task_owner_id_project_id_branch_id_chapter_id_base_revisio_fkey FOREIGN KEY (owner_id, project_id, branch_id, chapter_id, base_revision) REFERENCES lullomi.revision(owner_id, project_id, branch_id, chapter_id, id);


--
-- Name: task task_owner_id_project_id_branch_id_chapter_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.task
    ADD CONSTRAINT task_owner_id_project_id_branch_id_chapter_id_fkey FOREIGN KEY (owner_id, project_id, branch_id, chapter_id) REFERENCES lullomi.chapter(owner_id, project_id, branch_id, id);


--
-- Name: task task_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.task
    ADD CONSTRAINT task_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: task task_owner_id_study_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.task
    ADD CONSTRAINT task_owner_id_study_id_fkey FOREIGN KEY (owner_id, study_id) REFERENCES lullomi.study(owner_id, id);


--
-- Name: task task_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.task
    ADD CONSTRAINT task_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: transfer_item transfer_item_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.transfer_item
    ADD CONSTRAINT transfer_item_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: transfer_item transfer_item_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.transfer_item
    ADD CONSTRAINT transfer_item_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: transfer_item transfer_item_owner_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.transfer_item
    ADD CONSTRAINT transfer_item_owner_id_fkey FOREIGN KEY (owner_id) REFERENCES lullomi.account(id);


--
-- Name: transfer_item transfer_item_owner_id_restore_id_manifest_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.transfer_item
    ADD CONSTRAINT transfer_item_owner_id_restore_id_manifest_id_fkey FOREIGN KEY (owner_id, restore_id, manifest_id) REFERENCES lullomi.restore_job(owner_id, id, manifest_id);


--
-- Name: transfer_item transfer_item_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.transfer_item
    ADD CONSTRAINT transfer_item_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: volume volume_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.volume
    ADD CONSTRAINT volume_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: volume volume_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.volume
    ADD CONSTRAINT volume_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: volume volume_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.volume
    ADD CONSTRAINT volume_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: volume volume_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.volume
    ADD CONSTRAINT volume_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: workspace_state workspace_state_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.workspace_state
    ADD CONSTRAINT workspace_state_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: workspace_state workspace_state_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.workspace_state
    ADD CONSTRAINT workspace_state_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: workspace_state workspace_state_owner_id_device_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.workspace_state
    ADD CONSTRAINT workspace_state_owner_id_device_id_fkey FOREIGN KEY (owner_id, device_id) REFERENCES lullomi.device_session(owner_id, id);


--
-- Name: workspace_state workspace_state_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.workspace_state
    ADD CONSTRAINT workspace_state_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: workspace_state workspace_state_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.workspace_state
    ADD CONSTRAINT workspace_state_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: world world_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.world
    ADD CONSTRAINT world_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: world world_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.world
    ADD CONSTRAINT world_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: world world_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.world
    ADD CONSTRAINT world_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: world world_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.world
    ADD CONSTRAINT world_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: writing_delta writing_delta_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.writing_delta
    ADD CONSTRAINT writing_delta_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: writing_delta writing_delta_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.writing_delta
    ADD CONSTRAINT writing_delta_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: writing_delta writing_delta_owner_id_project_id_branch_id_chapter_id_rev_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.writing_delta
    ADD CONSTRAINT writing_delta_owner_id_project_id_branch_id_chapter_id_rev_fkey FOREIGN KEY (owner_id, project_id, branch_id, chapter_id, revision_id) REFERENCES lullomi.revision(owner_id, project_id, branch_id, chapter_id, id);


--
-- Name: writing_delta writing_delta_owner_id_project_id_branch_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.writing_delta
    ADD CONSTRAINT writing_delta_owner_id_project_id_branch_id_fkey FOREIGN KEY (owner_id, project_id, branch_id) REFERENCES lullomi.branch(owner_id, project_id, id);


--
-- Name: writing_delta writing_delta_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.writing_delta
    ADD CONSTRAINT writing_delta_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: writing_goal writing_goal_created_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.writing_goal
    ADD CONSTRAINT writing_goal_created_by_fkey FOREIGN KEY (created_by) REFERENCES lullomi.account(id);


--
-- Name: writing_goal writing_goal_deleted_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.writing_goal
    ADD CONSTRAINT writing_goal_deleted_by_fkey FOREIGN KEY (deleted_by) REFERENCES lullomi.account(id);


--
-- Name: writing_goal writing_goal_owner_id_project_id_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.writing_goal
    ADD CONSTRAINT writing_goal_owner_id_project_id_fkey FOREIGN KEY (owner_id, project_id) REFERENCES lullomi.project(owner_id, id);


--
-- Name: writing_goal writing_goal_updated_by_fkey; Type: FK CONSTRAINT; Schema: lullomi; Owner: -
--

ALTER TABLE ONLY lullomi.writing_goal
    ADD CONSTRAINT writing_goal_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES lullomi.account(id);


--
-- Name: auth_group_permissions auth_group_permissio_permission_id_84c5c92e_fk_auth_perm; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_group_permissions
    ADD CONSTRAINT auth_group_permissio_permission_id_84c5c92e_fk_auth_perm FOREIGN KEY (permission_id) REFERENCES public.auth_permission(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: auth_group_permissions auth_group_permissions_group_id_b120cbf9_fk_auth_group_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_group_permissions
    ADD CONSTRAINT auth_group_permissions_group_id_b120cbf9_fk_auth_group_id FOREIGN KEY (group_id) REFERENCES public.auth_group(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: auth_permission auth_permission_content_type_id_2f476e4b_fk_django_co; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_permission
    ADD CONSTRAINT auth_permission_content_type_id_2f476e4b_fk_django_co FOREIGN KEY (content_type_id) REFERENCES public.django_content_type(id) DEFERRABLE INITIALLY DEFERRED;

-- 与 domains.0001_initial 一致的服务身份和站点策略。
SET LOCAL lullomi.actor_id = '00000000-0000-4000-8000-000000000001';

INSERT INTO lullomi.account (id, username, display_name, account_kind)
VALUES ('00000000-0000-4000-8000-000000000001', '_worker', '系统', 'service');
INSERT INTO lullomi.site_policy
    (site_name, registration_mode, resource_profile, upload_bytes, storage_bytes, worker_limit, retention)
VALUES ('Lullomi', 'open', 'B', 33554432, 1073741824, 2, '{"daily":14,"weekly":8,"monthly":6}');

--
-- Data for Name: django_content_type; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.django_content_type (id, app_label, model) FROM stdin;
1	contenttypes	contenttype
2	auth	permission
3	auth	group
4	sessions	session
5	domains	account
6	domains	accountrecovery
7	domains	agentversion
8	domains	alias
9	domains	analysisitem
10	domains	annotation
11	domains	answerevidence
12	domains	approvedendpoint
13	domains	asset
14	domains	auditevent
15	domains	authorpreference
16	domains	backupmanifest
17	domains	branch
18	domains	branchclock
19	domains	chapter
20	domains	chapterhandoff
21	domains	chapterhead
22	domains	chapteroperation
23	domains	datapolicy
24	domains	deletionrequest
25	domains	dependency
26	domains	derivedrecord
27	domains	devicesession
28	domains	entity
29	domains	entitystate
30	domains	entitytype
31	domains	exportjob
32	domains	fact
33	domains	factsource
34	domains	fileobject
35	domains	finalization
36	domains	flowbinding
37	domains	flowversion
38	domains	foreshadow
39	domains	foreshadowevent
40	domains	idempotencyrecord
41	domains	importjob
42	domains	invalidation
43	domains	invite
44	domains	knowledge
45	domains	memorydecision
46	domains	memorypolicy
47	domains	modelcall
48	domains	modelconnection
49	domains	modelgrant
50	domains	modelprofile
51	domains	modulepermission
52	domains	noderun
53	domains	notification
54	domains	offlinechapter
55	domains	outbox
56	domains	outlinenode
57	domains	paragraphmap
58	domains	planningitem
59	domains	plotline
60	domains	plotlinelink
61	domains	project
62	domains	projectoverride
63	domains	protectedrange
64	domains	publicresource
65	domains	questionscope
66	domains	relation
67	domains	releaserecord
68	domains	releaseslot
69	domains	resourcegrant
70	domains	resourcereference
71	domains	restorejob
72	domains	reviewissue
73	domains	revision
74	domains	sitepolicy
75	domains	skillgrant
76	domains	skillversion
77	domains	snapshot
78	domains	snapshotitem
79	domains	storyevent
80	domains	study
81	domains	studychapter
82	domains	studydimension
83	domains	studyevidence
84	domains	studyfinding
85	domains	studyitem
86	domains	studyreport
87	domains	studyrun
88	domains	studyselection
89	domains	studytemplate
90	domains	studytemplateitem
91	domains	studyversion
92	domains	styleprofile
93	domains	styleproposal
94	domains	submission
95	domains	suggestion
96	domains	task
97	domains	taskevent
98	domains	transferitem
99	domains	volume
100	domains	workspacestate
101	domains	world
102	domains	writingdelta
103	domains	writinggoal
104	domains	ratelimitbucket
105	domains	agentdefinition
\.


--
-- Data for Name: auth_permission; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.auth_permission (id, name, content_type_id, codename) FROM stdin;
1	Can add content type	1	add_contenttype
2	Can change content type	1	change_contenttype
3	Can delete content type	1	delete_contenttype
4	Can view content type	1	view_contenttype
5	Can add permission	2	add_permission
6	Can change permission	2	change_permission
7	Can delete permission	2	delete_permission
8	Can view permission	2	view_permission
9	Can add group	3	add_group
10	Can change group	3	change_group
11	Can delete group	3	delete_group
12	Can view group	3	view_group
13	Can add session	4	add_session
14	Can change session	4	change_session
15	Can delete session	4	delete_session
16	Can view session	4	view_session
17	Can add account	5	add_account
18	Can change account	5	change_account
19	Can delete account	5	delete_account
20	Can view account	5	view_account
21	Can add account recovery	6	add_accountrecovery
22	Can change account recovery	6	change_accountrecovery
23	Can delete account recovery	6	delete_accountrecovery
24	Can view account recovery	6	view_accountrecovery
25	Can add agent version	7	add_agentversion
26	Can change agent version	7	change_agentversion
27	Can delete agent version	7	delete_agentversion
28	Can view agent version	7	view_agentversion
29	Can add alias	8	add_alias
30	Can change alias	8	change_alias
31	Can delete alias	8	delete_alias
32	Can view alias	8	view_alias
33	Can add analysis item	9	add_analysisitem
34	Can change analysis item	9	change_analysisitem
35	Can delete analysis item	9	delete_analysisitem
36	Can view analysis item	9	view_analysisitem
37	Can add annotation	10	add_annotation
38	Can change annotation	10	change_annotation
39	Can delete annotation	10	delete_annotation
40	Can view annotation	10	view_annotation
41	Can add answer evidence	11	add_answerevidence
42	Can change answer evidence	11	change_answerevidence
43	Can delete answer evidence	11	delete_answerevidence
44	Can view answer evidence	11	view_answerevidence
45	Can add approved endpoint	12	add_approvedendpoint
46	Can change approved endpoint	12	change_approvedendpoint
47	Can delete approved endpoint	12	delete_approvedendpoint
48	Can view approved endpoint	12	view_approvedendpoint
49	Can add asset	13	add_asset
50	Can change asset	13	change_asset
51	Can delete asset	13	delete_asset
52	Can view asset	13	view_asset
53	Can add audit event	14	add_auditevent
54	Can change audit event	14	change_auditevent
55	Can delete audit event	14	delete_auditevent
56	Can view audit event	14	view_auditevent
57	Can add author preference	15	add_authorpreference
58	Can change author preference	15	change_authorpreference
59	Can delete author preference	15	delete_authorpreference
60	Can view author preference	15	view_authorpreference
61	Can add backup manifest	16	add_backupmanifest
62	Can change backup manifest	16	change_backupmanifest
63	Can delete backup manifest	16	delete_backupmanifest
64	Can view backup manifest	16	view_backupmanifest
65	Can add branch	17	add_branch
66	Can change branch	17	change_branch
67	Can delete branch	17	delete_branch
68	Can view branch	17	view_branch
69	Can add branch clock	18	add_branchclock
70	Can change branch clock	18	change_branchclock
71	Can delete branch clock	18	delete_branchclock
72	Can view branch clock	18	view_branchclock
73	Can add chapter	19	add_chapter
74	Can change chapter	19	change_chapter
75	Can delete chapter	19	delete_chapter
76	Can view chapter	19	view_chapter
77	Can add chapter handoff	20	add_chapterhandoff
78	Can change chapter handoff	20	change_chapterhandoff
79	Can delete chapter handoff	20	delete_chapterhandoff
80	Can view chapter handoff	20	view_chapterhandoff
81	Can add chapter head	21	add_chapterhead
82	Can change chapter head	21	change_chapterhead
83	Can delete chapter head	21	delete_chapterhead
84	Can view chapter head	21	view_chapterhead
85	Can add chapter operation	22	add_chapteroperation
86	Can change chapter operation	22	change_chapteroperation
87	Can delete chapter operation	22	delete_chapteroperation
88	Can view chapter operation	22	view_chapteroperation
89	Can add data policy	23	add_datapolicy
90	Can change data policy	23	change_datapolicy
91	Can delete data policy	23	delete_datapolicy
92	Can view data policy	23	view_datapolicy
93	Can add deletion request	24	add_deletionrequest
94	Can change deletion request	24	change_deletionrequest
95	Can delete deletion request	24	delete_deletionrequest
96	Can view deletion request	24	view_deletionrequest
97	Can add dependency	25	add_dependency
98	Can change dependency	25	change_dependency
99	Can delete dependency	25	delete_dependency
396	Can view volume	99	view_volume
100	Can view dependency	25	view_dependency
101	Can add derived record	26	add_derivedrecord
102	Can change derived record	26	change_derivedrecord
103	Can delete derived record	26	delete_derivedrecord
104	Can view derived record	26	view_derivedrecord
105	Can add device session	27	add_devicesession
106	Can change device session	27	change_devicesession
107	Can delete device session	27	delete_devicesession
108	Can view device session	27	view_devicesession
109	Can add entity	28	add_entity
110	Can change entity	28	change_entity
111	Can delete entity	28	delete_entity
112	Can view entity	28	view_entity
113	Can add entity state	29	add_entitystate
114	Can change entity state	29	change_entitystate
115	Can delete entity state	29	delete_entitystate
116	Can view entity state	29	view_entitystate
117	Can add entity type	30	add_entitytype
118	Can change entity type	30	change_entitytype
119	Can delete entity type	30	delete_entitytype
120	Can view entity type	30	view_entitytype
121	Can add export job	31	add_exportjob
122	Can change export job	31	change_exportjob
123	Can delete export job	31	delete_exportjob
124	Can view export job	31	view_exportjob
125	Can add fact	32	add_fact
126	Can change fact	32	change_fact
127	Can delete fact	32	delete_fact
128	Can view fact	32	view_fact
129	Can add fact source	33	add_factsource
130	Can change fact source	33	change_factsource
131	Can delete fact source	33	delete_factsource
132	Can view fact source	33	view_factsource
133	Can add file object	34	add_fileobject
134	Can change file object	34	change_fileobject
135	Can delete file object	34	delete_fileobject
136	Can view file object	34	view_fileobject
137	Can add finalization	35	add_finalization
138	Can change finalization	35	change_finalization
139	Can delete finalization	35	delete_finalization
140	Can view finalization	35	view_finalization
141	Can add flow binding	36	add_flowbinding
142	Can change flow binding	36	change_flowbinding
143	Can delete flow binding	36	delete_flowbinding
144	Can view flow binding	36	view_flowbinding
145	Can add flow version	37	add_flowversion
146	Can change flow version	37	change_flowversion
147	Can delete flow version	37	delete_flowversion
148	Can view flow version	37	view_flowversion
149	Can add foreshadow	38	add_foreshadow
150	Can change foreshadow	38	change_foreshadow
151	Can delete foreshadow	38	delete_foreshadow
152	Can view foreshadow	38	view_foreshadow
153	Can add foreshadow event	39	add_foreshadowevent
154	Can change foreshadow event	39	change_foreshadowevent
155	Can delete foreshadow event	39	delete_foreshadowevent
156	Can view foreshadow event	39	view_foreshadowevent
157	Can add idempotency record	40	add_idempotencyrecord
158	Can change idempotency record	40	change_idempotencyrecord
159	Can delete idempotency record	40	delete_idempotencyrecord
160	Can view idempotency record	40	view_idempotencyrecord
161	Can add import job	41	add_importjob
162	Can change import job	41	change_importjob
163	Can delete import job	41	delete_importjob
164	Can view import job	41	view_importjob
165	Can add invalidation	42	add_invalidation
166	Can change invalidation	42	change_invalidation
167	Can delete invalidation	42	delete_invalidation
168	Can view invalidation	42	view_invalidation
169	Can add invite	43	add_invite
170	Can change invite	43	change_invite
171	Can delete invite	43	delete_invite
172	Can view invite	43	view_invite
173	Can add knowledge	44	add_knowledge
174	Can change knowledge	44	change_knowledge
175	Can delete knowledge	44	delete_knowledge
176	Can view knowledge	44	view_knowledge
177	Can add memory decision	45	add_memorydecision
178	Can change memory decision	45	change_memorydecision
179	Can delete memory decision	45	delete_memorydecision
180	Can view memory decision	45	view_memorydecision
181	Can add memory policy	46	add_memorypolicy
182	Can change memory policy	46	change_memorypolicy
183	Can delete memory policy	46	delete_memorypolicy
184	Can view memory policy	46	view_memorypolicy
185	Can add model call	47	add_modelcall
186	Can change model call	47	change_modelcall
187	Can delete model call	47	delete_modelcall
188	Can view model call	47	view_modelcall
189	Can add model connection	48	add_modelconnection
190	Can change model connection	48	change_modelconnection
191	Can delete model connection	48	delete_modelconnection
192	Can view model connection	48	view_modelconnection
193	Can add model grant	49	add_modelgrant
194	Can change model grant	49	change_modelgrant
195	Can delete model grant	49	delete_modelgrant
196	Can view model grant	49	view_modelgrant
197	Can add model profile	50	add_modelprofile
198	Can change model profile	50	change_modelprofile
199	Can delete model profile	50	delete_modelprofile
200	Can view model profile	50	view_modelprofile
201	Can add module permission	51	add_modulepermission
202	Can change module permission	51	change_modulepermission
203	Can delete module permission	51	delete_modulepermission
204	Can view module permission	51	view_modulepermission
205	Can add node run	52	add_noderun
206	Can change node run	52	change_noderun
207	Can delete node run	52	delete_noderun
208	Can view node run	52	view_noderun
209	Can add notification	53	add_notification
210	Can change notification	53	change_notification
211	Can delete notification	53	delete_notification
212	Can view notification	53	view_notification
213	Can add offline chapter	54	add_offlinechapter
214	Can change offline chapter	54	change_offlinechapter
215	Can delete offline chapter	54	delete_offlinechapter
216	Can view offline chapter	54	view_offlinechapter
217	Can add outbox	55	add_outbox
218	Can change outbox	55	change_outbox
219	Can delete outbox	55	delete_outbox
220	Can view outbox	55	view_outbox
221	Can add outline node	56	add_outlinenode
222	Can change outline node	56	change_outlinenode
223	Can delete outline node	56	delete_outlinenode
224	Can view outline node	56	view_outlinenode
225	Can add paragraph map	57	add_paragraphmap
226	Can change paragraph map	57	change_paragraphmap
227	Can delete paragraph map	57	delete_paragraphmap
228	Can view paragraph map	57	view_paragraphmap
229	Can add planning item	58	add_planningitem
230	Can change planning item	58	change_planningitem
231	Can delete planning item	58	delete_planningitem
232	Can view planning item	58	view_planningitem
233	Can add plotline	59	add_plotline
234	Can change plotline	59	change_plotline
235	Can delete plotline	59	delete_plotline
236	Can view plotline	59	view_plotline
237	Can add plotline link	60	add_plotlinelink
238	Can change plotline link	60	change_plotlinelink
239	Can delete plotline link	60	delete_plotlinelink
240	Can view plotline link	60	view_plotlinelink
241	Can add project	61	add_project
242	Can change project	61	change_project
243	Can delete project	61	delete_project
244	Can view project	61	view_project
245	Can add project override	62	add_projectoverride
246	Can change project override	62	change_projectoverride
247	Can delete project override	62	delete_projectoverride
248	Can view project override	62	view_projectoverride
249	Can add protected range	63	add_protectedrange
250	Can change protected range	63	change_protectedrange
251	Can delete protected range	63	delete_protectedrange
252	Can view protected range	63	view_protectedrange
253	Can add public resource	64	add_publicresource
254	Can change public resource	64	change_publicresource
255	Can delete public resource	64	delete_publicresource
256	Can view public resource	64	view_publicresource
257	Can add question scope	65	add_questionscope
258	Can change question scope	65	change_questionscope
259	Can delete question scope	65	delete_questionscope
260	Can view question scope	65	view_questionscope
261	Can add relation	66	add_relation
262	Can change relation	66	change_relation
263	Can delete relation	66	delete_relation
264	Can view relation	66	view_relation
265	Can add release record	67	add_releaserecord
266	Can change release record	67	change_releaserecord
267	Can delete release record	67	delete_releaserecord
268	Can view release record	67	view_releaserecord
269	Can add release slot	68	add_releaseslot
270	Can change release slot	68	change_releaseslot
271	Can delete release slot	68	delete_releaseslot
272	Can view release slot	68	view_releaseslot
273	Can add resource grant	69	add_resourcegrant
274	Can change resource grant	69	change_resourcegrant
275	Can delete resource grant	69	delete_resourcegrant
276	Can view resource grant	69	view_resourcegrant
277	Can add resource reference	70	add_resourcereference
278	Can change resource reference	70	change_resourcereference
279	Can delete resource reference	70	delete_resourcereference
280	Can view resource reference	70	view_resourcereference
281	Can add restore job	71	add_restorejob
282	Can change restore job	71	change_restorejob
283	Can delete restore job	71	delete_restorejob
284	Can view restore job	71	view_restorejob
285	Can add review issue	72	add_reviewissue
286	Can change review issue	72	change_reviewissue
287	Can delete review issue	72	delete_reviewissue
288	Can view review issue	72	view_reviewissue
289	Can add revision	73	add_revision
290	Can change revision	73	change_revision
291	Can delete revision	73	delete_revision
292	Can view revision	73	view_revision
293	Can add site policy	74	add_sitepolicy
294	Can change site policy	74	change_sitepolicy
295	Can delete site policy	74	delete_sitepolicy
296	Can view site policy	74	view_sitepolicy
297	Can add skill grant	75	add_skillgrant
298	Can change skill grant	75	change_skillgrant
299	Can delete skill grant	75	delete_skillgrant
300	Can view skill grant	75	view_skillgrant
301	Can add skill version	76	add_skillversion
302	Can change skill version	76	change_skillversion
303	Can delete skill version	76	delete_skillversion
304	Can view skill version	76	view_skillversion
305	Can add snapshot	77	add_snapshot
306	Can change snapshot	77	change_snapshot
307	Can delete snapshot	77	delete_snapshot
308	Can view snapshot	77	view_snapshot
309	Can add snapshot item	78	add_snapshotitem
310	Can change snapshot item	78	change_snapshotitem
311	Can delete snapshot item	78	delete_snapshotitem
312	Can view snapshot item	78	view_snapshotitem
313	Can add story event	79	add_storyevent
314	Can change story event	79	change_storyevent
315	Can delete story event	79	delete_storyevent
316	Can view story event	79	view_storyevent
317	Can add study	80	add_study
318	Can change study	80	change_study
319	Can delete study	80	delete_study
320	Can view study	80	view_study
321	Can add study chapter	81	add_studychapter
322	Can change study chapter	81	change_studychapter
323	Can delete study chapter	81	delete_studychapter
324	Can view study chapter	81	view_studychapter
325	Can add study dimension	82	add_studydimension
326	Can change study dimension	82	change_studydimension
327	Can delete study dimension	82	delete_studydimension
328	Can view study dimension	82	view_studydimension
329	Can add study evidence	83	add_studyevidence
330	Can change study evidence	83	change_studyevidence
331	Can delete study evidence	83	delete_studyevidence
332	Can view study evidence	83	view_studyevidence
333	Can add study finding	84	add_studyfinding
334	Can change study finding	84	change_studyfinding
335	Can delete study finding	84	delete_studyfinding
336	Can view study finding	84	view_studyfinding
337	Can add study item	85	add_studyitem
338	Can change study item	85	change_studyitem
339	Can delete study item	85	delete_studyitem
340	Can view study item	85	view_studyitem
341	Can add study report	86	add_studyreport
342	Can change study report	86	change_studyreport
343	Can delete study report	86	delete_studyreport
344	Can view study report	86	view_studyreport
345	Can add study run	87	add_studyrun
346	Can change study run	87	change_studyrun
347	Can delete study run	87	delete_studyrun
348	Can view study run	87	view_studyrun
349	Can add study selection	88	add_studyselection
350	Can change study selection	88	change_studyselection
351	Can delete study selection	88	delete_studyselection
352	Can view study selection	88	view_studyselection
353	Can add study template	89	add_studytemplate
354	Can change study template	89	change_studytemplate
355	Can delete study template	89	delete_studytemplate
356	Can view study template	89	view_studytemplate
357	Can add study template item	90	add_studytemplateitem
358	Can change study template item	90	change_studytemplateitem
359	Can delete study template item	90	delete_studytemplateitem
360	Can view study template item	90	view_studytemplateitem
361	Can add study version	91	add_studyversion
362	Can change study version	91	change_studyversion
363	Can delete study version	91	delete_studyversion
364	Can view study version	91	view_studyversion
365	Can add style profile	92	add_styleprofile
366	Can change style profile	92	change_styleprofile
367	Can delete style profile	92	delete_styleprofile
368	Can view style profile	92	view_styleprofile
369	Can add style proposal	93	add_styleproposal
370	Can change style proposal	93	change_styleproposal
371	Can delete style proposal	93	delete_styleproposal
372	Can view style proposal	93	view_styleproposal
373	Can add submission	94	add_submission
374	Can change submission	94	change_submission
375	Can delete submission	94	delete_submission
376	Can view submission	94	view_submission
377	Can add suggestion	95	add_suggestion
378	Can change suggestion	95	change_suggestion
379	Can delete suggestion	95	delete_suggestion
380	Can view suggestion	95	view_suggestion
381	Can add task	96	add_task
382	Can change task	96	change_task
383	Can delete task	96	delete_task
384	Can view task	96	view_task
385	Can add task event	97	add_taskevent
386	Can change task event	97	change_taskevent
387	Can delete task event	97	delete_taskevent
388	Can view task event	97	view_taskevent
389	Can add transfer item	98	add_transferitem
390	Can change transfer item	98	change_transferitem
391	Can delete transfer item	98	delete_transferitem
392	Can view transfer item	98	view_transferitem
393	Can add volume	99	add_volume
394	Can change volume	99	change_volume
395	Can delete volume	99	delete_volume
397	Can add workspace state	100	add_workspacestate
398	Can change workspace state	100	change_workspacestate
399	Can delete workspace state	100	delete_workspacestate
400	Can view workspace state	100	view_workspacestate
401	Can add world	101	add_world
402	Can change world	101	change_world
403	Can delete world	101	delete_world
404	Can view world	101	view_world
405	Can add writing delta	102	add_writingdelta
406	Can change writing delta	102	change_writingdelta
407	Can delete writing delta	102	delete_writingdelta
408	Can view writing delta	102	view_writingdelta
409	Can add writing goal	103	add_writinggoal
410	Can change writing goal	103	change_writinggoal
411	Can delete writing goal	103	delete_writinggoal
412	Can view writing goal	103	view_writinggoal
413	Can add rate limit bucket	104	add_ratelimitbucket
414	Can change rate limit bucket	104	change_ratelimitbucket
415	Can delete rate limit bucket	104	delete_ratelimitbucket
416	Can view rate limit bucket	104	view_ratelimitbucket
417	Can add agent definition	105	add_agentdefinition
418	Can change agent definition	105	change_agentdefinition
419	Can delete agent definition	105	delete_agentdefinition
420	Can view agent definition	105	view_agentdefinition
\.


--
-- Name: auth_permission_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.auth_permission_id_seq', 420, true);


--
-- Name: django_content_type_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.django_content_type_id_seq', 105, true);

COMMIT;
