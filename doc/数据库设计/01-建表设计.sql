-- Lullomi · PostgreSQL 数据库设计稿。仅供空白设计库验证，业务迁移由 Django 管理。
-- 所有写入先在同一事务设置 SET LOCAL lullomi.actor_id = '操作者 UUID'。
-- 表按模块排列。先创建表及唯一约束，随后统一添加跨表引用和审计触发器。
BEGIN;
CREATE SCHEMA lullomi;
SET LOCAL search_path TO lullomi, pg_catalog;

CREATE FUNCTION lullomi.stamp_record() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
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

-- ══ 账号与站点 ══
-- 作者、管理员与不可登录的服务身份
CREATE TABLE account (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    username text NOT NULL,
    display_name text NOT NULL,
    email text,
    email_verified_at timestamptz,
    password text,
    account_kind text NOT NULL DEFAULT 'author',
    is_staff boolean NOT NULL DEFAULT false,
    is_superuser boolean NOT NULL DEFAULT false,
    last_login timestamptz,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (account_kind IN ('author', 'service')),
    CHECK (account_kind <> 'service' OR (password IS NULL AND NOT is_staff AND NOT is_superuser)),
    CHECK (email IS NOT NULL OR email_verified_at IS NULL),
    UNIQUE (username)
);
COMMENT ON TABLE account IS '作者、管理员与不可登录的服务身份';
COMMENT ON COLUMN account.username IS '规范化用户名';
COMMENT ON COLUMN account.display_name IS '公开显示名';
COMMENT ON COLUMN account.email IS '规范化邮箱';
COMMENT ON COLUMN account.email_verified_at IS '完成验证时间';
COMMENT ON COLUMN account.password IS 'Django密码编码值，服务身份留空';
COMMENT ON COLUMN account.account_kind IS '账号类别';
COMMENT ON COLUMN account.is_staff IS '管理入口权限';
COMMENT ON COLUMN account.is_superuser IS '站点维护权限';
COMMENT ON COLUMN account.last_login IS '最近登录时间';
CREATE UNIQUE INDEX uq_account_live_1 ON account (email) WHERE NOT is_deleted;

-- 站点唯一配置与部署资源限制
CREATE TABLE site_policy (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    singleton boolean NOT NULL DEFAULT true,
    site_name text NOT NULL,
    registration_mode text NOT NULL,
    verify_email boolean NOT NULL DEFAULT false,
    mail_reset boolean NOT NULL DEFAULT false,
    smtp_ref text,
    resource_profile text NOT NULL,
    upload_bytes bigint NOT NULL,
    storage_bytes bigint NOT NULL,
    worker_limit integer NOT NULL,
    retention jsonb NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (singleton),
    CHECK (registration_mode IN ('open', 'invite', 'closed')),
    CHECK ((NOT verify_email AND NOT mail_reset) OR smtp_ref IS NOT NULL),
    CHECK (upload_bytes > 0),
    CHECK (storage_bytes > 0),
    CHECK (worker_limit > 0),
    UNIQUE (singleton)
);
COMMENT ON TABLE site_policy IS '站点唯一配置与部署资源限制';
COMMENT ON COLUMN site_policy.singleton IS '单例标记';
COMMENT ON COLUMN site_policy.site_name IS '站点名称';
COMMENT ON COLUMN site_policy.registration_mode IS '注册方式';
COMMENT ON COLUMN site_policy.verify_email IS '注册是否验证邮箱';
COMMENT ON COLUMN site_policy.mail_reset IS '是否允许邮件找回';
COMMENT ON COLUMN site_policy.smtp_ref IS '发信配置引用';
COMMENT ON COLUMN site_policy.resource_profile IS '资源档位';
COMMENT ON COLUMN site_policy.upload_bytes IS '单个上传上限';
COMMENT ON COLUMN site_policy.storage_bytes IS '默认个人容量';
COMMENT ON COLUMN site_policy.worker_limit IS '并发任务数';
COMMENT ON COLUMN site_policy.retention IS '备份保留策略';

-- 用户按模块授权
CREATE TABLE module_permission (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    module_key text NOT NULL,
    allowed boolean NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL))
);
COMMENT ON TABLE module_permission IS '用户按模块授权';
COMMENT ON COLUMN module_permission.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN module_permission.module_key IS '模块代码';
COMMENT ON COLUMN module_permission.allowed IS '是否授予此能力';
CREATE UNIQUE INDEX uq_module_permission_live_1 ON module_permission (owner_id, module_key) WHERE NOT is_deleted;

-- 单次注册邀请
CREATE TABLE invite (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    issuer_id uuid NOT NULL,
    token_digest text NOT NULL,
    expires_at timestamptz NOT NULL,
    redeemed_at timestamptz,
    redeemed_by uuid,
    revoked_at timestamptz,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK ((redeemed_at IS NULL) = (redeemed_by IS NULL)),
    CHECK (redeemed_at IS NULL OR (revoked_at IS NULL AND redeemed_at <= expires_at)),
    UNIQUE (token_digest)
);
COMMENT ON TABLE invite IS '单次注册邀请';
COMMENT ON COLUMN invite.issuer_id IS '签发账号';
COMMENT ON COLUMN invite.token_digest IS '不可逆凭据摘要，不存原文';
COMMENT ON COLUMN invite.expires_at IS '过期时间';
COMMENT ON COLUMN invite.redeemed_at IS '核销时间';
COMMENT ON COLUMN invite.redeemed_by IS '兑换账号';
COMMENT ON COLUMN invite.revoked_at IS '撤销时间';

-- 邮箱验证、密码重置与一次性恢复码
CREATE TABLE account_recovery (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    kind text NOT NULL,
    token_digest text NOT NULL,
    expires_at timestamptz,
    used_at timestamptz,
    revoked_at timestamptz,
    target_email text,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (kind IN ('verify_email', 'reset_password', 'recovery_code')),
    CHECK (used_at IS NULL OR revoked_at IS NULL),
    UNIQUE (token_digest)
);
COMMENT ON TABLE account_recovery IS '邮箱验证、密码重置与一次性恢复码';
COMMENT ON COLUMN account_recovery.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN account_recovery.kind IS '业务类型';
COMMENT ON COLUMN account_recovery.token_digest IS '不可逆凭据摘要，不存原文';
COMMENT ON COLUMN account_recovery.expires_at IS '过期时间';
COMMENT ON COLUMN account_recovery.used_at IS '已使用时间';
COMMENT ON COLUMN account_recovery.revoked_at IS '撤销时间';
COMMENT ON COLUMN account_recovery.target_email IS '待验证邮箱';
CREATE INDEX ix_account_recovery_1 ON account_recovery (owner_id, kind);

-- 登录设备与同步状态
CREATE TABLE device_session (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    session_ref text NOT NULL,
    device_label text NOT NULL,
    trusted boolean NOT NULL DEFAULT false,
    last_seen timestamptz NOT NULL,
    last_sync timestamptz,
    revoked_at timestamptz,
    expires_at timestamptz NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    UNIQUE (session_ref),
    UNIQUE (owner_id, id)
);
COMMENT ON TABLE device_session IS '登录设备与同步状态';
COMMENT ON COLUMN device_session.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN device_session.session_ref IS '会话摘要';
COMMENT ON COLUMN device_session.device_label IS '设备名称';
COMMENT ON COLUMN device_session.trusted IS '是否为个人设备';
COMMENT ON COLUMN device_session.last_seen IS '最后在线时间';
COMMENT ON COLUMN device_session.last_sync IS '最近同步时间';
COMMENT ON COLUMN device_session.revoked_at IS '撤销时间';
COMMENT ON COLUMN device_session.expires_at IS '过期时间';
CREATE INDEX ix_device_session_1 ON device_session (owner_id, last_seen);

-- 作者个人偏好与默认开关
CREATE TABLE author_preference (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    feature text NOT NULL,
    feature_enabled boolean,
    value_json jsonb NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL))
);
COMMENT ON TABLE author_preference IS '作者个人偏好与默认开关';
COMMENT ON COLUMN author_preference.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN author_preference.feature IS '偏好项';
COMMENT ON COLUMN author_preference.feature_enabled IS '功能开关，区别于整行启用';
COMMENT ON COLUMN author_preference.value_json IS '主题、模型或编辑器偏好';
CREATE UNIQUE INDEX uq_author_preference_live_1 ON author_preference (owner_id, feature) WHERE NOT is_deleted;

-- 注销预览、重新验证和清理进度
CREATE TABLE deletion_request (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    impact_version bigint NOT NULL,
    impact jsonb NOT NULL,
    requested_at timestamptz NOT NULL,
    confirmed_at timestamptz,
    revoked_at timestamptz,
    purged_at timestamptz,
    status text NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (status IN ('preview', 'confirmed', 'revoked', 'purged', 'cancelled')),
    CHECK (purged_at IS NULL OR revoked_at IS NOT NULL),
    CHECK (revoked_at IS NULL OR confirmed_at IS NOT NULL)
);
COMMENT ON TABLE deletion_request IS '注销预览、重新验证和清理进度';
COMMENT ON COLUMN deletion_request.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN deletion_request.impact_version IS '预览版本';
COMMENT ON COLUMN deletion_request.impact IS '影响范围与保留期';
COMMENT ON COLUMN deletion_request.requested_at IS '发起时间';
COMMENT ON COLUMN deletion_request.confirmed_at IS '再次确认时间';
COMMENT ON COLUMN deletion_request.revoked_at IS '撤销时间';
COMMENT ON COLUMN deletion_request.purged_at IS '清理完成时间';
COMMENT ON COLUMN deletion_request.status IS '业务状态，独立于启用与删除标识';
CREATE INDEX ix_deletion_request_1 ON deletion_request (owner_id, status);

-- 脱敏操作和登录审计
CREATE TABLE audit_event (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    actor_id uuid,
    action text NOT NULL,
    target_kind text NOT NULL,
    target_id uuid,
    outcome text NOT NULL,
    request_id uuid NOT NULL,
    occurred_at timestamptz NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL))
);
COMMENT ON TABLE audit_event IS '脱敏操作和登录审计';
COMMENT ON COLUMN audit_event.actor_id IS '发起账号，匿名登录失败可空';
COMMENT ON COLUMN audit_event.action IS '业务动作';
COMMENT ON COLUMN audit_event.target_kind IS '资源类别';
COMMENT ON COLUMN audit_event.target_id IS '目标标识';
COMMENT ON COLUMN audit_event.outcome IS '结果代码';
COMMENT ON COLUMN audit_event.request_id IS '请求跟踪号';
COMMENT ON COLUMN audit_event.occurred_at IS '事件发生时间';
CREATE INDEX ix_audit_event_1 ON audit_event (actor_id, occurred_at);
CREATE INDEX ix_audit_event_2 ON audit_event (target_kind, target_id);

-- 账号私有文件和完整性记录
CREATE TABLE file_object (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    storage_key text NOT NULL,
    checksum text NOT NULL,
    media_type text NOT NULL,
    size_bytes bigint NOT NULL,
    status text NOT NULL,
    expires_at timestamptz,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (size_bytes >= 0),
    UNIQUE (storage_key),
    UNIQUE (owner_id, id)
);
COMMENT ON TABLE file_object IS '账号私有文件和完整性记录';
COMMENT ON COLUMN file_object.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN file_object.storage_key IS '服务端私有存储定位符';
COMMENT ON COLUMN file_object.checksum IS '内容校验值';
COMMENT ON COLUMN file_object.media_type IS '内容类型';
COMMENT ON COLUMN file_object.size_bytes IS '字节数';
COMMENT ON COLUMN file_object.status IS '业务状态，独立于启用与删除标识';
COMMENT ON COLUMN file_object.expires_at IS '过期时间';
CREATE INDEX ix_file_object_1 ON file_object (owner_id, status);

-- ══ 作品、版本与编辑 ══
-- 作品与唯一主分支入口
CREATE TABLE project (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    title text NOT NULL,
    main_branch_id uuid NOT NULL,
    synopsis text,
    genre text,
    cover_id uuid,
    status text NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    UNIQUE (owner_id, id)
);
COMMENT ON TABLE project IS '作品与唯一主分支入口';
COMMENT ON COLUMN project.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN project.title IS '标题';
COMMENT ON COLUMN project.main_branch_id IS '主分支，创建时预分配';
COMMENT ON COLUMN project.synopsis IS '作品简介';
COMMENT ON COLUMN project.genre IS '题材';
COMMENT ON COLUMN project.cover_id IS '封面文件';
COMMENT ON COLUMN project.status IS '业务状态，独立于启用与删除标识';
CREATE INDEX ix_project_1 ON project (owner_id, updated_at);

-- 主线及未来分支的所有权边界
CREATE TABLE branch (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    name text NOT NULL,
    parent_id uuid,
    fork_revision_id uuid,
    order_version bigint NOT NULL DEFAULT 1,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (parent_id IS NULL OR parent_id <> id),
    CHECK (fork_revision_id IS NULL OR parent_id IS NOT NULL),
    CHECK (order_version > 0),
    UNIQUE (owner_id, project_id, id)
);
COMMENT ON TABLE branch IS '主线及未来分支的所有权边界';
COMMENT ON COLUMN branch.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN branch.project_id IS '所属作品';
COMMENT ON COLUMN branch.name IS '显示名称';
COMMENT ON COLUMN branch.parent_id IS '上级记录';
COMMENT ON COLUMN branch.fork_revision_id IS '同一作品内父分支的分叉版本';
COMMENT ON COLUMN branch.order_version IS '目录顺序版本号';

-- 单本作品偏好覆盖
CREATE TABLE project_override (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    feature text NOT NULL,
    mode text NOT NULL,
    value_json jsonb,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (mode IN ('inherit', 'on', 'off', 'custom'))
);
COMMENT ON TABLE project_override IS '单本作品偏好覆盖';
COMMENT ON COLUMN project_override.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN project_override.project_id IS '所属作品';
COMMENT ON COLUMN project_override.feature IS '功能代码';
COMMENT ON COLUMN project_override.mode IS '使用模式';
COMMENT ON COLUMN project_override.value_json IS '作品个性配置';
CREATE UNIQUE INDEX uq_project_override_live_1 ON project_override (project_id, feature) WHERE NOT is_deleted;

-- 卷与目录排序
CREATE TABLE volume (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    title text NOT NULL,
    sort_key bigint NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    UNIQUE (owner_id, project_id, branch_id, id)
);
COMMENT ON TABLE volume IS '卷与目录排序';
COMMENT ON COLUMN volume.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN volume.project_id IS '所属作品';
COMMENT ON COLUMN volume.branch_id IS '所属剧情分支';
COMMENT ON COLUMN volume.title IS '标题';
COMMENT ON COLUMN volume.sort_key IS '目录位置';
CREATE INDEX ix_volume_1 ON volume (branch_id, sort_key, id);

-- 章节身份、分类与排序
CREATE TABLE chapter (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    volume_id uuid,
    title text NOT NULL,
    sort_key bigint NOT NULL,
    chapter_kind text NOT NULL DEFAULT 'body',
    display_number text,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (chapter_kind IN ('prologue', 'body', 'extra', 'epilogue')),
    UNIQUE (owner_id, project_id, branch_id, id)
);
COMMENT ON TABLE chapter IS '章节身份、分类与排序';
COMMENT ON COLUMN chapter.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN chapter.project_id IS '所属作品';
COMMENT ON COLUMN chapter.branch_id IS '所属剧情分支';
COMMENT ON COLUMN chapter.volume_id IS '所属卷，空为未分卷';
COMMENT ON COLUMN chapter.title IS '标题';
COMMENT ON COLUMN chapter.sort_key IS '稳定排序键';
COMMENT ON COLUMN chapter.chapter_kind IS '章节类别';
COMMENT ON COLUMN chapter.display_number IS '展示编号，非主键';
CREATE INDEX ix_chapter_1 ON chapter (branch_id, volume_id, sort_key, id);

-- 章内不可变正文版本
CREATE TABLE revision (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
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
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (seq > 0),
    CHECK (schema_version > 0),
    CHECK (word_count >= 0),
    CHECK (parent_id IS NULL OR parent_id <> id),
    UNIQUE (chapter_id, seq),
    UNIQUE (owner_id, project_id, branch_id, id),
    UNIQUE (owner_id, project_id, branch_id, chapter_id, id)
);
COMMENT ON TABLE revision IS '章内不可变正文版本';
COMMENT ON COLUMN revision.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN revision.project_id IS '所属作品';
COMMENT ON COLUMN revision.branch_id IS '所属剧情分支';
COMMENT ON COLUMN revision.chapter_id IS '所属章节';
COMMENT ON COLUMN revision.seq IS '单调递增的序号';
COMMENT ON COLUMN revision.parent_id IS '上级记录';
COMMENT ON COLUMN revision.content_json IS '带段落标识的结构化正文';
COMMENT ON COLUMN revision.plain_text IS '同版检索正文';
COMMENT ON COLUMN revision.schema_version IS '序列化格式版本';
COMMENT ON COLUMN revision.checksum IS '内容校验值';
COMMENT ON COLUMN revision.origin IS '写入来源';
COMMENT ON COLUMN revision.word_count IS '正文非空白字符数，含标点';

-- 当前草稿与有效定稿双指针
CREATE TABLE chapter_head (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    chapter_id uuid NOT NULL,
    draft_id uuid NOT NULL,
    final_id uuid,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    UNIQUE (chapter_id)
);
COMMENT ON TABLE chapter_head IS '当前草稿与有效定稿双指针';
COMMENT ON COLUMN chapter_head.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN chapter_head.project_id IS '所属作品';
COMMENT ON COLUMN chapter_head.branch_id IS '所属剧情分支';
COMMENT ON COLUMN chapter_head.chapter_id IS '所属章节';
COMMENT ON COLUMN chapter_head.draft_id IS '当前草稿版本';
COMMENT ON COLUMN chapter_head.final_id IS '当前生效定稿版本';

-- 作者定稿和撤销记录
CREATE TABLE finalization (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    chapter_id uuid NOT NULL,
    revision_id uuid NOT NULL,
    approved_by uuid NOT NULL,
    confirmed_at timestamptz NOT NULL,
    revoked_at timestamptz,
    replaced_at timestamptz,
    operation_id uuid NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (approved_by = owner_id),
    CHECK (revoked_at IS NULL OR replaced_at IS NULL),
    UNIQUE (chapter_id, operation_id)
);
COMMENT ON TABLE finalization IS '作者定稿和撤销记录';
COMMENT ON COLUMN finalization.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN finalization.project_id IS '所属作品';
COMMENT ON COLUMN finalization.branch_id IS '所属剧情分支';
COMMENT ON COLUMN finalization.chapter_id IS '所属章节';
COMMENT ON COLUMN finalization.revision_id IS '对应的不可变正文版本';
COMMENT ON COLUMN finalization.approved_by IS '终审作者';
COMMENT ON COLUMN finalization.confirmed_at IS '定稿时间';
COMMENT ON COLUMN finalization.revoked_at IS '撤销时间';
COMMENT ON COLUMN finalization.replaced_at IS '被新版本替换时间';
COMMENT ON COLUMN finalization.operation_id IS '业务操作标识，用于去重';
CREATE INDEX ix_finalization_1 ON finalization (chapter_id, confirmed_at);

-- 拆章、合章与改稿后段落映射
CREATE TABLE paragraph_map (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    old_revision uuid NOT NULL,
    old_paragraph uuid NOT NULL,
    new_revision uuid NOT NULL,
    new_paragraph uuid NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    UNIQUE (old_revision, old_paragraph, new_revision, new_paragraph)
);
COMMENT ON TABLE paragraph_map IS '拆章、合章与改稿后段落映射';
COMMENT ON COLUMN paragraph_map.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN paragraph_map.project_id IS '所属作品';
COMMENT ON COLUMN paragraph_map.branch_id IS '所属剧情分支';
COMMENT ON COLUMN paragraph_map.old_revision IS '原版本';
COMMENT ON COLUMN paragraph_map.old_paragraph IS '原段落';
COMMENT ON COLUMN paragraph_map.new_revision IS '新版本';
COMMENT ON COLUMN paragraph_map.new_paragraph IS '新段落';
CREATE INDEX ix_paragraph_map_1 ON paragraph_map (new_revision, new_paragraph);

-- 批注、书签与原选区
CREATE TABLE annotation (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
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
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (kind IN ('comment', 'bookmark')),
    CHECK (range_start >= 0 AND range_end >= range_start)
);
COMMENT ON TABLE annotation IS '批注、书签与原选区';
COMMENT ON COLUMN annotation.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN annotation.project_id IS '所属作品';
COMMENT ON COLUMN annotation.branch_id IS '所属剧情分支';
COMMENT ON COLUMN annotation.chapter_id IS '所属章节';
COMMENT ON COLUMN annotation.revision_id IS '对应的不可变正文版本';
COMMENT ON COLUMN annotation.paragraph_id IS '正文内稳定段落标识';
COMMENT ON COLUMN annotation.range_start IS '起始字符位置（含）';
COMMENT ON COLUMN annotation.range_end IS '结束字符位置（不含）';
COMMENT ON COLUMN annotation.kind IS '业务类型';
COMMENT ON COLUMN annotation.body IS '批注文字';
COMMENT ON COLUMN annotation.current_revision_id IS '当前定位版本';
COMMENT ON COLUMN annotation.current_anchor IS '重定位后的段落与选区';
COMMENT ON COLUMN annotation.status IS '业务状态，独立于启用与删除标识';
CREATE INDEX ix_annotation_1 ON annotation (branch_id, chapter_id, status);

-- 锁定段与候选应用边界
CREATE TABLE protected_range (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    chapter_id uuid NOT NULL,
    revision_id uuid NOT NULL,
    paragraph_id uuid NOT NULL,
    range_start integer NOT NULL,
    range_end integer NOT NULL,
    reason text,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (range_start >= 0 AND range_end > range_start)
);
COMMENT ON TABLE protected_range IS '锁定段与候选应用边界';
COMMENT ON COLUMN protected_range.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN protected_range.project_id IS '所属作品';
COMMENT ON COLUMN protected_range.branch_id IS '所属剧情分支';
COMMENT ON COLUMN protected_range.chapter_id IS '所属章节';
COMMENT ON COLUMN protected_range.revision_id IS '对应的不可变正文版本';
COMMENT ON COLUMN protected_range.paragraph_id IS '正文内稳定段落标识';
COMMENT ON COLUMN protected_range.range_start IS '起始字符位置（含）';
COMMENT ON COLUMN protected_range.range_end IS '结束字符位置（不含）';
COMMENT ON COLUMN protected_range.reason IS '原因说明';
CREATE INDEX ix_protected_range_1 ON protected_range (revision_id, paragraph_id);

-- 个人设备在作品内的编辑器现场
CREATE TABLE workspace_state (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    device_id uuid NOT NULL,
    layout_key text NOT NULL,
    state_json jsonb NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL))
);
COMMENT ON TABLE workspace_state IS '个人设备在作品内的编辑器现场';
COMMENT ON COLUMN workspace_state.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN workspace_state.project_id IS '所属作品';
COMMENT ON COLUMN workspace_state.branch_id IS '所属剧情分支';
COMMENT ON COLUMN workspace_state.device_id IS '当前设备布局';
COMMENT ON COLUMN workspace_state.layout_key IS '布局标识';
COMMENT ON COLUMN workspace_state.state_json IS '多标签、光标、滚动位置与面板';
CREATE UNIQUE INDEX uq_workspace_state_live_1 ON workspace_state (branch_id, device_id) WHERE NOT is_deleted;

-- 离线建章永久去重映射
CREATE TABLE offline_chapter (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    client_chapter_id uuid NOT NULL,
    chapter_id uuid NOT NULL,
    operation_id uuid NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    UNIQUE (branch_id, client_chapter_id),
    UNIQUE (branch_id, chapter_id)
);
COMMENT ON TABLE offline_chapter IS '离线建章永久去重映射';
COMMENT ON COLUMN offline_chapter.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN offline_chapter.project_id IS '所属作品';
COMMENT ON COLUMN offline_chapter.branch_id IS '所属剧情分支';
COMMENT ON COLUMN offline_chapter.client_chapter_id IS '本机章标识';
COMMENT ON COLUMN offline_chapter.chapter_id IS '所属章节';
COMMENT ON COLUMN offline_chapter.operation_id IS '业务操作标识，用于去重';

-- 本书同一时点的版本快照
CREATE TABLE snapshot (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    reason text NOT NULL,
    order_version bigint NOT NULL,
    manifest_hash text NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    UNIQUE (owner_id, project_id, branch_id, id)
);
COMMENT ON TABLE snapshot IS '本书同一时点的版本快照';
COMMENT ON COLUMN snapshot.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN snapshot.project_id IS '所属作品';
COMMENT ON COLUMN snapshot.branch_id IS '所属剧情分支';
COMMENT ON COLUMN snapshot.reason IS '原因说明';
COMMENT ON COLUMN snapshot.order_version IS '目录顺序版本号';
COMMENT ON COLUMN snapshot.manifest_hash IS '内容清单校验值';
CREATE INDEX ix_snapshot_1 ON snapshot (branch_id, created_at);

-- 快照中的正文版本与资料副本
CREATE TABLE snapshot_item (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    snapshot_id uuid NOT NULL,
    object_kind text NOT NULL,
    object_id uuid NOT NULL,
    revision_id uuid,
    frozen_data jsonb,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK ((object_kind = 'chapter' AND revision_id IS NOT NULL) OR (object_kind <> 'chapter' AND revision_id IS NULL AND frozen_data IS NOT NULL)),
    UNIQUE (snapshot_id, object_kind, object_id)
);
COMMENT ON TABLE snapshot_item IS '快照中的正文版本与资料副本';
COMMENT ON COLUMN snapshot_item.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN snapshot_item.project_id IS '所属作品';
COMMENT ON COLUMN snapshot_item.branch_id IS '所属剧情分支';
COMMENT ON COLUMN snapshot_item.snapshot_id IS '一致性快照';
COMMENT ON COLUMN snapshot_item.object_kind IS '正文或设定等对象类型';
COMMENT ON COLUMN snapshot_item.object_id IS '对象原始标识';
COMMENT ON COLUMN snapshot_item.revision_id IS '对应的不可变正文版本';
COMMENT ON COLUMN snapshot_item.frozen_data IS '非正文对象的不可变副本';

-- 批量整理、替换与撤销历史
CREATE TABLE chapter_operation (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    kind text NOT NULL,
    before_snapshot_id uuid NOT NULL,
    after_snapshot_id uuid NOT NULL,
    affected_ids jsonb NOT NULL,
    inverse_of uuid,
    actor_id uuid NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    UNIQUE (owner_id, project_id, branch_id, id)
);
COMMENT ON TABLE chapter_operation IS '批量整理、替换与撤销历史';
COMMENT ON COLUMN chapter_operation.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN chapter_operation.project_id IS '所属作品';
COMMENT ON COLUMN chapter_operation.branch_id IS '所属剧情分支';
COMMENT ON COLUMN chapter_operation.kind IS '业务类型';
COMMENT ON COLUMN chapter_operation.before_snapshot_id IS '操作前快照';
COMMENT ON COLUMN chapter_operation.after_snapshot_id IS '操作后快照';
COMMENT ON COLUMN chapter_operation.affected_ids IS '受影响的章与引用清单';
COMMENT ON COLUMN chapter_operation.inverse_of IS '被撤销的原操作';
COMMENT ON COLUMN chapter_operation.actor_id IS '触发操作的账号';
CREATE INDEX ix_chapter_operation_1 ON chapter_operation (branch_id, created_at);

-- 初次或追加导入的私有预览
CREATE TABLE import_job (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    file_id uuid NOT NULL,
    manifest_hash text NOT NULL,
    mode text NOT NULL,
    mapping jsonb NOT NULL,
    order_version bigint NOT NULL,
    status text NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (mode IN ('new', 'append'))
);
COMMENT ON TABLE import_job IS '初次或追加导入的私有预览';
COMMENT ON COLUMN import_job.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN import_job.project_id IS '所属作品';
COMMENT ON COLUMN import_job.branch_id IS '所属剧情分支';
COMMENT ON COLUMN import_job.file_id IS '私有文件';
COMMENT ON COLUMN import_job.manifest_hash IS '原稿目录及内容校验值';
COMMENT ON COLUMN import_job.mode IS '使用模式';
COMMENT ON COLUMN import_job.mapping IS '章界、比较及修订方案';
COMMENT ON COLUMN import_job.order_version IS '目录顺序版本号';
COMMENT ON COLUMN import_job.status IS '业务状态，独立于启用与删除标识';
CREATE INDEX ix_import_job_1 ON import_job (branch_id, status);

-- 定稿交接、悬念与作者手记
CREATE TABLE chapter_handoff (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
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
    approved_at timestamptz,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL))
);
COMMENT ON TABLE chapter_handoff IS '定稿交接、悬念与作者手记';
COMMENT ON COLUMN chapter_handoff.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN chapter_handoff.project_id IS '所属作品';
COMMENT ON COLUMN chapter_handoff.branch_id IS '所属剧情分支';
COMMENT ON COLUMN chapter_handoff.chapter_id IS '所属章节';
COMMENT ON COLUMN chapter_handoff.revision_id IS '对应的不可变正文版本';
COMMENT ON COLUMN chapter_handoff.status IS '业务状态，独立于启用与删除标识';
COMMENT ON COLUMN chapter_handoff.summary IS '内容摘要';
COMMENT ON COLUMN chapter_handoff.pending_items IS '开放问题和下一章待办，分区保存';
COMMENT ON COLUMN chapter_handoff.source_refs IS '同版提取项及原文定位';
COMMENT ON COLUMN chapter_handoff.author_notes IS '作者手记';
COMMENT ON COLUMN chapter_handoff.approved_at IS '审核通过时间';
CREATE UNIQUE INDEX uq_chapter_handoff_live_1 ON chapter_handoff (chapter_id, revision_id) WHERE NOT is_deleted;

-- ══ 故事资料、剧情与长期记忆 ══
-- 作品世界和背景规则
CREATE TABLE world (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    name text NOT NULL,
    description text,
    rules jsonb NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    UNIQUE (owner_id, project_id, branch_id, id)
);
COMMENT ON TABLE world IS '作品世界和背景规则';
COMMENT ON COLUMN world.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN world.project_id IS '所属作品';
COMMENT ON COLUMN world.branch_id IS '所属剧情分支';
COMMENT ON COLUMN world.name IS '显示名称';
COMMENT ON COLUMN world.description IS '世界背景';
COMMENT ON COLUMN world.rules IS '规则、限制及例外';
CREATE INDEX ix_world_1 ON world (branch_id, name);

-- 可版本化的角色与设定字段模板
CREATE TABLE entity_type (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    world_id uuid NOT NULL,
    definition_id uuid NOT NULL,
    version integer NOT NULL,
    name text NOT NULL,
    schema_json jsonb NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (version > 0),
    UNIQUE (branch_id, definition_id, version),
    UNIQUE (owner_id, project_id, branch_id, world_id, id)
);
COMMENT ON TABLE entity_type IS '可版本化的角色与设定字段模板';
COMMENT ON COLUMN entity_type.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN entity_type.project_id IS '所属作品';
COMMENT ON COLUMN entity_type.branch_id IS '所属剧情分支';
COMMENT ON COLUMN entity_type.world_id IS '所属世界';
COMMENT ON COLUMN entity_type.definition_id IS '跨版本稳定定义标识';
COMMENT ON COLUMN entity_type.version IS '业务内容版本号';
COMMENT ON COLUMN entity_type.name IS '显示名称';
COMMENT ON COLUMN entity_type.schema_json IS '自定义字段定义';

-- 人物、地点、势力与物品
CREATE TABLE entity (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    world_id uuid NOT NULL,
    type_id uuid NOT NULL,
    name text NOT NULL,
    normalized text NOT NULL,
    attributes jsonb NOT NULL,
    locked boolean NOT NULL DEFAULT false,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    UNIQUE (owner_id, project_id, branch_id, id)
);
COMMENT ON TABLE entity IS '人物、地点、势力与物品';
COMMENT ON COLUMN entity.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN entity.project_id IS '所属作品';
COMMENT ON COLUMN entity.branch_id IS '所属剧情分支';
COMMENT ON COLUMN entity.world_id IS '所属世界';
COMMENT ON COLUMN entity.type_id IS '类型模板版本';
COMMENT ON COLUMN entity.name IS '显示名称';
COMMENT ON COLUMN entity.normalized IS '规范化检索值';
COMMENT ON COLUMN entity.attributes IS '自定义属性';
COMMENT ON COLUMN entity.locked IS '设定是否锁定';
CREATE INDEX ix_entity_1 ON entity (branch_id, normalized);

-- 人物与设定的别名检索
CREATE TABLE alias (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    entity_id uuid NOT NULL,
    alias text NOT NULL,
    normalized text NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL))
);
COMMENT ON TABLE alias IS '人物与设定的别名检索';
COMMENT ON COLUMN alias.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN alias.project_id IS '所属作品';
COMMENT ON COLUMN alias.branch_id IS '所属剧情分支';
COMMENT ON COLUMN alias.entity_id IS '故事实体';
COMMENT ON COLUMN alias.alias IS '别名';
COMMENT ON COLUMN alias.normalized IS '规范化检索值';
CREATE UNIQUE INDEX uq_alias_live_1 ON alias (entity_id, normalized) WHERE NOT is_deleted;
CREATE INDEX ix_alias_1 ON alias (branch_id, normalized);

-- 故事时间和读者获知顺序
CREATE TABLE branch_clock (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    chapter_id uuid NOT NULL,
    story_time bigint,
    disclosure_order bigint NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL))
);
COMMENT ON TABLE branch_clock IS '故事时间和读者获知顺序';
COMMENT ON COLUMN branch_clock.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN branch_clock.project_id IS '所属作品';
COMMENT ON COLUMN branch_clock.branch_id IS '所属剧情分支';
COMMENT ON COLUMN branch_clock.chapter_id IS '所属章节';
COMMENT ON COLUMN branch_clock.story_time IS '叙事时间刻度';
COMMENT ON COLUMN branch_clock.disclosure_order IS '披露顺序';
CREATE UNIQUE INDEX uq_branch_clock_live_1 ON branch_clock (branch_id, chapter_id) WHERE NOT is_deleted;
CREATE INDEX ix_branch_clock_1 ON branch_clock (branch_id, disclosure_order);

-- 树形大纲、章纲及剧情卡
CREATE TABLE outline_node (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    parent_id uuid,
    chapter_id uuid,
    title text NOT NULL,
    kind text NOT NULL,
    position bigint NOT NULL,
    body text NOT NULL,
    locked boolean NOT NULL DEFAULT false,
    revision_no integer NOT NULL DEFAULT 1,
    status text NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (parent_id IS NULL OR parent_id <> id),
    UNIQUE (owner_id, project_id, branch_id, id)
);
COMMENT ON TABLE outline_node IS '树形大纲、章纲及剧情卡';
COMMENT ON COLUMN outline_node.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN outline_node.project_id IS '所属作品';
COMMENT ON COLUMN outline_node.branch_id IS '所属剧情分支';
COMMENT ON COLUMN outline_node.parent_id IS '上级记录';
COMMENT ON COLUMN outline_node.chapter_id IS '所属章节';
COMMENT ON COLUMN outline_node.title IS '标题';
COMMENT ON COLUMN outline_node.kind IS '业务类型';
COMMENT ON COLUMN outline_node.position IS '排序位置';
COMMENT ON COLUMN outline_node.body IS '计划内容';
COMMENT ON COLUMN outline_node.locked IS '是否锁定';
COMMENT ON COLUMN outline_node.revision_no IS '大纲业务版本';
COMMENT ON COLUMN outline_node.status IS '业务状态，独立于启用与删除标识';
CREATE INDEX ix_outline_node_1 ON outline_node (branch_id, parent_id, position);

-- 自由策划、向导及对话备选
CREATE TABLE planning_item (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    mode text NOT NULL,
    outline_id uuid,
    proposal jsonb NOT NULL,
    status text NOT NULL,
    locked boolean NOT NULL DEFAULT false,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL))
);
COMMENT ON TABLE planning_item IS '自由策划、向导及对话备选';
COMMENT ON COLUMN planning_item.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN planning_item.project_id IS '所属作品';
COMMENT ON COLUMN planning_item.branch_id IS '所属剧情分支';
COMMENT ON COLUMN planning_item.mode IS '使用模式';
COMMENT ON COLUMN planning_item.outline_id IS '关联大纲';
COMMENT ON COLUMN planning_item.proposal IS '作者输入或备选方案';
COMMENT ON COLUMN planning_item.status IS '业务状态，独立于启用与删除标识';
COMMENT ON COLUMN planning_item.locked IS '是否锁定';
CREATE INDEX ix_planning_item_1 ON planning_item (branch_id, status);

-- 主线及支线
CREATE TABLE plotline (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    title text NOT NULL,
    summary text,
    status text NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    UNIQUE (owner_id, project_id, branch_id, id)
);
COMMENT ON TABLE plotline IS '主线及支线';
COMMENT ON COLUMN plotline.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN plotline.project_id IS '所属作品';
COMMENT ON COLUMN plotline.branch_id IS '所属剧情分支';
COMMENT ON COLUMN plotline.title IS '标题';
COMMENT ON COLUMN plotline.summary IS '内容摘要';
COMMENT ON COLUMN plotline.status IS '业务状态，独立于启用与删除标识';

-- 剧情线与大纲的多对多关联
CREATE TABLE plotline_link (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    plotline_id uuid NOT NULL,
    outline_id uuid NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL))
);
COMMENT ON TABLE plotline_link IS '剧情线与大纲的多对多关联';
COMMENT ON COLUMN plotline_link.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN plotline_link.project_id IS '所属作品';
COMMENT ON COLUMN plotline_link.branch_id IS '所属剧情分支';
COMMENT ON COLUMN plotline_link.plotline_id IS '剧情线';
COMMENT ON COLUMN plotline_link.outline_id IS '大纲节点';
CREATE UNIQUE INDEX uq_plotline_link_live_1 ON plotline_link (plotline_id, outline_id) WHERE NOT is_deleted;
CREATE INDEX ix_plotline_link_1 ON plotline_link (outline_id);

-- 伏笔计划和回收状态
CREATE TABLE foreshadow (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    title text NOT NULL,
    status text NOT NULL,
    planned_chapter_id uuid,
    note text,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    UNIQUE (owner_id, project_id, branch_id, id)
);
COMMENT ON TABLE foreshadow IS '伏笔计划和回收状态';
COMMENT ON COLUMN foreshadow.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN foreshadow.project_id IS '所属作品';
COMMENT ON COLUMN foreshadow.branch_id IS '所属剧情分支';
COMMENT ON COLUMN foreshadow.title IS '标题';
COMMENT ON COLUMN foreshadow.status IS '业务状态，独立于启用与删除标识';
COMMENT ON COLUMN foreshadow.planned_chapter_id IS '预计回收章';
COMMENT ON COLUMN foreshadow.note IS '补充说明';
CREATE INDEX ix_foreshadow_1 ON foreshadow (branch_id, status);

-- 伏笔埋设、强化、延期和回收记录
CREATE TABLE foreshadow_event (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    foreshadow_id uuid NOT NULL,
    chapter_id uuid NOT NULL,
    revision_id uuid NOT NULL,
    action text NOT NULL,
    note text,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL))
);
COMMENT ON TABLE foreshadow_event IS '伏笔埋设、强化、延期和回收记录';
COMMENT ON COLUMN foreshadow_event.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN foreshadow_event.project_id IS '所属作品';
COMMENT ON COLUMN foreshadow_event.branch_id IS '所属剧情分支';
COMMENT ON COLUMN foreshadow_event.foreshadow_id IS '伏笔';
COMMENT ON COLUMN foreshadow_event.chapter_id IS '所属章节';
COMMENT ON COLUMN foreshadow_event.revision_id IS '对应的不可变正文版本';
COMMENT ON COLUMN foreshadow_event.action IS '业务动作';
COMMENT ON COLUMN foreshadow_event.note IS '补充说明';
CREATE INDEX ix_foreshadow_event_1 ON foreshadow_event (foreshadow_id, created_at);

-- 发生于已知章节的故事事件
CREATE TABLE story_event (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    chapter_id uuid NOT NULL,
    revision_id uuid NOT NULL,
    title text NOT NULL,
    story_time bigint,
    status text NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    UNIQUE (owner_id, project_id, branch_id, id)
);
COMMENT ON TABLE story_event IS '发生于已知章节的故事事件';
COMMENT ON COLUMN story_event.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN story_event.project_id IS '所属作品';
COMMENT ON COLUMN story_event.branch_id IS '所属剧情分支';
COMMENT ON COLUMN story_event.chapter_id IS '所属章节';
COMMENT ON COLUMN story_event.revision_id IS '对应的不可变正文版本';
COMMENT ON COLUMN story_event.title IS '标题';
COMMENT ON COLUMN story_event.story_time IS '事件发生次序';
COMMENT ON COLUMN story_event.status IS '业务状态，独立于启用与删除标识';
CREATE INDEX ix_story_event_1 ON story_event (branch_id, story_time);

-- 按事实类型配置审核策略
CREATE TABLE memory_policy (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    fact_kind text NOT NULL,
    mode text NOT NULL,
    version integer NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (mode IN ('strict', 'balanced', 'automatic')),
    CHECK (version > 0)
);
COMMENT ON TABLE memory_policy IS '按事实类型配置审核策略';
COMMENT ON COLUMN memory_policy.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN memory_policy.project_id IS '所属作品';
COMMENT ON COLUMN memory_policy.fact_kind IS '事实类型';
COMMENT ON COLUMN memory_policy.mode IS '使用模式';
COMMENT ON COLUMN memory_policy.version IS '业务内容版本号';
CREATE UNIQUE INDEX uq_memory_policy_live_1 ON memory_policy (project_id, fact_kind) WHERE NOT is_deleted;

-- 手记、记忆候选及已确认事实
CREATE TABLE fact (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    kind text NOT NULL,
    body text NOT NULL,
    status text NOT NULL,
    importance text NOT NULL,
    policy_version integer NOT NULL,
    origin text NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (status IN ('pending', 'accepted', 'rejected', 'revoked', 'stale')),
    UNIQUE (owner_id, project_id, branch_id, id)
);
COMMENT ON TABLE fact IS '手记、记忆候选及已确认事实';
COMMENT ON COLUMN fact.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN fact.project_id IS '所属作品';
COMMENT ON COLUMN fact.branch_id IS '所属剧情分支';
COMMENT ON COLUMN fact.kind IS '业务类型';
COMMENT ON COLUMN fact.body IS '事实内容';
COMMENT ON COLUMN fact.status IS '业务状态，独立于启用与删除标识';
COMMENT ON COLUMN fact.importance IS '重要程度';
COMMENT ON COLUMN fact.policy_version IS '审核时使用的策略版本';
COMMENT ON COLUMN fact.origin IS '写入来源';
CREATE INDEX ix_fact_1 ON fact (branch_id, status, kind);

-- 事实的版本化原文依据
CREATE TABLE fact_source (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    fact_id uuid NOT NULL,
    chapter_id uuid NOT NULL,
    revision_id uuid NOT NULL,
    paragraph_id uuid NOT NULL,
    quote text NOT NULL,
    checksum text NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    UNIQUE (owner_id, project_id, branch_id, id)
);
COMMENT ON TABLE fact_source IS '事实的版本化原文依据';
COMMENT ON COLUMN fact_source.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN fact_source.project_id IS '所属作品';
COMMENT ON COLUMN fact_source.branch_id IS '所属剧情分支';
COMMENT ON COLUMN fact_source.fact_id IS '关联的故事事实';
COMMENT ON COLUMN fact_source.chapter_id IS '所属章节';
COMMENT ON COLUMN fact_source.revision_id IS '对应的不可变正文版本';
COMMENT ON COLUMN fact_source.paragraph_id IS '正文内稳定段落标识';
COMMENT ON COLUMN fact_source.quote IS '核对短引';
COMMENT ON COLUMN fact_source.checksum IS '内容校验值';
CREATE INDEX ix_fact_source_1 ON fact_source (revision_id, fact_id);
CREATE INDEX ix_fact_source_2 ON fact_source (fact_id);

-- 作者或自动策略的审核历史
CREATE TABLE memory_decision (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    fact_id uuid NOT NULL,
    actor_id uuid NOT NULL,
    before_state text NOT NULL,
    after_state text NOT NULL,
    reason text,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL))
);
COMMENT ON TABLE memory_decision IS '作者或自动策略的审核历史';
COMMENT ON COLUMN memory_decision.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN memory_decision.project_id IS '所属作品';
COMMENT ON COLUMN memory_decision.branch_id IS '所属剧情分支';
COMMENT ON COLUMN memory_decision.fact_id IS '关联的故事事实';
COMMENT ON COLUMN memory_decision.actor_id IS '触发操作的账号';
COMMENT ON COLUMN memory_decision.before_state IS '审核前状态';
COMMENT ON COLUMN memory_decision.after_state IS '审核后状态';
COMMENT ON COLUMN memory_decision.reason IS '原因说明';
CREATE INDEX ix_memory_decision_1 ON memory_decision (fact_id, created_at);

-- 角色所知与主观误解
CREATE TABLE knowledge (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    character_id uuid NOT NULL,
    fact_id uuid NOT NULL,
    learned_at uuid NOT NULL,
    belief text NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL))
);
COMMENT ON TABLE knowledge IS '角色所知与主观误解';
COMMENT ON COLUMN knowledge.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN knowledge.project_id IS '所属作品';
COMMENT ON COLUMN knowledge.branch_id IS '所属剧情分支';
COMMENT ON COLUMN knowledge.character_id IS '角色';
COMMENT ON COLUMN knowledge.fact_id IS '关联的故事事实';
COMMENT ON COLUMN knowledge.learned_at IS '获知章节';
COMMENT ON COLUMN knowledge.belief IS '相信、怀疑或误解';
CREATE INDEX ix_knowledge_1 ON knowledge (branch_id, character_id, learned_at);

-- 实体在事件前后的状态
CREATE TABLE entity_state (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    entity_id uuid NOT NULL,
    state_json jsonb NOT NULL,
    event_id uuid NOT NULL,
    source_id uuid NOT NULL,
    valid_from bigint NOT NULL,
    valid_to bigint,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (valid_to IS NULL OR valid_to > valid_from)
);
COMMENT ON TABLE entity_state IS '实体在事件前后的状态';
COMMENT ON COLUMN entity_state.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN entity_state.project_id IS '所属作品';
COMMENT ON COLUMN entity_state.branch_id IS '所属剧情分支';
COMMENT ON COLUMN entity_state.entity_id IS '故事实体';
COMMENT ON COLUMN entity_state.state_json IS '伤势、位置、持有物等';
COMMENT ON COLUMN entity_state.event_id IS '故事事件';
COMMENT ON COLUMN entity_state.source_id IS '依据记录';
COMMENT ON COLUMN entity_state.valid_from IS '生效起点';
COMMENT ON COLUMN entity_state.valid_to IS '失效边界，不含该位置';
CREATE INDEX ix_entity_state_1 ON entity_state (branch_id, entity_id, valid_from);

-- 有方向的人物及设定关系
CREATE TABLE relation (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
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
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (valid_to IS NULL OR valid_to > valid_from)
);
COMMENT ON TABLE relation IS '有方向的人物及设定关系';
COMMENT ON COLUMN relation.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN relation.project_id IS '所属作品';
COMMENT ON COLUMN relation.branch_id IS '所属剧情分支';
COMMENT ON COLUMN relation.subject_id IS '发起实体';
COMMENT ON COLUMN relation.predicate IS '关系类型';
COMMENT ON COLUMN relation.object_id IS '关联实体';
COMMENT ON COLUMN relation.event_id IS '故事事件';
COMMENT ON COLUMN relation.source_id IS '依据记录';
COMMENT ON COLUMN relation.valid_from IS '生效起点';
COMMENT ON COLUMN relation.valid_to IS '失效边界，不含该位置';
CREATE INDEX ix_relation_1 ON relation (branch_id, subject_id, valid_from);

-- 按版本生成的摘要与检索材料
CREATE TABLE derived_record (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    kind text NOT NULL,
    revision_id uuid NOT NULL,
    payload jsonb NOT NULL,
    status text NOT NULL,
    order_version bigint NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    UNIQUE (owner_id, project_id, branch_id, id)
);
COMMENT ON TABLE derived_record IS '按版本生成的摘要与检索材料';
COMMENT ON COLUMN derived_record.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN derived_record.project_id IS '所属作品';
COMMENT ON COLUMN derived_record.branch_id IS '所属剧情分支';
COMMENT ON COLUMN derived_record.kind IS '业务类型';
COMMENT ON COLUMN derived_record.revision_id IS '对应的不可变正文版本';
COMMENT ON COLUMN derived_record.payload IS '摘要或索引定位信息';
COMMENT ON COLUMN derived_record.status IS '业务状态，独立于启用与删除标识';
COMMENT ON COLUMN derived_record.order_version IS '目录顺序版本号';
CREATE INDEX ix_derived_record_1 ON derived_record (revision_id, status);

-- 原文版本到派生对象的依赖边
CREATE TABLE dependency (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    source_version uuid NOT NULL,
    derived_id uuid NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    UNIQUE (source_version, derived_id)
);
COMMENT ON TABLE dependency IS '原文版本到派生对象的依赖边';
COMMENT ON COLUMN dependency.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN dependency.project_id IS '所属作品';
COMMENT ON COLUMN dependency.branch_id IS '所属剧情分支';
COMMENT ON COLUMN dependency.source_version IS '依赖的正文版本';
COMMENT ON COLUMN dependency.derived_id IS '派生记录';
CREATE INDEX ix_dependency_1 ON dependency (derived_id);

-- 换版与撤回的即时失效记录
CREATE TABLE invalidation (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    invalid_version uuid NOT NULL,
    invalidated_at timestamptz NOT NULL,
    reason text NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL))
);
COMMENT ON TABLE invalidation IS '换版与撤回的即时失效记录';
COMMENT ON COLUMN invalidation.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN invalidation.project_id IS '所属作品';
COMMENT ON COLUMN invalidation.branch_id IS '所属剧情分支';
COMMENT ON COLUMN invalidation.invalid_version IS '停用的正文版本';
COMMENT ON COLUMN invalidation.invalidated_at IS '停止生效时间';
COMMENT ON COLUMN invalidation.reason IS '原因说明';
CREATE INDEX ix_invalidation_1 ON invalidation (invalid_version, invalidated_at);

-- ══ 个人素材、文风与模型 ══
-- 私人素材、笔记及灵感
CREATE TABLE asset (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    title text NOT NULL,
    kind text NOT NULL,
    file_id uuid,
    body text,
    checksum text NOT NULL,
    tags jsonb NOT NULL,
    source_label text,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (file_id IS NOT NULL OR body IS NOT NULL),
    UNIQUE (owner_id, id)
);
COMMENT ON TABLE asset IS '私人素材、笔记及灵感';
COMMENT ON COLUMN asset.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN asset.title IS '标题';
COMMENT ON COLUMN asset.kind IS '业务类型';
COMMENT ON COLUMN asset.file_id IS '私有文件';
COMMENT ON COLUMN asset.body IS '纯文本内容';
COMMENT ON COLUMN asset.checksum IS '内容校验值';
COMMENT ON COLUMN asset.tags IS '个人标签';
COMMENT ON COLUMN asset.source_label IS '来源提示，不附原书正文';
CREATE INDEX ix_asset_1 ON asset (owner_id, kind, updated_at);

-- 私人素材按书授权
CREATE TABLE resource_grant (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    asset_id uuid NOT NULL,
    revoked_at timestamptz,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    UNIQUE (owner_id, project_id, id)
);
COMMENT ON TABLE resource_grant IS '私人素材按书授权';
COMMENT ON COLUMN resource_grant.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN resource_grant.project_id IS '所属作品';
COMMENT ON COLUMN resource_grant.asset_id IS '私人素材';
COMMENT ON COLUMN resource_grant.revoked_at IS '撤销时间';
CREATE UNIQUE INDEX uq_resource_grant_live_1 ON resource_grant (project_id, asset_id) WHERE NOT is_deleted;

-- 章节对授权素材的引用
CREATE TABLE resource_reference (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    revision_id uuid NOT NULL,
    grant_id uuid NOT NULL,
    paragraph_id uuid NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL))
);
COMMENT ON TABLE resource_reference IS '章节对授权素材的引用';
COMMENT ON COLUMN resource_reference.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN resource_reference.project_id IS '所属作品';
COMMENT ON COLUMN resource_reference.branch_id IS '所属剧情分支';
COMMENT ON COLUMN resource_reference.revision_id IS '对应的不可变正文版本';
COMMENT ON COLUMN resource_reference.grant_id IS '引用的授权记录';
COMMENT ON COLUMN resource_reference.paragraph_id IS '正文内稳定段落标识';
CREATE INDEX ix_resource_reference_1 ON resource_reference (grant_id, revision_id);

-- 文风档案的版本和适用范围
CREATE TABLE style_profile (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    definition_id uuid NOT NULL,
    scene text NOT NULL,
    version integer NOT NULL,
    method_text text NOT NULL,
    sample_refs jsonb NOT NULL,
    approval text NOT NULL,
    approved_at timestamptz,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (approval IN ('pending', 'approved', 'rejected', 'revoked')),
    CHECK (approval <> 'approved' OR approved_at IS NOT NULL),
    UNIQUE (project_id, definition_id, version),
    UNIQUE (owner_id, project_id, id, version)
);
COMMENT ON TABLE style_profile IS '文风档案的版本和适用范围';
COMMENT ON COLUMN style_profile.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN style_profile.project_id IS '所属作品';
COMMENT ON COLUMN style_profile.definition_id IS '跨版本稳定定义标识';
COMMENT ON COLUMN style_profile.scene IS '适用场景';
COMMENT ON COLUMN style_profile.version IS '业务内容版本号';
COMMENT ON COLUMN style_profile.method_text IS '审核过的写法';
COMMENT ON COLUMN style_profile.sample_refs IS '同书获准样本清单';
COMMENT ON COLUMN style_profile.approval IS '授权审核状态';
COMMENT ON COLUMN style_profile.approved_at IS '审核通过时间';
CREATE INDEX ix_style_profile_1 ON style_profile (project_id, scene, approval);

-- 作品外发总开关
CREATE TABLE data_policy (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    external_allowed boolean NOT NULL DEFAULT false,
    policy_version integer NOT NULL DEFAULT 1,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    UNIQUE (project_id)
);
COMMENT ON TABLE data_policy IS '作品外发总开关';
COMMENT ON COLUMN data_policy.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN data_policy.project_id IS '所属作品';
COMMENT ON COLUMN data_policy.external_allowed IS '是否允许向外部模型发送';
COMMENT ON COLUMN data_policy.policy_version IS '审核时使用的策略版本';

-- 部署者核准的模型目标
CREATE TABLE approved_endpoint (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    endpoint text NOT NULL,
    private_network boolean NOT NULL,
    approved_at timestamptz NOT NULL,
    approved_by uuid NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL))
);
COMMENT ON TABLE approved_endpoint IS '部署者核准的模型目标';
COMMENT ON COLUMN approved_endpoint.endpoint IS '规范化目标地址';
COMMENT ON COLUMN approved_endpoint.private_network IS '是否属于私有服务';
COMMENT ON COLUMN approved_endpoint.approved_at IS '审核通过时间';
COMMENT ON COLUMN approved_endpoint.approved_by IS '核准管理员';
CREATE UNIQUE INDEX uq_approved_endpoint_live_1 ON approved_endpoint (endpoint) WHERE NOT is_deleted;

-- 作者服务地址、协议与密钥引用
CREATE TABLE model_connection (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    name text NOT NULL,
    endpoint text NOT NULL,
    protocol text NOT NULL,
    secret_ref text,
    endpoint_version bigint NOT NULL DEFAULT 1,
    authorized_version bigint,
    tested_at timestamptz,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (authorized_version IS NULL OR authorized_version <= endpoint_version),
    UNIQUE (owner_id, id)
);
COMMENT ON TABLE model_connection IS '作者服务地址、协议与密钥引用';
COMMENT ON COLUMN model_connection.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN model_connection.name IS '显示名称';
COMMENT ON COLUMN model_connection.endpoint IS '服务基础地址';
COMMENT ON COLUMN model_connection.protocol IS '请求协议';
COMMENT ON COLUMN model_connection.secret_ref IS '加密密钥存储引用';
COMMENT ON COLUMN model_connection.endpoint_version IS '目标版本';
COMMENT ON COLUMN model_connection.authorized_version IS '已授权目标版本';
COMMENT ON COLUMN model_connection.tested_at IS '上次测试时间';
CREATE INDEX ix_model_connection_1 ON model_connection (owner_id, name);

-- 模型能力、参数与可选计价
CREATE TABLE model_profile (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    connection_id uuid NOT NULL,
    model_name text NOT NULL,
    abilities jsonb NOT NULL,
    params jsonb NOT NULL,
    input_price numeric(24,10),
    output_price numeric(24,10),
    currency text,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (input_price >= 0 AND output_price >= 0),
    CHECK ((input_price IS NULL AND output_price IS NULL) OR currency IS NOT NULL),
    UNIQUE (owner_id, id)
);
COMMENT ON TABLE model_profile IS '模型能力、参数与可选计价';
COMMENT ON COLUMN model_profile.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN model_profile.connection_id IS '个人连接';
COMMENT ON COLUMN model_profile.model_name IS '模型名';
COMMENT ON COLUMN model_profile.abilities IS '模型能力';
COMMENT ON COLUMN model_profile.params IS '默认请求参数';
COMMENT ON COLUMN model_profile.input_price IS '每百万输入Token单价';
COMMENT ON COLUMN model_profile.output_price IS '每百万输出Token单价';
COMMENT ON COLUMN model_profile.currency IS '计价币种';
CREATE INDEX ix_model_profile_1 ON model_profile (owner_id, connection_id);

-- 作品的模型与备用连接授权
CREATE TABLE model_grant (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    model_profile_id uuid NOT NULL,
    endpoint_version bigint NOT NULL,
    purpose text NOT NULL,
    allow_fallback boolean NOT NULL DEFAULT false,
    revoked_at timestamptz,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL))
);
COMMENT ON TABLE model_grant IS '作品的模型与备用连接授权';
COMMENT ON COLUMN model_grant.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN model_grant.project_id IS '所属作品';
COMMENT ON COLUMN model_grant.model_profile_id IS '个人模型配置';
COMMENT ON COLUMN model_grant.endpoint_version IS '授权目标版本';
COMMENT ON COLUMN model_grant.purpose IS '使用节点或任务类型';
COMMENT ON COLUMN model_grant.allow_fallback IS '是否允许作为备用';
COMMENT ON COLUMN model_grant.revoked_at IS '撤销时间';
CREATE UNIQUE INDEX uq_model_grant_live_1 ON model_grant (project_id, model_profile_id, purpose) WHERE NOT is_deleted;

-- ══ 技能、智能体与工作流 ══
-- 技能独立版本
CREATE TABLE skill_version (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    definition_id uuid NOT NULL,
    version integer NOT NULL,
    title text NOT NULL,
    schema_version integer NOT NULL,
    definition jsonb NOT NULL,
    project_id uuid,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (version > 0),
    CHECK (schema_version > 0),
    UNIQUE (owner_id, definition_id, version),
    UNIQUE (owner_id, id)
);
COMMENT ON TABLE skill_version IS '技能独立版本';
COMMENT ON COLUMN skill_version.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN skill_version.definition_id IS '跨版本稳定定义标识';
COMMENT ON COLUMN skill_version.version IS '业务内容版本号';
COMMENT ON COLUMN skill_version.title IS '标题';
COMMENT ON COLUMN skill_version.schema_version IS '序列化格式版本';
COMMENT ON COLUMN skill_version.definition IS '带格式版本的定义与模板';
COMMENT ON COLUMN skill_version.project_id IS '仅在指定作品内可用，空为个人通用';

-- 智能体独立版本
CREATE TABLE agent_version (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    definition_id uuid NOT NULL,
    version integer NOT NULL,
    title text NOT NULL,
    schema_version integer NOT NULL,
    definition jsonb NOT NULL,
    project_id uuid,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (version > 0),
    CHECK (schema_version > 0),
    UNIQUE (owner_id, definition_id, version),
    UNIQUE (owner_id, id)
);
COMMENT ON TABLE agent_version IS '智能体独立版本';
COMMENT ON COLUMN agent_version.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN agent_version.definition_id IS '跨版本稳定定义标识';
COMMENT ON COLUMN agent_version.version IS '业务内容版本号';
COMMENT ON COLUMN agent_version.title IS '标题';
COMMENT ON COLUMN agent_version.schema_version IS '序列化格式版本';
COMMENT ON COLUMN agent_version.definition IS '带格式版本的定义与模板';
COMMENT ON COLUMN agent_version.project_id IS '仅在指定作品内可用，空为个人通用';

-- 工作流独立版本
CREATE TABLE flow_version (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    definition_id uuid NOT NULL,
    version integer NOT NULL,
    title text NOT NULL,
    schema_version integer NOT NULL,
    definition jsonb NOT NULL,
    project_id uuid,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (version > 0),
    CHECK (schema_version > 0),
    UNIQUE (owner_id, definition_id, version),
    UNIQUE (owner_id, id)
);
COMMENT ON TABLE flow_version IS '工作流独立版本';
COMMENT ON COLUMN flow_version.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN flow_version.definition_id IS '跨版本稳定定义标识';
COMMENT ON COLUMN flow_version.version IS '业务内容版本号';
COMMENT ON COLUMN flow_version.title IS '标题';
COMMENT ON COLUMN flow_version.schema_version IS '序列化格式版本';
COMMENT ON COLUMN flow_version.definition IS '带格式版本的定义与模板';
COMMENT ON COLUMN flow_version.project_id IS '仅在指定作品内可用，空为个人通用';

-- 节点、智能体与模型绑定
CREATE TABLE flow_binding (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    flow_version_id uuid NOT NULL,
    node_id text NOT NULL,
    agent_version_id uuid,
    model_profile_id uuid,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL))
);
COMMENT ON TABLE flow_binding IS '节点、智能体与模型绑定';
COMMENT ON COLUMN flow_binding.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN flow_binding.flow_version_id IS '流程版本';
COMMENT ON COLUMN flow_binding.node_id IS '流程定义内的节点标识';
COMMENT ON COLUMN flow_binding.agent_version_id IS '智能体版本';
COMMENT ON COLUMN flow_binding.model_profile_id IS '个人模型配置';
CREATE UNIQUE INDEX uq_flow_binding_live_1 ON flow_binding (flow_version_id, node_id) WHERE NOT is_deleted;

-- 智能体挂载的技能版本
CREATE TABLE skill_grant (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    agent_version_id uuid NOT NULL,
    skill_version_id uuid NOT NULL,
    scope text NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL))
);
COMMENT ON TABLE skill_grant IS '智能体挂载的技能版本';
COMMENT ON COLUMN skill_grant.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN skill_grant.agent_version_id IS '智能体版本';
COMMENT ON COLUMN skill_grant.skill_version_id IS '技能版本';
COMMENT ON COLUMN skill_grant.scope IS '适用范围';
CREATE UNIQUE INDEX uq_skill_grant_live_1 ON skill_grant (agent_version_id, skill_version_id, scope) WHERE NOT is_deleted;

-- 站内资源按版本送审
CREATE TABLE submission (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    kind text NOT NULL,
    source_version uuid NOT NULL,
    title text NOT NULL,
    sanitized_package jsonb NOT NULL,
    status text NOT NULL,
    reviewed_by uuid,
    reviewed_at timestamptz,
    note text,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL))
);
COMMENT ON TABLE submission IS '站内资源按版本送审';
COMMENT ON COLUMN submission.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN submission.kind IS '业务类型';
COMMENT ON COLUMN submission.source_version IS '作者私库提交版本';
COMMENT ON COLUMN submission.title IS '标题';
COMMENT ON COLUMN submission.sanitized_package IS '去私稿与凭据的分享包';
COMMENT ON COLUMN submission.status IS '业务状态，独立于启用与删除标识';
COMMENT ON COLUMN submission.reviewed_by IS '审核管理员';
COMMENT ON COLUMN submission.reviewed_at IS '处理时间';
COMMENT ON COLUMN submission.note IS '补充说明';
CREATE INDEX ix_submission_1 ON submission (status, created_at);

-- 审核后的独立公共副本
CREATE TABLE public_resource (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    submission_id uuid NOT NULL,
    title text NOT NULL,
    kind text NOT NULL,
    version integer NOT NULL,
    package jsonb NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    UNIQUE (submission_id)
);
COMMENT ON TABLE public_resource IS '审核后的独立公共副本';
COMMENT ON COLUMN public_resource.submission_id IS '通过审核的提交';
COMMENT ON COLUMN public_resource.title IS '标题';
COMMENT ON COLUMN public_resource.kind IS '业务类型';
COMMENT ON COLUMN public_resource.version IS '业务内容版本号';
COMMENT ON COLUMN public_resource.package IS '独立公共包，仅保留允许分享的配置';
CREATE INDEX ix_public_resource_1 ON public_resource (kind, title);

-- ══ 任务、审稿、问答与调用明细 ══
-- 作品与拆书任务的互斥归属
CREATE TABLE task (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    scope text NOT NULL,
    project_id uuid,
    branch_id uuid,
    study_id uuid,
    kind text NOT NULL,
    chapter_id uuid,
    base_revision uuid,
    author_confirmed_at timestamptz,
    flow_version_id uuid,
    idempotency_key text NOT NULL,
    request_hash text NOT NULL,
    status text NOT NULL,
    generation integer NOT NULL DEFAULT 1,
    input_refs jsonb NOT NULL,
    queue_reason text,
    available_at timestamptz NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK ((scope='project' AND project_id IS NOT NULL AND branch_id IS NOT NULL AND study_id IS NULL AND kind <> 'study') OR (scope='study' AND project_id IS NULL AND branch_id IS NULL AND study_id IS NOT NULL AND kind='study' AND chapter_id IS NULL AND base_revision IS NULL AND flow_version_id IS NULL)),
    CHECK (kind <> 'write' OR (chapter_id IS NOT NULL AND base_revision IS NOT NULL AND author_confirmed_at IS NOT NULL)),
    CHECK (base_revision IS NULL OR chapter_id IS NOT NULL),
    CHECK (status IN ('queued', 'running', 'awaiting_confirmation', 'paused', 'uncertain', 'failed', 'stale', 'completed', 'cancelled')),
    CHECK (generation > 0),
    UNIQUE (owner_id, idempotency_key),
    UNIQUE (owner_id, id),
    UNIQUE (owner_id, project_id, branch_id, id),
    UNIQUE (id, chapter_id, base_revision),
    UNIQUE (owner_id, study_id, id)
);
COMMENT ON TABLE task IS '作品与拆书任务的互斥归属';
COMMENT ON COLUMN task.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN task.scope IS '适用范围';
COMMENT ON COLUMN task.project_id IS '所属作品';
COMMENT ON COLUMN task.branch_id IS '所属剧情分支';
COMMENT ON COLUMN task.study_id IS '私有参考书';
COMMENT ON COLUMN task.kind IS '业务类型';
COMMENT ON COLUMN task.chapter_id IS '所属章节';
COMMENT ON COLUMN task.base_revision IS '生成或编辑的基准版本';
COMMENT ON COLUMN task.author_confirmed_at IS '作者确认本次范围的时间';
COMMENT ON COLUMN task.flow_version_id IS '冻结工作流版本';
COMMENT ON COLUMN task.idempotency_key IS '提交幂等键';
COMMENT ON COLUMN task.request_hash IS '请求内容指纹';
COMMENT ON COLUMN task.status IS '业务状态，独立于启用与删除标识';
COMMENT ON COLUMN task.generation IS '执行代次，旧代次结果不可写回';
COMMENT ON COLUMN task.input_refs IS '已确认来源清单与配置快照';
COMMENT ON COLUMN task.queue_reason IS '排队原因';
COMMENT ON COLUMN task.available_at IS '最早可执行时间';
CREATE INDEX ix_task_1 ON task (owner_id, status, updated_at);
CREATE INDEX ix_task_2 ON task (branch_id, kind, created_at);

-- 工作流节点执行与租约
CREATE TABLE node_run (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    task_id uuid NOT NULL,
    generation integer NOT NULL,
    node_path text NOT NULL,
    round_no integer NOT NULL,
    attempt integer NOT NULL,
    status text NOT NULL,
    lease_until timestamptz,
    lease_owner text,
    output_ref text,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (round_no >= 0),
    CHECK (attempt > 0),
    CHECK (generation > 0),
    UNIQUE (task_id, generation, node_path, round_no, attempt),
    UNIQUE (owner_id, id),
    UNIQUE (owner_id, task_id, id)
);
COMMENT ON TABLE node_run IS '工作流节点执行与租约';
COMMENT ON COLUMN node_run.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN node_run.task_id IS '所属任务';
COMMENT ON COLUMN node_run.generation IS '执行代次，旧代次结果不可写回';
COMMENT ON COLUMN node_run.node_path IS '流程内节点路径';
COMMENT ON COLUMN node_run.round_no IS '修订轮次';
COMMENT ON COLUMN node_run.attempt IS '尝试序号';
COMMENT ON COLUMN node_run.status IS '业务状态，独立于启用与删除标识';
COMMENT ON COLUMN node_run.lease_until IS '租约截止';
COMMENT ON COLUMN node_run.lease_owner IS '当前执行者标记';
COMMENT ON COLUMN node_run.output_ref IS '作者私有输出定位';
CREATE INDEX ix_node_run_1 ON node_run (status, lease_until);

-- 断线可续接的任务事件
CREATE TABLE task_event (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    task_id uuid NOT NULL,
    seq bigint NOT NULL,
    generation integer NOT NULL,
    kind text NOT NULL,
    payload_ref text,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (seq > 0),
    CHECK (generation > 0),
    UNIQUE (task_id, seq),
    UNIQUE (owner_id, task_id, seq)
);
COMMENT ON TABLE task_event IS '断线可续接的任务事件';
COMMENT ON COLUMN task_event.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN task_event.task_id IS '所属任务';
COMMENT ON COLUMN task_event.seq IS '单调递增的序号';
COMMENT ON COLUMN task_event.generation IS '执行代次，旧代次结果不可写回';
COMMENT ON COLUMN task_event.kind IS '业务类型';
COMMENT ON COLUMN task_event.payload_ref IS '当前作者可读取的事件内容引用';

-- 本人站内任务通知
CREATE TABLE notification (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    task_id uuid NOT NULL,
    event_seq bigint NOT NULL,
    read_at timestamptz,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    UNIQUE (task_id, event_seq)
);
COMMENT ON TABLE notification IS '本人站内任务通知';
COMMENT ON COLUMN notification.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN notification.task_id IS '所属任务';
COMMENT ON COLUMN notification.event_seq IS '事件序号';
COMMENT ON COLUMN notification.read_at IS '首次阅读时间';
CREATE INDEX ix_notification_1 ON notification (owner_id, read_at);

-- 事务内登记的待投递事件
CREATE TABLE outbox (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    task_id uuid NOT NULL,
    kind text NOT NULL,
    event_key text NOT NULL,
    deliver_after timestamptz NOT NULL,
    processed_at timestamptz,
    attempt integer NOT NULL DEFAULT 0,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (attempt >= 0),
    UNIQUE (owner_id, event_key)
);
COMMENT ON TABLE outbox IS '事务内登记的待投递事件';
COMMENT ON COLUMN outbox.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN outbox.task_id IS '所属任务';
COMMENT ON COLUMN outbox.kind IS '业务类型';
COMMENT ON COLUMN outbox.event_key IS '事件去重键';
COMMENT ON COLUMN outbox.deliver_after IS '计划投递时间';
COMMENT ON COLUMN outbox.processed_at IS '处理完成时间';
COMMENT ON COLUMN outbox.attempt IS '尝试序号';

-- 可重放的写入请求结果
CREATE TABLE idempotency_record (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    action text NOT NULL,
    request_key text NOT NULL,
    request_hash text NOT NULL,
    result_ref text NOT NULL,
    expires_at timestamptz,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    UNIQUE (owner_id, action, request_key)
);
COMMENT ON TABLE idempotency_record IS '可重放的写入请求结果';
COMMENT ON COLUMN idempotency_record.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN idempotency_record.action IS '业务动作';
COMMENT ON COLUMN idempotency_record.request_key IS '幂等键';
COMMENT ON COLUMN idempotency_record.request_hash IS '请求内容指纹';
COMMENT ON COLUMN idempotency_record.result_ref IS '已完成结果标识';
COMMENT ON COLUMN idempotency_record.expires_at IS '过期时间';

-- 每次实际模型请求的统计明细
CREATE TABLE model_call (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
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
    basis text NOT NULL DEFAULT 'unknown',
    status text NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (input_tokens >= 0 AND output_tokens >= 0 AND amount >= 0),
    CHECK ((basis='unknown' AND amount IS NULL) OR (basis IN ('provider','estimated') AND amount IS NOT NULL AND currency IS NOT NULL)),
    UNIQUE (call_id)
);
COMMENT ON TABLE model_call IS '每次实际模型请求的统计明细';
COMMENT ON COLUMN model_call.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN model_call.node_run_id IS '实际节点执行记录';
COMMENT ON COLUMN model_call.call_id IS '调用唯一标识';
COMMENT ON COLUMN model_call.model_profile_id IS '个人模型配置';
COMMENT ON COLUMN model_call.model_name IS '实际模型名';
COMMENT ON COLUMN model_call.provider_ref IS '服务商回执';
COMMENT ON COLUMN model_call.input_tokens IS '实际输入数';
COMMENT ON COLUMN model_call.output_tokens IS '实际输出数';
COMMENT ON COLUMN model_call.amount IS '金额，未知时留空';
COMMENT ON COLUMN model_call.currency IS '币种';
COMMENT ON COLUMN model_call.basis IS '计费依据';
COMMENT ON COLUMN model_call.status IS '业务状态，独立于启用与删除标识';
CREATE INDEX ix_model_call_1 ON model_call (owner_id, created_at);
CREATE INDEX ix_model_call_2 ON model_call (node_run_id);

-- 历史分析逐章覆盖状态
CREATE TABLE analysis_item (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    task_id uuid NOT NULL,
    chapter_id uuid NOT NULL,
    revision_id uuid NOT NULL,
    config_hash text NOT NULL,
    status text NOT NULL,
    result_ref text,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    UNIQUE (task_id, revision_id)
);
COMMENT ON TABLE analysis_item IS '历史分析逐章覆盖状态';
COMMENT ON COLUMN analysis_item.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN analysis_item.project_id IS '所属作品';
COMMENT ON COLUMN analysis_item.branch_id IS '所属剧情分支';
COMMENT ON COLUMN analysis_item.task_id IS '所属任务';
COMMENT ON COLUMN analysis_item.chapter_id IS '所属章节';
COMMENT ON COLUMN analysis_item.revision_id IS '对应的不可变正文版本';
COMMENT ON COLUMN analysis_item.config_hash IS '配置指纹';
COMMENT ON COLUMN analysis_item.status IS '业务状态，独立于启用与删除标识';
COMMENT ON COLUMN analysis_item.result_ref IS '有效分析结果位置';
CREATE INDEX ix_analysis_item_1 ON analysis_item (revision_id, config_hash);

-- 单章候选与多轮修订
CREATE TABLE suggestion (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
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
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL))
);
COMMENT ON TABLE suggestion IS '单章候选与多轮修订';
COMMENT ON COLUMN suggestion.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN suggestion.project_id IS '所属作品';
COMMENT ON COLUMN suggestion.branch_id IS '所属剧情分支';
COMMENT ON COLUMN suggestion.task_id IS '所属任务';
COMMENT ON COLUMN suggestion.node_run_id IS '实际节点执行记录';
COMMENT ON COLUMN suggestion.chapter_id IS '所属章节';
COMMENT ON COLUMN suggestion.base_revision IS '候选基准版本';
COMMENT ON COLUMN suggestion.range_ref IS '预览选区';
COMMENT ON COLUMN suggestion.candidate_ref IS '候选稿私有定位';
COMMENT ON COLUMN suggestion.status IS '业务状态，独立于启用与删除标识';
CREATE INDEX ix_suggestion_1 ON suggestion (chapter_id, status);

-- 审核问题、证据与例外
CREATE TABLE review_issue (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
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
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL))
);
COMMENT ON TABLE review_issue IS '审核问题、证据与例外';
COMMENT ON COLUMN review_issue.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN review_issue.project_id IS '所属作品';
COMMENT ON COLUMN review_issue.branch_id IS '所属剧情分支';
COMMENT ON COLUMN review_issue.task_id IS '所属任务';
COMMENT ON COLUMN review_issue.node_run_id IS '实际节点执行记录';
COMMENT ON COLUMN review_issue.chapter_id IS '所属章节';
COMMENT ON COLUMN review_issue.revision_id IS '对应的不可变正文版本';
COMMENT ON COLUMN review_issue.kind IS '业务类型';
COMMENT ON COLUMN review_issue.evidence_refs IS '章段版本和核验结果';
COMMENT ON COLUMN review_issue.severity IS '影响级别';
COMMENT ON COLUMN review_issue.disposition IS '处理方式';
COMMENT ON COLUMN review_issue.reason IS '原因说明';
CREATE INDEX ix_review_issue_1 ON review_issue (revision_id, kind);

-- 问答截止章节与角色视角
CREATE TABLE question_scope (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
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
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    UNIQUE (task_id),
    UNIQUE (owner_id, project_id, branch_id, id)
);
COMMENT ON TABLE question_scope IS '问答截止章节与角色视角';
COMMENT ON COLUMN question_scope.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN question_scope.project_id IS '所属作品';
COMMENT ON COLUMN question_scope.branch_id IS '所属剧情分支';
COMMENT ON COLUMN question_scope.task_id IS '所属任务';
COMMENT ON COLUMN question_scope.through_chapter_id IS '截止章节，包含本章';
COMMENT ON COLUMN question_scope.order_version IS '目录顺序版本号';
COMMENT ON COLUMN question_scope.viewpoint_id IS '角色，空为读者';
COMMENT ON COLUMN question_scope.source_manifest IS '检索范围与原文版本';
COMMENT ON COLUMN question_scope.question IS '作者问题';
COMMENT ON COLUMN question_scope.answer IS '只读回答';
COMMENT ON COLUMN question_scope.status IS '业务状态，独立于启用与删除标识';

-- 问答对应的原文证据
CREATE TABLE answer_evidence (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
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
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (range_start >= 0 AND range_end > range_start)
);
COMMENT ON TABLE answer_evidence IS '问答对应的原文证据';
COMMENT ON COLUMN answer_evidence.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN answer_evidence.project_id IS '所属作品';
COMMENT ON COLUMN answer_evidence.branch_id IS '所属剧情分支';
COMMENT ON COLUMN answer_evidence.question_id IS '提问';
COMMENT ON COLUMN answer_evidence.chapter_id IS '所属章节';
COMMENT ON COLUMN answer_evidence.revision_id IS '对应的不可变正文版本';
COMMENT ON COLUMN answer_evidence.paragraph_id IS '正文内稳定段落标识';
COMMENT ON COLUMN answer_evidence.range_start IS '起始字符位置（含）';
COMMENT ON COLUMN answer_evidence.range_end IS '结束字符位置（不含）';
COMMENT ON COLUMN answer_evidence.quote IS '已核对原句';
CREATE INDEX ix_answer_evidence_1 ON answer_evidence (question_id);
CREATE INDEX ix_answer_evidence_2 ON answer_evidence (revision_id);

-- ══ 拆书与方法复用 ══
-- 私人参考书，独立于作品
CREATE TABLE study (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    title text NOT NULL,
    status text NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    UNIQUE (owner_id, id)
);
COMMENT ON TABLE study IS '私人参考书，独立于作品';
COMMENT ON COLUMN study.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN study.title IS '标题';
COMMENT ON COLUMN study.status IS '业务状态，独立于启用与删除标识';
CREATE INDEX ix_study_1 ON study (owner_id, updated_at);

-- 参考书原件和分章版本
CREATE TABLE study_version (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    study_id uuid NOT NULL,
    version integer NOT NULL,
    file_id uuid,
    manifest_hash text NOT NULL,
    source_status text NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (version > 0),
    CHECK ((source_status='available' AND file_id IS NOT NULL) OR (source_status='missing' AND file_id IS NULL)),
    UNIQUE (study_id, version),
    UNIQUE (owner_id, study_id, id)
);
COMMENT ON TABLE study_version IS '参考书原件和分章版本';
COMMENT ON COLUMN study_version.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN study_version.study_id IS '私有参考书';
COMMENT ON COLUMN study_version.version IS '业务内容版本号';
COMMENT ON COLUMN study_version.file_id IS '私有文件';
COMMENT ON COLUMN study_version.manifest_hash IS '分章清单摘要';
COMMENT ON COLUMN study_version.source_status IS '原件可见性';

-- 参考书版本内的独立章节
CREATE TABLE study_chapter (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    study_id uuid NOT NULL,
    version_id uuid NOT NULL,
    chapter_key uuid NOT NULL,
    ordinal integer NOT NULL,
    title text NOT NULL,
    text_ref text,
    checksum text NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (ordinal > 0),
    UNIQUE (version_id, chapter_key),
    UNIQUE (version_id, ordinal),
    UNIQUE (owner_id, study_id, version_id, chapter_key)
);
COMMENT ON TABLE study_chapter IS '参考书版本内的独立章节';
COMMENT ON COLUMN study_chapter.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN study_chapter.study_id IS '私有参考书';
COMMENT ON COLUMN study_chapter.version_id IS '参考书版本';
COMMENT ON COLUMN study_chapter.chapter_key IS '参考章节标识';
COMMENT ON COLUMN study_chapter.ordinal IS '从 1 开始的位置';
COMMENT ON COLUMN study_chapter.title IS '标题';
COMMENT ON COLUMN study_chapter.text_ref IS '原文位置，迁移缺原件时为空';
COMMENT ON COLUMN study_chapter.checksum IS '内容校验值';

-- 拆书分析条件和问题版本
CREATE TABLE study_dimension (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    definition_id uuid NOT NULL,
    version integer NOT NULL,
    name text NOT NULL,
    question text NOT NULL,
    output_schema jsonb NOT NULL,
    example text,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (version > 0),
    UNIQUE (owner_id, definition_id, version),
    UNIQUE (owner_id, id)
);
COMMENT ON TABLE study_dimension IS '拆书分析条件和问题版本';
COMMENT ON COLUMN study_dimension.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN study_dimension.definition_id IS '跨版本稳定定义标识';
COMMENT ON COLUMN study_dimension.version IS '业务内容版本号';
COMMENT ON COLUMN study_dimension.name IS '显示名称';
COMMENT ON COLUMN study_dimension.question IS '分析问题';
COMMENT ON COLUMN study_dimension.output_schema IS '回答结构';
COMMENT ON COLUMN study_dimension.example IS '作者示例';

-- 私人分析模板版本
CREATE TABLE study_template (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    definition_id uuid NOT NULL,
    title text NOT NULL,
    version integer NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (version > 0),
    UNIQUE (owner_id, definition_id, version),
    UNIQUE (owner_id, id)
);
COMMENT ON TABLE study_template IS '私人分析模板版本';
COMMENT ON COLUMN study_template.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN study_template.definition_id IS '跨版本稳定定义标识';
COMMENT ON COLUMN study_template.title IS '标题';
COMMENT ON COLUMN study_template.version IS '业务内容版本号';

-- 模板选定的维度与顺序
CREATE TABLE study_template_item (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    template_version_id uuid NOT NULL,
    dimension_version_id uuid NOT NULL,
    position integer NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    UNIQUE (template_version_id, dimension_version_id),
    UNIQUE (template_version_id, position)
);
COMMENT ON TABLE study_template_item IS '模板选定的维度与顺序';
COMMENT ON COLUMN study_template_item.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN study_template_item.template_version_id IS '模板具体版本';
COMMENT ON COLUMN study_template_item.dimension_version_id IS '维度具体版本';
COMMENT ON COLUMN study_template_item.position IS '排序位置';

-- 一次全书或选章拆解
CREATE TABLE study_run (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    study_id uuid NOT NULL,
    version_id uuid NOT NULL,
    task_id uuid NOT NULL,
    scope text NOT NULL,
    template_version_id uuid,
    dimensions jsonb NOT NULL,
    config_hash text NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (scope IN ('all', 'selected')),
    UNIQUE (task_id),
    UNIQUE (owner_id, study_id, version_id, id),
    UNIQUE (owner_id, id)
);
COMMENT ON TABLE study_run IS '一次全书或选章拆解';
COMMENT ON COLUMN study_run.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN study_run.study_id IS '私有参考书';
COMMENT ON COLUMN study_run.version_id IS '参考书版本';
COMMENT ON COLUMN study_run.task_id IS '所属任务';
COMMENT ON COLUMN study_run.scope IS '适用范围';
COMMENT ON COLUMN study_run.template_version_id IS '分析模板版本';
COMMENT ON COLUMN study_run.dimensions IS '冻结实际维度、问题及格式';
COMMENT ON COLUMN study_run.config_hash IS '配置指纹';
CREATE INDEX ix_study_run_1 ON study_run (study_id, created_at);

-- 拆书运行获准的章节白名单
CREATE TABLE study_selection (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    study_id uuid NOT NULL,
    version_id uuid NOT NULL,
    run_id uuid NOT NULL,
    chapter_key uuid NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    UNIQUE (run_id, chapter_key),
    UNIQUE (owner_id, study_id, version_id, run_id, chapter_key)
);
COMMENT ON TABLE study_selection IS '拆书运行获准的章节白名单';
COMMENT ON COLUMN study_selection.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN study_selection.study_id IS '私有参考书';
COMMENT ON COLUMN study_selection.version_id IS '参考书版本';
COMMENT ON COLUMN study_selection.run_id IS '拆书运行批次';
COMMENT ON COLUMN study_selection.chapter_key IS '参考章节标识';

-- 拆书分段进度和可恢复结果
CREATE TABLE study_item (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    study_id uuid NOT NULL,
    version_id uuid NOT NULL,
    run_id uuid NOT NULL,
    chapter_key uuid NOT NULL,
    part_no integer NOT NULL,
    status text NOT NULL,
    result_ref text,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (part_no > 0),
    CHECK (status IN ('queued', 'running', 'completed', 'failed', 'uncertain', 'cancelled')),
    UNIQUE (run_id, chapter_key, part_no),
    UNIQUE (run_id, chapter_key, part_no, status)
);
COMMENT ON TABLE study_item IS '拆书分段进度和可恢复结果';
COMMENT ON COLUMN study_item.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN study_item.study_id IS '私有参考书';
COMMENT ON COLUMN study_item.version_id IS '参考书版本';
COMMENT ON COLUMN study_item.run_id IS '拆书运行批次';
COMMENT ON COLUMN study_item.chapter_key IS '参考章节标识';
COMMENT ON COLUMN study_item.part_no IS '分片号';
COMMENT ON COLUMN study_item.status IS '业务状态，独立于启用与删除标识';
COMMENT ON COLUMN study_item.result_ref IS '已处理片段引用';
CREATE INDEX ix_study_item_1 ON study_item (run_id, status);

-- 拆书报告与完成范围快照
CREATE TABLE study_report (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    study_id uuid NOT NULL,
    version_id uuid NOT NULL,
    run_id uuid NOT NULL,
    generation integer NOT NULL,
    coverage jsonb NOT NULL,
    summary text NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (generation > 0),
    UNIQUE (run_id, generation),
    UNIQUE (owner_id, study_id, version_id, run_id, id)
);
COMMENT ON TABLE study_report IS '拆书报告与完成范围快照';
COMMENT ON COLUMN study_report.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN study_report.study_id IS '私有参考书';
COMMENT ON COLUMN study_report.version_id IS '参考书版本';
COMMENT ON COLUMN study_report.run_id IS '拆书运行批次';
COMMENT ON COLUMN study_report.generation IS '执行代次，旧代次结果不可写回';
COMMENT ON COLUMN study_report.coverage IS '当次已完成与缺失章节';
COMMENT ON COLUMN study_report.summary IS '内容摘要';

-- 逐维度结论与练习建议
CREATE TABLE study_finding (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    study_id uuid NOT NULL,
    version_id uuid NOT NULL,
    run_id uuid NOT NULL,
    report_id uuid NOT NULL,
    dimension text NOT NULL,
    claim text NOT NULL,
    kind text NOT NULL,
    exercise text,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    UNIQUE (owner_id, study_id, version_id, run_id, id)
);
COMMENT ON TABLE study_finding IS '逐维度结论与练习建议';
COMMENT ON COLUMN study_finding.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN study_finding.study_id IS '私有参考书';
COMMENT ON COLUMN study_finding.version_id IS '参考书版本';
COMMENT ON COLUMN study_finding.run_id IS '拆书运行批次';
COMMENT ON COLUMN study_finding.report_id IS '报告版本';
COMMENT ON COLUMN study_finding.dimension IS '分析维度';
COMMENT ON COLUMN study_finding.claim IS '分析结论';
COMMENT ON COLUMN study_finding.kind IS '业务类型';
COMMENT ON COLUMN study_finding.exercise IS '练习建议';
CREATE INDEX ix_study_finding_1 ON study_finding (report_id, dimension);

-- 限定在同次分析已完成分片内的短引
CREATE TABLE study_evidence (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    study_id uuid NOT NULL,
    version_id uuid NOT NULL,
    run_id uuid NOT NULL,
    finding_id uuid NOT NULL,
    chapter_key uuid NOT NULL,
    part_no integer NOT NULL,
    item_status text NOT NULL DEFAULT 'completed',
    paragraph_id uuid NOT NULL,
    range_start integer NOT NULL,
    range_end integer NOT NULL,
    quote text NOT NULL,
    checksum text NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (item_status = 'completed'),
    CHECK (range_start >= 0 AND range_end > range_start)
);
COMMENT ON TABLE study_evidence IS '限定在同次分析已完成分片内的短引';
COMMENT ON COLUMN study_evidence.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN study_evidence.study_id IS '私有参考书';
COMMENT ON COLUMN study_evidence.version_id IS '参考书版本';
COMMENT ON COLUMN study_evidence.run_id IS '拆书运行批次';
COMMENT ON COLUMN study_evidence.finding_id IS '分析结论';
COMMENT ON COLUMN study_evidence.chapter_key IS '参考章节标识';
COMMENT ON COLUMN study_evidence.part_no IS '来源分片';
COMMENT ON COLUMN study_evidence.item_status IS '只允许已完成片段';
COMMENT ON COLUMN study_evidence.paragraph_id IS '正文内稳定段落标识';
COMMENT ON COLUMN study_evidence.range_start IS '起始字符位置（含）';
COMMENT ON COLUMN study_evidence.range_end IS '结束字符位置（不含）';
COMMENT ON COLUMN study_evidence.quote IS '必要短引';
COMMENT ON COLUMN study_evidence.checksum IS '内容校验值';
CREATE INDEX ix_study_evidence_1 ON study_evidence (finding_id);
CREATE INDEX ix_study_evidence_2 ON study_evidence (run_id, chapter_key, part_no);

-- 作者摘编的待审文风候选
CREATE TABLE style_proposal (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    method_text text NOT NULL,
    source_run_id uuid,
    status text NOT NULL,
    style_profile_id uuid,
    project_id uuid,
    approved_version integer,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK ((status='approved' AND style_profile_id IS NOT NULL AND project_id IS NOT NULL AND approved_version IS NOT NULL) OR (status <> 'approved' AND style_profile_id IS NULL AND approved_version IS NULL))
);
COMMENT ON TABLE style_proposal IS '作者摘编的待审文风候选';
COMMENT ON COLUMN style_proposal.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN style_proposal.method_text IS '作者改写的方法';
COMMENT ON COLUMN style_proposal.source_run_id IS '来源拆书运行，可解除';
COMMENT ON COLUMN style_proposal.status IS '业务状态，独立于启用与删除标识';
COMMENT ON COLUMN style_proposal.style_profile_id IS '明确授权后生成的文风版本';
COMMENT ON COLUMN style_proposal.project_id IS '目标作品';
COMMENT ON COLUMN style_proposal.approved_version IS '审核通过的内容版本';
CREATE INDEX ix_style_proposal_1 ON style_proposal (owner_id, status);

-- ══ 连载、字数与发布记录 ══
-- 日、周与完本目标
CREATE TABLE writing_goal (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    period text NOT NULL,
    metric text NOT NULL,
    target bigint,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (metric IN ('words', 'chapters')),
    CHECK (target > 0)
);
COMMENT ON TABLE writing_goal IS '日、周与完本目标';
COMMENT ON COLUMN writing_goal.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN writing_goal.project_id IS '所属作品';
COMMENT ON COLUMN writing_goal.period IS '统计周期';
COMMENT ON COLUMN writing_goal.metric IS '计量单位';
COMMENT ON COLUMN writing_goal.target IS '正数目标，留空为不设定';
CREATE UNIQUE INDEX uq_writing_goal_live_1 ON writing_goal (project_id, period, metric) WHERE NOT is_deleted;

-- 去重后的手写、采纳与删除字数
CREATE TABLE writing_delta (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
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
    recorded_at timestamptz NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (manual_added >= 0 AND ai_accepted >= 0 AND removed >= 0),
    CHECK (origin NOT IN ('import','restore','switch') OR (manual_added=0 AND ai_accepted=0 AND removed=0)),
    UNIQUE (chapter_id, operation_id)
);
COMMENT ON TABLE writing_delta IS '去重后的手写、采纳与删除字数';
COMMENT ON COLUMN writing_delta.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN writing_delta.project_id IS '所属作品';
COMMENT ON COLUMN writing_delta.branch_id IS '所属剧情分支';
COMMENT ON COLUMN writing_delta.chapter_id IS '所属章节';
COMMENT ON COLUMN writing_delta.revision_id IS '对应的不可变正文版本';
COMMENT ON COLUMN writing_delta.operation_id IS '业务操作标识，用于去重';
COMMENT ON COLUMN writing_delta.manual_added IS '手写新增';
COMMENT ON COLUMN writing_delta.ai_accepted IS '采纳字数';
COMMENT ON COLUMN writing_delta.removed IS '删除字数';
COMMENT ON COLUMN writing_delta.origin IS '写入来源';
COMMENT ON COLUMN writing_delta.recorded_at IS '业务发生时间';
CREATE INDEX ix_writing_delta_1 ON writing_delta (branch_id, recorded_at);

-- 发布序列与缺章占位
CREATE TABLE release_slot (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    queue_version bigint NOT NULL,
    position integer NOT NULL,
    chapter_id uuid,
    kind text NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (queue_version > 0),
    CHECK (position > 0),
    UNIQUE (branch_id, kind, queue_version, position),
    UNIQUE (branch_id, kind, queue_version, chapter_id)
);
COMMENT ON TABLE release_slot IS '发布序列与缺章占位';
COMMENT ON COLUMN release_slot.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN release_slot.project_id IS '所属作品';
COMMENT ON COLUMN release_slot.branch_id IS '所属剧情分支';
COMMENT ON COLUMN release_slot.queue_version IS '发布队列版本号';
COMMENT ON COLUMN release_slot.position IS '排序位置';
COMMENT ON COLUMN release_slot.chapter_id IS '所属章节';
COMMENT ON COLUMN release_slot.kind IS '业务类型';

-- 手工登记的已发布版本
CREATE TABLE release_record (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    project_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    chapter_id uuid NOT NULL,
    revision_id uuid NOT NULL,
    channel text NOT NULL,
    published_at timestamptz NOT NULL,
    marked_at timestamptz NOT NULL,
    queue_version bigint NOT NULL,
    position integer NOT NULL,
    note text,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (position > 0),
    CHECK (queue_version > 0)
);
COMMENT ON TABLE release_record IS '手工登记的已发布版本';
COMMENT ON COLUMN release_record.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN release_record.project_id IS '所属作品';
COMMENT ON COLUMN release_record.branch_id IS '所属剧情分支';
COMMENT ON COLUMN release_record.chapter_id IS '所属章节';
COMMENT ON COLUMN release_record.revision_id IS '对应的不可变正文版本';
COMMENT ON COLUMN release_record.channel IS '实际平台';
COMMENT ON COLUMN release_record.published_at IS '发布时间';
COMMENT ON COLUMN release_record.marked_at IS '登记时间';
COMMENT ON COLUMN release_record.queue_version IS '发布队列版本号';
COMMENT ON COLUMN release_record.position IS '排序位置';
COMMENT ON COLUMN release_record.note IS '补充说明';
CREATE INDEX ix_release_record_1 ON release_record (branch_id, chapter_id);
CREATE INDEX ix_release_record_2 ON release_record (channel, published_at);

-- ══ 备份、导出与迁移 ══
-- 作品、个人资料或站点备份清单
CREATE TABLE backup_manifest (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    scope text NOT NULL,
    project_id uuid,
    schema_version integer NOT NULL,
    storage_key text NOT NULL,
    checksum text NOT NULL,
    verified_at timestamptz,
    entries jsonb NOT NULL,
    base_id uuid,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (scope IN ('project', 'personal', 'site')),
    CHECK ((scope='project') = (project_id IS NOT NULL)),
    CHECK (schema_version > 0),
    UNIQUE (owner_id, id)
);
COMMENT ON TABLE backup_manifest IS '作品、个人资料或站点备份清单';
COMMENT ON COLUMN backup_manifest.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN backup_manifest.scope IS '适用范围';
COMMENT ON COLUMN backup_manifest.project_id IS '所属作品';
COMMENT ON COLUMN backup_manifest.schema_version IS '序列化格式版本';
COMMENT ON COLUMN backup_manifest.storage_key IS '服务端私有存储定位符';
COMMENT ON COLUMN backup_manifest.checksum IS '内容校验值';
COMMENT ON COLUMN backup_manifest.verified_at IS '校验完成时间';
COMMENT ON COLUMN backup_manifest.entries IS '文件、对象和依赖清单';
COMMENT ON COLUMN backup_manifest.base_id IS '后续增量基线';
CREATE INDEX ix_backup_manifest_1 ON backup_manifest (owner_id, scope, created_at);

-- 阅读稿、资料包和整书包的导出进度
CREATE TABLE export_job (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    scope text NOT NULL,
    manifest_id uuid,
    file_id uuid,
    include_study_source boolean NOT NULL DEFAULT false,
    status text NOT NULL,
    expires_at timestamptz,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CHECK (NOT include_study_source OR scope='personal'),
    CHECK (scope IN ('reading', 'project', 'personal', 'study'))
);
COMMENT ON TABLE export_job IS '阅读稿、资料包和整书包的导出进度';
COMMENT ON COLUMN export_job.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN export_job.scope IS '适用范围';
COMMENT ON COLUMN export_job.manifest_id IS '备份或迁移清单';
COMMENT ON COLUMN export_job.file_id IS '私有文件';
COMMENT ON COLUMN export_job.include_study_source IS '是否由本人主动包含拆书原件';
COMMENT ON COLUMN export_job.status IS '业务状态，独立于启用与删除标识';
COMMENT ON COLUMN export_job.expires_at IS '过期时间';
CREATE INDEX ix_export_job_1 ON export_job (owner_id, status);

-- 恢复预览与新副本提交记录
CREATE TABLE restore_job (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    manifest_id uuid NOT NULL,
    mode text NOT NULL,
    status text NOT NULL,
    request_key text NOT NULL,
    restore_mapping jsonb NOT NULL,
    completed_at timestamptz,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    UNIQUE (owner_id, request_key),
    UNIQUE (owner_id, id, manifest_id)
);
COMMENT ON TABLE restore_job IS '恢复预览与新副本提交记录';
COMMENT ON COLUMN restore_job.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN restore_job.manifest_id IS '备份或迁移清单';
COMMENT ON COLUMN restore_job.mode IS '使用模式';
COMMENT ON COLUMN restore_job.status IS '业务状态，独立于启用与删除标识';
COMMENT ON COLUMN restore_job.request_key IS '恢复幂等标识';
COMMENT ON COLUMN restore_job.restore_mapping IS '同名项和缺失授权的处理结果';
COMMENT ON COLUMN restore_job.completed_at IS '完成时间';

-- 逐个迁移对象的身份重映射
CREATE TABLE transfer_item (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid,
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL,
    restore_id uuid NOT NULL,
    manifest_id uuid NOT NULL,
    item_type text NOT NULL,
    source_id uuid NOT NULL,
    target_id uuid,
    state text NOT NULL,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    UNIQUE (restore_id, item_type, source_id)
);
COMMENT ON TABLE transfer_item IS '逐个迁移对象的身份重映射';
COMMENT ON COLUMN transfer_item.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN transfer_item.restore_id IS '本次恢复';
COMMENT ON COLUMN transfer_item.manifest_id IS '备份或迁移清单';
COMMENT ON COLUMN transfer_item.item_type IS '对象类型';
COMMENT ON COLUMN transfer_item.source_id IS '包内原始标识，不能直接授权';
COMMENT ON COLUMN transfer_item.target_id IS '目标标识';
COMMENT ON COLUMN transfer_item.state IS '当前处理状态';

-- 首次安装时初始化服务身份和站点管理员。
-- 使用 psql 执行本文件时传入 Django 密码哈希，例如：
-- psql -X -v ON_ERROR_STOP=1 -v admin_password_hash='<Django password hash>' -f 01-建表设计.sql
-- 不要把明文密码或真实哈希提交到设计文件。正式迁移由 Django 管理，不重复执行本文件。
INSERT INTO account (
    id, created_by, updated_by, username, display_name, password,
    account_kind, is_staff, is_superuser
) VALUES
    (
        '00000000-0000-4000-8000-000000000001',
        '00000000-0000-4000-8000-000000000001',
        '00000000-0000-4000-8000-000000000001',
        '_worker', '系统', NULL, 'service', false, false
    ),
    (
        '00000000-0000-4000-8000-000000000002',
        '00000000-0000-4000-8000-000000000001',
        '00000000-0000-4000-8000-000000000001',
        'admin', '管理员', :'admin_password_hash', 'author', true, false
    );

-- 未删除但停用的记录也占用业务键。按状态流转的唯一性另行限制。
CREATE UNIQUE INDEX uq_finalization_current ON finalization (chapter_id)
    WHERE revoked_at IS NULL AND replaced_at IS NULL AND NOT is_deleted;
CREATE UNIQUE INDEX uq_recovery_code ON account_recovery (owner_id)
    WHERE kind = 'recovery_code' AND used_at IS NULL AND revoked_at IS NULL AND NOT is_deleted;
CREATE INDEX ix_task_ready ON task (available_at, id) WHERE status = 'queued' AND is_enabled AND NOT is_deleted;
CREATE INDEX ix_outbox_pending ON outbox (deliver_after, id) WHERE processed_at IS NULL AND is_enabled AND NOT is_deleted;
CREATE INDEX ix_project_trash ON project (owner_id, deleted_at DESC) WHERE is_deleted;
CREATE INDEX ix_chapter_trash ON chapter (branch_id, deleted_at DESC) WHERE is_deleted;

-- 作品与主分支、章节与版本指针的循环引用在事务末检查入口。其他归属和内容约束立即生效。
ALTER TABLE module_permission ADD FOREIGN KEY (owner_id)
    REFERENCES account (id);
ALTER TABLE invite ADD FOREIGN KEY (issuer_id)
    REFERENCES account (id);
ALTER TABLE invite ADD FOREIGN KEY (redeemed_by)
    REFERENCES account (id);
ALTER TABLE account_recovery ADD FOREIGN KEY (owner_id)
    REFERENCES account (id);
ALTER TABLE device_session ADD FOREIGN KEY (owner_id)
    REFERENCES account (id);
ALTER TABLE author_preference ADD FOREIGN KEY (owner_id)
    REFERENCES account (id);
ALTER TABLE deletion_request ADD FOREIGN KEY (owner_id)
    REFERENCES account (id);
ALTER TABLE audit_event ADD FOREIGN KEY (actor_id)
    REFERENCES account (id);
ALTER TABLE file_object ADD FOREIGN KEY (owner_id)
    REFERENCES account (id);
ALTER TABLE project ADD FOREIGN KEY (owner_id)
    REFERENCES account (id);
ALTER TABLE project ADD FOREIGN KEY (owner_id, cover_id)
    REFERENCES file_object (owner_id, id);
ALTER TABLE project ADD FOREIGN KEY (owner_id, id, main_branch_id)
    REFERENCES branch (owner_id, project_id, id) DEFERRABLE INITIALLY DEFERRED;
ALTER TABLE branch ADD FOREIGN KEY (owner_id, project_id)
    REFERENCES project (owner_id, id);
ALTER TABLE branch ADD FOREIGN KEY (owner_id, project_id, parent_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE branch ADD FOREIGN KEY (owner_id, project_id, parent_id, fork_revision_id)
    REFERENCES revision (owner_id, project_id, branch_id, id);
ALTER TABLE project_override ADD FOREIGN KEY (owner_id, project_id)
    REFERENCES project (owner_id, id);
ALTER TABLE volume ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE chapter ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE chapter ADD FOREIGN KEY (owner_id, project_id, branch_id, volume_id)
    REFERENCES volume (owner_id, project_id, branch_id, id);
ALTER TABLE chapter ADD FOREIGN KEY (id)
    REFERENCES chapter_head (chapter_id) DEFERRABLE INITIALLY DEFERRED;
ALTER TABLE revision ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE revision ADD FOREIGN KEY (owner_id, project_id, branch_id, chapter_id)
    REFERENCES chapter (owner_id, project_id, branch_id, id);
ALTER TABLE revision ADD FOREIGN KEY (owner_id, project_id, branch_id, chapter_id, parent_id)
    REFERENCES revision (owner_id, project_id, branch_id, chapter_id, id);
ALTER TABLE chapter_head ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE chapter_head ADD FOREIGN KEY (owner_id, project_id, branch_id, chapter_id)
    REFERENCES chapter (owner_id, project_id, branch_id, id);
ALTER TABLE chapter_head ADD FOREIGN KEY (owner_id, project_id, branch_id, chapter_id, draft_id)
    REFERENCES revision (owner_id, project_id, branch_id, chapter_id, id);
ALTER TABLE chapter_head ADD FOREIGN KEY (owner_id, project_id, branch_id, chapter_id, final_id)
    REFERENCES revision (owner_id, project_id, branch_id, chapter_id, id);
ALTER TABLE finalization ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE finalization ADD FOREIGN KEY (owner_id, project_id, branch_id, chapter_id, revision_id)
    REFERENCES revision (owner_id, project_id, branch_id, chapter_id, id);
ALTER TABLE paragraph_map ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE paragraph_map ADD FOREIGN KEY (owner_id, project_id, branch_id, old_revision)
    REFERENCES revision (owner_id, project_id, branch_id, id);
ALTER TABLE paragraph_map ADD FOREIGN KEY (owner_id, project_id, branch_id, new_revision)
    REFERENCES revision (owner_id, project_id, branch_id, id);
ALTER TABLE annotation ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE annotation ADD FOREIGN KEY (owner_id, project_id, branch_id, chapter_id, revision_id)
    REFERENCES revision (owner_id, project_id, branch_id, chapter_id, id);
ALTER TABLE annotation ADD FOREIGN KEY (owner_id, project_id, branch_id, current_revision_id)
    REFERENCES revision (owner_id, project_id, branch_id, id);
ALTER TABLE protected_range ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE protected_range ADD FOREIGN KEY (owner_id, project_id, branch_id, chapter_id, revision_id)
    REFERENCES revision (owner_id, project_id, branch_id, chapter_id, id);
ALTER TABLE workspace_state ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE workspace_state ADD FOREIGN KEY (owner_id, device_id)
    REFERENCES device_session (owner_id, id);
ALTER TABLE offline_chapter ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE offline_chapter ADD FOREIGN KEY (owner_id, project_id, branch_id, chapter_id)
    REFERENCES chapter (owner_id, project_id, branch_id, id);
ALTER TABLE snapshot ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE snapshot_item ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE snapshot_item ADD FOREIGN KEY (owner_id, project_id, branch_id, snapshot_id)
    REFERENCES snapshot (owner_id, project_id, branch_id, id);
ALTER TABLE snapshot_item ADD FOREIGN KEY (owner_id, project_id, branch_id, object_id, revision_id)
    REFERENCES revision (owner_id, project_id, branch_id, chapter_id, id);
ALTER TABLE chapter_operation ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE chapter_operation ADD FOREIGN KEY (owner_id, project_id, branch_id, before_snapshot_id)
    REFERENCES snapshot (owner_id, project_id, branch_id, id);
ALTER TABLE chapter_operation ADD FOREIGN KEY (owner_id, project_id, branch_id, after_snapshot_id)
    REFERENCES snapshot (owner_id, project_id, branch_id, id);
ALTER TABLE chapter_operation ADD FOREIGN KEY (owner_id, project_id, branch_id, inverse_of)
    REFERENCES chapter_operation (owner_id, project_id, branch_id, id);
ALTER TABLE chapter_operation ADD FOREIGN KEY (actor_id)
    REFERENCES account (id);
ALTER TABLE import_job ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE import_job ADD FOREIGN KEY (owner_id, file_id)
    REFERENCES file_object (owner_id, id);
ALTER TABLE chapter_handoff ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE chapter_handoff ADD FOREIGN KEY (owner_id, project_id, branch_id, chapter_id, revision_id)
    REFERENCES revision (owner_id, project_id, branch_id, chapter_id, id);
ALTER TABLE world ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE entity_type ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE entity_type ADD FOREIGN KEY (owner_id, project_id, branch_id, world_id)
    REFERENCES world (owner_id, project_id, branch_id, id);
ALTER TABLE entity ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE entity ADD FOREIGN KEY (owner_id, project_id, branch_id, world_id, type_id)
    REFERENCES entity_type (owner_id, project_id, branch_id, world_id, id);
ALTER TABLE alias ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE alias ADD FOREIGN KEY (owner_id, project_id, branch_id, entity_id)
    REFERENCES entity (owner_id, project_id, branch_id, id);
ALTER TABLE branch_clock ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE branch_clock ADD FOREIGN KEY (owner_id, project_id, branch_id, chapter_id)
    REFERENCES chapter (owner_id, project_id, branch_id, id);
ALTER TABLE outline_node ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE outline_node ADD FOREIGN KEY (owner_id, project_id, branch_id, parent_id)
    REFERENCES outline_node (owner_id, project_id, branch_id, id);
ALTER TABLE outline_node ADD FOREIGN KEY (owner_id, project_id, branch_id, chapter_id)
    REFERENCES chapter (owner_id, project_id, branch_id, id);
ALTER TABLE planning_item ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE planning_item ADD FOREIGN KEY (owner_id, project_id, branch_id, outline_id)
    REFERENCES outline_node (owner_id, project_id, branch_id, id);
ALTER TABLE plotline ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE plotline_link ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE plotline_link ADD FOREIGN KEY (owner_id, project_id, branch_id, plotline_id)
    REFERENCES plotline (owner_id, project_id, branch_id, id);
ALTER TABLE plotline_link ADD FOREIGN KEY (owner_id, project_id, branch_id, outline_id)
    REFERENCES outline_node (owner_id, project_id, branch_id, id);
ALTER TABLE foreshadow ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE foreshadow ADD FOREIGN KEY (owner_id, project_id, branch_id, planned_chapter_id)
    REFERENCES chapter (owner_id, project_id, branch_id, id);
ALTER TABLE foreshadow_event ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE foreshadow_event ADD FOREIGN KEY (owner_id, project_id, branch_id, chapter_id, revision_id)
    REFERENCES revision (owner_id, project_id, branch_id, chapter_id, id);
ALTER TABLE foreshadow_event ADD FOREIGN KEY (owner_id, project_id, branch_id, foreshadow_id)
    REFERENCES foreshadow (owner_id, project_id, branch_id, id);
ALTER TABLE story_event ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE story_event ADD FOREIGN KEY (owner_id, project_id, branch_id, chapter_id, revision_id)
    REFERENCES revision (owner_id, project_id, branch_id, chapter_id, id);
ALTER TABLE memory_policy ADD FOREIGN KEY (owner_id, project_id)
    REFERENCES project (owner_id, id);
ALTER TABLE fact ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE fact_source ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE fact_source ADD FOREIGN KEY (owner_id, project_id, branch_id, chapter_id, revision_id)
    REFERENCES revision (owner_id, project_id, branch_id, chapter_id, id);
ALTER TABLE fact_source ADD FOREIGN KEY (owner_id, project_id, branch_id, fact_id)
    REFERENCES fact (owner_id, project_id, branch_id, id);
ALTER TABLE memory_decision ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE memory_decision ADD FOREIGN KEY (owner_id, project_id, branch_id, fact_id)
    REFERENCES fact (owner_id, project_id, branch_id, id);
ALTER TABLE memory_decision ADD FOREIGN KEY (actor_id)
    REFERENCES account (id);
ALTER TABLE knowledge ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE knowledge ADD FOREIGN KEY (owner_id, project_id, branch_id, character_id)
    REFERENCES entity (owner_id, project_id, branch_id, id);
ALTER TABLE knowledge ADD FOREIGN KEY (owner_id, project_id, branch_id, fact_id)
    REFERENCES fact (owner_id, project_id, branch_id, id);
ALTER TABLE knowledge ADD FOREIGN KEY (owner_id, project_id, branch_id, learned_at)
    REFERENCES chapter (owner_id, project_id, branch_id, id);
ALTER TABLE entity_state ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE entity_state ADD FOREIGN KEY (owner_id, project_id, branch_id, event_id)
    REFERENCES story_event (owner_id, project_id, branch_id, id);
ALTER TABLE entity_state ADD FOREIGN KEY (owner_id, project_id, branch_id, source_id)
    REFERENCES fact_source (owner_id, project_id, branch_id, id);
ALTER TABLE entity_state ADD FOREIGN KEY (owner_id, project_id, branch_id, entity_id)
    REFERENCES entity (owner_id, project_id, branch_id, id);
ALTER TABLE relation ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE relation ADD FOREIGN KEY (owner_id, project_id, branch_id, event_id)
    REFERENCES story_event (owner_id, project_id, branch_id, id);
ALTER TABLE relation ADD FOREIGN KEY (owner_id, project_id, branch_id, source_id)
    REFERENCES fact_source (owner_id, project_id, branch_id, id);
ALTER TABLE relation ADD FOREIGN KEY (owner_id, project_id, branch_id, subject_id)
    REFERENCES entity (owner_id, project_id, branch_id, id);
ALTER TABLE relation ADD FOREIGN KEY (owner_id, project_id, branch_id, object_id)
    REFERENCES entity (owner_id, project_id, branch_id, id);
ALTER TABLE derived_record ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE derived_record ADD FOREIGN KEY (owner_id, project_id, branch_id, revision_id)
    REFERENCES revision (owner_id, project_id, branch_id, id);
ALTER TABLE dependency ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE dependency ADD FOREIGN KEY (owner_id, project_id, branch_id, source_version)
    REFERENCES revision (owner_id, project_id, branch_id, id);
ALTER TABLE dependency ADD FOREIGN KEY (owner_id, project_id, branch_id, derived_id)
    REFERENCES derived_record (owner_id, project_id, branch_id, id);
ALTER TABLE invalidation ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE invalidation ADD FOREIGN KEY (owner_id, project_id, branch_id, invalid_version)
    REFERENCES revision (owner_id, project_id, branch_id, id);
ALTER TABLE asset ADD FOREIGN KEY (owner_id)
    REFERENCES account (id);
ALTER TABLE asset ADD FOREIGN KEY (owner_id, file_id)
    REFERENCES file_object (owner_id, id);
ALTER TABLE resource_grant ADD FOREIGN KEY (owner_id, project_id)
    REFERENCES project (owner_id, id);
ALTER TABLE resource_grant ADD FOREIGN KEY (owner_id, asset_id)
    REFERENCES asset (owner_id, id);
ALTER TABLE resource_reference ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE resource_reference ADD FOREIGN KEY (owner_id, project_id, grant_id)
    REFERENCES resource_grant (owner_id, project_id, id);
ALTER TABLE resource_reference ADD FOREIGN KEY (owner_id, project_id, branch_id, revision_id)
    REFERENCES revision (owner_id, project_id, branch_id, id);
ALTER TABLE style_profile ADD FOREIGN KEY (owner_id, project_id)
    REFERENCES project (owner_id, id);
ALTER TABLE data_policy ADD FOREIGN KEY (owner_id, project_id)
    REFERENCES project (owner_id, id);
ALTER TABLE approved_endpoint ADD FOREIGN KEY (approved_by)
    REFERENCES account (id);
ALTER TABLE model_connection ADD FOREIGN KEY (owner_id)
    REFERENCES account (id);
ALTER TABLE model_profile ADD FOREIGN KEY (owner_id)
    REFERENCES account (id);
ALTER TABLE model_profile ADD FOREIGN KEY (owner_id, connection_id)
    REFERENCES model_connection (owner_id, id);
ALTER TABLE model_grant ADD FOREIGN KEY (owner_id, project_id)
    REFERENCES project (owner_id, id);
ALTER TABLE model_grant ADD FOREIGN KEY (owner_id, model_profile_id)
    REFERENCES model_profile (owner_id, id);
ALTER TABLE skill_version ADD FOREIGN KEY (owner_id)
    REFERENCES account (id);
ALTER TABLE skill_version ADD FOREIGN KEY (owner_id, project_id)
    REFERENCES project (owner_id, id);
ALTER TABLE agent_version ADD FOREIGN KEY (owner_id)
    REFERENCES account (id);
ALTER TABLE agent_version ADD FOREIGN KEY (owner_id, project_id)
    REFERENCES project (owner_id, id);
ALTER TABLE flow_version ADD FOREIGN KEY (owner_id)
    REFERENCES account (id);
ALTER TABLE flow_version ADD FOREIGN KEY (owner_id, project_id)
    REFERENCES project (owner_id, id);
ALTER TABLE flow_binding ADD FOREIGN KEY (owner_id)
    REFERENCES account (id);
ALTER TABLE flow_binding ADD FOREIGN KEY (owner_id, flow_version_id)
    REFERENCES flow_version (owner_id, id);
ALTER TABLE flow_binding ADD FOREIGN KEY (owner_id, agent_version_id)
    REFERENCES agent_version (owner_id, id);
ALTER TABLE flow_binding ADD FOREIGN KEY (owner_id, model_profile_id)
    REFERENCES model_profile (owner_id, id);
ALTER TABLE skill_grant ADD FOREIGN KEY (owner_id)
    REFERENCES account (id);
ALTER TABLE skill_grant ADD FOREIGN KEY (owner_id, agent_version_id)
    REFERENCES agent_version (owner_id, id);
ALTER TABLE skill_grant ADD FOREIGN KEY (owner_id, skill_version_id)
    REFERENCES skill_version (owner_id, id);
ALTER TABLE submission ADD FOREIGN KEY (owner_id)
    REFERENCES account (id);
ALTER TABLE submission ADD FOREIGN KEY (reviewed_by)
    REFERENCES account (id);
ALTER TABLE public_resource ADD FOREIGN KEY (submission_id)
    REFERENCES submission (id);
ALTER TABLE task ADD FOREIGN KEY (owner_id)
    REFERENCES account (id);
ALTER TABLE task ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE task ADD FOREIGN KEY (owner_id, project_id, branch_id, chapter_id)
    REFERENCES chapter (owner_id, project_id, branch_id, id);
ALTER TABLE task ADD FOREIGN KEY (owner_id, flow_version_id)
    REFERENCES flow_version (owner_id, id);
ALTER TABLE task ADD FOREIGN KEY (owner_id, project_id, branch_id, chapter_id, base_revision)
    REFERENCES revision (owner_id, project_id, branch_id, chapter_id, id);
ALTER TABLE task ADD FOREIGN KEY (owner_id, study_id)
    REFERENCES study (owner_id, id);
ALTER TABLE node_run ADD FOREIGN KEY (owner_id)
    REFERENCES account (id);
ALTER TABLE node_run ADD FOREIGN KEY (owner_id, task_id)
    REFERENCES task (owner_id, id);
ALTER TABLE task_event ADD FOREIGN KEY (owner_id)
    REFERENCES account (id);
ALTER TABLE task_event ADD FOREIGN KEY (owner_id, task_id)
    REFERENCES task (owner_id, id);
ALTER TABLE notification ADD FOREIGN KEY (owner_id)
    REFERENCES account (id);
ALTER TABLE notification ADD FOREIGN KEY (owner_id, task_id, event_seq)
    REFERENCES task_event (owner_id, task_id, seq);
ALTER TABLE outbox ADD FOREIGN KEY (owner_id)
    REFERENCES account (id);
ALTER TABLE outbox ADD FOREIGN KEY (owner_id, task_id)
    REFERENCES task (owner_id, id);
ALTER TABLE idempotency_record ADD FOREIGN KEY (owner_id)
    REFERENCES account (id);
ALTER TABLE model_call ADD FOREIGN KEY (owner_id)
    REFERENCES account (id);
ALTER TABLE model_call ADD FOREIGN KEY (owner_id, node_run_id)
    REFERENCES node_run (owner_id, id);
ALTER TABLE model_call ADD FOREIGN KEY (owner_id, model_profile_id)
    REFERENCES model_profile (owner_id, id);
ALTER TABLE analysis_item ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE analysis_item ADD FOREIGN KEY (owner_id, project_id, branch_id, chapter_id, revision_id)
    REFERENCES revision (owner_id, project_id, branch_id, chapter_id, id);
ALTER TABLE analysis_item ADD FOREIGN KEY (owner_id, project_id, branch_id, task_id)
    REFERENCES task (owner_id, project_id, branch_id, id);
ALTER TABLE suggestion ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE suggestion ADD FOREIGN KEY (owner_id, project_id, branch_id, chapter_id, base_revision)
    REFERENCES revision (owner_id, project_id, branch_id, chapter_id, id);
ALTER TABLE suggestion ADD FOREIGN KEY (owner_id, project_id, branch_id, task_id)
    REFERENCES task (owner_id, project_id, branch_id, id);
ALTER TABLE suggestion ADD FOREIGN KEY (owner_id, task_id, node_run_id)
    REFERENCES node_run (owner_id, task_id, id);
ALTER TABLE suggestion ADD FOREIGN KEY (task_id, chapter_id, base_revision)
    REFERENCES task (id, chapter_id, base_revision);
ALTER TABLE review_issue ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE review_issue ADD FOREIGN KEY (owner_id, project_id, branch_id, chapter_id, revision_id)
    REFERENCES revision (owner_id, project_id, branch_id, chapter_id, id);
ALTER TABLE review_issue ADD FOREIGN KEY (owner_id, project_id, branch_id, task_id)
    REFERENCES task (owner_id, project_id, branch_id, id);
ALTER TABLE review_issue ADD FOREIGN KEY (owner_id, task_id, node_run_id)
    REFERENCES node_run (owner_id, task_id, id);
ALTER TABLE question_scope ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE question_scope ADD FOREIGN KEY (owner_id, project_id, branch_id, through_chapter_id)
    REFERENCES chapter (owner_id, project_id, branch_id, id);
ALTER TABLE question_scope ADD FOREIGN KEY (owner_id, project_id, branch_id, viewpoint_id)
    REFERENCES entity (owner_id, project_id, branch_id, id);
ALTER TABLE question_scope ADD FOREIGN KEY (owner_id, project_id, branch_id, task_id)
    REFERENCES task (owner_id, project_id, branch_id, id);
ALTER TABLE answer_evidence ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE answer_evidence ADD FOREIGN KEY (owner_id, project_id, branch_id, chapter_id, revision_id)
    REFERENCES revision (owner_id, project_id, branch_id, chapter_id, id);
ALTER TABLE answer_evidence ADD FOREIGN KEY (owner_id, project_id, branch_id, question_id)
    REFERENCES question_scope (owner_id, project_id, branch_id, id);
ALTER TABLE study ADD FOREIGN KEY (owner_id)
    REFERENCES account (id);
ALTER TABLE study_version ADD FOREIGN KEY (owner_id, study_id)
    REFERENCES study (owner_id, id);
ALTER TABLE study_version ADD FOREIGN KEY (owner_id, file_id)
    REFERENCES file_object (owner_id, id);
ALTER TABLE study_chapter ADD FOREIGN KEY (owner_id, study_id, version_id)
    REFERENCES study_version (owner_id, study_id, id);
ALTER TABLE study_dimension ADD FOREIGN KEY (owner_id)
    REFERENCES account (id);
ALTER TABLE study_template ADD FOREIGN KEY (owner_id)
    REFERENCES account (id);
ALTER TABLE study_template_item ADD FOREIGN KEY (owner_id)
    REFERENCES account (id);
ALTER TABLE study_template_item ADD FOREIGN KEY (owner_id, template_version_id)
    REFERENCES study_template (owner_id, id);
ALTER TABLE study_template_item ADD FOREIGN KEY (owner_id, dimension_version_id)
    REFERENCES study_dimension (owner_id, id);
ALTER TABLE study_run ADD FOREIGN KEY (owner_id, study_id, version_id)
    REFERENCES study_version (owner_id, study_id, id);
ALTER TABLE study_run ADD FOREIGN KEY (owner_id, template_version_id)
    REFERENCES study_template (owner_id, id);
ALTER TABLE study_run ADD FOREIGN KEY (owner_id, study_id, task_id)
    REFERENCES task (owner_id, study_id, id);
ALTER TABLE study_selection ADD FOREIGN KEY (owner_id, study_id, version_id)
    REFERENCES study_version (owner_id, study_id, id);
ALTER TABLE study_selection ADD FOREIGN KEY (owner_id, study_id, version_id, run_id)
    REFERENCES study_run (owner_id, study_id, version_id, id);
ALTER TABLE study_selection ADD FOREIGN KEY (owner_id, study_id, version_id, chapter_key)
    REFERENCES study_chapter (owner_id, study_id, version_id, chapter_key);
ALTER TABLE study_item ADD FOREIGN KEY (owner_id, study_id, version_id)
    REFERENCES study_version (owner_id, study_id, id);
ALTER TABLE study_item ADD FOREIGN KEY (owner_id, study_id, version_id, run_id, chapter_key)
    REFERENCES study_selection (owner_id, study_id, version_id, run_id, chapter_key);
ALTER TABLE study_report ADD FOREIGN KEY (owner_id, study_id, version_id)
    REFERENCES study_version (owner_id, study_id, id);
ALTER TABLE study_report ADD FOREIGN KEY (owner_id, study_id, version_id, run_id)
    REFERENCES study_run (owner_id, study_id, version_id, id);
ALTER TABLE study_finding ADD FOREIGN KEY (owner_id, study_id, version_id)
    REFERENCES study_version (owner_id, study_id, id);
ALTER TABLE study_finding ADD FOREIGN KEY (owner_id, study_id, version_id, run_id, report_id)
    REFERENCES study_report (owner_id, study_id, version_id, run_id, id);
ALTER TABLE study_evidence ADD FOREIGN KEY (owner_id, study_id, version_id)
    REFERENCES study_version (owner_id, study_id, id);
ALTER TABLE study_evidence ADD FOREIGN KEY (owner_id, study_id, version_id, run_id, finding_id)
    REFERENCES study_finding (owner_id, study_id, version_id, run_id, id);
ALTER TABLE study_evidence ADD FOREIGN KEY (run_id, chapter_key, part_no, item_status)
    REFERENCES study_item (run_id, chapter_key, part_no, status);
ALTER TABLE study_evidence ADD FOREIGN KEY (owner_id, study_id, version_id, run_id, chapter_key)
    REFERENCES study_selection (owner_id, study_id, version_id, run_id, chapter_key);
ALTER TABLE style_proposal ADD FOREIGN KEY (owner_id)
    REFERENCES account (id);
ALTER TABLE style_proposal ADD FOREIGN KEY (owner_id, source_run_id)
    REFERENCES study_run (owner_id, id);
ALTER TABLE style_proposal ADD FOREIGN KEY (owner_id, project_id)
    REFERENCES project (owner_id, id);
ALTER TABLE style_proposal ADD FOREIGN KEY (owner_id, project_id, style_profile_id, approved_version)
    REFERENCES style_profile (owner_id, project_id, id, version);
ALTER TABLE writing_goal ADD FOREIGN KEY (owner_id, project_id)
    REFERENCES project (owner_id, id);
ALTER TABLE writing_delta ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE writing_delta ADD FOREIGN KEY (owner_id, project_id, branch_id, chapter_id, revision_id)
    REFERENCES revision (owner_id, project_id, branch_id, chapter_id, id);
ALTER TABLE release_slot ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE release_slot ADD FOREIGN KEY (owner_id, project_id, branch_id, chapter_id)
    REFERENCES chapter (owner_id, project_id, branch_id, id);
ALTER TABLE release_record ADD FOREIGN KEY (owner_id, project_id, branch_id)
    REFERENCES branch (owner_id, project_id, id);
ALTER TABLE release_record ADD FOREIGN KEY (owner_id, project_id, branch_id, chapter_id, revision_id)
    REFERENCES revision (owner_id, project_id, branch_id, chapter_id, id);
ALTER TABLE backup_manifest ADD FOREIGN KEY (owner_id)
    REFERENCES account (id);
ALTER TABLE backup_manifest ADD FOREIGN KEY (owner_id, project_id)
    REFERENCES project (owner_id, id);
ALTER TABLE backup_manifest ADD FOREIGN KEY (owner_id, base_id)
    REFERENCES backup_manifest (owner_id, id);
ALTER TABLE export_job ADD FOREIGN KEY (owner_id)
    REFERENCES account (id);
ALTER TABLE export_job ADD FOREIGN KEY (owner_id, manifest_id)
    REFERENCES backup_manifest (owner_id, id);
ALTER TABLE export_job ADD FOREIGN KEY (owner_id, file_id)
    REFERENCES file_object (owner_id, id);
ALTER TABLE restore_job ADD FOREIGN KEY (owner_id)
    REFERENCES account (id);
ALTER TABLE restore_job ADD FOREIGN KEY (owner_id, manifest_id)
    REFERENCES backup_manifest (owner_id, id);
ALTER TABLE transfer_item ADD FOREIGN KEY (owner_id)
    REFERENCES account (id);
ALTER TABLE transfer_item ADD FOREIGN KEY (owner_id, restore_id, manifest_id)
    REFERENCES restore_job (owner_id, id, manifest_id);

-- 将统一操作者外键、字段注释与写入规则挂到本设计的全部表，含账号自身。
DO $$
DECLARE
    rel text;
    col text;
    cfg record;
BEGIN
    FOR cfg IN SELECT * FROM (VALUES
        ('account', 'mutable', 'site'),
        ('site_policy', 'mutable', 'site'),
        ('module_permission', 'mutable', 'user'),
        ('invite', 'mutable', 'site'),
        ('account_recovery', 'mutable', 'user'),
        ('device_session', 'mutable', 'user'),
        ('author_preference', 'mutable', 'user'),
        ('deletion_request', 'mutable', 'user'),
        ('audit_event', 'fixed', 'site'),
        ('file_object', 'mutable', 'user'),
        ('project', 'mutable', 'user'),
        ('branch', 'mutable', 'project'),
        ('project_override', 'mutable', 'project'),
        ('volume', 'mutable', 'book'),
        ('chapter', 'mutable', 'book'),
        ('revision', 'fixed', 'book'),
        ('chapter_head', 'mutable', 'book'),
        ('finalization', 'mutable', 'book'),
        ('paragraph_map', 'fixed', 'book'),
        ('annotation', 'mutable', 'book'),
        ('protected_range', 'mutable', 'book'),
        ('workspace_state', 'mutable', 'book'),
        ('offline_chapter', 'fixed', 'book'),
        ('snapshot', 'fixed', 'book'),
        ('snapshot_item', 'fixed', 'book'),
        ('chapter_operation', 'fixed', 'book'),
        ('import_job', 'mutable', 'book'),
        ('chapter_handoff', 'mutable', 'book'),
        ('world', 'mutable', 'book'),
        ('entity_type', 'fixed', 'book'),
        ('entity', 'mutable', 'book'),
        ('alias', 'mutable', 'book'),
        ('branch_clock', 'mutable', 'book'),
        ('outline_node', 'mutable', 'book'),
        ('planning_item', 'mutable', 'book'),
        ('plotline', 'mutable', 'book'),
        ('plotline_link', 'mutable', 'book'),
        ('foreshadow', 'mutable', 'book'),
        ('foreshadow_event', 'fixed', 'book'),
        ('story_event', 'mutable', 'book'),
        ('memory_policy', 'mutable', 'project'),
        ('fact', 'mutable', 'book'),
        ('fact_source', 'fixed', 'book'),
        ('memory_decision', 'fixed', 'book'),
        ('knowledge', 'mutable', 'book'),
        ('entity_state', 'mutable', 'book'),
        ('relation', 'mutable', 'book'),
        ('derived_record', 'mutable', 'book'),
        ('dependency', 'mutable', 'book'),
        ('invalidation', 'fixed', 'book'),
        ('asset', 'mutable', 'user'),
        ('resource_grant', 'mutable', 'project'),
        ('resource_reference', 'mutable', 'book'),
        ('style_profile', 'mutable', 'project'),
        ('data_policy', 'mutable', 'project'),
        ('approved_endpoint', 'mutable', 'site'),
        ('model_connection', 'mutable', 'user'),
        ('model_profile', 'mutable', 'user'),
        ('model_grant', 'mutable', 'project'),
        ('skill_version', 'fixed', 'user'),
        ('agent_version', 'fixed', 'user'),
        ('flow_version', 'fixed', 'user'),
        ('flow_binding', 'mutable', 'user'),
        ('skill_grant', 'mutable', 'user'),
        ('submission', 'mutable', 'user'),
        ('public_resource', 'mutable', 'site'),
        ('task', 'mutable', 'user'),
        ('node_run', 'mutable', 'user'),
        ('task_event', 'fixed', 'user'),
        ('notification', 'mutable', 'user'),
        ('outbox', 'mutable', 'user'),
        ('idempotency_record', 'mutable', 'user'),
        ('model_call', 'mutable', 'user'),
        ('analysis_item', 'mutable', 'book'),
        ('suggestion', 'mutable', 'book'),
        ('review_issue', 'mutable', 'book'),
        ('question_scope', 'mutable', 'book'),
        ('answer_evidence', 'fixed', 'book'),
        ('study', 'mutable', 'user'),
        ('study_version', 'mutable', 'study'),
        ('study_chapter', 'mutable', 'edition'),
        ('study_dimension', 'fixed', 'user'),
        ('study_template', 'fixed', 'user'),
        ('study_template_item', 'fixed', 'user'),
        ('study_run', 'fixed', 'edition'),
        ('study_selection', 'fixed', 'edition'),
        ('study_item', 'mutable', 'edition'),
        ('study_report', 'fixed', 'edition'),
        ('study_finding', 'fixed', 'edition'),
        ('study_evidence', 'fixed', 'edition'),
        ('style_proposal', 'mutable', 'user'),
        ('writing_goal', 'mutable', 'project'),
        ('writing_delta', 'fixed', 'book'),
        ('release_slot', 'mutable', 'book'),
        ('release_record', 'fixed', 'book'),
        ('backup_manifest', 'mutable', 'user'),
        ('export_job', 'mutable', 'user'),
        ('restore_job', 'mutable', 'user'),
        ('transfer_item', 'mutable', 'user')
    ) AS spec(tbl, behavior, scope) LOOP
        rel := cfg.tbl;
        FOREACH col IN ARRAY ARRAY['created_by','updated_by','deleted_by'] LOOP
            EXECUTE format('ALTER TABLE lullomi.%I ADD FOREIGN KEY (%I) REFERENCES lullomi.account(id)', rel, col);
        END LOOP;
        EXECUTE format('CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.%I FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record(%L, %L)', rel, cfg.behavior, cfg.scope);
        EXECUTE format('COMMENT ON COLUMN lullomi.%I.id IS %L', rel, '主键，生成后不可变');
        EXECUTE format('COMMENT ON COLUMN lullomi.%I.created_at IS %L', rel, '创建时间，写入后不可变');
        EXECUTE format('COMMENT ON COLUMN lullomi.%I.updated_at IS %L', rel, '修改时间，每次更新时刷新');
        EXECUTE format('COMMENT ON COLUMN lullomi.%I.created_by IS %L', rel, '创建人，引用账号，写入后不可变');
        EXECUTE format('COMMENT ON COLUMN lullomi.%I.updated_by IS %L', rel, '修改人，引用本次事务的操作者');
        EXECUTE format('COMMENT ON COLUMN lullomi.%I.is_enabled IS %L', rel, '启用标识，停用记录不能参与业务');
        EXECUTE format('COMMENT ON COLUMN lullomi.%I.is_deleted IS %L', rel, '删除标识，回收后为真');
        EXECUTE format('COMMENT ON COLUMN lullomi.%I.deleted_at IS %L', rel, '本次逻辑删除时间，恢复后清空');
        EXECUTE format('COMMENT ON COLUMN lullomi.%I.deleted_by IS %L', rel, '本次删除人，恢复后清空');
        EXECUTE format('COMMENT ON COLUMN lullomi.%I.lock_version IS %L', rel, '并发版本号，每次写入递增');
    END LOOP;
END;
$$;
COMMIT;
