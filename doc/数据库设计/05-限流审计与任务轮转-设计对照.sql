-- PostgreSQL 16+，适用于 0002（独立设计库已执行 04），目标 domains.0003_review_controls。
-- 先停 API 与 Worker、备份并核验。服务身份和 stamp_record 必须存在，旧计数原样保留。
-- 仅用于独立设计库对照，不用于部署，不可与对应 Django 迁移叠加。重复执行会报错并回滚。
BEGIN;
SET LOCAL lullomi.actor_id = '00000000-0000-4000-8000-000000000001';
ALTER TABLE lullomi.rate_limit_bucket
    DROP CONSTRAINT rate_limit_bucket_pkey,
    ADD COLUMN id uuid DEFAULT gen_random_uuid() PRIMARY KEY,
    ADD COLUMN created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    ADD COLUMN updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    ADD COLUMN created_by uuid NOT NULL DEFAULT '00000000-0000-4000-8000-000000000001' REFERENCES lullomi.account(id),
    ADD COLUMN updated_by uuid NOT NULL DEFAULT '00000000-0000-4000-8000-000000000001' REFERENCES lullomi.account(id),
    ADD COLUMN is_enabled boolean NOT NULL DEFAULT true,
    ADD COLUMN is_deleted boolean NOT NULL DEFAULT false,
    ADD COLUMN deleted_at timestamptz,
    ADD COLUMN deleted_by uuid REFERENCES lullomi.account(id),
    ADD COLUMN lock_version bigint NOT NULL DEFAULT 1,
    ADD UNIQUE (key),
    ADD CHECK (lock_version >= 1 AND updated_at >= created_at),
    ADD CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL));
ALTER TABLE lullomi.rate_limit_bucket ALTER COLUMN created_by DROP DEFAULT, ALTER COLUMN updated_by DROP DEFAULT;
CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.rate_limit_bucket
    FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'site');
COMMENT ON TABLE lullomi.rate_limit_bucket IS '公开注册和登录的共享限流窗口';
COMMENT ON COLUMN lullomi.rate_limit_bucket.id IS '主键，生成后不可变';
COMMENT ON COLUMN lullomi.rate_limit_bucket.created_at IS '创建时间，写入后不可变';
COMMENT ON COLUMN lullomi.rate_limit_bucket.updated_at IS '修改时间，每次更新时刷新';
COMMENT ON COLUMN lullomi.rate_limit_bucket.created_by IS '创建人，引用账号，写入后不可变';
COMMENT ON COLUMN lullomi.rate_limit_bucket.updated_by IS '修改人，引用本次事务的操作者';
COMMENT ON COLUMN lullomi.rate_limit_bucket.is_enabled IS '启用标识，停用记录不能参与业务';
COMMENT ON COLUMN lullomi.rate_limit_bucket.is_deleted IS '删除标识，回收后为真';
COMMENT ON COLUMN lullomi.rate_limit_bucket.deleted_at IS '本次逻辑删除时间，恢复后清空';
COMMENT ON COLUMN lullomi.rate_limit_bucket.deleted_by IS '本次删除人，恢复后清空';
COMMENT ON COLUMN lullomi.rate_limit_bucket.lock_version IS '并发版本号，每次写入递增';
COMMENT ON COLUMN lullomi.rate_limit_bucket.key IS '入口和维度摘要组成的唯一限流键';
COMMENT ON COLUMN lullomi.rate_limit_bucket.window_start IS '该键当前限流窗口的起点';
COMMENT ON COLUMN lullomi.rate_limit_bucket.attempts IS '该窗口已计入的请求次数';
CREATE INDEX ix_task_event_owner_started ON lullomi.task_event (owner_id, created_at DESC)
    WHERE kind = 'started' AND is_enabled AND NOT is_deleted;
-- 预期无旧计数丢失，触发器、唯一键与轮转索引由 03-约束验证.sql 进一步验证。
SELECT count(*) AS retained_buckets FROM lullomi.rate_limit_bucket;
COMMIT;
-- 执行后单独运行 03-约束验证.sql，应为 100 表。回退须停机并切回 0002 代码。
-- 下列反向事务保留键、窗口和计数，移除新增审计信息。需完整历史时使用已核验的升级前副本。
/*
BEGIN;
DROP INDEX lullomi.ix_task_event_owner_started;
DROP TRIGGER stamp_record ON lullomi.rate_limit_bucket;
COMMENT ON TABLE lullomi.rate_limit_bucket IS NULL;
COMMENT ON COLUMN lullomi.rate_limit_bucket.key IS NULL;
COMMENT ON COLUMN lullomi.rate_limit_bucket.window_start IS NULL;
COMMENT ON COLUMN lullomi.rate_limit_bucket.attempts IS NULL;
ALTER TABLE lullomi.rate_limit_bucket
    DROP CONSTRAINT rate_limit_bucket_key_key,
    DROP COLUMN id, DROP COLUMN created_at, DROP COLUMN updated_at,
    DROP COLUMN created_by, DROP COLUMN updated_by, DROP COLUMN is_enabled,
    DROP COLUMN is_deleted, DROP COLUMN deleted_at, DROP COLUMN deleted_by,
    DROP COLUMN lock_version, ADD PRIMARY KEY (key);
COMMIT;
*/
